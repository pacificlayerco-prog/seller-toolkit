"""Marketplace Fee Showdown — pure math, stdlib only, no network/PII.
Compare what a seller KEEPS per order across channels, solve the price
needed for a target margin on each, batch-compare a catalog, and find the
order volume where a subscription channel overtakes a marketplace.
Fee presets are date-stamped defaults (Dec 2026 public schedules); every
rate is overridable because presets go stale. Estimates, not tax advice.
AI-assisted code; verify presets on publish day and quarterly.
"""
import math

PRESET_DATE = "2026-12-25"
# pct = % of (price + shipping_charged); fixed = $/order before plan share.
# plan_monthly is spread over orders_per_month.
PRESETS = {
    "etsy":    {"label": "Etsy", "pct": 9.5, "fixed": 0.45, "plan_monthly": 0.0,
                "note": "6.5% transaction + 3% processing, $0.25 processing + $0.20 listing; Offsite Ads excluded"},
    "ebay":    {"label": "eBay (no Store)", "pct": 13.6, "fixed": 0.40, "plan_monthly": 0.0,
                "note": "13.6% final value most categories + $0.40/order over $10 ($0.30 at/under)"},
    "amazon_fba": {"label": "Amazon FBA", "pct": 15.0, "fixed": 4.13, "plan_monthly": 39.99,
                "note": "15% referral most categories + $4.13 FBA example (small std, peak, incl 3.5% surcharge) + Professional plan; set fixed to YOUR size tier"},
    "amazon_fbm": {"label": "Amazon FBM (Individual)", "pct": 15.0, "fixed": 0.99, "plan_monthly": 0.0,
                "note": "15% referral + $0.99/item Individual plan; you ship"},
    "shopify": {"label": "Shopify Basic", "pct": 2.9, "fixed": 0.30, "plan_monthly": 39.0,
                "note": "2.9% + $0.30 card + $39/mo plan spread over orders; traffic/ads NOT included"},
}
MAX_ROWS = 100

def _num(v, name, lo=0.0, hi=1e7, allow_zero=True):
    if isinstance(v, bool) or not isinstance(v, (int, float)) or not math.isfinite(v):
        raise ValueError(f"{name} must be a finite number")
    if v < lo or (not allow_zero and v == 0) or v > hi:
        raise ValueError(f"{name} must be {'>' if not allow_zero else '>='} {lo} and <= {hi}")
    return float(v)

def _r(x): return round(x + 1e-9, 2)

def _channel(name, overrides):
    if name == "custom":
        o = (overrides or {}).get("custom")
        if not isinstance(o, dict):
            raise ValueError("custom channel needs overrides.custom {pct, fixed, plan_monthly}")
        base = {"label": str(o.get("label", "Custom"))[:40], "pct": 0.0, "fixed": 0.0,
                "plan_monthly": 0.0, "note": "caller-supplied rates"}
    elif name in PRESETS:
        base = dict(PRESETS[name])
    else:
        raise ValueError(f"unknown channel {name!r}; choose from {sorted(PRESETS)+['custom']}")
    o = (overrides or {}).get(name)
    if o is not None:
        if not isinstance(o, dict):
            raise ValueError(f"overrides.{name} must be an object")
        for k in ("pct", "fixed", "plan_monthly"):
            if k in o:
                base[k] = _num(o[k], f"overrides.{name}.{k}", hi=100 if k == "pct" else 1e5)
    if base["pct"] >= 100:
        raise ValueError(f"{name} pct must be < 100")
    return base

def _one(name, ch, price, ship_charged, ship_cost, product_cost, orders, ad_pct=0.0):
    # eBay per-order fee steps down at/under $10 total.
    fixed = ch["fixed"]
    if name == "ebay" and price + ship_charged <= 10 and fixed == 0.40:
        fixed = 0.30
    # Amazon FBA: seller does not pay own postage (in fixed FBA fee).
    own_ship = 0.0 if name == "amazon_fba" else ship_cost
    pct_fees = (ch["pct"] + ad_pct) / 100 * (price + ship_charged)
    plan_share = ch["plan_monthly"] / orders if orders else 0.0
    fees = pct_fees + fixed + plan_share
    profit = price + ship_charged - fees - product_cost - own_ship
    return {"channel": name, "label": ch["label"], "fees_per_order": _r(fees),
            "fee_pct_of_price": _r(fees / price * 100) if price else None,
            "plan_share_per_order": _r(plan_share),
            "own_shipping_counted": _r(own_ship),
            "profit_per_order": _r(profit),
            "margin_pct": _r(profit / price * 100) if price else None,
            "monthly_profit": _r(profit * orders), "note": ch["note"]}

def _common(a):
    price = _num(a.get("price"), "price", allow_zero=False)
    return (price, _num(a.get("shipping_charged", 0), "shipping_charged"),
            _num(a.get("shipping_cost", 0), "shipping_cost"),
            _num(a.get("product_cost", 0), "product_cost"),
            _num(a.get("orders_per_month", 100), "orders_per_month", allow_zero=False, hi=1e6),
            _num(a.get("ad_pct", 0), "ad_pct", hi=90))

def _channels(a):
    names = a.get("channels") or list(PRESETS)
    if not isinstance(names, list) or not (1 <= len(names) <= 8) or len(set(names)) != len(names):
        raise ValueError("channels must be a list of 1..8 unique channel names")
    return [(n, _channel(n, a.get("overrides"))) for n in names]

def compare_channels(a):
    price, sc, ship, cost, orders, ad = _common(a)
    rows = [_one(n, c, price, sc, ship, cost, orders, ad) for n, c in _channels(a)]
    rows.sort(key=lambda r: -r["profit_per_order"])
    best, worst = rows[0], rows[-1]
    return {"preset_date": PRESET_DATE, "price": price, "orders_per_month": orders,
            "ranking": rows, "best_channel": best["channel"],
            "best_vs_worst_per_order": _r(best["profit_per_order"] - worst["profit_per_order"]),
            "best_vs_worst_monthly": _r((best["profit_per_order"] - worst["profit_per_order"]) * orders),
            "warning": "Traffic, conversion, ads (unless ad_pct set), returns and tax differ by channel and are NOT in this math. Presets Dec 2026; override any rate."}

def price_for_margin(a):
    """Solve price so profit = target_margin_pct% of price, per channel.
    profit = P+sc - k(P+sc) - fixed - plan/orders - cost - ship
    => P(1-k-m) = k*sc + fixed + plan/orders + cost + ship - sc"""
    _, sc, ship, cost, orders, ad = _common({**a, "price": a.get("price", 1)})
    m = _num(a.get("target_margin_pct", 30), "target_margin_pct", hi=95) / 100
    out = []
    for n, c in _channels(a):
        k = (c["pct"] + ad) / 100
        own_ship = 0.0 if n == "amazon_fba" else ship
        denom = 1 - k - m
        if denom <= 0:
            out.append({"channel": n, "label": c["label"], "error":
                        f"target margin + fees >= 100% ({(k+m)*100:.1f}%); lower the target"})
            continue
        rhs = k * sc + c["fixed"] + c["plan_monthly"] / orders + cost + own_ship - sc
        p = rhs / denom
        if p <= 0:
            out.append({"channel": n, "label": c["label"], "error": "shipping charged already covers costs; any positive price beats target"})
            continue
        chk = _one(n, c, p, sc, ship, cost, orders, ad)
        out.append({"channel": n, "label": c["label"], "required_price": _r(p),
                    "profit_at_price": chk["profit_per_order"], "margin_pct": chk["margin_pct"]})
    ok = [r for r in out if "required_price" in r]
    return {"preset_date": PRESET_DATE, "target_margin_pct": m * 100, "results": out,
            "cheapest_price_channel": min(ok, key=lambda r: r["required_price"])["channel"] if ok else None}

def batch_catalog_compare(a):
    rows = a.get("rows")
    if not isinstance(rows, list) or not (1 <= len(rows) <= MAX_ROWS):
        raise ValueError(f"rows must be a list of 1..{MAX_ROWS} SKUs")
    chans = _channels(a)
    orders_default = _num(a.get("orders_per_month", 100), "orders_per_month", allow_zero=False, hi=1e6)
    ad = _num(a.get("ad_pct", 0), "ad_pct", hi=90)
    results, errors = [], []
    for i, row in enumerate(rows):
        try:
            if not isinstance(row, dict):
                raise ValueError("row must be an object")
            sku = str(row.get("sku", f"row-{i+1}"))[:60]
            price, sc, ship, cost, orders, _ = _common(
                {**row, "orders_per_month": row.get("orders_per_month", orders_default)})
            per = [_one(n, c, price, sc, ship, cost, orders, ad) for n, c in chans]
            per.sort(key=lambda r: -r["profit_per_order"])
            results.append({"sku": sku, "price": price, "orders_per_month": orders,
                            "best_channel": per[0]["channel"],
                            "best_profit_per_order": per[0]["profit_per_order"],
                            "worst_channel": per[-1]["channel"],
                            "monthly_gain_best_vs_worst": _r(
                                (per[0]["profit_per_order"] - per[-1]["profit_per_order"]) * orders),
                            "loses_money_everywhere": per[0]["profit_per_order"] < 0,
                            "channels": {r["channel"]: r["profit_per_order"] for r in per}})
        except Exception as e:  # per-row isolation: one bad SKU never kills the batch
            errors.append({"row": i + 1, "error": str(e)})
    results.sort(key=lambda r: -r["monthly_gain_best_vs_worst"])
    return {"preset_date": PRESET_DATE, "sku_count": len(results), "errors": errors,
            "total_monthly_gain_if_best_channel": _r(sum(r["monthly_gain_best_vs_worst"] for r in results)),
            "losing_skus": [r["sku"] for r in results if r["loses_money_everywhere"]],
            "results": results,
            "warning": "Best-on-fees is not best overall: traffic/conversion differ. Use to price each channel, not to abandon one blindly."}

def volume_crossover(a):
    """At what monthly orders does channel B (usually subscription) overtake A?"""
    price, sc, ship, cost, _, ad = _common({**a, "orders_per_month": 100})
    na, nb = a.get("channel_a", "etsy"), a.get("channel_b", "shopify")
    ca, cb = _channel(na, a.get("overrides")), _channel(nb, a.get("overrides"))
    def profit_at(n, c, orders):
        return _one(n, c, price, sc, ship, cost, orders, ad)["profit_per_order"]
    # profit(order) = base - plan/orders; solve analytically on unrounded bases.
    def base(n, c):
        return profit_at(n, c, 1e9)  # plan share ~0
    ba, bb = base(na, ca), base(nb, cb)
    diff_plan = cb["plan_monthly"] - ca["plan_monthly"]
    out = {"preset_date": PRESET_DATE, "channel_a": na, "channel_b": nb,
           "profit_a_at_10_orders": profit_at(na, ca, 10), "profit_b_at_10_orders": profit_at(nb, cb, 10),
           "profit_a_at_100_orders": profit_at(na, ca, 100), "profit_b_at_100_orders": profit_at(nb, cb, 100),
           "profit_a_at_1000_orders": profit_at(na, ca, 1000), "profit_b_at_1000_orders": profit_at(nb, cb, 1000)}
    if bb <= ba:
        out["crossover_orders_per_month"] = None
        out["verdict"] = f"{nb} never overtakes {na} on fees alone at this price (per-order profit is lower even before its plan)."
    elif diff_plan <= 0:
        out["crossover_orders_per_month"] = 1
        out["verdict"] = f"{nb} already wins at 1 order/month on fees alone."
    else:
        x = diff_plan / (bb - ba)
        out["crossover_orders_per_month"] = math.ceil(x)
        out["verdict"] = f"{nb} overtakes {na} at ~{math.ceil(x)} orders/month on fees alone (traffic/ads not counted)."
    return out

TOOLS = {
    "compare_channels": (compare_channels, "Rank Etsy/eBay/Amazon FBA/FBM/Shopify/custom by profit kept per order for one product."),
    "price_for_margin": (price_for_margin, "Solve the price needed for a target margin on each channel."),
    "batch_catalog_compare": (batch_catalog_compare, "Compare up to 100 SKUs across channels; best channel and monthly $ gain per SKU."),
    "volume_crossover": (volume_crossover, "Find the monthly order volume where a subscription channel overtakes a marketplace."),
}

def call_tool(name, args):
    if name not in TOOLS:
        raise ValueError(f"unknown tool {name!r}; choose from {sorted(TOOLS)}")
    if not isinstance(args, dict):
        raise ValueError("arguments must be a JSON object")
    return TOOLS[name][0](args)
