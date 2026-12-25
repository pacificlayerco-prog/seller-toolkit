"""Return / Refund True-Cost — pure math, stdlib only, no network/PII.
What returns really take from profit, per SKU and across a catalog: expected
profit per order at your return rate, break-even return rate, the price
uplift that covers returns, and policy comparison (buyer-pays vs free
returns vs restocking fee). Conversion effects are NOT modeled — stated in
every result. AI-assisted code.
"""
import math

MAX_ROWS = 100

def _num(v, name, lo=0.0, hi=1e7, allow_zero=True):
    if isinstance(v, bool) or not isinstance(v, (int, float)) or not math.isfinite(v):
        raise ValueError(f"{name} must be a finite number")
    if v < lo or (not allow_zero and v == 0) or v > hi:
        raise ValueError(f"{name} must be {'>' if not allow_zero else '>='} {lo} and <= {hi}")
    return float(v)

def _r(x): return round(x + 1e-9, 2)

def _params(a, prefix=""):
    p = lambda k: f"{prefix}{k}"
    return {
        "price": _num(a.get("price"), p("price"), allow_zero=False),
        "shipping_charged": _num(a.get("shipping_charged", 0), p("shipping_charged")),
        "product_cost": _num(a.get("product_cost", 0), p("product_cost")),
        "shipping_out_cost": _num(a.get("shipping_out_cost", 0), p("shipping_out_cost")),
        "return_label_cost": _num(a.get("return_label_cost", 0), p("return_label_cost")),
        "handling_cost": _num(a.get("handling_cost", 0), p("handling_cost")),
        "fee_pct": _num(a.get("fee_pct", 0), p("fee_pct"), hi=95),
        "fee_fixed": _num(a.get("fee_fixed", 0), p("fee_fixed")),
        "nonrefundable_fee_share_pct": _num(a.get("nonrefundable_fee_share_pct", 0),
                                            p("nonrefundable_fee_share_pct"), hi=100),
        "unsellable_pct": _num(a.get("unsellable_pct", 0), p("unsellable_pct"), hi=100),
        "return_rate_pct": _num(a.get("return_rate_pct", 0), p("return_rate_pct"), hi=100),
        "restocking_fee_pct": _num(a.get("restocking_fee_pct", 0), p("restocking_fee_pct"), hi=100),
        "buyer_pays_return_label": bool(a.get("buyer_pays_return_label", False)),
        "orders_per_month": _num(a.get("orders_per_month", 100), p("orders_per_month"),
                                 allow_zero=False, hi=1e7),
    }

def _core(q):
    """Kept-order profit and returned-order profit (usually negative).
    Returned: full refund of price+shipping charged; resellable share of
    product cost is recovered, unsellable share is lost; outbound shipping
    is sunk; label/handling/non-refundable fees add; restocking fee offsets."""
    revenue = q["price"] + q["shipping_charged"]
    fees = q["fee_pct"] / 100 * revenue + q["fee_fixed"]
    kept = revenue - fees - q["product_cost"] - q["shipping_out_cost"]
    label = 0.0 if q["buyer_pays_return_label"] else q["return_label_cost"]
    returned = (-(q["nonrefundable_fee_share_pct"] / 100 * fees)
                - q["shipping_out_cost"] - label - q["handling_cost"]
                - q["unsellable_pct"] / 100 * q["product_cost"]
                + q["restocking_fee_pct"] / 100 * q["price"])
    r = q["return_rate_pct"] / 100
    expected = (1 - r) * kept + r * returned
    return revenue, fees, kept, returned, expected

def return_cost(a):
    q = _params(a)
    revenue, fees, kept, returned, expected = _core(q)
    r = q["return_rate_pct"] / 100
    orders = q["orders_per_month"]
    drag = kept - expected  # per order shipped, vs a no-returns world
    return {"kept_order_profit": _r(kept), "returned_order_profit": _r(returned),
            "loss_per_return_vs_kept": _r(kept - returned),
            "expected_profit_per_order_shipped": _r(expected),
            "expected_margin_pct_of_price": _r(expected / q["price"] * 100),
            "return_drag_per_order": _r(drag),
            "monthly_profit_expected": _r(expected * orders),
            "monthly_profit_if_no_returns": _r(kept * orders),
            "monthly_return_drag": _r(drag * orders),
            "annual_return_drag": _r(drag * orders * 12),
            "expected_returns_per_month": _r(r * orders),
            "one_point_return_rate_cut_worth_monthly": _r(0.01 * (kept - returned) * orders),
            "note": "Full-refund model; resellable stock recovered at cost. Conversion/ads/tax not modeled."}

def breakeven_and_uplift(a):
    q = _params(a)
    _, _, kept, returned, expected = _core(q)
    r = q["return_rate_pct"] / 100
    out = {"kept_order_profit": _r(kept), "returned_order_profit": _r(returned),
           "current_return_rate_pct": q["return_rate_pct"],
           "expected_profit_per_order_shipped": _r(expected)}
    if kept <= 0:
        out["breakeven_return_rate_pct"] = 0.0
        out["verdict"] = "Kept orders already lose money before returns; fix price/cost first."
    elif returned >= 0:
        out["breakeven_return_rate_pct"] = 100.0
        out["verdict"] = "Returns do not lose money in this model (check restocking/label inputs)."
    else:
        be = kept / (kept - returned) * 100
        out["breakeven_return_rate_pct"] = _r(be)
        out["headroom_points"] = _r(be - q["return_rate_pct"])
        out["verdict"] = (f"Profit hits zero at {be:.1f}% returns; you are at "
                          f"{q['return_rate_pct']:.1f}% ({be - q['return_rate_pct']:.1f} pts of headroom).")
    # Price uplift on every order so expected profit = kept-order profit
    # at today's price. Uplift is fee'd at fee_pct and refunded on returns,
    # so net kept share of $1 uplift = (1-r)(1-fee) + r*(restock share of uplift).
    drag = kept - expected
    net_share = (1 - r) * (1 - q["fee_pct"] / 100) + r * q["restocking_fee_pct"] / 100
    if drag <= 0:
        out["price_uplift_to_cover_returns"] = 0.0
    elif net_share <= 0:
        out["price_uplift_to_cover_returns"] = None
        out["uplift_note"] = "No price uplift covers returns at a 100% return rate."
    else:
        uplift = drag / net_share
        out["price_uplift_to_cover_returns"] = _r(uplift)
        out["uplift_pct_of_price"] = _r(uplift / q["price"] * 100)
        out["new_price"] = _r(q["price"] + uplift)
    return out

def policy_compare(a):
    """Same SKU/rate under 3 policies. Return RATE held constant — in real
    life free returns may raise both conversion and returns; not modeled."""
    base = _params(a)
    policies = {
        "seller_pays_label_no_restock": {"buyer_pays_return_label": False, "restocking_fee_pct": 0},
        "buyer_pays_label": {"buyer_pays_return_label": True, "restocking_fee_pct": 0},
        f"restocking_fee_{a.get('restocking_fee_pct', 15)}pct": {
            "buyer_pays_return_label": base["buyer_pays_return_label"],
            "restocking_fee_pct": _num(a.get("restocking_fee_pct", 15), "restocking_fee_pct", hi=100)},
    }
    rows = []
    for name, over in policies.items():
        q = {**base, **over}
        _, _, kept, returned, expected = _core(q)
        rows.append({"policy": name, "returned_order_profit": _r(returned),
                     "expected_profit_per_order": _r(expected),
                     "monthly_profit": _r(expected * q["orders_per_month"])})
    rows.sort(key=lambda x: -x["expected_profit_per_order"])
    return {"return_rate_pct_held_constant": base["return_rate_pct"], "policies": rows,
            "best_on_math_alone": rows[0]["policy"],
            "warning": "Math alone favors charging buyers. Marketplace policy, law, reviews and conversion may forbid or punish it — check your channel rules. Not legal advice."}

def batch_return_audit(a):
    rows = a.get("rows")
    if not isinstance(rows, list) or not (1 <= len(rows) <= MAX_ROWS):
        raise ValueError(f"rows must be a list of 1..{MAX_ROWS} SKUs")
    defaults = {k: v for k, v in a.items() if k != "rows"}
    results, errors = [], []
    for i, row in enumerate(rows):
        try:
            if not isinstance(row, dict):
                raise ValueError("row must be an object")
            merged = {**defaults, **row}
            q = _params(merged, prefix=f"row{i+1}.")
            _, _, kept, returned, expected = _core(q)
            drag_mo = (kept - expected) * q["orders_per_month"]
            results.append({"sku": str(row.get("sku", f"row-{i+1}"))[:60],
                            "return_rate_pct": q["return_rate_pct"],
                            "kept_order_profit": _r(kept),
                            "expected_profit_per_order": _r(expected),
                            "monthly_return_drag": _r(drag_mo),
                            "annual_return_drag": _r(drag_mo * 12),
                            "loses_money_after_returns": expected < 0})
        except Exception as e:
            errors.append({"row": i + 1, "error": str(e)})
    results.sort(key=lambda x: -x["monthly_return_drag"])
    return {"sku_count": len(results), "errors": errors,
            "total_monthly_return_drag": _r(sum(x["monthly_return_drag"] for x in results)),
            "total_annual_return_drag": _r(sum(x["monthly_return_drag"] for x in results) * 12),
            "losing_skus": [x["sku"] for x in results if x["loses_money_after_returns"]],
            "results_ranked_by_drag": results}

TOOLS = {
    "return_cost": (return_cost, "True cost of returns for one product: expected profit, monthly/annual drag, value of 1pt fewer returns."),
    "breakeven_and_uplift": (breakeven_and_uplift, "Break-even return rate, headroom, and price uplift that covers returns."),
    "policy_compare": (policy_compare, "Compare seller-pays vs buyer-pays label vs restocking fee (rate held constant)."),
    "batch_return_audit": (batch_return_audit, "Audit up to 100 SKUs; rank by monthly return drag, flag losers."),
}

def call_tool(name, args):
    if name not in TOOLS:
        raise ValueError(f"unknown tool {name!r}; choose from {sorted(TOOLS)}")
    if not isinstance(args, dict):
        raise ValueError("arguments must be a JSON object")
    return TOOLS[name][0](args)
