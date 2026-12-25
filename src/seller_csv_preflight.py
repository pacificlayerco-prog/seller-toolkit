"""Seller CSV Preflight v0.1 — data cleanup + marketplace validation for small sellers.

Stdlib only. Input is CSV *text* the caller already holds (no fetching, no
scraping, no enrichment). Returns issues with severity, safe fixes applied,
and a cleaned CSV. Never invents values: empty in, empty out (flagged).

Profiles encode published marketplace limits (checked Dec 24, 2026):
- Etsy: title <=140 chars, <=13 tags, each tag <=20 chars, materials <=13 x 45,
  price > 0 plain decimal, quantity whole >=1, >=1 image (IMAGE1..IMAGE10).
- eBay: title <=140 chars, price > 0, quantity whole >=0, SKU recommended.
- Shopify: Title + Handle required, price >=0, inventory whole, image URL https.
- generic: structural hygiene only.

PII fence: columns that look like buyer email/address/phone are flagged and
their values are never echoed into issues.
"""
from __future__ import annotations

import csv
import io
import re
from collections import Counter

VERSION = "0.1.0"
MAX_INPUT_CHARS = 2_000_000
MAX_ROWS = 5_000
MAX_COLS = 100
MAX_CELL = 10_000
MAX_ISSUES = 500

ALIASES = {
    "title": {"title", "product title", "product name", "name", "listing title"},
    "sku": {"sku", "seller sku", "custom label", "item sku", "variant sku"},
    "price": {"price", "variant price", "start price", "buy it now price", "amount"},
    "quantity": {"quantity", "qty", "stock", "inventory", "variant inventory qty", "available"},
    "tags": {"tags", "keywords", "search terms"},
    "materials": {"materials"},
    "handle": {"handle", "url handle"},
    "description": {"description", "body (html)", "body", "desc"},
    "currency": {"currency", "currency code"},
}
PII_HINTS = ("email", "buyer", "ship to", "address", "phone", "recipient", "customer name")
SCI_NOTATION = re.compile(r"^\d+(\.\d+)?[eE]\+\d+$")
MOJIBAKE = re.compile(r"Ã[\x80-\xbf]|â€|�")
FORMULA_START = ("=", "+", "-", "@", "\t=", "\r=")

PROFILES = {
    "etsy":   {"title_max": 140, "tags_max": 13, "tag_max": 20, "materials_max": 13,
               "material_max": 45, "required": ["title", "price", "quantity"],
               "qty_min": 1, "price_min_exclusive": True, "images": True},
    "ebay":   {"title_max": 140, "tags_max": None, "tag_max": None, "materials_max": None,
               "material_max": None, "required": ["title", "price"],
               "qty_min": 0, "price_min_exclusive": True, "images": False},
    "shopify": {"title_max": None, "tags_max": None, "tag_max": None, "materials_max": None,
                "material_max": None, "required": ["title", "handle"],
                "qty_min": 0, "price_min_exclusive": False, "images": False},
    "generic": {"title_max": None, "tags_max": None, "tag_max": None, "materials_max": None,
                "material_max": None, "required": [],
                "qty_min": 0, "price_min_exclusive": False, "images": False},
}


def _issue(issues, row, field, code, severity, message, fix=None):
    if len(issues) < MAX_ISSUES:
        d = {"row": row, "field": field, "code": code, "severity": severity, "message": message}
        if fix:
            d["fix_applied"] = fix
        issues.append(d)


def _clean_price(raw):
    s = raw.strip().replace("$", "").replace("£", "").replace("€", "")
    s = re.sub(r"(?i)\b(usd|eur|gbp)\b", "", s).strip()
    if re.fullmatch(r"\d{1,3}(,\d{3})+(\.\d+)?", s):      # 1,299.00 thousands
        s = s.replace(",", "")
    elif re.fullmatch(r"\d+,\d{1,2}", s):                  # 24,50 decimal comma
        s = s.replace(",", ".")
    return s


def preflight(csv_text: str, profile: str = "etsy", drop_exact_duplicates: bool = False) -> dict:
    if not isinstance(csv_text, str) or not csv_text.strip():
        raise ValueError("csv_text is empty — paste the CSV content (header row + data rows).")
    if len(csv_text) > MAX_INPUT_CHARS:
        raise ValueError(f"csv_text is {len(csv_text)} chars; limit is {MAX_INPUT_CHARS}. Split the file.")
    profile = str(profile).lower().strip()
    if profile not in PROFILES:
        raise ValueError(f"Unknown profile {profile!r}. Use one of: {', '.join(PROFILES)}.")
    rules = PROFILES[profile]

    text = csv_text.lstrip("\ufeff")
    first_line = text.splitlines()[0] if text.splitlines() else ""
    delimiter = max([",", ";", "\t", "|"], key=lambda d: first_line.count(d))
    reader = csv.reader(io.StringIO(text), delimiter=delimiter)
    rows = list(reader)
    if not rows:
        raise ValueError("No rows parsed — check the file is really CSV text.")
    header = [h.strip() for h in rows[0]]
    if len(header) > MAX_COLS:
        raise ValueError(f"{len(header)} columns; limit is {MAX_COLS}.")
    if len(rows) - 1 > MAX_ROWS:
        raise ValueError(f"{len(rows)-1} data rows; limit is {MAX_ROWS} per call. Split the file.")

    issues: list[dict] = []
    # Header checks
    seen_h = Counter(h.lower() for h in header)
    for h, n in seen_h.items():
        if n > 1:
            _issue(issues, 1, h, "duplicate_header", "error",
                   f"Header {h!r} appears {n} times — importers map only one. Rename duplicates.")
    colmap: dict[str, int] = {}
    for i, h in enumerate(header):
        for canon, names in ALIASES.items():
            if h.lower() in names and canon not in colmap:
                colmap[canon] = i
        if any(p in h.lower() for p in PII_HINTS):
            _issue(issues, 1, h, "pii_column", "warning",
                   f"Column {h!r} looks like buyer/personal data. Remove it before sharing this file; values were not echoed.")
    image_cols = [i for i, h in enumerate(header) if re.fullmatch(r"(?i)image\s*_?\d+|image src", h)]
    for req in rules["required"]:
        if req not in colmap:
            _issue(issues, 1, req, "missing_column", "error",
                   f"No {req!r} column found for profile {profile}. Headers seen: {', '.join(header[:12])}.")

    cleaned: list[list[str]] = []
    sku_rows: dict[str, int] = {}
    title_rows: dict[str, int] = {}
    exact_seen: set[tuple] = set()
    fixes = 0
    empty_dropped = dup_dropped = 0

    for r_idx, raw_row in enumerate(rows[1:], start=2):
        if all(not c.strip() for c in raw_row):
            empty_dropped += 1
            continue
        if len(raw_row) != len(header):
            _issue(issues, r_idx, None, "column_count", "error",
                   f"Row has {len(raw_row)} fields, header has {len(header)} — likely an unquoted comma/quote. Padded/truncated in cleaned output; fix at source.")
            raw_row = (raw_row + [""] * len(header))[: len(header)]
        row = []
        for c in raw_row:
            c = c[:MAX_CELL]
            trimmed = re.sub(r"[ \t]+", " ", c).strip()
            if trimmed != c:
                fixes += 1
            row.append(trimmed)
        key = tuple(row)
        if key in exact_seen:
            _issue(issues, r_idx, None, "exact_duplicate_row", "warning",
                   "Row is an exact duplicate of an earlier row.")
            if drop_exact_duplicates:
                dup_dropped += 1
                continue
        exact_seen.add(key)

        def get(canon):
            i = colmap.get(canon)
            return row[i] if i is not None else None

        def setv(canon, val):
            nonlocal fixes
            i = colmap.get(canon)
            if i is not None and row[i] != val:
                row[i] = val
                fixes += 1

        for canon in rules["required"]:
            v = get(canon)
            if v is not None and v == "":
                _issue(issues, r_idx, canon, "missing_required", "error",
                       f"{canon} is empty — {profile} will reject this row. Not invented; fill it at source.")
        title = get("title")
        if title:
            if rules["title_max"] and len(title) > rules["title_max"]:
                _issue(issues, r_idx, "title", "title_too_long", "error",
                       f"Title is {len(title)} chars; {profile} limit is {rules['title_max']}. Shorten it — not truncated for you.")
            tkey = title.lower()
            if tkey in title_rows:
                _issue(issues, r_idx, "title", "duplicate_title", "warning",
                       f"Same title as row {title_rows[tkey]} — copied row never edited?")
            else:
                title_rows[tkey] = r_idx
            if MOJIBAKE.search(title):
                _issue(issues, r_idx, "title", "encoding_mojibake", "warning",
                       "Title contains mojibake (Ã©/â€/�) — file was saved in the wrong encoding. Re-save as CSV UTF-8.")
        sku = get("sku")
        if sku:
            if SCI_NOTATION.match(sku):
                _issue(issues, r_idx, "sku", "sku_scientific_notation", "error",
                       "SKU looks like Excel scientific notation (e.g. 1.23E+15) — original digits are lost. Fix in the source sheet, set SKU column to Text.")
            skey = sku.lower()
            if skey in sku_rows:
                _issue(issues, r_idx, "sku", "duplicate_sku", "error",
                       f"Duplicate SKU also on row {sku_rows[skey]} — inventory sync/import will collide.")
            else:
                sku_rows[skey] = r_idx
        price = get("price")
        if price:
            cleaned_price = _clean_price(price)
            if cleaned_price != price:
                setv("price", cleaned_price)
                _issue(issues, r_idx, "price", "price_format", "info",
                       "Price had currency symbols/separators.", fix=f"{price!r} -> {cleaned_price!r}")
            try:
                pv = float(cleaned_price)
                if pv < 0 or (rules["price_min_exclusive"] and pv == 0):
                    _issue(issues, r_idx, "price", "price_not_positive", "error",
                           f"Price {cleaned_price} must be > 0 for {profile}.")
            except ValueError:
                _issue(issues, r_idx, "price", "price_not_a_number", "error",
                       f"Price {price!r} is not a plain number like 24.50.")
        qty = get("quantity")
        if qty:
            q = qty.replace(",", "")
            try:
                qf = float(q)
                if qf != int(qf):
                    _issue(issues, r_idx, "quantity", "quantity_not_whole", "error",
                           f"Quantity {qty!r} is not a whole number.")
                elif int(qf) < rules["qty_min"]:
                    _issue(issues, r_idx, "quantity", "quantity_too_low", "error",
                           f"Quantity {int(qf)} is below the {profile} minimum of {rules['qty_min']}.")
                elif str(int(qf)) != qty:
                    setv("quantity", str(int(qf)))
            except ValueError:
                _issue(issues, r_idx, "quantity", "quantity_not_a_number", "error",
                       f"Quantity {qty!r} is not a number.")
        for canon, max_n, max_len in (("tags", rules["tags_max"], rules["tag_max"]),
                                      ("materials", rules["materials_max"], rules["material_max"])):
            v = get(canon)
            if v:
                parts = [p.strip() for p in re.split(r"[,|;]", v) if p.strip()]
                deduped = list(dict.fromkeys(p.lower() for p in parts))
                # keep original casing of first occurrence
                seen_low, kept = set(), []
                for p in parts:
                    if p.lower() not in seen_low:
                        seen_low.add(p.lower()); kept.append(p)
                if len(kept) != len(parts) or ", " .join(kept) != v:
                    setv(canon, ", ".join(kept))
                    if len(kept) != len(parts):
                        _issue(issues, r_idx, canon, f"{canon}_duplicates_removed", "info",
                               f"Removed {len(parts)-len(kept)} duplicate/empty {canon}.",
                               fix=", ".join(kept)[:120])
                if max_n and len(kept) > max_n:
                    _issue(issues, r_idx, canon, f"{canon}_too_many", "error",
                           f"{len(kept)} {canon}; {profile} allows {max_n}. Drop the weakest — not dropped for you.")
                if max_len:
                    for p in kept:
                        if len(p) > max_len:
                            _issue(issues, r_idx, canon, f"{canon}_item_too_long", "error",
                                   f"{canon[:-1]} {p[:40]!r} is {len(p)} chars; limit {max_len}.")
        if rules["images"] and image_cols:
            vals = [row[i] for i in image_cols]
            if not any(vals):
                _issue(issues, r_idx, "images", "no_image", "error",
                       "No image in any IMAGE column — listing cannot publish.")
            else:
                gap = False
                for v in vals:
                    if not v:
                        gap = True
                    elif gap:
                        _issue(issues, r_idx, "images", "image_gap", "warning",
                               "An earlier IMAGE slot is empty but a later one is filled — compact the slots.")
                        break
                for v in vals:
                    if v and ("drive.google." in v or "dropbox." in v):
                        _issue(issues, r_idx, "images", "image_share_link", "warning",
                               "Image is a Drive/Dropbox share link, not a direct image URL — importers usually can't fetch it.")
                    elif v and not v.startswith("https://"):
                        _issue(issues, r_idx, "images", "image_not_https", "warning",
                               "Image URL is not https:// — many importers reject it.")
        # Formula-injection neutralization in cleaned output (spreadsheet safety)
        for i, c in enumerate(row):
            if c.startswith(FORMULA_START) and len(c) > 1 and not re.fullmatch(r"-\d+(\.\d+)?", c):
                row[i] = "'" + c
                fixes += 1
                _issue(issues, r_idx, header[i], "formula_injection_neutralized", "warning",
                       "Cell started with =/+/-/@ and would run as a spreadsheet formula; prefixed with ' in cleaned output.")
        cleaned.append(row)

    out = io.StringIO()
    w = csv.writer(out, lineterminator="\n")
    w.writerow(header)
    w.writerows(cleaned)

    counts = Counter(i["severity"] for i in issues)
    data_rows = len(cleaned)
    error_rows = len({i["row"] for i in issues if i["severity"] == "error" and i["row"] and i["row"] > 1})
    score = 100 if data_rows == 0 else max(0, round(100 * (1 - error_rows / data_rows)))
    return {
        "version": VERSION, "profile": profile, "delimiter": delimiter,
        "summary": {
            "data_rows_in": len(rows) - 1, "data_rows_out": data_rows,
            "empty_rows_dropped": empty_dropped, "exact_duplicates_dropped": dup_dropped,
            "errors": counts.get("error", 0), "warnings": counts.get("warning", 0),
            "info": counts.get("info", 0), "fixes_applied": fixes,
            "rows_with_errors": error_rows, "readiness_score": score,
            "ready_to_import": counts.get("error", 0) == 0,
            "issues_truncated": len(issues) >= MAX_ISSUES,
        },
        "issues": issues,
        "cleaned_csv": out.getvalue(),
        "notes": ["Safe fixes only: trim, price format, tag/material dedupe, formula neutralization.",
                  "Never invented: missing titles/prices/quantities are flagged, not filled.",
                  "Keep your original file untouched; import the cleaned copy only after reviewing errors."],
    }
