"""Seller Website SEO + AI-Readiness Auditor (prototype v0.1, Dec 25 2026).

Pure-function audit: the caller supplies page HTML (and optionally the
site's llms.txt / robots.txt contents). This module NEVER fetches a URL,
never logs in, and keeps no copy of inputs -- so there is no SSRF surface,
no scraping, and no credential handling. Host-platform retention of
input/output still applies wherever it is deployed.

Honesty fences baked into the output:
- llms.txt is a *proposal* (llmstxt.org), not a ratified standard, and
  Google has said it does not use it. It is scored as AI-agent readiness,
  never sold as a Google ranking factor.
- Product schema checks follow Google's merchant-listing requirements
  (name, image, offers with price > 0 and priceCurrency). Passing this
  audit does not guarantee rich results / merchant listings.
- Generated drafts never invent prices, ratings, or availability. Missing
  facts come back as explicit TODOs, not plausible-looking filler.
- Blocking AI crawlers in robots.txt can be a legitimate choice; it is
  reported, not moralized.

Stdlib only. AI-assisted build.
"""
import json
import re
from datetime import date
from html.parser import HTMLParser
from urllib.parse import urlparse, urljoin

VERSION = "0.1.0"
MAX_HTML = 750_000
MAX_LLMS = 200_000
MAX_ROBOTS = 100_000
MAX_BATCH = 20
MAX_LINKS = 200

AI_BOTS = ["gptbot", "oai-searchbot", "chatgpt-user", "claudebot",
           "claude-user", "perplexitybot", "google-extended", "ccbot",
           "applebot-extended", "meta-externalagent"]
AVAILABILITY = {"instock", "outofstock", "preorder", "backorder",
                "discontinued", "instoreonly", "limitedavailability",
                "onlineonly", "presale", "soldout"}
_CTRL = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]")


def _clean(s, cap=300):
    if not isinstance(s, str):
        return ""
    return _CTRL.sub("", s).strip()[:cap]


def _check_url(url):
    if not isinstance(url, str) or not url.strip():
        raise ValueError("url is required (the page's public URL; it is "
                         "only parsed, never fetched)")
    p = urlparse(url.strip())
    if p.scheme not in ("http", "https") or not p.hostname:
        raise ValueError("url must be an absolute http(s) URL")
    if p.username or p.password:
        raise ValueError("url must not contain credentials")
    return url.strip(), p


def _check_text(name, val, cap, required=False):
    if val is None:
        if required:
            raise ValueError(f"{name} is required")
        return None
    if not isinstance(val, str):
        raise ValueError(f"{name} must be a string")
    if len(val) > cap:
        raise ValueError(f"{name} too large ({len(val)} chars, cap {cap})")
    return val


# ---------------------------------------------------------------- parsing
class _Page(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.title = ""
        self._in_title = False
        self.lang = ""
        self.metas = {}          # name/property -> content (first wins)
        self.links = []          # (rel, href, type)
        self.h1, self.h2 = [], []
        self._heading = None
        self.imgs = []           # (src, alt or None)
        self.anchors = []        # (href, text)
        self._anchor = None
        self.jsonld_raw = []
        self._script = None     # "jsonld" | "other" | None
        self._style = False
        self.text = []

    def handle_starttag(self, tag, attrs):
        a = {k.lower(): (v or "") for k, v in attrs}
        if tag == "html":
            self.lang = a.get("lang", "")
        elif tag == "title":
            self._in_title = True
        elif tag == "meta":
            key = (a.get("name") or a.get("property") or "").lower()
            if key and key not in self.metas:
                self.metas[key] = a.get("content", "")
        elif tag == "link":
            self.links.append((a.get("rel", "").lower(), a.get("href", ""),
                               a.get("type", "").lower()))
        elif tag in ("h1", "h2"):
            self._heading = [tag, []]
        elif tag == "img":
            self.imgs.append((a.get("src", ""), a.get("alt")))
        elif tag == "a" and a.get("href"):
            self._anchor = [a["href"], []]
        elif tag == "script":
            self._script = "jsonld" if "ld+json" in a.get("type", "").lower() else "other"
            if self._script == "jsonld":
                self.jsonld_raw.append([])
        elif tag == "style":
            self._style = True

    def handle_endtag(self, tag):
        if tag == "title":
            self._in_title = False
        elif tag in ("h1", "h2") and self._heading and self._heading[0] == tag:
            txt = _clean(" ".join(self._heading[1]))
            (self.h1 if tag == "h1" else self.h2).append(txt)
            self._heading = None
        elif tag == "a" and self._anchor:
            self.anchors.append((self._anchor[0],
                                 _clean(" ".join(self._anchor[1]), 120)))
            self._anchor = None
        elif tag == "script":
            self._script = None
        elif tag == "style":
            self._style = False

    def handle_data(self, data):
        if self._script == "jsonld" and self.jsonld_raw:
            self.jsonld_raw[-1].append(data)
            return
        if self._script or self._style:
            return
        if self._in_title:
            self.title += data
        if self._heading:
            self._heading[1].append(data)
        if self._anchor:
            self._anchor[1].append(data)
        if data.strip():
            self.text.append(data.strip())


def _parse_page(html):
    p = _Page()
    try:
        p.feed(html)
        p.close()
    except Exception:
        pass  # malformed HTML still audits on what was collected
    p.title = _clean(p.title)
    return p


def _jsonld_nodes(page):
    """Return (nodes, parse_errors). Flattens @graph and top-level lists."""
    nodes, errors = [], 0
    for chunks in page.jsonld_raw:
        raw = "".join(chunks).strip()
        if not raw:
            errors += 1
            continue
        try:
            data = json.loads(raw)
        except (ValueError, RecursionError):
            errors += 1
            continue
        stack = data if isinstance(data, list) else [data]
        seen = 0
        while stack and seen < 200:
            seen += 1
            node = stack.pop()
            if isinstance(node, dict):
                nodes.append(node)
                graph = node.get("@graph")
                if isinstance(graph, list):
                    stack.extend(graph)
            elif isinstance(node, list):
                stack.extend(node)
    return nodes, errors


def _types(node):
    t = node.get("@type", "")
    vals = t if isinstance(t, list) else [t]
    return {str(v).rsplit("/", 1)[-1].lower() for v in vals if v}


def _first(v):
    return v[0] if isinstance(v, list) and v else v


def _as_price(v):
    """(numeric_or_None, was_string)"""
    if isinstance(v, bool):
        return None, False
    if isinstance(v, (int, float)):
        return float(v), False
    if isinstance(v, str):
        m = re.fullmatch(r"\s*[$€£]?\s*(\d+(?:[.,]\d{1,2})?)\s*", v)
        if m:
            return float(m.group(1).replace(",", ".")), True
    return None, False


# ---------------------------------------------------------------- findings
class _Audit:
    def __init__(self):
        self.checks = []

    def add(self, cat, cid, status, earned, maximum, message, fix=""):
        self.checks.append({
            "category": cat, "id": cid, "status": status,
            "points": round(earned, 1), "max_points": maximum,
            "message": message, **({"fix": fix} if fix and status != "pass" else {}),
        })

    def scores(self):
        cats = {}
        for c in self.checks:
            if c["max_points"] == 0:
                continue
            e, m = cats.get(c["category"], (0.0, 0.0))
            cats[c["category"]] = (e + c["points"], m + c["max_points"])
        out = {k: round(100 * e / m) if m else None for k, (e, m) in cats.items()}
        weights = {"seo": 0.30, "product_schema": 0.40, "ai_readiness": 0.30}
        live = {k: w for k, w in weights.items() if out.get(k) is not None}
        overall = (round(sum(out[k] * w for k, w in live.items()) / sum(live.values()))
                   if live else 0)
        return out, overall


# ---------------------------------------------------------------- llms.txt
def validate_llms_txt(text):
    """Validate llms.txt content against the llmstxt.org proposal shape."""
    text = _check_text("llms_txt", text, MAX_LLMS, required=True)
    if text.strip() == "":
        return {"present": False, "valid_shape": False, "links": [],
                "issues": ["llms.txt is missing/empty"]}
    body = text.lstrip("\ufeff")
    lines = body.splitlines()
    issues, links = [], []
    h1 = [ln for ln in lines if re.match(r"^#\s+\S", ln)]
    first = next((ln for ln in lines if ln.strip()), "")
    if not h1:
        issues.append("no H1 site name (the one required element)")
    elif not re.match(r"^#\s+\S", first):
        issues.append("H1 is not the first content line")
    if len(h1) > 1:
        issues.append(f"{len(h1)} H1 lines; spec expects exactly one")
    if not any(ln.startswith(">") and len(ln.strip()) > 3 for ln in lines[:12]):
        issues.append("no blockquote summary near the top")
    h2 = [ln[3:].strip() for ln in lines if re.match(r"^##\s+\S", ln)]
    if not h2:
        issues.append("no H2 sections grouping links")
    in_section, bad_items = False, 0
    for ln in lines:
        if re.match(r"^##\s+\S", ln):
            in_section = True
            continue
        if in_section and re.match(r"^\s*[-*]\s+", ln):
            m = re.match(r"^\s*[-*]\s*\[([^\]]+)\]\(([^)\s]+)\)\s*(?::\s*(.*))?$", ln)
            if m:
                links.append({"title": _clean(m.group(1), 120),
                              "url": _clean(m.group(2), 500),
                              "note": _clean(m.group(3) or "", 200)})
            else:
                bad_items += 1
    if bad_items:
        issues.append(f"{bad_items} list item(s) are not '- [Title](url): note' links")
    if not links:
        issues.append("no markdown links in H2 sections")
    abs_links = [l for l in links if l["url"].startswith(("http://", "https://"))]
    md_links = [l for l in links if re.search(r"\.md($|[?#])", l["url"])]
    noted = [l for l in links if l["note"]]
    if links and len(noted) < len(links) / 2:
        issues.append("most links have no ': note' explaining what the page answers")
    return {
        "present": True, "valid_shape": not issues, "issues": issues,
        "site_name": _clean(h1[0][2:]) if h1 else "",
        "sections": h2[:30], "link_count": len(links),
        "absolute_link_share": round(len(abs_links) / len(links), 2) if links else 0,
        "markdown_twin_share": round(len(md_links) / len(links), 2) if links else 0,
        "noted_link_share": round(len(noted) / len(links), 2) if links else 0,
        "size_chars": len(text), "links": links[:MAX_LINKS],
        "note": "llms.txt is a proposal, not a standard; Google says it does "
                "not use it. Value is for AI agents/tools that fetch it.",
    }


def generate_llms_txt(args):
    if not isinstance(args, dict):
        raise ValueError("args must be an object")
    name = _clean(args.get("site_name", ""), 120)
    if not name:
        raise ValueError("site_name is required")
    summary = _clean(args.get("summary", ""), 400)
    links = args.get("links") or []
    if not isinstance(links, list) or len(links) > MAX_LINKS:
        raise ValueError(f"links must be a list of at most {MAX_LINKS}")
    sections = {}
    for l in links:
        if not isinstance(l, dict):
            continue
        title, url = _clean(l.get("title", ""), 120), _clean(l.get("url", ""), 500)
        if not title or not url.startswith(("http://", "https://")):
            continue
        title = title.replace("[", "(").replace("]", ")")
        sec = _clean(l.get("section", "Pages"), 60) or "Pages"
        note = _clean(l.get("note", ""), 200)
        sections.setdefault(sec, []).append(
            f"- [{title}]({url})" + (f": {note}" if note else ""))
    out = [f"# {name}", ""]
    if summary:
        out += [f"> {summary}", ""]
    for sec in sorted(sections, key=lambda s: (s == "Optional", s)):
        out += [f"## {sec}", *sections[sec], ""]
    return {"llms_txt_draft": "\n".join(out).rstrip() + "\n",
            "link_count": sum(len(v) for v in sections.values()),
            "todo": ([] if summary else ["add a one-sentence blockquote summary"])
                    + ["review every link/note for accuracy before publishing at /llms.txt"]}


# ---------------------------------------------------------------- robots
def _robots_ai(robots):
    """Which AI bots are fully disallowed (Disallow: /) in robots.txt."""
    groups, current = {}, []
    sitemap = False
    for raw in robots.splitlines():
        ln = raw.split("#", 1)[0].strip()
        if not ln or ":" not in ln:
            continue
        key, val = (x.strip() for x in ln.split(":", 1))
        key = key.lower()
        if key == "user-agent":
            current = [val.lower()]
            groups.setdefault(val.lower(), [])
        elif key in ("disallow", "allow") and current:
            for ua in current:
                groups.setdefault(ua, []).append((key, val))
        elif key == "sitemap":
            sitemap = True
    blocked, mentioned = [], []
    for bot in AI_BOTS:
        rules = groups.get(bot)
        if rules is None:
            continue
        mentioned.append(bot)
        dis_all = any(k == "disallow" and v == "/" for k, v in rules)
        allow_root = any(k == "allow" and v == "/" for k, v in rules)
        if dis_all and not allow_root:
            blocked.append(bot)
    star = groups.get("*", [])
    star_blocked = any(k == "disallow" and v == "/" for k, v in star)
    return {"blocked_ai_bots": blocked, "mentioned_ai_bots": mentioned,
            "wildcard_blocks_all": star_blocked, "has_sitemap_line": sitemap}


# ---------------------------------------------------------------- product schema
def _product_checks(a, page, nodes, parse_errors, url, today):
    products = [n for n in nodes if "product" in _types(n)]
    cat = "product_schema"
    if parse_errors and not nodes:
        a.add(cat, "jsonld_parse", "fail", 0, 10,
              f"{parse_errors} JSON-LD block(s) present but none parse as JSON",
              "Fix the JSON syntax; search engines ignore unparseable blocks.")
    elif parse_errors:
        a.add(cat, "jsonld_parse", "warn", 5, 10,
              f"{parse_errors} JSON-LD block(s) fail to parse (others are fine)",
              "Fix or remove the broken block(s).")
    elif nodes:
        a.add(cat, "jsonld_parse", "pass", 10, 10, "JSON-LD parses cleanly")
    else:
        a.add(cat, "jsonld_parse", "fail", 0, 10, "No JSON-LD structured data found",
              "Add a Product JSON-LD block (draft included in this report).")
    if not products:
        a.add(cat, "product_node", "fail", 0, 15,
              "No Product schema node (Google merchant listings need one)",
              "Add @type Product with name, image, and offers.")
        for cid, mx, msg in [("product_name", 10, "name"), ("product_image", 10, "image"),
                             ("offers", 10, "offers"), ("offer_price", 10, "price"),
                             ("offer_currency", 8, "priceCurrency")]:
            a.add(cat, cid, "fail", 0, mx, f"Missing Product {msg} (no Product node)")
        return None
    if len(products) > 1:
        a.add(cat, "product_node", "warn", 10, 15,
              f"{len(products)} Product nodes on one page; auditing the first",
              "One buyable product per page should have one Product node.")
    else:
        a.add(cat, "product_node", "pass", 15, 15, "Exactly one Product node")
    p = products[0]

    name = _clean(str(p.get("name", "")))
    a.add(cat, "product_name", "pass" if name else "fail", 10 if name else 0, 10,
          f"Product name: {name!r}" if name else "Product name missing (required)",
          "Set name to the product name exactly as shown on the page.")
    image = _first(p.get("image"))
    img_url = image.get("url", "") if isinstance(image, dict) else str(image or "")
    img_ok = img_url.startswith(("http://", "https://"))
    a.add(cat, "product_image", "pass" if img_ok else "fail", 10 if img_ok else 0, 10,
          "Product image is an absolute URL" if img_ok
          else "Product image missing or not an absolute URL (required)",
          "Use crawlable absolute image URLs; multiple angles/ratios help.")
    desc = _clean(str(p.get("description", "")), 500)
    a.add(cat, "product_description", "pass" if len(desc) >= 40 else "warn",
          5 if len(desc) >= 40 else (2 if desc else 0), 5,
          "Product description present" if desc else "No Product description (recommended)",
          "Add a factual 1-3 sentence description matching the page.")
    brand = p.get("brand")
    brand_name = brand.get("name") if isinstance(brand, dict) else brand
    a.add(cat, "product_brand", "pass" if brand_name else "warn",
          5 if brand_name else 2, 5,
          f"Brand: {_clean(str(brand_name))}" if brand_name else "No brand (recommended)",
          "Add brand as {\"@type\":\"Brand\",\"name\":\"...\"}.")
    ident = any(p.get(k) for k in ("sku", "gtin", "gtin13", "gtin14", "mpn"))
    a.add(cat, "product_identifier", "pass" if ident else "warn",
          5 if ident else 2, 5,
          "SKU/GTIN/MPN present" if ident else "No sku/gtin/mpn identifier (recommended)",
          "Add sku (and gtin if the product really has one; never invent a GTIN).")

    offers = _first(p.get("offers"))
    if not isinstance(offers, dict):
        a.add(cat, "offers", "fail", 0, 10, "No offers block (required for merchant listings)",
              "Add offers with price, priceCurrency, availability.")
        a.add(cat, "offer_price", "fail", 0, 10, "No offer price")
        a.add(cat, "offer_currency", "fail", 0, 8, "No priceCurrency")
        return p
    a.add(cat, "offers", "pass", 10, 10, "offers block present")
    raw_price = offers.get("price")
    if raw_price is None and isinstance(offers.get("priceSpecification"), dict):
        raw_price = offers["priceSpecification"].get("price")
    price, was_string = _as_price(raw_price)
    if price is None:
        a.add(cat, "offer_price", "fail", 0, 10, "Offer price missing or not numeric",
              "Set offers.price to a plain number, e.g. 48.99.")
    elif price <= 0:
        a.add(cat, "offer_price", "fail", 0, 10,
              f"Offer price is {price}; merchant listings require price > 0")
    elif was_string:
        a.add(cat, "offer_price", "warn", 7, 10,
              f"Offer price {price} is a string; a number is safer",
              "Emit price as a JSON number, not a string.")
    else:
        a.add(cat, "offer_price", "pass", 10, 10, f"Offer price {price}")
    cur = str(offers.get("priceCurrency", "")).strip()
    a.add(cat, "offer_currency", "pass" if re.fullmatch(r"[A-Z]{3}", cur) else "fail",
          8 if re.fullmatch(r"[A-Z]{3}", cur) else 0, 8,
          f"priceCurrency {cur}" if cur else "priceCurrency missing (required)",
          "Use the 3-letter ISO code, e.g. USD.")
    avail_raw = str(offers.get("availability", "")).strip()
    avail = avail_raw.rsplit("/", 1)[-1].lower()
    if not avail_raw:
        a.add(cat, "offer_availability", "warn", 3, 8, "No availability (recommended)",
              "Add https://schema.org/InStock (or the true state).")
    elif avail in AVAILABILITY:
        a.add(cat, "offer_availability", "pass", 8, 8, f"availability {avail_raw}")
    else:
        a.add(cat, "offer_availability", "fail", 0, 8,
              f"availability {avail_raw!r} is not a schema.org value",
              "Use e.g. https://schema.org/InStock.")
    pvu = str(offers.get("priceValidUntil", "")).strip()
    if pvu:
        try:
            past = date.fromisoformat(pvu[:10]) < today
        except ValueError:
            past = None
        if past:
            a.add(cat, "price_valid_until", "fail", 0, 4,
                  f"priceValidUntil {pvu} is in the past; Google may drop the result",
                  "Update it or remove the property.")
        elif past is False:
            a.add(cat, "price_valid_until", "pass", 4, 4, "priceValidUntil is in the future")
        else:
            a.add(cat, "price_valid_until", "warn", 1, 4,
                  f"priceValidUntil {pvu!r} is not an ISO date")
    ship = offers.get("shippingDetails")
    a.add(cat, "shipping_details", "pass" if ship else "warn", 5 if ship else 2, 5,
          "shippingDetails present" if ship else "No shippingDetails (recommended)",
          "Add OfferShippingDetails with rate, destination, delivery time if known.")
    ret = offers.get("hasMerchantReturnPolicy") or p.get("hasMerchantReturnPolicy")
    a.add(cat, "return_policy", "pass" if ret else "warn", 5 if ret else 2, 5,
          "Return policy in schema" if ret else "No hasMerchantReturnPolicy (recommended)",
          "Add your real return window/fees; do not copy another store's policy.")
    rating = p.get("aggregateRating")
    if isinstance(rating, dict):
        rv, _ = _as_price(rating.get("ratingValue"))
        rc, _ = _as_price(rating.get("reviewCount", rating.get("ratingCount")))
        best, _ = _as_price(rating.get("bestRating", 5))
        ok = rv is not None and rc and rc > 0 and best and 0 < rv <= best
        a.add(cat, "aggregate_rating", "pass" if ok else "fail", 5 if ok else 0, 5,
              f"aggregateRating {rv} from {rc} reviews" if ok
              else "aggregateRating is incomplete/impossible (value, count, or bestRating)",
              "Only mark up real reviews; fix ratingValue/reviewCount.")
    else:
        a.add(cat, "aggregate_rating", "warn", 2, 5,
              "No aggregateRating (fine if you have no reviews; never invent one)")
    # Cross-checks against the visible page.
    if price and price > 0:
        visible = {float(m.replace(",", ""))
                   for m in re.findall(r"\$\s*(\d{1,6}(?:,\d{3})*(?:\.\d{2})?)",
                                       " ".join(page.text))}
        meta_price, _ = _as_price(page.metas.get("product:price:amount", ""))
        if meta_price:
            visible.add(meta_price)
        if not visible:
            a.add(cat, "price_matches_page", "warn", 4, 10,
                  "No visible $ price found in HTML to cross-check schema price "
                  "(price may be JS-rendered, which crawlers also struggle with)")
        elif any(abs(v - price) < 0.005 for v in visible):
            a.add(cat, "price_matches_page", "pass", 10, 10,
                  "Schema price matches a price visible on the page")
        else:
            a.add(cat, "price_matches_page", "warn", 2, 10,
                  f"Schema price {price} matches no visible price "
                  f"({sorted(visible)[:5]}); stale schema is a common silent failure",
                  "Make schema price and page price come from the same source.")
    if name and (page.h1 or page.title):
        toks = lambda s: {w for w in re.findall(r"[a-z0-9]+", s.lower()) if len(w) > 2}
        overlap = toks(name) & toks((page.h1[0] if page.h1 else "") + " " + page.title)
        share = len(overlap) / max(1, len(toks(name)))
        a.add(cat, "name_matches_page", "pass" if share >= 0.5 else "warn",
              5 if share >= 0.5 else 2, 5,
              "Schema name matches page heading/title" if share >= 0.5
              else "Schema name barely overlaps the page heading/title",
              "Keep schema name and visible product name in sync.")
    return p


def generate_product_schema(args):
    if not isinstance(args, dict):
        raise ValueError("args must be an object")
    name = _clean(args.get("name", ""))
    if not name:
        raise ValueError("name is required")
    todo, node = [], {"@context": "https://schema.org", "@type": "Product",
                      "name": name}
    for key in ("description", "sku", "gtin13", "mpn"):
        if args.get(key):
            node[key] = _clean(str(args[key]), 500)
    if args.get("image"):
        imgs = args["image"] if isinstance(args["image"], list) else [args["image"]]
        imgs = [i for i in (_clean(str(x), 500) for x in imgs[:10])
                if i.startswith(("http://", "https://"))]
        if imgs:
            node["image"] = imgs
    if "image" not in node:
        todo.append("image: add absolute product image URL(s) (required)")
    if args.get("brand"):
        node["brand"] = {"@type": "Brand", "name": _clean(str(args["brand"]), 120)}
    price, _ = _as_price(args.get("price"))
    offer = {"@type": "Offer"}
    if args.get("url"):
        u, _p = _check_url(str(args["url"]))
        offer["url"] = u
    if price is not None and price > 0:
        offer["price"] = round(price, 2)
    else:
        todo.append("offers.price: add the real price as a number > 0 (required)")
    cur = str(args.get("price_currency", "")).strip().upper()
    if re.fullmatch(r"[A-Z]{3}", cur):
        offer["priceCurrency"] = cur
    else:
        todo.append("offers.priceCurrency: add 3-letter ISO code, e.g. USD (required)")
    avail = str(args.get("availability", "")).strip()
    if avail.rsplit("/", 1)[-1].lower() in AVAILABILITY:
        offer["availability"] = "https://schema.org/" + avail.rsplit("/", 1)[-1]
    else:
        todo.append("offers.availability: add the true state, e.g. InStock")
    node["offers"] = offer
    todo.append("add shippingDetails + hasMerchantReturnPolicy with your real terms")
    todo.append("only add aggregateRating if real reviews exist")
    return {"product_jsonld_draft": node, "todo": todo,
            "note": "Draft only. Verify every value against the live page "
                    "before publishing; stale schema is worse than none."}


# ---------------------------------------------------------------- main audit
def audit_page(args):
    if not isinstance(args, dict):
        raise ValueError("args must be an object")
    url, parsed = _check_url(args.get("url"))
    html = _check_text("html", args.get("html"), MAX_HTML, required=True)
    if not html.strip():
        raise ValueError("html is empty")
    llms = _check_text("llms_txt", args.get("llms_txt"), MAX_LLMS)
    robots = _check_text("robots_txt", args.get("robots_txt"), MAX_ROBOTS)
    today_raw = args.get("today")
    try:
        today = date.fromisoformat(str(today_raw)[:10]) if today_raw else date.today()
    except ValueError:
        raise ValueError("today must be an ISO date (YYYY-MM-DD)")
    page = _parse_page(html)
    nodes, parse_errors = _jsonld_nodes(page)
    types_present = set()
    for n in nodes:
        types_present |= _types(n)
    og_type = page.metas.get("og:type", "").lower()
    declared = str(args.get("page_type", "")).lower()
    if declared not in ("", "product", "home", "collection", "other"):
        raise ValueError("page_type must be product/home/collection/other")
    is_product = bool(declared == "product" or (
        declared == "" and (og_type == "product" or "product" in types_present
                            or "product:price:amount" in page.metas
                            or re.search(r"/products?/", parsed.path))))
    a = _Audit()
    host = parsed.hostname.lower()

    # ---- SEO basics
    t = page.title
    a.add("seo", "title", "pass" if 15 <= len(t) <= 60 else ("warn" if t else "fail"),
          10 if 15 <= len(t) <= 60 else (5 if t else 0), 10,
          f"Title {len(t)} chars: {t!r}" if t else "No <title>",
          "Aim for a descriptive 15-60 character title.")
    desc = _clean(page.metas.get("description", ""), 500)
    a.add("seo", "meta_description",
          "pass" if 50 <= len(desc) <= 160 else ("warn" if desc else "fail"),
          10 if 50 <= len(desc) <= 160 else (5 if desc else 0), 10,
          f"Meta description {len(desc)} chars" if desc else "No meta description",
          "Write a factual 50-160 character description.")
    canon = next((h for rel, h, _ty in page.links if "canonical" in rel.split()), "")
    if not canon:
        a.add("seo", "canonical", "fail", 0, 8, "No canonical link",
              "Add <link rel=\"canonical\" href=\"absolute page URL\">.")
    elif not canon.startswith(("http://", "https://")):
        a.add("seo", "canonical", "warn", 4, 8, "Canonical is relative, not absolute",
              "Use the full absolute URL.")
    elif urlparse(canon).hostname and urlparse(canon).hostname.lower() != host:
        a.add("seo", "canonical", "warn", 4, 8,
              "Canonical points at a different host than the page URL",
              "Intentional (domain move) or a copy-paste bug; verify.")
    else:
        a.add("seo", "canonical", "pass", 8, 8, "Absolute canonical on same host")
    a.add("seo", "h1", "pass" if len(page.h1) == 1 else ("warn" if page.h1 else "fail"),
          8 if len(page.h1) == 1 else (4 if page.h1 else 0), 8,
          f"{len(page.h1)} H1 heading(s)" + (f": {page.h1[0]!r}" if page.h1 else ""),
          "Exactly one H1 naming the page/product.")
    a.add("seo", "h2_structure", "pass" if page.h2 else "warn",
          4 if page.h2 else 1, 4,
          f"{len(page.h2)} H2 section heading(s)" if page.h2 else "No H2 sections",
          "Break content into labelled sections (helps humans and AI).")
    robots_meta = page.metas.get("robots", "").lower()
    noindex = "noindex" in robots_meta
    a.add("seo", "indexable", "fail" if noindex else "pass", 0 if noindex else 10, 10,
          "Meta robots says noindex: search engines will drop this page"
          if noindex else "Page is indexable (no noindex)",
          "Remove noindex unless this page must stay out of search.")
    og = [k for k in ("og:title", "og:description", "og:image") if page.metas.get(k)]
    a.add("seo", "open_graph", "pass" if len(og) == 3 else ("warn" if og else "fail"),
          {3: 10, 2: 6, 1: 3, 0: 0}[len(og)], 10,
          f"Open Graph tags present: {', '.join(og) or 'none'}",
          "Add og:title, og:description, og:image for link previews.")
    if is_product:
        og_price = page.metas.get("product:price:amount") or page.metas.get("og:price:amount")
        a.add("seo", "og_product_price", "pass" if og_price else "warn",
              4 if og_price else 1, 4,
              "product:price:amount meta present" if og_price
              else "No product:price:amount meta (some platforms read it)",
              "Add product:price:amount + product:price:currency.")
    a.add("seo", "twitter_card", "pass" if page.metas.get("twitter:card") else "warn",
          4 if page.metas.get("twitter:card") else 1, 4,
          "Twitter/X card meta present" if page.metas.get("twitter:card")
          else "No twitter:card meta")
    a.add("seo", "lang_viewport",
          "pass" if page.lang and page.metas.get("viewport") else "warn",
          (2 if page.lang else 0) + (2 if page.metas.get("viewport") else 0), 4,
          f"lang={page.lang or 'missing'}, viewport="
          f"{'yes' if page.metas.get('viewport') else 'missing'}",
          "Set <html lang> and a viewport meta.")
    a.add("seo", "https", "pass" if parsed.scheme == "https" else "fail",
          6 if parsed.scheme == "https" else 0, 6,
          "HTTPS URL" if parsed.scheme == "https" else "Page URL is plain HTTP",
          "Serve over HTTPS; browsers and search engines penalize HTTP stores.")
    if page.imgs:
        with_alt = sum(1 for _s, alt in page.imgs if alt and alt.strip())
        share = with_alt / len(page.imgs)
        a.add("seo", "image_alt", "pass" if share >= 0.9 else ("warn" if share >= 0.5 else "fail"),
              round(10 * share, 1), 10,
              f"{with_alt}/{len(page.imgs)} images have alt text",
              "Describe each product image in alt text (accessibility + image search).")
    else:
        a.add("seo", "image_alt", "warn", 2, 10, "No <img> tags in HTML "
              "(images may be JS/CSS-loaded, invisible to many crawlers)")
    internal = []
    for href, text in page.anchors:
        absu = urljoin(url, href)
        hp = urlparse(absu)
        if hp.scheme in ("http", "https") and hp.hostname and hp.hostname.lower() == host:
            internal.append((absu.split("#")[0], text))
    uniq_internal = list(dict.fromkeys(u for u, _t in internal))
    a.add("seo", "internal_links",
          "pass" if len(uniq_internal) >= 3 else ("warn" if uniq_internal else "fail"),
          6 if len(uniq_internal) >= 3 else (3 if uniq_internal else 0), 6,
          f"{len(uniq_internal)} unique internal link(s)",
          "Link to related products, shipping/returns, and contact pages.")

    # ---- Product schema
    product_node = None
    if is_product:
        product_node = _product_checks(a, page, nodes, parse_errors, url, today)
    else:
        a.add("product_schema", "not_a_product_page", "pass", 0, 0,
              "Not detected as a product page; Product schema not scored. "
              "Pass page_type='product' to force it.")

    # ---- AI readiness
    words = len(" ".join(page.text).split())
    a.add("ai_readiness", "readable_text",
          "pass" if words >= 150 else ("warn" if words >= 40 else "fail"),
          10 if words >= 150 else (5 if words >= 40 else 0), 10,
          f"~{words} words of visible text in the HTML",
          "AI tools and crawlers read HTML text; a JS-only shell reads as empty.")
    for cid, typ, label, mx in [("organization_schema", "organization", "Organization", 5),
                                ("breadcrumb_schema", "breadcrumblist", "BreadcrumbList", 5),
                                ("faq_schema", "faqpage", "FAQPage", 5)]:
        present = typ in types_present or (typ == "organization"
                                           and "localbusiness" in types_present)
        a.add("ai_readiness", cid, "pass" if present else "warn",
              mx if present else 2, mx,
              f"{label} schema present" if present else f"No {label} schema",
              f"Add {label} JSON-LD with real facts only."
              + (" Only mark up Q&A visible on the page." if typ == "faqpage" else ""))
    md_twin = any(ty == "text/markdown" or "describedby" in rel
                  for rel, _h, ty in page.links)
    a.add("ai_readiness", "markdown_twin_link", "pass" if md_twin else "warn",
          5 if md_twin else 2, 5,
          "Page links a markdown/llms alternate" if md_twin
          else "No markdown-twin / llms alternate link in <head>",
          "Optional: <link rel=\"alternate\" type=\"text/markdown\" href=\"...md\">.")
    llms_report = None
    if llms is None:
        a.add("ai_readiness", "llms_txt", "warn", 0, 0,
              "llms.txt not supplied, so not scored. Pass its contents, or "
              "'' to confirm it is missing.")
    else:
        llms_report = validate_llms_txt(llms)
        if not llms_report["present"]:
            a.add("ai_readiness", "llms_txt_present", "fail", 0, 20,
                  "No /llms.txt (AI agents that look for a site map find nothing)",
                  "Publish the draft llms.txt in this report at /llms.txt.")
        else:
            a.add("ai_readiness", "llms_txt_present", "pass", 20, 20, "/llms.txt present")
            issues = llms_report["issues"]
            a.add("ai_readiness", "llms_txt_shape",
                  "pass" if not issues else "warn",
                  max(0, 20 - 5 * len(issues)), 20,
                  "llms.txt follows the proposal shape" if not issues
                  else "llms.txt issues: " + "; ".join(issues[:4]),
                  "H1 name, blockquote summary, H2 sections of '- [Title](url): note'.")
            a.add("ai_readiness", "llms_txt_links",
                  "pass" if llms_report["link_count"] >= 5 else "warn",
                  10 if llms_report["link_count"] >= 5 else 4, 10,
                  f"{llms_report['link_count']} links, "
                  f"{int(llms_report['markdown_twin_share']*100)}% markdown twins, "
                  f"{int(llms_report['noted_link_share']*100)}% with notes",
                  "Link your key product/policy pages; .md twins and notes help agents.")
    robots_report = None
    if robots is None:
        a.add("ai_readiness", "robots_txt", "warn", 0, 0,
              "robots.txt not supplied, so AI-crawler access not scored.")
    else:
        robots_report = _robots_ai(robots)
        blocked = robots_report["blocked_ai_bots"]
        if robots_report["wildcard_blocks_all"]:
            a.add("ai_readiness", "ai_crawler_access", "fail", 0, 15,
                  "robots.txt blocks ALL crawlers (User-agent: * / Disallow: /)",
                  "That also blocks Google. Fix unless the site must be invisible.")
        elif len(blocked) >= 4:
            a.add("ai_readiness", "ai_crawler_access", "warn", 5, 15,
                  f"robots.txt fully blocks {len(blocked)} AI bots: {', '.join(blocked)}",
                  "Fine if intentional; those assistants then cannot read your store.")
        elif blocked:
            a.add("ai_readiness", "ai_crawler_access", "warn", 10, 15,
                  f"robots.txt fully blocks: {', '.join(blocked)}",
                  "Fine if intentional; blocked assistants cannot cite your pages.")
        else:
            a.add("ai_readiness", "ai_crawler_access", "pass", 15, 15,
                  "No AI crawler is fully blocked in robots.txt")
        a.add("ai_readiness", "robots_sitemap",
              "pass" if robots_report["has_sitemap_line"] else "warn",
              5 if robots_report["has_sitemap_line"] else 2, 5,
              "robots.txt declares a Sitemap" if robots_report["has_sitemap_line"]
              else "No Sitemap: line in robots.txt",
              "Add 'Sitemap: https://yourstore/sitemap.xml'.")

    scores, overall = a.scores()
    grade = ("A" if overall >= 90 else "B" if overall >= 80 else
             "C" if overall >= 65 else "D" if overall >= 50 else "F")
    fails = [c for c in a.checks if c["status"] == "fail"]
    warns = [c for c in a.checks if c["status"] == "warn" and c["max_points"] > 0]
    fixes = sorted(fails + warns,
                   key=lambda c: (c["status"] != "fail",
                                  -(c["max_points"] - c["points"])))[:8]

    # Drafts (never invent facts).
    site_name = _clean(str(args.get("site_name", "")), 120) or (
        llms_report["site_name"] if llms_report and llms_report.get("site_name") else host)
    draft_links, seen = [], set()
    for href, text in page.anchors:
        absu = urljoin(url, href).split("#")[0]
        hp = urlparse(absu)
        if hp.hostname and hp.hostname.lower() == host and absu not in seen and text:
            seen.add(absu)
            section = ("Products" if re.search(r"/products?/|/collections?/", hp.path)
                       else "Policies" if re.search(
                           r"ship|return|refund|faq|contact|about|privacy|terms", hp.path)
                       else "Pages")
            draft_links.append({"title": text, "url": absu, "section": section})
        if len(draft_links) >= 25:
            break
    llms_draft = None
    if llms is None or not (llms_report and llms_report["valid_shape"]):
        llms_draft = generate_llms_txt({
            "site_name": site_name, "summary": desc, "links": draft_links})
    schema_draft = None
    if is_product and (product_node is None or fails):
        price_meta, _ = _as_price(page.metas.get("product:price:amount", ""))
        schema_draft = generate_product_schema({
            "name": (page.h1[0] if page.h1 else t) or "TODO product name",
            "description": desc,
            "image": page.metas.get("og:image", ""),
            "url": canon or url,
            "price": price_meta,
            "price_currency": page.metas.get("product:price:currency", ""),
            "brand": site_name if args.get("site_name") else "",
        })

    return {
        "version": VERSION, "url": url, "is_product_page": is_product,
        "overall_score": overall, "grade": grade, "category_scores": scores,
        "checks_run": sum(1 for c in a.checks if c["max_points"] > 0),
        "fail_count": len(fails), "warn_count": len(warns),
        "top_fixes": [{"id": c["id"], "status": c["status"],
                       "message": c["message"], "fix": c.get("fix", "")}
                      for c in fixes],
        "checks": a.checks,
        "extracted": {"title": t, "h1": page.h1[:3],
                      "meta_description_chars": len(desc),
                      "schema_types": sorted(types_present),
                      "visible_words": words, "images": len(page.imgs),
                      "internal_links": len(uniq_internal)},
        "llms_txt_report": ({k: v for k, v in llms_report.items() if k != "links"}
                            if llms_report else None),
        "robots_report": robots_report,
        "drafts": {"llms_txt": llms_draft, "product_jsonld": schema_draft},
        "honesty": [
            "llms.txt is a proposal, not a standard; Google says it does not "
            "use it. It only helps AI agents/tools that fetch it.",
            "Passing product-schema checks does not guarantee Google rich "
            "results or merchant listings.",
            "Drafts contain only facts found on the page plus TODOs; nothing "
            "was invented. Review before publishing.",
            "This audit reads supplied HTML only; it never fetches your site.",
        ],
    }


def audit_batch(args):
    if not isinstance(args, dict):
        raise ValueError("args must be an object")
    pages = args.get("pages")
    if not isinstance(pages, list) or not (1 <= len(pages) <= MAX_BATCH):
        raise ValueError(f"pages must be a list of 1..{MAX_BATCH}")
    results, errors = [], []
    for i, p in enumerate(pages):
        try:
            if not isinstance(p, dict):
                raise ValueError("page must be an object")
            merged = dict(p)
            for shared in ("llms_txt", "robots_txt", "site_name", "today"):
                if shared not in merged and shared in args:
                    merged[shared] = args[shared]
            r = audit_page(merged)
            results.append({"url": r["url"], "overall_score": r["overall_score"],
                            "grade": r["grade"], "category_scores": r["category_scores"],
                            "fail_count": r["fail_count"],
                            "top_fix_ids": [f["id"] for f in r["top_fixes"][:3]]})
        except Exception as e:  # one bad page never kills the batch
            errors.append({"index": i, "error": _clean(str(e), 200)})
    if not results:
        raise ValueError("every page in the batch was invalid: "
                         + "; ".join(e["error"] for e in errors[:3]))
    from collections import Counter
    common = Counter(fid for r in results for fid in r["top_fix_ids"])
    return {"version": VERSION, "pages_audited": len(results),
            "error_count": len(errors), "errors": errors,
            "average_score": round(sum(r["overall_score"] for r in results) / len(results)),
            "worst_pages": sorted(results, key=lambda r: r["overall_score"])[:5],
            "most_common_top_fixes": [{"id": k, "pages": v}
                                      for k, v in common.most_common(8)],
            "results": results}


TOOLS = {
    "audit_page": (audit_page,
                   "Audit one seller page's SEO + Product schema + AI readiness "
                   "(llms.txt, robots AI bots) from supplied HTML. Never fetches."),
    "audit_batch": (audit_batch,
                    f"Audit up to {MAX_BATCH} pages; shared llms/robots applied; "
                    "per-page errors isolated."),
    "validate_llms_txt": (lambda a: validate_llms_txt((a or {}).get("llms_txt")),
                          "Validate llms.txt content against the llmstxt.org proposal."),
    "generate_llms_txt": (generate_llms_txt,
                          "Draft an llms.txt from site name, summary, and real links."),
    "generate_product_schema": (generate_product_schema,
                                "Draft Product JSON-LD from real facts; TODOs, never invented data."),
}


def call_tool(name, args):
    if name not in TOOLS:
        raise ValueError(f"unknown tool {name!r}; tools: {', '.join(sorted(TOOLS))}")
    return TOOLS[name][0](args or {})
