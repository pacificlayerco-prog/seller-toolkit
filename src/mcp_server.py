"""Seller Toolkit v3 CANDIDATE — unified MCPize bundle (48 tools, stdlib only).
NOT deployed; v2 (35 tools) is the deployed-pending build. Deploy = publish, gated.

Families: Weekly Seller Audit (seller_math v0.7) + TagForge (seo_audit) +
CSV Preflight + Shipping/Landed/Free-shipping (shipping_math, carrier-preset
dim_weight supersedes the v1 dim_weight) + 3D Print Quote (print_quote) +
Etsy Listing Health (etsy_listing_health) + Store SEO/AI audit (seo_ai_audit,
audit_page/audit_batch renamed audit_store_page/audit_store_batch).
No network, no scraping, no logins; code keeps no copy of inputs (host
platform logs/retention still apply). AI-assisted build.
Run: python3 src/mcp_server.py  (local test only; deploy = publish, gated)
"""
import sys, json, os
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import re
import seller_math, seo_audit, shipping_math, print_quote, etsy_listing_health, seo_ai_audit
import fee_math, farm_math, return_math, seller_ops
from seller_csv_preflight import preflight as _csv_preflight
from schemas import SCHEMAS

VERSION = "3.0.0-candidate"
# (module, rename map) — order = listing order
_FAMILIES = [
    (seller_math, {}),
    (seo_audit, {}),
    (shipping_math, {}),          # dim_weight here overrides seller_math's
    (print_quote, {}),
    (etsy_listing_health, {}),
    (seo_ai_audit, {"audit_page": "audit_store_page",
                    "audit_batch": "audit_store_batch"}),
    (fee_math, {}),       # Marketplace Fee Showdown (4)
    (farm_math, {}),      # Print Farm Queue (3)
    (return_math, {}),    # Return True-Cost (4)
]
TOOLS = {}
_ROUTE = {}  # public name -> (module, original name)
for _mod, _renames in _FAMILIES:
    for _name, (_fn, _desc) in _mod.TOOLS.items():
        _public = _renames.get(_name, _name)
        TOOLS[_public] = (_fn, _desc)
        _ROUTE[_public] = (_mod, _name)
for _n in ("reorder_plan", "reorder_what_if"):
    TOOLS[_n] = seller_ops.TOOLS[_n]; _ROUTE[_n] = (seller_ops, _n)
TOOLS["csv_preflight"] = (_csv_preflight,
    "CSV PREFLIGHT: validate+clean an Etsy/eBay/Shopify listing CSV "
    "(<=5000 rows): duplicate SKUs, over-limit titles/tags, mangled "
    "prices/SKUs, missing images, cleaned CSV + audit trail.")
_ROUTE["csv_preflight"] = (None, "csv_preflight")
assert set(TOOLS) == set(SCHEMAS), (sorted(set(TOOLS) ^ set(SCHEMAS)))

def call_tool(name, args):
    if name not in TOOLS:
        raise ValueError(f"unknown tool {name!r}; use {sorted(TOOLS)}")
    if args is None:
        args = {}
    if not isinstance(args, dict):
        raise ValueError("args must be an object")
    args = {k: v for k, v in args.items() if v is not None}  # null = omitted
    _allowed = set(SCHEMAS[name].get("properties", {}))
    _unknown = sorted(set(args) - _allowed)
    if _unknown:
        raise ValueError(f"unknown argument(s) {_unknown} for {name}; "
                         f"allowed: {sorted(_allowed)}")
    if name == "csv_preflight":
        return _redact(_csv_preflight(args.get("csv_text", ""), args.get("profile", "etsy"),
                              bool(args.get("drop_exact_duplicates", False))))
    mod, orig = _ROUTE[name]
    return _redact(mod.call_tool(orig, args))

_PII = [re.compile(r"[\w.+-]+@[\w-]+\.[\w.-]+"),
        re.compile(r"\b\d{3}-\d{2}-\d{4}\b"),
        re.compile(r"\b(?:\d[ -]?){13,16}\b"),
        re.compile(r"\b(?:\+?1[ .-]?)?(?:\(\d{3}\)|\d{3})[ .-]\d{3}[ .-]\d{4}\b")]
def _redact(x):
    if isinstance(x, str):
        for rx in _PII: x = rx.sub("[redacted]", x)
        return x
    if isinstance(x, list): return [_redact(v) for v in x]
    if isinstance(x, dict): return {k: _redact(v) for k, v in x.items()}
    return x

SUPPORTED_PROTOCOLS = {"2024-11-05", "2025-03-26", "2025-06-18"}
_SUFFIX = (" Estimate only; rates/presets date-stamped in results. "
           "Send IDs and numbers only, never customer names/addresses. "
           "Nothing is fetched or scraped; you supply the data.")

def handle(req):
    if not isinstance(req, dict):
        return {"jsonrpc": "2.0", "id": None,
                "error": {"code": -32600, "message": "invalid request: expected an object"}}
    m, i = req.get("method"), req.get("id")
    if m == "initialize":
        params = req.get("params") if isinstance(req.get("params"), dict) else {}
        want = params.get("protocolVersion")
        version = want if want in SUPPORTED_PROTOCOLS else "2024-11-05"
        return {"jsonrpc": "2.0", "id": i, "result": {
            "protocolVersion": version, "capabilities": {"tools": {}},
            "serverInfo": {"name": "seller-toolkit", "version": VERSION}}}
    if m == "ping":
        return {"jsonrpc": "2.0", "id": i, "result": {}}
    if m == "tools/list":
        return {"jsonrpc": "2.0", "id": i, "result": {"tools": [
            {"name": n, "description": d + _SUFFIX, "inputSchema": SCHEMAS[n],
             "annotations": {"readOnlyHint": True, "destructiveHint": False,
                             "idempotentHint": True, "openWorldHint": False}}
            for n, (f, d) in TOOLS.items()]}}
    if m == "tools/call":
        p = req.get("params") if isinstance(req.get("params"), dict) else {}
        try:
            out = call_tool(p.get("name", ""), p.get("arguments", {}))
            return {"jsonrpc": "2.0", "id": i, "result": {
                "content": [{"type": "text", "text": json.dumps(out)}],
                "structuredContent": out, "isError": False}}
        except Exception as e:
            return {"jsonrpc": "2.0", "id": i, "result": {
                "content": [{"type": "text", "text": f"Error: {e}"}],
                "isError": True}}
    if m and m.startswith("notifications/") and i is None:
        return None
    return {"jsonrpc": "2.0", "id": i,
            "error": {"code": -32601, "message": f"unknown method {m}"}}

if __name__ == "__main__":
    for line in sys.stdin:
        if len(line) > 2_500_000:
            print(json.dumps({"jsonrpc": "2.0", "id": None, "error": {
                "code": -32600, "message": "request too large (2.5MB cap)"}}),
                flush=True); continue
        line = line.strip()
        if not line:
            continue
        try:
            req = json.loads(line)
        except json.JSONDecodeError:
            print(json.dumps({"jsonrpc": "2.0", "id": None, "error": {
                "code": -32700, "message": "parse error"}}), flush=True); continue
        resp = handle(req)
        if resp:
            print(json.dumps(resp), flush=True)
