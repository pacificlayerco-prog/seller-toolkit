"""Extra API lane C: 3 sellable pure-math seller APIs (stdlib only, no scraping).

1. Channel Fee Compare  - Etsy vs eBay vs Shopify, same order, all-in.
2. Inventory Reorder    - safety stock / reorder point / EOQ / ABC, batch.
3. Return Cost          - expected profit after returns + policy hurdle.

Fee presets are US defaults checked 2026-12-25 against published Dec-2026
summaries of the platforms' own fee pages (see LISTINGS.md sources). Every
rate is caller-overridable; presets are estimates, not a fee guarantee.
Inputs are numbers/SKUs only - never send customer names/addresses.
AI-assisted build; $0, nothing published.
"""
import math
from statistics import NormalDist, mean, pstdev

PRESET_DATE = "2026-12-25"
MAX_ROWS = 100

# ---------- validation helpers ----------
def _num(v, name, lo=None, hi=None, default=None):
    if v is None:
        if default is not None:
            return float(default)
        raise ValueError(f"{name} is required")
    if isinstance(v, bool) or not isinstance(v, (int, float)):
        raise ValueError(f"{name} must be a number")
    v = float(v)
    if not math.isfinite(v):
        raise ValueError(f"{name} must be finite")
    if lo is not None and v < lo:
        raise ValueError(f"{name} must be >= {lo}")
    if hi is not None and v > hi:
        raise ValueError(f"{name} must be <= {hi}")
    return v

def _pct(v, name, default=None):
    return _num(v, name, 0, 100, default)

def _rows(v, name):
    if not isinstance(v, list) or not v:
        raise ValueError(f"{name} must be a non-empty list")
    if len(v) > MAX_ROWS:
        raise ValueError(f"{name} capped at {MAX_ROWS} rows per call")
    for r in v:
        if not isinstance(r, dict):
            raise ValueError(f"each {name} row must be an object")
    return v

def _r2(x):
    return round(float(x) + 0.0, 2)

# ================================================================
# API 1: CHANNEL FEE COMPARE
# ================================================================
# US presets, checked 2026-12-25:
#  Etsy: $0.20 listing/unit, 6.5% transaction on price+shipping(+gift wrap),
#        3% + $0.25 processing on gross incl. tax, Offsite Ads 12/15% optional.
#  eBay: most categories 13.6% of total sale (price+shipping+tax) up to $7,500
#        per item then 2.35% above, + $0.40/order ($0.30 if order <= $10).
#  Shopify Basic (Shopify Payments): 2.9% + $0.30 on gross, $39/mo plan
#        billed monthly ($29/mo billed yearly) - plan amortised over orders.
def _channel_fees(a):
    price = _num(a.get("price"), "price", 0.01, 1_000_000)
    qty = _num(a.get("quantity"), "quantity", 1, 10000, 1)
    if qty != int(qty):
        raise ValueError("quantity must be a whole number")
    ship_charged = _num(a.get("shipping_charged"), "shipping_charged", 0, None, 0)
    tax = _num(a.get("sales_tax_collected"), "sales_tax_collected", 0, None, 0)
    gift = _num(a.get("gift_wrap_charged"), "gift_wrap_charged", 0, None, 0)
    orders_mo = _num(a.get("monthly_orders"), "monthly_orders", 1, 10_000_000, 30)
    item_total = price * qty
    gross = item_total + ship_charged + gift + tax   # buyer-paid total
    fee_base_no_tax = item_total + ship_charged + gift

    # --- Etsy ---
    etsy = {
        "listing_fee": 0.20 * qty,
        "transaction_fee": 0.065 * fee_base_no_tax,
        "payment_processing": 0.03 * gross + 0.25,
    }
    offsite_pct = _pct(a.get("etsy_offsite_ads_pct"), "etsy_offsite_ads_pct", 0)
    if offsite_pct:
        # capped at $100/order per published policy summaries
        etsy["offsite_ads_fee"] = min(offsite_pct / 100 * fee_base_no_tax, 100.0)
    etsy_fixed_mo = _num(a.get("etsy_monthly_fixed"), "etsy_monthly_fixed", 0, None, 0)

    # --- eBay ---
    ebay_pct = _pct(a.get("ebay_final_value_pct"), "ebay_final_value_pct", 13.6)
    # per-item tier: 2.35% on portion of per-item total above $7,500
    per_item = gross / qty
    ebay_var = qty * (ebay_pct / 100 * min(per_item, 7500)
                      + 0.0235 * max(per_item - 7500, 0))
    ebay = {
        "final_value_fee": ebay_var,
        "per_order_fee": _num(a.get("ebay_per_order_fee"), "ebay_per_order_fee",
                              0, None, 0.30 if gross <= 10 else 0.40),
    }
    ins = _num(a.get("ebay_insertion_fee_per_order"), "ebay_insertion_fee_per_order", 0, None, 0)
    if ins:
        ebay["insertion_fee"] = ins
    ebay_fixed_mo = _num(a.get("ebay_monthly_fixed"), "ebay_monthly_fixed", 0, None, 0)

    # --- Shopify ---
    shop_pct = _pct(a.get("shopify_card_pct"), "shopify_card_pct", 2.9)
    shop_fixed_fee = _num(a.get("shopify_card_fixed"), "shopify_card_fixed", 0, None, 0.30)
    third = _pct(a.get("shopify_third_party_pct"), "shopify_third_party_pct", 0)
    shopify = {"card_processing": shop_pct / 100 * gross + shop_fixed_fee}
    if third:
        shopify["third_party_transaction_fee"] = third / 100 * gross
    shop_fixed_mo = _num(a.get("shopify_monthly_fixed"), "shopify_monthly_fixed", 0, None, 39)

    out = {}
    for name, fees, fixed_mo in (("etsy", etsy, etsy_fixed_mo),
                                 ("ebay", ebay, ebay_fixed_mo),
                                 ("shopify", shopify, shop_fixed_mo)):
        var = sum(fees.values())
        amort = fixed_mo / orders_mo
        out[name] = {
            "fees": {k: _r2(v) for k, v in fees.items()},
            "variable_fees_per_order": _r2(var),
            "monthly_fixed_amortised_per_order": _r2(amort),
            "all_in_fees_per_order": _r2(var + amort),
            "effective_fee_pct_of_gross": _r2(100 * (var + amort) / gross) if gross else 0,
            "_var": var, "_fixed_mo": fixed_mo,
        }
    return price, qty, gross, fee_base_no_tax, orders_mo, out

def compare_channels(**a):
    """Same order on Etsy/eBay/Shopify: fees, profit, winner, break-evens."""
    price, qty, gross, base, orders_mo, ch = _channel_fees(a)
    unit_cost = _num(a.get("unit_cost"), "unit_cost", 0, None, 0)
    ship_cost = _num(a.get("shipping_cost"), "shipping_cost", 0, None, 0)
    other = _num(a.get("other_cost_per_order"), "other_cost_per_order", 0, None, 0)
    tax = _num(a.get("sales_tax_collected"), "sales_tax_collected", 0, None, 0)
    # seller keeps buyer total minus tax remitted, minus fees, minus own costs
    keep_before_fees = gross - tax
    for name, d in ch.items():
        profit = keep_before_fees - d["all_in_fees_per_order"] - unit_cost * qty - ship_cost - other
        d["profit_per_order"] = _r2(profit)
        d["margin_pct_of_item_total"] = _r2(100 * profit / (price * qty))
        d["monthly_profit_at_volume"] = _r2(profit * orders_mo)
    ranked = sorted(ch, key=lambda n: ch[n]["all_in_fees_per_order"])
    winner, runner = ranked[0], ranked[1]
    # break-even monthly orders: channel X (higher fixed, lower variable)
    # catches channel Y when orders = fixed_diff / variable_saving_per_order
    breakevens = {}
    for x in ch:
        for y in ch:
            if x == y:
                continue
            saving = ch[y]["_var"] - ch[x]["_var"]
            fixed_diff = ch[x]["_fixed_mo"] - ch[y]["_fixed_mo"]
            if saving > 0 and fixed_diff > 0:
                breakevens[f"{x}_beats_{y}_above_orders_per_month"] = math.ceil(fixed_diff / saving)
            elif saving > 0 and fixed_diff <= 0:
                breakevens[f"{x}_beats_{y}_above_orders_per_month"] = 1
    for d in ch.values():
        d.pop("_var"); d.pop("_fixed_mo")
    return {
        "preset_date": PRESET_DATE,
        "assumptions": "US presets (Etsy 6.5%+3%+$0.25+$0.20/unit; eBay 13.6% most categories +$0.40; "
                       "Shopify Basic 2.9%+$0.30 + $39/mo). Override any rate. Fees only - "
                       "traffic/conversion differ by channel and are NOT modelled.",
        "order": {"price": price, "quantity": int(qty), "buyer_total_gross": _r2(gross),
                  "monthly_orders_assumed": orders_mo},
        "channels": ch,
        "cheapest_channel_at_this_volume": winner,
        "saving_vs_runner_up_per_order": _r2(ch[runner]["all_in_fees_per_order"]
                                             - ch[winner]["all_in_fees_per_order"]),
        "saving_vs_runner_up_per_month": _r2((ch[runner]["all_in_fees_per_order"]
                                              - ch[winner]["all_in_fees_per_order"]) * orders_mo),
        "breakeven_orders_per_month": breakevens,
    }

def fee_sweep(**a):
    """compare_channels across a list of prices - where the winner flips."""
    prices = a.get("prices")
    if not isinstance(prices, list) or not prices or len(prices) > 50:
        raise ValueError("prices must be a list of 1-50 numbers")
    rows = []
    for p in prices:
        r = compare_channels(**{**a, "price": _num(p, "price", 0.01, 1_000_000)})
        rows.append({"price": p, "winner": r["cheapest_channel_at_this_volume"],
                     **{n: r["channels"][n]["all_in_fees_per_order"] for n in r["channels"]}})
    flips = [rows[i]["price"] for i in range(1, len(rows)) if rows[i]["winner"] != rows[i-1]["winner"]]
    return {"preset_date": PRESET_DATE, "rows": rows, "winner_flips_at_prices": flips}

def price_for_target_profit(**a):
    """Item price needed per channel for a target profit/order (tax=0 basis)."""
    target = _num(a.get("target_profit_per_order"), "target_profit_per_order", None, None, 0)
    # profit(p) is linear in p for each channel (below eBay $7,500 tier):
    # solve by evaluating at p=100 and p=200 and extrapolating the line.
    def profit_at(channel, p):
        r = compare_channels(**{k: v for k, v in a.items()
                                if k != "target_profit_per_order"},
                             price=p, sales_tax_collected=0)
        return r["channels"][channel]["profit_per_order"]
    out = {}
    for channel in ("etsy", "ebay", "shopify"):
        p1, p2 = profit_at(channel, 100), profit_at(channel, 200)
        slope = (p2 - p1) / 100
        if slope <= 0:
            raise ValueError(f"{channel}: fees eat >=100% of price - check overrides")
        price_needed = 100 + (target - p1) / slope
        out[channel] = {"price_needed": _r2(max(price_needed, 0.01)),
                        "keeps_per_extra_dollar_of_price": _r2(slope)}
    return {"preset_date": PRESET_DATE, "target_profit_per_order": target,
            "basis": "sales tax excluded; eBay tier above $7,500/item not in the line",
            "channels": out}

# ================================================================
# API 2: INVENTORY REORDER
# ================================================================
def _reorder_one(r):
    sku = str(r.get("sku", "SKU"))[:64]
    on_hand = _num(r.get("on_hand"), "on_hand", 0, 10_000_000)
    on_order = _num(r.get("on_order"), "on_order", 0, None, 0)
    hist = r.get("daily_sales_history")
    if hist is not None:
        if not isinstance(hist, list) or len(hist) < 2 or len(hist) > 366:
            raise ValueError("daily_sales_history must be 2-366 numbers")
        hist = [_num(x, "daily_sales_history[]", 0, 1_000_000) for x in hist]
        d_mean, d_std = mean(hist), pstdev(hist)
    else:
        d_mean = _num(r.get("avg_daily_sales"), "avg_daily_sales", 0, 1_000_000)
        d_std = _num(r.get("daily_sales_std"), "daily_sales_std", 0, None,
                     0.3 * d_mean)  # stated default if caller gives no spread
    lead = _num(r.get("lead_time_days"), "lead_time_days", 0, 365, 7)
    lead_std = _num(r.get("lead_time_std_days"), "lead_time_std_days", 0, 365, 0)
    service = _num(r.get("service_level_pct"), "service_level_pct", 50, 99.99, 95)
    unit_cost = _num(r.get("unit_cost"), "unit_cost", 0, None, 0)
    order_cost = _num(r.get("order_cost"), "order_cost", 0, None, 25)
    holding_pct = _pct(r.get("holding_cost_pct_per_year"), "holding_cost_pct_per_year", 25)
    pack = _num(r.get("pack_size"), "pack_size", 1, None, 1)
    moq = _num(r.get("min_order_qty"), "min_order_qty", 0, None, 0)

    z = NormalDist().inv_cdf(service / 100)
    # demand-during-lead-time spread, demand + lead-time variability combined
    sigma_ltd = math.sqrt(lead * d_std**2 + d_mean**2 * lead_std**2)
    safety = z * sigma_ltd
    rop = d_mean * lead + safety
    annual_demand = d_mean * 365
    holding_unit_yr = unit_cost * holding_pct / 100
    eoq = math.sqrt(2 * annual_demand * order_cost / holding_unit_yr) \
        if annual_demand > 0 and holding_unit_yr > 0 else 0.0
    position = on_hand + on_order
    need = max(rop - position, 0)
    suggested = 0
    if need > 0 or (eoq and position <= rop):
        raw = max(eoq, need, moq)
        suggested = int(math.ceil(raw / pack) * pack)
    days_cover = on_hand / d_mean if d_mean > 0 else None
    if d_mean == 0:
        status = "no_sales"
    elif position <= safety:
        status = "critical_order_now"
    elif position <= rop:
        status = "order_now"
    elif days_cover is not None and days_cover <= lead + 7:
        status = "order_soon"
    else:
        status = "ok"
    return {
        "sku": sku, "status": status,
        "avg_daily_sales": round(d_mean, 3), "daily_sales_std": round(d_std, 3),
        "lead_time_days": lead, "service_level_pct": service, "z": round(z, 3),
        "safety_stock_units": math.ceil(safety),
        "reorder_point_units": math.ceil(rop),
        "on_hand": on_hand, "on_order": on_order, "inventory_position": position,
        "days_of_cover_on_hand": round(days_cover, 1) if days_cover is not None else None,
        "stockout_in_days_at_avg_rate": round(days_cover, 1) if days_cover is not None else None,
        "eoq_units": round(eoq, 1),
        "suggested_order_qty": suggested,
        "suggested_order_cost": _r2(suggested * unit_cost),
        "annual_demand_units": round(annual_demand),
        "annual_spend": _r2(annual_demand * unit_cost),
        "cash_tied_up_on_hand": _r2(on_hand * unit_cost),
        "_annual_spend_raw": annual_demand * unit_cost,
    }

def reorder_plan(**a):
    """Batch (<=100 SKUs): reorder points, safety stock, EOQ, ABC, urgency."""
    rows = _rows(a.get("items"), "items")
    results, errors = [], []
    for i, r in enumerate(rows):
        try:
            results.append(_reorder_one(r))
        except ValueError as e:
            errors.append({"row": i, "sku": str(r.get("sku", ""))[:64], "error": str(e)})
    # ABC by share of annual spend: A = first 80%, B = next 15%, C = rest
    total_spend = sum(x["_annual_spend_raw"] for x in results) or 1
    cum = 0
    for x in sorted(results, key=lambda x: -x["_annual_spend_raw"]):
        cum += x["_annual_spend_raw"] / total_spend
        x["abc_class"] = "A" if cum <= 0.80 else ("B" if cum <= 0.95 else "C")
    for x in results:
        x.pop("_annual_spend_raw")
    order = {"critical_order_now": 0, "order_now": 1, "order_soon": 2, "ok": 3, "no_sales": 4}
    results.sort(key=lambda x: (order[x["status"]],
                                x["days_of_cover_on_hand"] if x["days_of_cover_on_hand"] is not None else 1e9))
    return {
        "method": "safety stock = z x sqrt(lead x demand_var + demand^2 x lead_var); "
                  "EOQ = sqrt(2 x annual_demand x order_cost / holding_per_unit_year). "
                  "Normal-demand assumption; lumpy/seasonal SKUs need judgement.",
        "summary": {
            "skus": len(results), "errors": len(errors),
            "order_now_or_critical": sum(1 for x in results if x["status"] in ("order_now", "critical_order_now")),
            "suggested_order_total_cost": _r2(sum(x["suggested_order_cost"] for x in results)),
            "cash_tied_up_on_hand": _r2(sum(x["cash_tied_up_on_hand"] for x in results)),
        },
        "items": results, "row_errors": errors,
    }

def reorder_what_if(**a):
    """One SKU across service levels / lead times - cost of extra safety."""
    base = {k: v for k, v in a.items() if k not in ("service_levels", "lead_times")}
    services = a.get("service_levels") or [90, 95, 99]
    leads = a.get("lead_times") or [base.get("lead_time_days", 7)]
    if len(services) > 10 or len(leads) > 10:
        raise ValueError("service_levels/lead_times capped at 10 each")
    grid = []
    for s in services:
        for l in leads:
            r = _reorder_one({**base, "service_level_pct": s, "lead_time_days": l})
            grid.append({"service_level_pct": s, "lead_time_days": l,
                         "safety_stock_units": r["safety_stock_units"],
                         "reorder_point_units": r["reorder_point_units"],
                         "safety_stock_cash": _r2(r["safety_stock_units"]
                                                  * _num(base.get("unit_cost"), "unit_cost", 0, None, 0))})
    return {"sku": str(base.get("sku", "SKU"))[:64], "grid": grid}

# ================================================================
# API 3: RETURN COST
# ================================================================
def _return_one(r):
    sku = str(r.get("sku", "SKU"))[:64]
    price = _num(r.get("price"), "price", 0.01, 1_000_000)
    cost = _num(r.get("unit_cost"), "unit_cost", 0, None, 0)
    ship_charged = _num(r.get("shipping_charged"), "shipping_charged", 0, None, 0)
    ship_cost = _num(r.get("shipping_cost"), "shipping_cost", 0, None, 0)
    fee_pct = _pct(r.get("selling_fee_pct"), "selling_fee_pct", 10)
    fee_fixed = _num(r.get("selling_fee_fixed"), "selling_fee_fixed", 0, None, 0)
    fee_refunded_pct = _pct(r.get("fee_refunded_on_return_pct"),
                            "fee_refunded_on_return_pct", 100)
    return_rate = _pct(r.get("return_rate_pct"), "return_rate_pct", 10) / 100
    ret_ship = _num(r.get("return_shipping_cost"), "return_shipping_cost", 0, None, 0)
    seller_pays_ret_ship = r.get("seller_pays_return_shipping", True)
    if not isinstance(seller_pays_ret_ship, bool):
        raise ValueError("seller_pays_return_shipping must be true/false")
    restock = _num(r.get("restock_inspect_cost"), "restock_inspect_cost", 0, None, 0)
    recovery_pct = _pct(r.get("resale_recovery_pct"), "resale_recovery_pct", 70)
    refund_ship_charged = r.get("refund_shipping_charged", True)
    if not isinstance(refund_ship_charged, bool):
        raise ValueError("refund_shipping_charged must be true/false")
    orders_mo = _num(r.get("monthly_orders"), "monthly_orders", 0, None, 0)

    fees = fee_pct / 100 * (price + ship_charged) + fee_fixed
    kept_profit = price + ship_charged - cost - ship_cost - fees
    # returned order: refund price (+shipping charged if policy), recover
    # resale value of unit, pay return ship/restock, lose unrefunded fee share.
    refund = price + (ship_charged if refund_ship_charged else 0)
    recovered = recovery_pct / 100 * cost  # value back, as cost avoided on resale
    returned_profit = (-refund + (price + ship_charged)      # sale then refund
                       - cost + recovered                    # unit back at recovery value
                       - ship_cost                           # outbound label sunk
                       - (ret_ship if seller_pays_ret_ship else 0)
                       - restock
                       - fees * (1 - fee_refunded_pct / 100))
    expected = (1 - return_rate) * kept_profit + return_rate * returned_profit
    drag_per_order = kept_profit - expected
    # return rate where expected profit hits zero (linear in rate)
    span = kept_profit - returned_profit
    breakeven_rate = (kept_profit / span * 100) if span > 0 and kept_profit > 0 else None
    return {
        "sku": sku,
        "profit_if_kept": _r2(kept_profit),
        "profit_if_returned": _r2(returned_profit),
        "cost_of_one_return_vs_kept_sale": _r2(span),
        "return_rate_pct": _r2(return_rate * 100),
        "expected_profit_per_initial_order": _r2(expected),
        "return_drag_per_order": _r2(drag_per_order),
        "return_drag_pct_of_kept_profit": _r2(100 * drag_per_order / kept_profit) if kept_profit > 0 else None,
        "breakeven_return_rate_pct": _r2(breakeven_rate) if breakeven_rate is not None else None,
        "monthly_return_drag": _r2(drag_per_order * orders_mo) if orders_mo else None,
        "price_uplift_to_cover_returns_pct": _r2(100 * drag_per_order / price),
        "_drag_raw": drag_per_order, "_orders_mo": orders_mo,
    }

def return_economics(**a):
    """One SKU: expected profit after returns, drag, break-even return rate."""
    r = _return_one(a)
    r.pop("_drag_raw"); r.pop("_orders_mo")
    r["method"] = ("expected = (1-rate) x kept profit + rate x returned profit; "
                   "resale recovery valued at % of unit cost. Caller supplies rates - "
                   "no scraping, no platform data pulled.")
    return r

def return_batch(**a):
    """<=100 SKUs ranked by monthly return drag $ - fix the worst first."""
    rows = _rows(a.get("items"), "items")
    results, errors = [], []
    for i, r in enumerate(rows):
        try:
            results.append(_return_one(r))
        except ValueError as e:
            errors.append({"row": i, "sku": str(r.get("sku", ""))[:64], "error": str(e)})
    results.sort(key=lambda x: -(x["monthly_return_drag"] or x["_drag_raw"]))
    total_drag = sum((x["monthly_return_drag"] or 0) for x in results)
    for x in results:
        x.pop("_drag_raw"); x.pop("_orders_mo")
    return {"summary": {"skus": len(results), "errors": len(errors),
                        "total_monthly_return_drag": _r2(total_drag),
                        "skus_expected_unprofitable": sum(
                            1 for x in results if x["expected_profit_per_initial_order"] < 0)},
            "items": results, "row_errors": errors}

def return_policy_compare(**a):
    """Buyer-pays vs free returns: required conversion lift to break even.

    Hurdle model, not a prediction: you supply each policy's assumed return
    rate; it returns the extra orders free returns must create to pay for
    itself."""
    base = {k: v for k, v in a.items() if not k.startswith("free_")
            and not k.startswith("buyer_pays_")}
    buyer = _return_one({**base, "seller_pays_return_shipping": False,
                         "return_rate_pct": _pct(a.get("buyer_pays_return_rate_pct"),
                                                 "buyer_pays_return_rate_pct", 8)})
    free = _return_one({**base, "seller_pays_return_shipping": True,
                        "return_rate_pct": _pct(a.get("free_return_rate_pct"),
                                                "free_return_rate_pct", 14)})
    e_buyer = buyer["expected_profit_per_initial_order"]
    e_free = free["expected_profit_per_initial_order"]
    lift = None
    if e_free > 0 and e_buyer > 0:
        lift = _r2(100 * (e_buyer / e_free - 1))
    return {
        "buyer_pays_return_shipping": {k: buyer[k] for k in
            ("return_rate_pct", "expected_profit_per_initial_order", "return_drag_per_order")},
        "free_returns": {k: free[k] for k in
            ("return_rate_pct", "expected_profit_per_initial_order", "return_drag_per_order")},
        "required_order_lift_pct_for_free_returns_to_break_even": lift,
        "verdict": ("free returns never pays at these rates (expected profit <= 0)"
                    if e_free <= 0 else
                    f"free returns must lift orders by >{lift}% to beat buyer-pays"),
        "note": "Hurdle model only - whether free returns actually lifts conversion "
                "that much is your test to run, not a claim of this tool.",
    }

TOOLS = {
    # API 1
    "compare_channels": (compare_channels, "Etsy vs eBay vs Shopify all-in fees/profit for the same order, winner + break-even orders/month."),
    "fee_sweep": (fee_sweep, "Channel fee comparison across prices; shows where the cheapest channel flips."),
    "price_for_target_profit": (price_for_target_profit, "Item price needed on each channel for a target profit per order."),
    # API 2
    "reorder_plan": (reorder_plan, "Batch <=100 SKUs: safety stock, reorder point, EOQ, suggested order qty, ABC class, urgency."),
    "reorder_what_if": (reorder_what_if, "One SKU: safety stock / reorder point across service levels and lead times."),
    # API 3
    "return_economics": (return_economics, "Expected profit per order after returns, return drag, break-even return rate."),
    "return_batch": (return_batch, "Batch <=100 SKUs ranked by monthly return drag $."),
    "return_policy_compare": (return_policy_compare, "Buyer-pays vs free returns: conversion lift free returns must create to break even."),
}

API_OF_TOOL = {
    "compare_channels": "channel-fee-compare", "fee_sweep": "channel-fee-compare",
    "price_for_target_profit": "channel-fee-compare",
    "reorder_plan": "inventory-reorder", "reorder_what_if": "inventory-reorder",
    "return_economics": "return-cost", "return_batch": "return-cost",
    "return_policy_compare": "return-cost",
}

def call_tool(name, args):
    if name not in TOOLS:
        raise ValueError(f"unknown tool {name!r}; tools: {sorted(TOOLS)}")
    if not isinstance(args, dict):
        raise ValueError("arguments must be an object")
    return TOOLS[name][0](**args)
