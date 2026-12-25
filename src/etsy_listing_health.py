"""Etsy Listing Health Checker — public data only, no login, no scraping.

The caller supplies fields anyone can see on a public listing page (or in
their own shop export): title, price, photo/video counts, shipping,
processing, returns, description, tags, attributes, variations, FAQ.
This module NEVER fetches etsy.com (or anywhere): there is no network
code here at all. A listing URL is parsed for its ID only, never opened.

Wedge vs sibling tools: TagForge audits SEO/tags deeply; Weekly Seller
Audit triages views/sales. This checks buyer-facing completeness and
public inconsistencies (e.g. title says "free shipping", shipping isn't)
that cost the click-to-cart step. Scores are a transparent heuristic,
not Etsy ranking/conversion data. Not affiliated with Etsy.

Field limits date-stamped: title <=140 chars, 13 tags x <=20 chars,
up to 20 photos / 2 videos (photo limit rose from 10 in Oct 2025 per
Etsy listing help summaries checked Dec 25, 2026 — verify on the live
form; if the form disagrees, the form wins).
"""
import csv
import io
import math
import re
import unicodedata
from collections import Counter
from datetime import date
from urllib.parse import urlparse

RULES_AS_OF = "2026-12-25"
NOTE = ("Heuristic check of public, caller-supplied fields only. No scraping, "
        "no login, no Etsy ranking/search/conversion data. Not affiliated "
        "with or endorsed by Etsy. Etsy is a trademark of Etsy, Inc.")
MAX_LISTINGS = 100
MAX_CSV_CHARS = 2_000_000

# Core fields drive the confidence figure; missing optional fields are
# reported as unknown rather than silently assumed good or bad.
CORE_FIELDS = ("title", "price", "photo_count", "description",
               "shipping_cost", "processing_min_days", "tags")
PII_HINTS = ("buyer", "email", "address", "phone", "recipient", "ship_to_name",
             "customer_name", "full_name", "street", "zip", "postal")


def _s(v, cap=20000):
    if v is None:
        return ""
    if not isinstance(v, str):
        raise ValueError("expected string")
    return re.sub(r"[\x00-\x1f\x7f]", " ", v).strip()[:cap]


def _num(v, name, lo=None, hi=None):
    if v is None or v == "":
        return None
    if isinstance(v, bool) or not isinstance(v, (int, float)):
        raise ValueError(f"{name} must be a number")
    if not math.isfinite(v):
        raise ValueError(f"{name} must be finite")
    if lo is not None and v < lo:
        raise ValueError(f"{name} must be >= {lo}")
    if hi is not None and v > hi:
        raise ValueError(f"{name} must be <= {hi}")
    return float(v)


def _int(v, name, lo=0, hi=100000):
    n = _num(v, name, lo, hi)
    return None if n is None else int(n)


def _bool(v, name):
    if v is None or v == "":
        return None
    if not isinstance(v, bool):
        raise ValueError(f"{name} must be true/false")
    return v


def _str_list(v, name, cap=100):
    if v is None:
        return None
    if not isinstance(v, list) or len(v) > cap or not all(
            isinstance(x, str) and len(x) <= 500 for x in v):
        raise ValueError(f"{name} must be a list of <= {cap} strings <=500 chars")
    return [_s(x, 500) for x in v if _s(x, 500)]


def _norm(s):
    s = unicodedata.normalize("NFKD", s.lower())
    s = "".join(c for c in s if not unicodedata.combining(c))
    return re.sub(r"\s+", " ", re.sub(r"[^a-z0-9 ]", " ", s)).strip()


def parse_listing_url(url):
    """Extract listing ID/slug from a public Etsy URL. Parses text only —
    the URL is never fetched. Rejects credentials and non-Etsy hosts so a
    pasted login/redirect link can't be mistaken for a listing."""
    u = _s(url, 2000)
    if not u:
        raise ValueError("url is required")
    p = urlparse(u if "://" in u else "https://" + u)
    host = (p.hostname or "").lower()
    if p.username or p.password:
        raise ValueError("url contains credentials; paste the plain public listing URL")
    if host not in ("etsy.com", "www.etsy.com"):
        raise ValueError(f"not an etsy.com URL (host: {host or 'none'})")
    m = re.match(r"^/listing/(\d{1,20})(?:/([^/?#]+))?", p.path)
    if not m:
        raise ValueError("not a listing URL; expected etsy.com/listing/<id>/<slug>")
    return {"listing_id": m.group(1), "slug": m.group(2) or "",
            "canonical_url": f"https://www.etsy.com/listing/{m.group(1)}",
            "fetched": False,
            "note": "ID extracted from the URL text only. Nothing was fetched; "
                    "paste the public fields (or your export row) to check health."}


def check_listing_health(listing=None, as_of=None):
    """Score one listing 0-100 across media / offer / description /
    findability-basics / completeness. Every deduction names its fix."""
    if not isinstance(listing, dict):
        raise ValueError("listing must be an object of public fields")
    if len(listing) > 60:
        raise ValueError("listing has too many fields (max 60)")
    today = None
    if as_of:
        try:
            today = date.fromisoformat(_s(as_of, 10))
        except ValueError:
            raise ValueError("as_of must be YYYY-MM-DD")

    title = _s(listing.get("title"), 500)
    desc = _s(listing.get("description"))
    price = _num(listing.get("price"), "price", 0, 10_000_000)
    sale_price = _num(listing.get("sale_price"), "sale_price", 0, 10_000_000)
    currency = _s(listing.get("currency"), 10).upper()
    photos = _int(listing.get("photo_count"), "photo_count", 0, 100)
    videos = _int(listing.get("video_count"), "video_count", 0, 20)
    alt = _int(listing.get("photos_with_alt_text"), "photos_with_alt_text", 0, 100)
    min_px = _int(listing.get("smallest_photo_px"), "smallest_photo_px", 0, 50000)
    ship_cost = _num(listing.get("shipping_cost"), "shipping_cost", 0, 100000)
    free_ship = _bool(listing.get("free_shipping"), "free_shipping")
    if free_ship is None and ship_cost is not None:
        free_ship = ship_cost == 0
    ships_to = _int(listing.get("ships_to_countries"), "ships_to_countries", 0, 300)
    proc_min = _int(listing.get("processing_min_days"), "processing_min_days", 0, 365)
    proc_max = _int(listing.get("processing_max_days"), "processing_max_days", 0, 365)
    returns = _bool(listing.get("accepts_returns"), "accepts_returns")
    return_days = _int(listing.get("return_window_days"), "return_window_days", 0, 3650)
    tags = _str_list(listing.get("tags"), "tags")
    attrs = _str_list(listing.get("attributes"), "attributes")
    materials = _str_list(listing.get("materials"), "materials")
    variations = _int(listing.get("variation_count"), "variation_count", 0, 1000)
    faq = _int(listing.get("faq_count"), "faq_count", 0, 100)
    quantity = _int(listing.get("quantity"), "quantity", 0, 10_000_000)
    is_digital = _bool(listing.get("is_digital"), "is_digital")
    personalization = _bool(listing.get("personalization_offered"),
                            "personalization_offered")
    pers_instructions = _s(listing.get("personalization_instructions"), 2000)
    category = _s(listing.get("category"), 300)
    state = _s(listing.get("state"), 30).lower()
    expires = _s(listing.get("expires_on"), 10)
    rating = _num(listing.get("shop_rating"), "shop_rating", 0, 5)
    reviews = _int(listing.get("shop_review_count"), "shop_review_count", 0, 10**9)

    cats = {"media": 25, "offer_clarity": 25, "description": 20,
            "findability_basics": 15, "completeness": 15}
    earned = dict(cats)
    flags, fixes = [], []

    def hit(cat, points, flag, fix):
        earned[cat] = max(0, earned[cat] - points)
        flags.append(flag)
        fixes.append({"priority": points, "category": cat, "fix": fix})

    # --- media (25) ---
    if photos is None:
        hit("media", 10, "photo_count_unknown",
            "Supply photo_count; buyers can't judge what they can't see.")
    elif photos == 0:
        hit("media", 18, "no_photos", "Add photos — a listing with none cannot sell.")
    elif photos < 5:
        hit("media", 10, f"only_{photos}_photos",
            "Add photos toward 10+: scale, detail, in-use, packaging, size chart.")
    elif photos < 10:
        hit("media", 4, f"{photos}_photos_under_10",
            "Fill toward 10-20 photos (limit is 20): variation and detail shots.")
    if videos is None:
        hit("media", 2, "video_count_unknown", "Supply video_count (0 if none).")
    elif videos == 0:
        hit("media", 4, "no_video",
            "Add a 5-15s video; it shows scale/motion photos can't.")
    if photos and alt is not None and alt < photos:
        hit("media", 2, "alt_text_incomplete",
            f"Add alt text to {photos - alt} photo(s) for accessibility/search.")
    if min_px is not None and min_px < 635:
        hit("media", 3, "photo_under_635px",
            "Replace sub-635px photos; Etsy warns small first photos rank lower.")
    elif min_px is not None and min_px < 2000:
        hit("media", 1, "photo_under_2000px",
            "Etsy recommends >=2000px photos; re-export larger where possible.")

    # --- offer clarity (25): price / shipping / processing / returns ---
    if price is None:
        hit("offer_clarity", 8, "price_unknown", "Supply the public price.")
    elif price == 0:
        hit("offer_clarity", 8, "price_zero", "Price is 0 — buyers see a broken offer.")
    if price and sale_price is not None:
        if sale_price >= price:
            hit("offer_clarity", 5, "sale_price_not_lower",
                "Sale price is not below price; fix or remove the sale.")
        elif sale_price < price * 0.25:
            hit("offer_clarity", 3, "sale_over_75pct_off",
                ">75% off reads as inflated-anchor pricing; check both prices.")
    if price is not None and not currency:
        hit("offer_clarity", 1, "currency_unknown", "Supply currency (e.g. USD).")
    if is_digital is not True:
        if ship_cost is None and free_ship is None:
            hit("offer_clarity", 6, "shipping_cost_unknown",
                "Supply shipping_cost / free_shipping; surprise shipping kills carts.")
        if ships_to is not None and ships_to <= 1:
            hit("offer_clarity", 2, "ships_to_one_country",
                "Consider adding shipping destinations if you can serve them.")
        if proc_min is None:
            hit("offer_clarity", 5, "processing_time_unknown",
                "Supply processing days; buyers compare delivery dates.")
        elif proc_max is not None and proc_max < proc_min:
            hit("offer_clarity", 5, "processing_range_inverted",
                "processing_max_days is below the min; swap/fix the range.")
        elif (proc_max or proc_min) > 10:
            hit("offer_clarity", 3, "processing_over_10_days",
                "Processing over 10 business days loses impatient buyers; "
                "tighten it or explain why in the description.")
    if returns is None:
        hit("offer_clarity", 2, "returns_policy_unknown",
            "Supply accepts_returns; an unstated policy reads as no returns.")
    elif returns is False:
        hit("offer_clarity", 3, "no_returns",
            "No returns accepted; if the item allows it, a window builds trust.")
    elif return_days is not None and return_days < 14:
        hit("offer_clarity", 1, "short_return_window",
            "Return window under 14 days; consider 30 if margins allow.")

    # --- description (20) ---
    low = _norm(desc)
    if not desc:
        hit("description", 14, "no_description",
            "Write a description: what it is, size, material, what's included.")
    else:
        if len(desc) < 200:
            hit("description", 6, "description_under_200_chars",
                "Expand under-200-char description: size, material, use, shipping.")
        if is_digital is not True and not re.search(
                r"\d\s*(in|inch|inches|cm|mm|ft|feet|\"|x\s*\d)", desc.lower()):
            hit("description", 4, "no_dimensions_in_description",
                "State dimensions with units; size guessing causes returns.")
        if not any(k in low for k in ("included", "includes", "you will receive",
                                      "package contains", "what you get")):
            hit("description", 3, "whats_included_not_stated",
                "Say exactly what's included (and what's not).")
        if not any(k in low for k in ("material", "made of", "made from", "pla",
                                      "wood", "cotton", "steel", "resin")) \
                and not materials:
            hit("description", 2, "material_not_stated",
                "State the material in the description or materials field.")
        if is_digital is not True and not any(
                k in low for k in ("ship", "delivery", "processing", "dispatch")):
            hit("description", 2, "shipping_not_mentioned",
                "Mention shipping/processing expectations in the description.")

    # --- findability basics (15): count/format only, TagForge goes deep ---
    if not title:
        hit("findability_basics", 8, "missing_title", "Add a title naming the item first.")
    else:
        if len(title) > 140:
            hit("findability_basics", 6, "title_over_140",
                f"Cut title by {len(title) - 140} chars to Etsy's 140 limit.")
        if len(title.split()) >= 15:
            hit("findability_basics", 2, "title_15_plus_words",
                "Etsy guidance is fewer than 15 words; cut filler/repeats.")
        letters = [c for c in title if c.isalpha()]
        if letters and sum(c.isupper() for c in letters) / len(letters) > 0.7 \
                and len(letters) > 10:
            hit("findability_basics", 2, "title_mostly_caps",
                "Title is mostly ALL CAPS; sentence case reads as trustworthy.")
    if tags is None:
        hit("findability_basics", 4, "tags_unknown", "Supply tags to check slot use.")
    else:
        if len(tags) < 13:
            hit("findability_basics", min(6, 13 - len(tags)),
                f"tags_{len(tags)}_of_13",
                f"Fill {13 - len(tags)} empty tag slot(s) with buyer phrases.")
        bad = [t for t in tags if len(t) > 20]
        if bad:
            hit("findability_basics", min(6, 2 * len(bad)), "tags_over_20_chars",
                "Shorten tags over 20 chars: " + ", ".join(bad[:3]))

    # --- completeness (15) ---
    if not category:
        hit("completeness", 3, "category_unknown",
            "Supply the category; attributes hang off it.")
    if attrs is None:
        hit("completeness", 2, "attributes_unknown",
            "Supply attributes; they power filters buyers use.")
    elif not attrs:
        hit("completeness", 3, "no_attributes",
            "Fill category attributes (color/size/occasion) for filter matching.")
    if faq is None:
        hit("completeness", 1, "faq_unknown", "Supply faq_count (0 if none).")
    elif faq == 0:
        hit("completeness", 2, "no_faq",
            "Add FAQs for size/shipping/personalization questions you repeat.")
    if quantity is not None and quantity == 0:
        hit("completeness", 6, "quantity_zero",
            "Quantity is 0 — listing reads as sold out.")
    if state and state not in ("active", "live", "published"):
        hit("completeness", 8, f"state_{state}",
            f"State is '{state}', not active; buyers can't buy it.")
    if expires and today:
        try:
            if date.fromisoformat(expires) < today:
                hit("completeness", 6, "listing_expired",
                    f"Expired {expires}; renew or let it lapse deliberately.")
        except ValueError:
            hit("completeness", 1, "expires_on_unparseable",
                "expires_on must be YYYY-MM-DD.")
    if personalization and not pers_instructions:
        hit("completeness", 3, "personalization_without_instructions",
            "Personalization is on with no instructions; buyers will guess wrong.")

    # --- public inconsistencies: title/description claims vs fields ---
    tlow = _norm(title)
    inconsistencies = []
    def inconsistent(flag, fix):
        inconsistencies.append(flag)
        hit("offer_clarity", 4, flag, fix)
    if "free shipping" in tlow and free_ship is False:
        inconsistent("title_claims_free_shipping_but_shipping_charged",
                     "Title promises free shipping but shipping is charged; "
                     "align one of them before a buyer reports it.")
    if ("digital download" in tlow or "instant download" in tlow) \
            and is_digital is False:
        inconsistent("title_claims_digital_but_listing_is_physical",
                     "Title says digital download but listing is physical.")
    if is_digital is True and ship_cost:
        inconsistent("digital_listing_charges_shipping",
                     "Digital listing charges shipping; remove the charge.")
    if is_digital is True and (proc_max or proc_min or 0) > 1:
        inconsistent("digital_listing_has_processing_days",
                     "Digital listing shows multi-day processing; buyers expect instant.")
    if "personalized" in tlow or "personalised" in tlow:
        if personalization is False:
            inconsistent("title_claims_personalized_but_option_off",
                         "Title says personalized but the option is off.")

    supplied = sum(1 for f in CORE_FIELDS
                   if listing.get(f) not in (None, "", []))
    confidence = round(100 * supplied / len(CORE_FIELDS))
    score = sum(earned.values())
    fixes.sort(key=lambda x: -x["priority"])
    lid = listing.get("id")
    lid = re.sub(r"[\x00-\x1f\x7f]", "", str(lid))[:64] \
        if isinstance(lid, (str, int)) else None
    return {
        "id": lid, "score": score,
        "grade": "A" if score >= 90 else "B" if score >= 75 else
                 "C" if score >= 60 else "D" if score >= 40 else "F",
        "confidence_pct": confidence,
        "confidence_note": ("Share of core public fields supplied; a high score "
                            "on low confidence means 'nothing wrong in what you "
                            "sent', not 'healthy'."),
        "categories": {k: {"earned": earned[k], "of": v} for k, v in cats.items()},
        "flags": flags, "inconsistencies": inconsistencies,
        "fixes_ranked": fixes,
        "public_context": {"price": price, "sale_price": sale_price,
                           "currency": currency or None, "free_shipping": free_ship,
                           "photo_count": photos, "video_count": videos,
                           "shop_rating": rating, "shop_review_count": reviews},
        "rules_as_of": RULES_AS_OF, "note": NOTE,
    }


def check_shop_health(listings=None, previous_summary=None, as_of=None):
    """Batch: up to 100 listings, worst-first fixes, shop-wide rates,
    processing/price outliers, week-over-week delta via summary round-trip."""
    if not isinstance(listings, list) or not (1 <= len(listings) <= MAX_LISTINGS):
        raise ValueError(f"listings must be a list of 1..{MAX_LISTINGS}")
    rows = []
    for i, l in enumerate(listings):
        try:
            r = check_listing_health(l, as_of=as_of)
            rows.append({"index": i, "id": r["id"] or str(i), "ok": True,
                         "score": r["score"], "grade": r["grade"],
                         "confidence_pct": r["confidence_pct"],
                         "flags": r["flags"],
                         "inconsistencies": r["inconsistencies"],
                         "top_fix": r["fixes_ranked"][0]["fix"]
                         if r["fixes_ranked"] else None,
                         "_cats": r["categories"], "_ctx": r["public_context"],
                         "_listing": l})
        except ValueError as e:
            rows.append({"index": i, "id": str(i), "ok": False, "error": str(e)})
    ok = [r for r in rows if r["ok"]]
    if not ok:
        raise ValueError(f"all listings invalid; first: {rows[0]['error']}")

    def rate(pred, key):
        vals = [r for r in ok if r["_ctx"].get(key) is not None]
        return (round(100 * sum(1 for r in vals if pred(r["_ctx"][key]))
                      / len(vals), 1) if vals else None)

    def _median(vals):
        if not vals:
            return None
        m = len(vals) // 2
        return vals[m] if len(vals) % 2 else (vals[m - 1] + vals[m]) / 2

    prices = sorted(r["_ctx"]["price"] for r in ok if r["_ctx"]["price"])
    median_price = _median(prices)
    proc = [(r["id"], r["_listing"].get("processing_max_days")
             or r["_listing"].get("processing_min_days")) for r in ok]
    proc_vals = sorted(v for _, v in proc if isinstance(v, (int, float)))
    median_proc = _median(proc_vals)
    outliers = []
    if median_proc is not None:
        outliers = [{"id": i, "processing_days": v, "shop_median": median_proc}
                    for i, v in proc
                    if isinstance(v, (int, float)) and v >= median_proc + 5][:10]

    flag_counts = Counter(f.split(":")[0] for r in ok for f in r["flags"])
    cat_avg = {c: round(sum(r["_cats"][c]["earned"] for r in ok) / len(ok), 1)
               for c in ok[0]["_cats"]}
    summary = {
        "count": len(rows), "ok_count": len(ok),
        "error_count": len(rows) - len(ok),
        "avg_score": round(sum(r["score"] for r in ok) / len(ok), 1),
        "grade_counts": dict(Counter(r["grade"] for r in ok)),
        "category_avg_earned": cat_avg,
        "pct_free_shipping": rate(lambda v: v is True, "free_shipping"),
        "pct_with_video": rate(lambda v: v > 0, "video_count"),
        "pct_10plus_photos": rate(lambda v: v >= 10, "photo_count"),
        "median_price": median_price,
        "median_processing_days": median_proc,
        "processing_outliers": outliers,
        "inconsistency_count": sum(len(r["inconsistencies"]) for r in ok),
        "flag_counts": dict(flag_counts.most_common()),
    }
    delta = None
    if isinstance(previous_summary, dict) and previous_summary:
        def d(key):
            a, b = summary.get(key), previous_summary.get(key)
            return round(a - b, 1) if isinstance(a, (int, float)) \
                and isinstance(b, (int, float)) else None
        delta = {"avg_score": d("avg_score"),
                 "pct_with_video": d("pct_with_video"),
                 "pct_free_shipping": d("pct_free_shipping"),
                 "inconsistency_count": d("inconsistency_count"),
                 "note": "Positive avg_score delta = shop got healthier."}
    worst = sorted(ok, key=lambda r: r["score"])[:10]
    for r in rows:
        for k in ("_cats", "_ctx", "_listing"):
            r.pop(k, None)
    return {**summary, "delta_vs_previous": delta,
            "summary_for_next_run": {k: summary[k] for k in
                                     ("avg_score", "pct_with_video",
                                      "pct_free_shipping",
                                      "inconsistency_count", "count")},
            "fix_first_10_worst": [{k: r[k] for k in
                                    ("id", "score", "grade", "top_fix", "flags")}
                                   for r in worst],
            "results": rows, "rules_as_of": RULES_AS_OF, "note": NOTE}


_CSV_NUM = {"price", "sale_price", "shipping_cost", "shop_rating"}
_CSV_INT = {"photo_count", "video_count", "photos_with_alt_text",
            "smallest_photo_px", "ships_to_countries", "processing_min_days",
            "processing_max_days", "return_window_days", "variation_count",
            "faq_count", "quantity", "shop_review_count"}
_CSV_BOOL = {"free_shipping", "accepts_returns", "is_digital",
             "personalization_offered"}
_CSV_LIST = {"tags", "attributes", "materials"}
_CSV_STR = {"id", "title", "description", "currency", "category", "state",
            "expires_on", "personalization_instructions"}


def check_shop_csv(csv_text=None, previous_summary=None, as_of=None):
    """CSV of public listing fields (export/paste). Buyer-PII columns are
    dropped and never echoed. Tags/attributes split on | or ;."""
    if not isinstance(csv_text, str) or not csv_text.strip():
        raise ValueError("csv_text is required")
    if len(csv_text) > MAX_CSV_CHARS:
        raise ValueError(f"csv_text over {MAX_CSV_CHARS} chars")
    # Keep newlines/tabs (row structure); strip other control chars.
    text = re.sub(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]", " ", csv_text)
    sample = text[:4096]
    delim = max(",\t;", key=sample.count)
    reader = csv.DictReader(io.StringIO(text), delimiter=delim)
    if not reader.fieldnames:
        raise ValueError("csv has no header row")
    headers = {h.strip().lower().replace(" ", "_"): h for h in reader.fieldnames if h}
    dropped = sorted(h for h in headers if any(p in h for p in PII_HINTS))
    known = _CSV_NUM | _CSV_INT | _CSV_BOOL | _CSV_LIST | _CSV_STR
    listings = []
    for raw in reader:
        if len(listings) >= MAX_LISTINGS:
            raise ValueError(f"csv over {MAX_LISTINGS} listings; split the batch")
        if not any((v or "").strip() for v in raw.values() if v):
            continue
        row = {}
        for norm_h, orig_h in headers.items():
            if norm_h in dropped or norm_h not in known:
                continue
            v = (raw.get(orig_h) or "").strip()
            if v == "":
                continue
            try:
                if norm_h in _CSV_NUM:
                    row[norm_h] = float(v.replace("$", "").replace(",", ""))
                elif norm_h in _CSV_INT:
                    row[norm_h] = int(float(v.replace(",", "")))
                elif norm_h in _CSV_BOOL:
                    row[norm_h] = v.lower() in ("true", "yes", "y", "1")
                elif norm_h in _CSV_LIST:
                    row[norm_h] = [x.strip() for x in re.split(r"[|;]", v) if x.strip()]
                else:
                    row[norm_h] = v
            except ValueError:
                row[norm_h] = v  # let per-row validation report it by name
        listings.append(row)
    if not listings:
        raise ValueError("csv has no data rows")
    out = check_shop_health(listings, previous_summary, as_of)
    out["pii_columns_dropped"] = dropped
    out["ignored_columns"] = sorted(h for h in headers
                                     if h not in known and h not in dropped)
    return out


TOOLS = {
    "check_listing_health": (check_listing_health,
        "Score one Etsy listing's buyer-facing health from public fields "
        "you supply. No scraping/login."),
    "check_shop_health": (check_shop_health,
        "Batch-check up to 100 listings: worst-first fixes, shop rates, "
        "inconsistencies, week-over-week delta."),
    "check_shop_csv": (check_shop_csv,
        "Same batch check from CSV text of public fields; PII columns dropped."),
    "parse_listing_url": (parse_listing_url,
        "Extract listing ID from a public Etsy URL (text only, never fetched)."),
}


def call_tool(name, args):
    if name not in TOOLS:
        raise ValueError(f"unknown tool {name!r}; use {sorted(TOOLS)}")
    if not isinstance(args, dict):
        raise ValueError("args must be object")
    fn = TOOLS[name][0]
    try:
        return fn(**args)
    except TypeError as e:
        import inspect
        raise ValueError(f"bad arguments for {name}: valid fields "
                         f"{sorted(inspect.signature(fn).parameters)}") from e
