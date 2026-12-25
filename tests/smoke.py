"""Smoke: initialize + tools/list (35) + a real call to EVERY tool."""
import json, subprocess, sys, pathlib
root = pathlib.Path(__file__).parent.parent
listing = {"id": "L1", "title": "Wall Funnel Holder for Garage Oil Changes, 3 Funnels",
           "description": "Wall-mounted holder for three funnels, 9 x 4 x 3 inches, PLA, "
                          "screws included, funnels not included. Ships in 3-5 business "
                          "days with tracking. Returns accepted within 30 days.",
           "price": 48.99, "photo_count": 12, "video_count": 1, "quantity": 25,
           "tags": ["funnel holder", "garage organizer"], "state": "active",
           "processing_min_days": 3, "processing_max_days": 5, "free_shipping": True}
CALLS = {
 "marketplace_profit": {"channel": "etsy", "price": 48.99, "shipping_charged": 5.99, "item_cost": 12, "shipping_cost": 9.5},
 "required_price": {"channel": "etsy", "item_cost": 12, "shipping_cost": 9.5, "target_margin_pct": 40},
 "dim_weight": {"length_in": 16, "width_in": 12, "height_in": 10, "actual_lb": 2, "carrier": "usps"},
 "print_cost": {"grams": 180, "print_hours": 6.5, "labor_minutes": 12},
 "title_cleanup": {"title": "  Wall   Funnel Holder!!!  "},
 "listing_health": {"listings": [{"id": "1", "views": 500, "sales": 5, "price": 48.99}]},
 "batch_audit": {"rows": [
    {"id": "A1", "price": 48.99, "shipping_charged": 5.99, "item_cost": 12, "shipping_cost": 9.5,
     "length_in": 14, "width_in": 10, "height_in": 8, "actual_lb": 2, "billed_lb": 9, "label_id": "L1"},
    {"id": "A2", "price": 24.99, "shipping_charged": 5.99, "item_cost": 6, "shipping_cost": 9.5, "label_id": "L1"}]},
 "fee_compare": {"price": 48.99, "item_cost": 12, "shipping_cost": 9.5},
 "break_even": {"net_per_unit": 10, "fixed_monthly_cost": 200},
 "discount_guardrail": {"channel": "etsy", "price": 48.99, "item_cost": 12, "shipping_cost": 9.5, "proposed_discount_pct": 25},
 "audit_listing_seo": {"title": listing["title"], "tags": listing["tags"]},
 "audit_shop_seo": {"listings": [
    {"id": "1", "title": "Garage Organizer Wall Mount", "tags": ["garage organizer"]},
    {"id": "2", "title": "Garage Organizer Shelf", "tags": ["garage organizer"]},
    {"id": "3", "title": "Garage Organizer Bin", "tags": ["garage organizer"]}]},
 "build_tag_set": {"product": "funnel holder", "seed_phrases": ["oil funnel holder"],
                   "audiences": ["mechanic"], "uses": ["oil change"]},
 "csv_preflight": {"profile": "etsy", "csv_text":
    "SKU,TITLE,PRICE,QUANTITY,TAGS,IMAGE1\nX1,Widget, $1,299.00 ,2,red;blue,http://img/1.jpg\nX1,Widget2,9.99,1,red,\n"},
 "compare_carriers": {"length_in": 16, "width_in": 12, "height_in": 10, "actual_lb": 2},
 "landed_cost": {"units": 100, "unit_cost": 10, "freight_total": 300, "duty_pct": 10},
 "landed_batch": {"items": [{"sku": "A", "qty": 50, "unit_cost": 10},
                            {"sku": "B", "qty": 50, "unit_cost": 20}],
                  "shared_freight_total": 300},
 "free_shipping_threshold": {"avg_order_value": 40, "gross_margin_pct": 50,
                             "avg_shipping_cost": 9.5, "shipping_charged_now": 5.99},
 "price_for_free_shipping": {"landed_cost_per_unit": 15, "shipping_cost": 9.5,
                             "selling_fee_pct": 10, "target_margin_pct": 40},
 "box_fit": {"item_length_in": 10, "item_width_in": 8, "item_height_in": 6,
             "item_weight_lb": 2,
             "boxes": [{"name": "big", "length_in": 16, "width_in": 12, "height_in": 10},
                       {"name": "snug", "length_in": 11, "width_in": 9, "height_in": 7}]},
 "catalog_audit": {"rows": [{"sku": "BULKY-LAMP", "length_in": 16, "width_in": 12,
                             "height_in": 10, "actual_lb": 2, "price": 39.99,
                             "landed_cost": 20, "units_per_month": 30}],
                   "rate_per_billable_lb": 1.50},
 "print_quote": {"grams": 180, "print_hours": 6.5, "labor_minutes": 12,
                 "channel": "etsy", "target_margin_pct": 40},
 "batch_quote": {"items": [{"label": "holder", "grams": 180, "print_hours": 6.5}]},
 "price_check": {"current_price": 24.99, "unit_cost": 12.79, "channel": "etsy"},
 "filament_grams": {"material": "pla", "length_m": 60},
 "machine_rate": {"printer_price": 600},
 "check_listing_health": {"listing": listing, "as_of": "2026-12-25"},
 "check_shop_health": {"listings": [listing], "as_of": "2026-12-25"},
 "check_shop_csv": {"csv_text": "id,title,price,photo_count\n1,Widget,9.99,3\n"},
 "parse_listing_url": {"url": "https://www.etsy.com/listing/1234567890/wall-funnel-holder"},
 "audit_store_page": {"url": "https://example-store.com/products/holder",
    "html": "<html><head><title>Holder</title></head><body><h1>Holder</h1></body></html>"},
 "audit_store_batch": {"pages": [{"url": "https://example-store.com/",
    "html": "<html><head><title>Store</title></head><body><h1>Store</h1></body></html>"}]},
 "validate_llms_txt": {"llms_txt": "# Store\n\n> Summary\n\n## Products\n- [Holder](https://example-store.com/holder)\n"},
 "generate_llms_txt": {"site_name": "Example Store", "summary": "Garage organizers",
                       "links": [{"title": "Holder", "url": "https://example-store.com/holder"}]},
 "generate_product_schema": {"name": "Wall Funnel Holder", "price": 48.99,
                             "price_currency": "USD"},
}
reqs = [{"jsonrpc": "2.0", "id": 1, "method": "initialize",
         "params": {"protocolVersion": "2025-03-26"}},
        {"jsonrpc": "2.0", "id": 2, "method": "tools/list"}]
for n, (name, args) in enumerate(CALLS.items(), start=3):
    reqs.append({"jsonrpc": "2.0", "id": n, "method": "tools/call",
                 "params": {"name": name, "arguments": args}})
p = subprocess.run([sys.executable, "src/mcp_server.py"], cwd=root,
                   input="\n".join(json.dumps(r) for r in reqs),
                   capture_output=True, text=True, timeout=60)
assert p.returncode == 0, p.stderr
lines = [json.loads(l) for l in p.stdout.strip().splitlines()]
tools = [t["name"] for t in lines[1]["result"]["tools"]]
print("TOOLS", len(tools), tools)
assert len(tools) == 35, tools
assert set(tools) == set(CALLS), set(tools) ^ set(CALLS)
for r, name in zip(lines[2:], CALLS):
    assert r["result"]["isError"] is False, (name, r)
    print("OK", name, json.dumps(r["result"]["structuredContent"])[:160])
print(f"SMOKE PASS: 35 tools listed, {len(CALLS)} real calls, all isError=false")
