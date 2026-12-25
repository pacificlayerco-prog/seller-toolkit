"""DIM + Landed Cost + Free-Shipping Calculator Bundle — pure math only.
No scraping, no network, no carrier rate fetching, no PII needed. This code
keeps no copy of inputs; the hosting platform's run records may retain them,
so callers should send SKUs/IDs and numbers only.
Built with AI assistance; every result shows its math and preset date.
Carrier DIM presets are published defaults as of PRESETS_AS_OF — your
contract/service/country can differ; your carrier invoice wins.
Not tax, customs, or financial advice. Duty rates are caller-supplied.
"""
import csv, hashlib, io, itertools, json, math, re
from datetime import date

PRESETS_AS_OF = "2026-12-25"
NOTE = ("Estimate from caller-supplied costs/rates and published DIM presets "
        f"as of {PRESETS_AS_OF}; verify against your carrier contract/invoice. "
        "Not customs/tax/financial advice.")
# Published default divisors (in^3 per lb), checked Dec 2026:
# UPS Daily 139 (domestic+export), UPS Retail domestic 166 / export 139,
# FedEx common parcels 139, FedEx Intl Deferred Freight 166,
# USPS 139 since 2026-07-12 (was 166), only when volume > 1,728 in^3,
# DHL 139 in/lb (5,000 cm^3/kg). Sides round up to whole inch, DIM up to lb.
CARRIERS = {
    "ups_daily":        {"divisor": 139, "label": "UPS Daily Rates"},
    "ups_retail_domestic": {"divisor": 166, "label": "UPS Retail Rates (domestic)"},
    "ups_retail_export":   {"divisor": 139, "label": "UPS Retail Rates (export)"},
    "fedex":            {"divisor": 139, "label": "FedEx (common parcels)"},
    "fedex_intl_deferred_freight": {"divisor": 166, "label": "FedEx Intl Deferred Freight"},
    "usps":             {"divisor": 139, "label": "USPS (Priority/Ground Advantage etc.)",
                         "min_volume_in3_exclusive": 1728},
    "dhl":              {"divisor": 139, "label": "DHL (139 in/lb; 5000 cm3/kg)"},
    "custom":           {"divisor": None, "label": "Custom divisor"},
}

def _num(v, name, lo=0.0, hi=1e7):
    if isinstance(v, bool) or not isinstance(v, (int, float)):
        raise ValueError(f"{name} must be a number")
    if not math.isfinite(v) or v < lo or v > hi:
        raise ValueError(f"{name} out of range {lo}..{hi}")
    return float(v)

def _r(x): return round(x + 1e-9, 2)
def _clean(v, cap=64):
    if isinstance(v, (dict, list)): v = "?"
    return re.sub(r"[\x00-\x1f\x7f]", "", str(v))[:cap]

def _note():
    try: age = (date.today() - date.fromisoformat(PRESETS_AS_OF)).days
    except Exception: age = 0
    return NOTE + (f" WARNING: DIM presets are {age} days old; re-verify." if age > 90 else "")

def _carrier(carrier, divisor):
    c = carrier.strip().lower() if isinstance(carrier, str) else carrier
    if c not in CARRIERS:
        raise ValueError(f"unknown carrier {carrier!r}; use {sorted(CARRIERS)}")
    if divisor is not None:
        d = _num(divisor, "divisor", 1, 10000)
        return c, d, CARRIERS[c]["label"] + " (divisor overridden)"
    if c == "custom":
        raise ValueError("carrier=custom requires divisor")
    return c, float(CARRIERS[c]["divisor"]), CARRIERS[c]["label"]

# ---------------------------------------------------------------- DIM weight
def dim_weight(length_in=0, width_in=0, height_in=0, actual_lb=0,
               carrier="ups_daily", divisor=None):
    L = _num(length_in, "length_in", 0.01, 1000)
    W = _num(width_in, "width_in", 0.01, 1000)
    H = _num(height_in, "height_in", 0.01, 1000)
    a = _num(actual_lb, "actual_lb", 0, 10000)
    c, d, label = _carrier(carrier, divisor)
    rl, rw, rh = math.ceil(L), math.ceil(W), math.ceil(H)  # sides round UP
    vol = rl * rw * rh
    dim_exact = vol / d
    dim_lb = math.ceil(dim_exact)
    threshold = CARRIERS[c].get("min_volume_in3_exclusive")
    applies = threshold is None or vol > threshold
    billable = max(dim_lb, math.ceil(a)) if applies else math.ceil(a)
    sides = sorted([rl, rw, rh], reverse=True)
    girth = 2 * (sides[1] + sides[2])
    return {
        "carrier": c, "carrier_label": label, "divisor": d,
        "entered_in": [L, W, H], "rounded_up_in": [rl, rw, rh],
        "volume_in3": vol, "dim_applies": applies,
        "dim_not_applied_reason": (None if applies else
            f"volume {vol} in3 is not over {threshold} in3 (1 cu ft); DIM does not apply for this preset"),
        "dim_lb_exact": _r(dim_exact), "dim_lb": dim_lb if applies else 0,
        "actual_lb": _r(a), "actual_lb_rounded_up": math.ceil(a),
        "billable_lb": billable,
        "winner": ("dim" if applies and dim_lb > math.ceil(a) else "actual"),
        "length_plus_girth_in": sides[0] + girth,
        "math": f"ceil sides {rl}x{rw}x{rh}={vol} in3 / {d:g} = {dim_exact:.2f} -> {dim_lb} lb DIM vs {a:g} lb actual",
        "surcharges": "length+girth shown only; oversize/remote/residential surcharges are NOT included — check your carrier guide",
        "presets_as_of": PRESETS_AS_OF, "note": _note(),
    }

def compare_carriers(length_in=0, width_in=0, height_in=0, actual_lb=0, carriers=None):
    names = carriers if carriers is not None else [k for k in CARRIERS if k != "custom"]
    if not isinstance(names, list) or not (1 <= len(names) <= 20):
        raise ValueError("carriers must be a list of 1..20 preset names")
    rows = [dim_weight(length_in, width_in, height_in, actual_lb, carrier=n) for n in names]
    rows.sort(key=lambda x: (x["billable_lb"], x["carrier"]))
    return {"ranked_by_billable_lb": [
                {"carrier": r["carrier"], "label": r["carrier_label"], "divisor": r["divisor"],
                 "dim_applies": r["dim_applies"], "dim_lb": r["dim_lb"],
                 "billable_lb": r["billable_lb"], "winner": r["winner"]} for r in rows],
            "spread_lb": rows[-1]["billable_lb"] - rows[0]["billable_lb"],
            "warning": "Lowest billable lb is not lowest price — base rates, zones and surcharges differ by carrier/service.",
            "presets_as_of": PRESETS_AS_OF, "note": _note()}

# ---------------------------------------------------------------- landed cost
def landed_cost(units=0, unit_cost=0, freight_total=0, insurance_pct=None,
                insurance_fixed=None, duty_pct=0, tariff_pct=0, duty_basis="goods",
                brokerage_total=0, other_fees_total=0, inland_total=0,
                defect_pct=0, sellable_units=None, target_margin_pct=None,
                selling_fee_pct=0):
    u = _num(units, "units", 0.01, 1e9); uc = _num(unit_cost, "unit_cost")
    fr = _num(freight_total, "freight_total"); br = _num(brokerage_total, "brokerage_total")
    of = _num(other_fees_total, "other_fees_total"); inl = _num(inland_total, "inland_total")
    dp = _num(duty_pct, "duty_pct", 0, 500); tp = _num(tariff_pct, "tariff_pct", 0, 500)
    defect = _num(defect_pct, "defect_pct", 0, 99.99)
    fee = _num(selling_fee_pct, "selling_fee_pct", 0, 99)
    basis = duty_basis.strip().lower() if isinstance(duty_basis, str) else duty_basis
    if basis not in ("goods", "cif"):
        raise ValueError("duty_basis must be 'goods' (US transaction value) or 'cif' (goods+freight+insurance)")
    if insurance_pct is not None and insurance_fixed is not None:
        raise ValueError("give insurance_pct OR insurance_fixed, not both")
    goods = u * uc
    if insurance_fixed is not None:
        ins = _num(insurance_fixed, "insurance_fixed"); ins_how = "fixed"
    elif insurance_pct is not None:
        ip = _num(insurance_pct, "insurance_pct", 0, 100)
        ins = (goods + fr) * ip / 100; ins_how = f"{ip:g}% of goods+freight"
    else:
        ins, ins_how = 0.0, "none entered"
    duty_base = goods if basis == "goods" else goods + fr + ins
    duty = duty_base * (dp + tp) / 100
    total = goods + fr + ins + duty + br + of + inl
    if sellable_units is not None:
        sellable = _num(sellable_units, "sellable_units", 0.01, 1e9)
        if sellable > u: raise ValueError("sellable_units cannot exceed units")
    else:
        sellable = u * (1 - defect / 100)
    per = total / sellable
    out = {
        "units": u, "sellable_units": _r(sellable),
        "breakdown_total": {"goods": _r(goods), "freight": _r(fr), "insurance": _r(ins),
                            "duty_and_tariff": _r(duty), "brokerage": _r(br),
                            "other_fees": _r(of), "inland": _r(inl), "total_landed": _r(total)},
        "insurance_basis": ins_how,
        "duty_basis": basis, "duty_base": _r(duty_base),
        "duty_plus_tariff_pct": _r(dp + tp),
        "landed_per_sellable_unit": _r(per),
        "landed_multiplier_vs_unit_cost": _r(per / uc) if uc else None,
        "extras_per_unit_over_unit_cost": _r(per - uc),
        "sensitivity": {
            "duty_plus_5pp_per_unit": _r((total + duty_base * 0.05) / sellable),
            "freight_plus_20pct_per_unit": _r((total + fr * 0.20) / sellable),
        },
        "math": f"({goods:.2f} goods + {fr:.2f} freight + {ins:.2f} insurance + {duty:.2f} duty "
                f"({dp+tp:g}% of {duty_base:.2f} {basis} base) + {br:.2f} brokerage + {of:.2f} other "
                f"+ {inl:.2f} inland) / {sellable:g} sellable = {per:.2f}/unit",
        "note": _note(),
    }
    if target_margin_pct is not None:
        tm = _num(target_margin_pct, "target_margin_pct", 0, 95)
        denom = 1 - fee / 100 - tm / 100
        if denom <= 0.01:
            raise ValueError("target margin unreachable once selling_fee_pct is included")
        price = math.ceil(per / denom * 100 - 1e-9) / 100
        out["required_price_for_target_margin"] = _r(price)
        out["target_margin_pct"] = tm; out["selling_fee_pct"] = fee
        out["price_math"] = f"landed {per:.2f} / (1 - {fee:g}% fees - {tm:g}% margin), rounded up to cent"
    return out

def landed_batch(items=None, shared_freight_total=0, shared_brokerage_total=0,
                 shared_other_total=0, allocate_by="value", duty_pct=0, duty_basis="goods"):
    """Multi-SKU shipment: allocate shared costs by value|quantity|weight|volume.
    Duty is per-item duty_pct if given, else the global duty_pct, on goods value
    (or goods+allocated freight when duty_basis=cif; insurance not modeled here —
    fold it into shared_other_total)."""
    if not isinstance(items, list) or not (1 <= len(items) <= 100):
        raise ValueError("items must be a list of 1..100 SKUs")
    alloc = allocate_by.strip().lower() if isinstance(allocate_by, str) else allocate_by
    if alloc not in ("value", "quantity", "weight", "volume"):
        raise ValueError("allocate_by must be value|quantity|weight|volume")
    basis = duty_basis.strip().lower() if isinstance(duty_basis, str) else duty_basis
    if basis not in ("goods", "cif"): raise ValueError("duty_basis must be goods|cif")
    shared = (_num(shared_freight_total, "shared_freight_total")
              + _num(shared_brokerage_total, "shared_brokerage_total")
              + _num(shared_other_total, "shared_other_total"))
    freight_only = _num(shared_freight_total, "shared_freight_total")
    global_duty = _num(duty_pct, "duty_pct", 0, 500)
    parsed, weights = [], []
    for i, it in enumerate(items):
        if not isinstance(it, dict): raise ValueError(f"items[{i}] must be an object")
        qty = _num(it.get("qty", 0), f"items[{i}].qty", 0.01, 1e9)
        uc = _num(it.get("unit_cost", 0), f"items[{i}].unit_cost")
        w = {"value": qty * uc, "quantity": qty,
             "weight": qty * _num(it.get("weight_lb_per_unit", 0), f"items[{i}].weight_lb_per_unit"),
             "volume": qty * _num(it.get("volume_in3_per_unit", 0), f"items[{i}].volume_in3_per_unit")}[alloc]
        if alloc in ("weight", "volume") and w <= 0:
            raise ValueError(f"items[{i}] needs {'weight_lb_per_unit' if alloc=='weight' else 'volume_in3_per_unit'} > 0 to allocate by {alloc}")
        weights.append(w)
        parsed.append({"sku": _clean(it.get("sku", i)), "qty": qty, "unit_cost": uc,
                       "goods": qty * uc,
                       "duty_pct": _num(it.get("duty_pct", global_duty), f"items[{i}].duty_pct", 0, 500)})
    tw = sum(weights)
    if tw <= 0: raise ValueError(f"total allocation weight by {alloc} is zero — check unit_cost/qty")
    rows, grand = [], 0.0
    for p, w in zip(parsed, weights):
        share = w / tw
        shared_i = shared * share
        freight_i = freight_only * share
        duty_base = p["goods"] if basis == "goods" else p["goods"] + freight_i
        duty = duty_base * p["duty_pct"] / 100
        total_i = p["goods"] + shared_i + duty
        grand += total_i
        rows.append({**p, "goods": _r(p["goods"]), "allocation_share_pct": _r(share * 100),
                     "shared_allocated": _r(shared_i), "duty": _r(duty),
                     "total_landed": _r(total_i), "landed_per_unit": _r(total_i / p["qty"]),
                     "multiplier_vs_unit_cost": _r(total_i / p["qty"] / p["unit_cost"]) if p["unit_cost"] else None})
    return {"allocate_by": alloc, "duty_basis": basis, "shared_total_allocated": _r(shared),
            "grand_total_landed": _r(grand), "items": rows,
            "check_allocated_sum": _r(sum(r["shared_allocated"] for r in rows)),
            "note": "Allocation method changes per-SKU landed cost, not the grand total. " + _note()}

# ------------------------------------------------------------- free shipping
def free_shipping_threshold(avg_order_value=0, gross_margin_pct=0, avg_shipping_cost=0,
                            shipping_charged_now=0, candidate_thresholds=None):
    """Transparent breakeven model — NOT a conversion prediction.
    Assumes a qualifying basket rises to exactly the threshold (when above AOV)
    at the same margin %, and the seller then absorbs the full shipping cost."""
    aov = _num(avg_order_value, "avg_order_value", 0.01)
    m = _num(gross_margin_pct, "gross_margin_pct", 0.01, 99) / 100
    ship = _num(avg_shipping_cost, "avg_shipping_cost")
    charged = _num(shipping_charged_now, "shipping_charged_now")
    cands = candidate_thresholds if candidate_thresholds is not None else \
        [round(aov * f) for f in (0.75, 1.0, 1.25, 1.5, 2.0)]
    if not isinstance(cands, list) or not (1 <= len(cands) <= 20):
        raise ValueError("candidate_thresholds must be a list of 1..20 numbers")
    current = aov * m - (ship - charged)
    rows = []
    for t in cands:
        t = _num(t, "candidate_threshold", 0.01)
        basket = max(t, aov)
        free_contrib = basket * m - ship
        delta = free_contrib - current
        lift = None
        if free_contrib > 0 and current > 0:
            lift = _r(max(current / free_contrib - 1, 0) * 100)
        rows.append({
            "threshold": _r(t), "assumed_basket": _r(basket),
            "extra_merchandise_needed": _r(max(t - aov, 0)),
            "contribution_per_qualifying_order": _r(free_contrib),
            "delta_vs_today_per_order": _r(delta),
            "required_order_volume_lift_pct_if_basket_does_not_grow": lift,
            "verdict": ("pays_for_itself_if_basket_reaches_threshold" if delta >= 0
                        else "needs_conversion_lift_or_higher_threshold"),
        })
    breakeven_t = aov + charged / m if charged else aov
    return {
        "inputs": {"avg_order_value": _r(aov), "gross_margin_pct": _r(m * 100),
                   "avg_shipping_cost": _r(ship), "shipping_charged_now": _r(charged)},
        "contribution_per_order_today": _r(current),
        "breakeven_threshold_if_basket_rises_to_it": _r(breakeven_t),
        "breakeven_math": f"AOV {aov:.2f} + shipping you stop charging {charged:.2f} / margin {m*100:g}% = {breakeven_t:.2f}",
        "candidates": rows,
        "assumptions": ("Margin % is on merchandise revenue before shipping. Qualifying basket = "
                        "max(threshold, AOV) at same margin. No conversion/basket prediction is made — "
                        "required lift is the hurdle your test must clear."),
        "note": _note(),
    }

def price_for_free_shipping(landed_cost_per_unit=0, shipping_cost=0, selling_fee_pct=0,
                            target_margin_pct=30, shipping_charged_alternative=0):
    lc = _num(landed_cost_per_unit, "landed_cost_per_unit")
    ship = _num(shipping_cost, "shipping_cost")
    fee = _num(selling_fee_pct, "selling_fee_pct", 0, 99)
    tm = _num(target_margin_pct, "target_margin_pct", 0, 95)
    alt = _num(shipping_charged_alternative, "shipping_charged_alternative")
    denom = 1 - fee / 100 - tm / 100
    if denom <= 0.01: raise ValueError("target margin unreachable once selling_fee_pct is included")
    def price(cost): return math.ceil(cost / denom * 100 - 1e-9) / 100
    free_price = price(lc + ship)
    charged_price = price(lc + max(ship - alt, 0))
    charm = math.ceil(free_price - 0.99) + 0.99 if free_price > 0.99 else free_price
    return {"required_price_free_shipping": _r(free_price),
            "next_charm_price_at_or_above": _r(charm),
            "required_price_if_shipping_charged_separately": _r(charged_price),
            "shipping_charged_alternative": _r(alt),
            "buyer_total_charged_route": _r(charged_price + alt),
            "free_shipping_price_premium": _r(free_price - charged_price),
            "math": f"(landed {lc:.2f} + shipping {ship:.2f}) / (1 - {fee:g}% fees - {tm:g}% margin), up to cent",
            "note": _note()}

# ------------------------------------------------------------------ box fit
def box_fit(item_length_in=0, item_width_in=0, item_height_in=0, item_weight_lb=0,
            boxes=None, padding_in=0.5, carrier="ups_daily", divisor=None,
            base_rate=0, rate_per_billable_lb=0, current_box_name=None):
    dims = [_num(item_length_in, "item_length_in", 0.01, 1000),
            _num(item_width_in, "item_width_in", 0.01, 1000),
            _num(item_height_in, "item_height_in", 0.01, 1000)]
    wt = _num(item_weight_lb, "item_weight_lb", 0, 10000)
    pad = _num(padding_in, "padding_in", 0, 24)
    base = _num(base_rate, "base_rate"); rpl = _num(rate_per_billable_lb, "rate_per_billable_lb")
    if not isinstance(boxes, list) or not (1 <= len(boxes) <= 50):
        raise ValueError("boxes must be a list of 1..50 {name,length_in,width_in,height_in,box_cost,empty_weight_lb}")
    need = [d + 2 * pad for d in dims]
    rows = []
    for i, b in enumerate(boxes):
        if not isinstance(b, dict): raise ValueError(f"boxes[{i}] must be an object")
        bd = [_num(b.get(k, 0), f"boxes[{i}].{k}", 0.01, 1000)
              for k in ("length_in", "width_in", "height_in")]
        fits = any(all(n <= x for n, x in zip(perm, bd))
                   for perm in set(itertools.permutations(need)))
        name = _clean(b.get("name", i))
        if not fits:
            rows.append({"name": name, "fits": False, "box_in": bd}); continue
        empty = _num(b.get("empty_weight_lb", 0), f"boxes[{i}].empty_weight_lb", 0, 1000)
        box_cost = _num(b.get("box_cost", 0), f"boxes[{i}].box_cost")
        d = dim_weight(bd[0], bd[1], bd[2], wt + empty, carrier=carrier, divisor=divisor)
        est_ship = base + rpl * d["billable_lb"] if (base or rpl) else None
        rows.append({"name": name, "fits": True, "box_in": bd,
                     "billable_lb": d["billable_lb"], "dim_lb": d["dim_lb"], "winner": d["winner"],
                     "void_fill_pct": _r((1 - math.prod(dims) / math.prod(bd)) * 100),
                     "box_cost": _r(box_cost),
                     "est_shipping": _r(est_ship) if est_ship is not None else None,
                     "est_total_pack_plus_ship": _r(box_cost + est_ship) if est_ship is not None else None})
    fitting = [r for r in rows if r["fits"]]
    if not fitting:
        return {"fits_any_box": False, "item_in": dims, "padding_in_each_side": pad,
                "needed_in_with_padding": [_r(x) for x in need], "boxes": rows,
                "verdict": "no box fits with this padding — add a bigger box or reduce padding",
                "note": _note()}
    key = (lambda r: r["est_total_pack_plus_ship"]) if (base or rpl) else (lambda r: r["billable_lb"])
    fitting.sort(key=key)
    best = fitting[0]
    out = {"fits_any_box": True, "item_in": dims, "padding_in_each_side": pad,
           "needed_in_with_padding": [_r(x) for x in need],
           "ranked_fitting_boxes": fitting,
           "non_fitting_boxes": [r["name"] for r in rows if not r["fits"]],
           "best_box": best["name"],
           "ranked_by": "est. pack+ship $" if (base or rpl) else "billable lb (no rate given)",
           "note": "Rotation allowed; padding on every side. Est. shipping uses YOUR base + per-lb rate — not a carrier quote. " + _note()}
    if current_box_name is not None:
        cur = next((r for r in fitting if r["name"] == _clean(current_box_name)), None)
        if cur is None:
            out["current_box"] = {"name": _clean(current_box_name), "fits": False,
                                  "warning": "current box not in fitting list"}
        elif base or rpl:
            out["savings_vs_current_per_shipment"] = _r(cur["est_total_pack_plus_ship"] - best["est_total_pack_plus_ship"])
            out["current_box"] = cur
        else:
            out["billable_lb_saved_vs_current"] = cur["billable_lb"] - best["billable_lb"]
            out["current_box"] = cur
    return out

# ------------------------------------------------------------ catalog audit
PII_COLS = {"name", "buyer", "buyer_name", "customer", "customer_name", "email",
            "phone", "address", "street", "city", "zip", "postal_code", "recipient"}
ALIASES = {"id": "sku", "item": "sku", "cost": "landed_cost", "unit_cost": "landed_cost",
           "length": "length_in", "width": "width_in", "height": "height_in",
           "weight_lb": "actual_lb", "weight": "actual_lb", "postage": "shipping_cost",
           "ship_cost": "shipping_cost", "ship_charged": "shipping_charged",
           "units_month": "monthly_units", "units": "monthly_units"}
AUDIT_FIELDS = {"sku", "price", "landed_cost", "length_in", "width_in", "height_in",
                "actual_lb", "shipping_cost", "shipping_charged", "free_shipping",
                "monthly_units", "billed_lb"}

def _parse_csv(text):
    if not isinstance(text, str) or len(text) > 200_000:
        raise ValueError("csv_text must be a string <= 200KB")
    first = text.strip().splitlines()[0] if text.strip() else ""
    delim = max([",", ";", "\t"], key=first.count)
    rows, dropped = [], set()
    for raw in csv.DictReader(io.StringIO(text), delimiter=delim):
        row = {}
        for k, v in raw.items():
            if k is None: continue
            key = re.sub(r"[^a-z0-9_]", "_", k.strip().lower()).strip("_")
            if key in PII_COLS: dropped.add(key); continue
            key = ALIASES.get(key, key)
            if key not in AUDIT_FIELDS: continue
            if isinstance(v, str):
                v = v.strip().replace("$", "").replace(",", "")
                if key == "free_shipping":
                    v = v.lower() in ("1", "true", "yes", "y")
                elif key != "sku":
                    try: v = float(v)
                    except ValueError: pass  # validation below names the field
            row[key] = v
        if row: rows.append(row)
    return rows, sorted(dropped)

def catalog_audit(rows=None, csv_text=None, carrier="ups_daily", divisor=None,
                  base_rate=0, rate_per_billable_lb=0, margin_floor_pct=15,
                  previous_summary=None):
    dropped = []
    if csv_text is not None:
        if rows is not None: raise ValueError("give rows OR csv_text, not both")
        rows, dropped = _parse_csv(csv_text)
    if not isinstance(rows, list) or not (1 <= len(rows) <= 100):
        raise ValueError("rows must be a list of 1..100 SKUs (or csv_text with 1..100 rows)")
    base = _num(base_rate, "base_rate"); rpl = _num(rate_per_billable_lb, "rate_per_billable_lb")
    floor = _num(margin_floor_pct, "margin_floor_pct", 0, 99)
    out, alerts = [], []
    for i, r in enumerate(rows):
        sku = _clean(r.get("sku", i)) if isinstance(r, dict) else str(i)
        try:
            if not isinstance(r, dict): raise ValueError(f"rows[{i}] must be an object")
            unknown = set(r) - AUDIT_FIELDS
            price = _num(r.get("price", 0), f"rows[{i}].price", 0.01)
            landed = _num(r.get("landed_cost", 0), f"rows[{i}].landed_cost")
            d = dim_weight(r.get("length_in", 0), r.get("width_in", 0), r.get("height_in", 0),
                           r.get("actual_lb", 0), carrier=carrier, divisor=divisor)
            if r.get("shipping_cost") is not None:
                ship = _num(r["shipping_cost"], f"rows[{i}].shipping_cost"); ship_how = "entered"
            elif base or rpl:
                ship = base + rpl * d["billable_lb"]; ship_how = "base+rate*billable_lb"
            else:
                raise ValueError(f"rows[{i}] needs shipping_cost, or pass base_rate/rate_per_billable_lb")
            free = r.get("free_shipping", False)
            if not isinstance(free, bool): raise ValueError(f"rows[{i}].free_shipping must be true/false")
            charged = 0.0 if free else _num(r.get("shipping_charged", 0), f"rows[{i}].shipping_charged")
            units = _num(r.get("monthly_units", 1), f"rows[{i}].monthly_units", 0, 1e7)
            contrib = price + charged - landed - ship
            margin = contrib / (price + charged) * 100 if price + charged else 0
            flags = []
            actual_ceil = max(d["actual_lb_rounded_up"], 1)
            if d["winner"] == "dim" and d["billable_lb"] >= 1.5 * actual_ceil:
                extra = (d["billable_lb"] - actual_ceil) * rpl if rpl else None
                flags.append("dim_trap")
                alerts.append({"sku": sku, "flag": "dim_trap",
                               "dollars_at_stake_monthly": _r(extra * units) if extra is not None else None,
                               "detail": f"billable {d['billable_lb']} lb vs actual {d['actual_lb']:g} lb"
                                         + (f"; ~${extra:.2f}/order DIM premium at your per-lb rate" if extra is not None else ""),
                               "action": "smaller box / less void fill, or reprice for DIM"})
            if r.get("billed_lb") is not None:
                billed = _num(r["billed_lb"], f"rows[{i}].billed_lb")
                if billed > d["billable_lb"]:
                    rec = (billed - d["billable_lb"]) * rpl if rpl else None
                    flags.append("billed_over_billable")
                    alerts.append({"sku": sku, "flag": "billed_over_billable",
                                   "dollars_at_stake_monthly": _r(rec * units) if rec is not None else None,
                                   "detail": f"billed {billed:g} lb vs billable {d['billable_lb']} lb",
                                   "action": "check entered dims/weight; dispute with evidence if carrier erred"})
            if contrib < 0:
                flags.append("loses_money_per_order")
                alerts.append({"sku": sku, "flag": "loses_money_per_order",
                               "dollars_at_stake_monthly": _r(-contrib * units),
                               "detail": f"contribution ${contrib:.2f}/order" + (" with free shipping" if free else ""),
                               "action": "raise price, charge shipping, or cut landed/box cost"})
            elif margin < floor:
                flags.append("margin_under_floor")
                alerts.append({"sku": sku, "flag": "margin_under_floor",
                               "dollars_at_stake_monthly": _r((floor / 100 * (price + charged) - contrib) * units),
                               "detail": f"margin {margin:.1f}% under {floor:g}% floor",
                               "action": "reprice or reduce shipping/landed cost"})
            out.append({"sku": sku, "ok": True, "price": _r(price), "landed_cost": _r(landed),
                        "billable_lb": d["billable_lb"], "dim_lb": d["dim_lb"], "winner": d["winner"],
                        "shipping_cost": _r(ship), "shipping_cost_source": ship_how,
                        "shipping_charged": _r(charged), "free_shipping": free,
                        "contribution_per_order": _r(contrib), "margin_pct": _r(margin),
                        "monthly_units": units, "monthly_contribution": _r(contrib * units),
                        "flags": flags,
                        **({"ignored_fields": sorted(unknown)} if unknown else {})})
        except ValueError as e:
            out.append({"sku": sku, "ok": False, "error": str(e)})
    ok = [x for x in out if x["ok"]]
    if not ok:
        raise ValueError(f"all {len(out)} rows invalid; first error: {out[0]['error']}")
    alerts.sort(key=lambda a: -(a["dollars_at_stake_monthly"] or 0))
    summary = {"sku_count": len(ok), "error_count": len(out) - len(ok),
               "losing_skus": sum(1 for x in ok if x["contribution_per_order"] < 0),
               "dim_trap_skus": sum(1 for x in ok if "dim_trap" in x["flags"]),
               "monthly_contribution_total": _r(sum(x["monthly_contribution"] for x in ok)),
               # Alerts overlap (a DIM trap can also be a loser) — count only the
               # largest alert per SKU so the headline never double-counts.
               "alert_dollars_at_stake_monthly_no_double_count": _r(sum(
                   max([a["dollars_at_stake_monthly"] or 0 for a in alerts if a["sku"] == s] or [0])
                   for s in {a["sku"] for a in alerts}))}
    result = {"rows": out, "alerts_ranked_by_dollars": alerts, "summary": summary,
              "summary_for_next_run": summary, "pii_columns_dropped": dropped,
              "presets_as_of": PRESETS_AS_OF, "note": _note()}
    if previous_summary is not None:
        if not isinstance(previous_summary, dict):
            raise ValueError("previous_summary must be the summary_for_next_run object from last run")
        result["delta_vs_previous"] = {
            k: _r(summary[k] - previous_summary[k]) for k in summary
            if isinstance(previous_summary.get(k), (int, float))}
    result["run_fingerprint"] = hashlib.sha256(
        json.dumps({"rows": rows, "carrier": carrier}, sort_keys=True, default=str).encode()
    ).hexdigest()[:16]
    return result

TOOLS = {
    "dim_weight": (dim_weight, "Billable weight for one box: carrier DIM presets (UPS/FedEx/USPS/DHL/custom), side+lb rounding, USPS 1-cu-ft threshold."),
    "compare_carriers": (compare_carriers, "Same box under every DIM preset, ranked by billable lb."),
    "landed_cost": (landed_cost, "True landed cost per sellable unit: goods+freight+insurance+duty/tariff (goods or CIF basis)+brokerage+inland, defects, sensitivity, price for target margin."),
    "landed_batch": (landed_batch, "Multi-SKU shipment landed cost with shared freight/fees allocated by value, quantity, weight, or volume (<=100 SKUs)."),
    "free_shipping_threshold": (free_shipping_threshold, "Free-shipping threshold breakeven + required conversion lift per candidate. Transparent model, no fake prediction."),
    "price_for_free_shipping": (price_for_free_shipping, "Price needed to absorb shipping at a target margin, vs charging shipping separately."),
    "box_fit": (box_fit, "Pick the cheapest fitting box (rotation+padding) by DIM billable lb or your pack+ship rate; savings vs current box."),
    "catalog_audit": (catalog_audit, "Audit <=100 SKUs (JSON/CSV): DIM traps, billed-over-billable, free-shipping losers, margin floor, $-ranked alerts, run-over-run delta."),
}

def call_tool(name, args):
    if name not in TOOLS:
        raise ValueError(f"unknown tool {name!r}; use {sorted(TOOLS)}")
    if args is None: args = {}
    if not isinstance(args, dict): raise ValueError("args must be an object")
    fn = TOOLS[name][0]
    allowed = set(fn.__code__.co_varnames[:fn.__code__.co_argcount])
    unknown = set(args) - allowed
    if unknown:
        raise ValueError(f"unknown args for {name}: {sorted(unknown)}; allowed: {sorted(allowed)}")
    return fn(**args)
