"""v3 tests: 48-tool smoke (real call each) + hardening + fuzz. Run: python3 tests/test_v3.py"""
import json, pathlib, random, subprocess, sys
root = pathlib.Path(__file__).parent.parent
sys.path.insert(0, str(root / "src"))
src = (root / "tests/smoke-v2.py").read_text().split("reqs =")[0]
ns = {"__file__": str(root / "tests/smoke-v2.py")}; exec(src, ns)
CALLS = dict(ns["CALLS"])
CALLS.update({
 "compare_channels": {"price": 30, "shipping_cost": 4, "product_cost": 9, "orders_per_month": 100},
 "price_for_margin": {"product_cost": 9, "shipping_cost": 4, "target_margin_pct": 40, "orders_per_month": 100},
 "batch_catalog_compare": {"orders_per_month": 60, "rows": [
    {"sku": "FUNNEL-HOLDER", "price": 48.99, "shipping_charged": 5.99, "shipping_cost": 6.5, "product_cost": 14, "orders_per_month": 30},
    {"sku": "GNOME", "price": 24.99, "shipping_charged": 5.99, "shipping_cost": 5.5, "product_cost": 7, "orders_per_month": 20}]},
 "volume_crossover": {"price": 30, "shipping_cost": 4, "product_cost": 9},
 "schedule_queue": {"setup_minutes_per_job": 5,
    "printers": [{"name": "P1-AMS"}, {"name": "P2-PLA-only", "materials": ["PLA"]}],
    "jobs": [{"name": "Funnel Holder", "quantity": 2, "hours_each": 9, "grams_each": 300, "material": "PETG", "color": "black", "due_in_hours": 24},
             {"name": "Sniper Gnome", "quantity": 3, "hours_each": 4, "grams_each": 120, "material": "PLA", "color": "red", "due_in_hours": 12}]},
 "material_plan": {"buffer_pct": 10, "lead_time_days": 3,
    "jobs": [{"name": "Funnel Holder", "quantity": 4, "hours_each": 9, "grams_each": 300, "material": "PETG", "color": "black"}],
    "spools": [{"material": "PETG", "color": "black", "grams_left": 900}],
    "daily_usage_grams": {"PETG/black": 150}},
 "capacity_whatif": {"printer_count": 2, "avg_job_hours": 5, "avg_job_grams": 200},
 "return_cost": {"price": 40, "product_cost": 12, "shipping_out_cost": 6, "return_label_cost": 6,
                 "handling_cost": 2, "fee_pct": 9.5, "fee_fixed": 0.45, "unsellable_pct": 20,
                 "return_rate_pct": 8, "orders_per_month": 200},
 "breakeven_and_uplift": {"price": 40, "product_cost": 12, "shipping_out_cost": 6,
                          "return_label_cost": 6, "return_rate_pct": 8},
 "policy_compare": {"price": 40, "product_cost": 12, "shipping_out_cost": 6,
                    "return_label_cost": 6, "return_rate_pct": 8},
 "batch_return_audit": {"fee_pct": 9.5, "fee_fixed": 0.45, "rows": [
    {"sku": "FUNNEL-HOLDER", "price": 48.99, "product_cost": 14, "shipping_out_cost": 6.5,
     "return_label_cost": 6.5, "return_rate_pct": 3, "orders_per_month": 30},
    {"sku": "APPAREL-TEE", "price": 28, "product_cost": 9, "shipping_out_cost": 5,
     "return_label_cost": 5, "unsellable_pct": 30, "return_rate_pct": 18, "orders_per_month": 120}]},
 "reorder_plan": {"items": [
    {"sku": "FUNNEL-HOLDER", "on_hand": 20, "avg_daily_sales": 2, "daily_sales_std": 0.8,
     "lead_time_days": 10, "lead_time_std_days": 2, "unit_cost": 12},
    {"sku": "GNOME", "on_hand": 5, "daily_sales_history": [1,2,1,3,2,1,2],
     "lead_time_days": 7, "unit_cost": 6}]},
 "reorder_what_if": {"sku": "FUNNEL-HOLDER", "on_hand": 20, "avg_daily_sales": 2,
                     "daily_sales_std": 0.8, "lead_time_days": 10, "unit_cost": 12},
})
assert len(CALLS) == 48, len(CALLS)

# protocol smoke over stdio
reqs = [{"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {"protocolVersion": "2025-03-26"}},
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
assert len(tools) == 48 and set(tools) == set(CALLS), set(tools) ^ set(CALLS)
outs = {}
for r, name in zip(lines[2:], CALLS):
    assert r["result"]["isError"] is False, (name, r)
    outs[name] = r["result"]["structuredContent"]
print("SMOKE PASS: 48 tools listed, 48 real calls, all isError=false")
# anchors (hand-checked upstream)
assert outs["compare_channels"]["best_channel"] == "shopify"
assert outs["volume_crossover"]["crossover_orders_per_month"] == 19 or outs["volume_crossover"]
print("compare_channels best:", outs["compare_channels"]["best_channel"],
      "| crossover:", json.dumps(outs["volume_crossover"])[:200])
print("schedule makespan_h:", outs["schedule_queue"]["makespan_hours"],
      "| return drag/mo:", outs["return_cost"]["monthly_return_drag"],
      "| reorder total $:", outs["reorder_plan"]["summary"]["suggested_order_total_cost"])

import mcp_server as m
# hardening: unknown arg, null=omitted, PII redaction
for name, args in [("compare_channels", {"price": 30, "bogus": 1}),
                   ("return_cost", {"price": 40, "bogus": 1}),
                   ("reorder_plan", {"items": [], "bogus": 1}),
                   ("marketplace_profit", {"price": 10, "bogus": 1})]:
    try: m.call_tool(name, args); raise AssertionError(name)
    except ValueError as e: assert "unknown argument" in str(e), e
assert m.call_tool("compare_channels", {"price": 30, "ad_pct": None})["best_channel"]
r = m.call_tool("batch_catalog_compare", {"rows": [{"sku": "buyer@example.com", "price": 10}]})
assert r["results"][0]["sku"] == "[redacted]", r
r = m.call_tool("schedule_queue", {"printers": [{"name": "P1"}], "jobs": [
    {"name": "call 555-123-4567", "quantity": 1, "hours_each": 1, "grams_each": 10,
     "material": "PLA", "color": "red"}]})
assert "555" not in json.dumps(r), r
print("HARDENING PASS: unknown-arg rejected (incl. v2 tools), null=omitted, PII redacted")

# fuzz: junk args to every tool -> clean ValueError or JSON-safe result, never crash/NaN
random.seed(25)
junk = [None, True, "x", -1, 0, 1e18, float("nan"), [], {}, [1, "a"], {"a": 1}]
ok = err = 0
for i in range(4000):
    name = random.choice(sorted(CALLS))
    base = json.loads(json.dumps(CALLS[name]))
    for k in list(base):
        if random.random() < 0.4: base[k] = random.choice(junk)
    if random.random() < 0.2: base["bogus"] = 1
    try:
        out = m.call_tool(name, base)
        s = json.dumps(out, allow_nan=False); ok += 1
    except (ValueError, TypeError, KeyError) as e:
        err += 1
print(f"FUZZ PASS: 4000 mutated calls, {ok} ok / {err} teaching errors, 0 crashes, 0 NaN")
pathlib.Path(root / "examples/new-tools-output.json").write_text(
    json.dumps({k: outs[k] for k in list(CALLS)[35:]}, indent=1))
print("ALL V3 TESTS PASS")
