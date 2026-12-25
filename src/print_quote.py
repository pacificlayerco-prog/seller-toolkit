"""3D Print Cost & Quote core — pure math, no network, no storage.

True cost per good part = (material + machine time + power + hands-on labor)
divided by (1 - failure rate), plus packaging/other (only spent on good
parts). Suggested prices solve exactly for a target margin AFTER marketplace
fees, so a quote that looks profitable on filament alone cannot quietly lose
money to fees, failures, or unpaid labor.

Fee rates are estimates from published US schedules as of RATES_AS_OF (same
table as the Weekly Seller Audit lane, Dec 24 2026); verify in your account.
Material densities are typical published values; your spool's datasheet wins.
Estimates only — not tax/financial advice. Send numbers/IDs only, no PII.
"""
import math
from datetime import date

RATES_AS_OF = "2026-12-24"
VERSION = "0.1.0"
NOTE = ("Estimate only. Fee rates as of " + RATES_AS_OF +
        " (published US schedules); your marketplace statement wins. "
        "Densities are typical values; your filament datasheet wins.")

# Same fee table as seller_math.py (lane 1) — keep in sync.
FEES = {
    "etsy":   {"transaction_pct": 6.5, "processing_pct": 3.0,
               "processing_fixed": 0.25, "listing_fixed": 0.20},
    # eBay most categories: 13.6% up to $7,500/item, 2.35% above;
    # per-order fee $0.30 at <=$10 gross, $0.40 above (handled in _fees).
    "ebay":   {"transaction_pct": 13.6, "processing_pct": 0.0,
               "processing_fixed": 0.40, "listing_fixed": 0.0},
    "direct": {"transaction_pct": 0.0, "processing_pct": 2.9,
               "processing_fixed": 0.30, "listing_fixed": 0.0},
    "none":   {"transaction_pct": 0.0, "processing_pct": 0.0,
               "processing_fixed": 0.0, "listing_fixed": 0.0},
}

# Typical filament densities, g/cm3.
MATERIALS = {
    "pla": 1.24, "petg": 1.27, "abs": 1.04, "asa": 1.07, "tpu": 1.21,
    "nylon": 1.14, "pc": 1.20, "hips": 1.03, "pva": 1.23, "pla_cf": 1.30,
}

MAX_BATCH = 50
QTY_BREAKS = [1, 5, 10, 25, 50, 100]


def _r(x):
    return round(float(x) + 0.0, 2)  # +0.0 kills -0.0


def _num(name, v, lo=0.0, hi=None, required=False):
    if v is None:
        if required:
            raise ValueError(f"{name} is required (a number >= {lo})")
        return None
    if isinstance(v, bool) or not isinstance(v, (int, float)):
        raise ValueError(f"{name} must be a number, got {type(v).__name__}")
    v = float(v)
    if not math.isfinite(v):
        raise ValueError(f"{name} must be finite")
    if v < lo:
        raise ValueError(f"{name} must be >= {lo}, got {v}")
    if hi is not None and v > hi:
        raise ValueError(f"{name} must be <= {hi}, got {v}")
    return v


def _note():
    try:
        age = (date.today() - date.fromisoformat(RATES_AS_OF)).days
    except Exception:
        age = 0
    return NOTE + (f" WARNING: fee rates are {age} days old; re-verify "
                   "before relying." if age > 90 else "")


def _channel(channel, custom):
    if custom is not None:
        if not isinstance(custom, dict):
            raise ValueError("custom must be an object of fee rates")
        rates = {}
        for k in ("transaction_pct", "processing_pct",
                  "processing_fixed", "listing_fixed"):
            rates[k] = _num(f"custom.{k}", custom.get(k, 0), 0, 100)
        return "custom", rates
    ch = str(channel or "etsy").lower()
    if ch not in FEES:
        raise ValueError(f"channel must be one of {sorted(FEES)} or pass "
                         f"custom rates; got {channel!r}")
    return ch, FEES[ch]


def _fees(channel, rates, gross):
    """Fee breakdown on gross = price + shipping_charged."""
    if channel == "ebay":
        txn = min(gross, 7500) * 13.6 / 100 + max(gross - 7500, 0) * 2.35 / 100
        per_order = 0.30 if gross <= 10 else 0.40
        return {"transaction": _r(txn), "processing": 0.0,
                "processing_fixed": per_order, "listing_fixed": 0.0}
    return {
        "transaction": _r(gross * rates["transaction_pct"] / 100),
        "processing": _r(gross * rates["processing_pct"] / 100),
        "processing_fixed": _r(rates["processing_fixed"]),
        "listing_fixed": _r(rates["listing_fixed"]),
    }


def _price_for_margin(channel, rates, unit_cost, shipping_cost,
                      shipping_charged, margin_pct):
    """Smallest cent price whose net margin >= margin_pct of gross.

    margin = (gross - fees - unit_cost - shipping_cost) / gross.
    Solved algebraically, then bumped by cents until the cent-rounded
    fee math actually clears the target (rounding can shave a hair).
    """
    pct = (rates["transaction_pct"] + rates["processing_pct"]) / 100
    if channel == "ebay":
        pct = 0.136  # tier above $7,500 only helps; solver stays safe
    fixed = rates["processing_fixed"] + rates["listing_fixed"]
    m = margin_pct / 100
    denom = 1 - pct - m
    if denom <= 0.01:
        raise ValueError(
            f"target margin {margin_pct}% unreachable: fees take "
            f"{pct*100:.1f}% + margin leaves nothing; lower the margin")
    # gross*(1-pct-m) = unit_cost + shipping_cost + fixed
    gross = (unit_cost + shipping_cost + fixed) / denom
    price = max(0.01, math.ceil((gross - shipping_charged) * 100) / 100)
    for _ in range(10000):
        g = price + shipping_charged
        fees = sum(_fees(channel, rates, g).values())
        net = g - fees - unit_cost - shipping_cost
        if g > 0 and net / g * 100 >= margin_pct - 1e-9:
            return _r(price)
        price = _r(price + 0.01)
    raise ValueError("could not solve price for target margin")


def _cost_parts(grams, filament_per_kg, print_hours, machine_per_hour,
                watts, kwh_rate, labor_minutes, labor_per_hour,
                failure_pct, packaging, other_cost, setup_minutes, qty):
    material = grams / 1000 * filament_per_kg
    machine = print_hours * machine_per_hour
    power = print_hours * watts / 1000 * kwh_rate
    labor = (labor_minutes + setup_minutes / qty) / 60 * labor_per_hour
    pre_failure = material + machine + power + labor
    failure_adj = pre_failure / (1 - failure_pct / 100) - pre_failure
    unit = pre_failure + failure_adj + packaging + other_cost
    return {
        "material": _r(material), "machine_time": _r(machine),
        "power": _r(power), "labor": _r(labor),
        "failure_allowance": _r(failure_adj),
        "packaging": _r(packaging), "other": _r(other_cost),
        "unit_cost": _r(unit),
    }


def print_quote(grams=None, filament_per_kg=20.0, print_hours=0.0,
                machine_per_hour=0.50, watts=120.0, kwh_rate=0.17,
                labor_minutes=0.0, labor_per_hour=20.0, failure_pct=5.0,
                packaging=0.0, other_cost=0.0, setup_minutes=0.0,
                quantity=1, channel="etsy", custom=None,
                shipping_cost=0.0, shipping_charged=0.0,
                target_margin_pct=40.0, current_price=None,
                label=None):
    """True cost + suggested price for one printed part (per unit).

    Defaults are stated in `assumptions` so a quote never hides them:
    $20/kg filament, $0.50/hr machine, 120W, $0.17/kWh, $20/hr labor,
    5% failures. Override every one you know.
    """
    grams = _num("grams", grams, 0, 100000, required=True)
    if grams == 0:
        raise ValueError("grams must be > 0 (slicer filament estimate)")
    filament_per_kg = _num("filament_per_kg", filament_per_kg, 0, 10000)
    print_hours = _num("print_hours", print_hours, 0, 10000)
    machine_per_hour = _num("machine_per_hour", machine_per_hour, 0, 1000)
    watts = _num("watts", watts, 0, 100000)
    kwh_rate = _num("kwh_rate", kwh_rate, 0, 100)
    labor_minutes = _num("labor_minutes", labor_minutes, 0, 100000)
    labor_per_hour = _num("labor_per_hour", labor_per_hour, 0, 10000)
    failure_pct = _num("failure_pct", failure_pct, 0, 95)
    packaging = _num("packaging", packaging, 0, 100000)
    other_cost = _num("other_cost", other_cost, 0, 100000)
    setup_minutes = _num("setup_minutes", setup_minutes, 0, 100000)
    quantity = _num("quantity", quantity, 1, 1000000)
    if int(quantity) != quantity:
        raise ValueError("quantity must be a whole number")
    quantity = int(quantity)
    shipping_cost = _num("shipping_cost", shipping_cost, 0, 100000)
    shipping_charged = _num("shipping_charged", shipping_charged, 0, 100000)
    target_margin_pct = _num("target_margin_pct", target_margin_pct, 0, 95)
    if current_price is not None:
        current_price = _num("current_price", current_price, 0, 1000000)
    ch, rates = _channel(channel, custom)

    parts = _cost_parts(grams, filament_per_kg, print_hours,
                        machine_per_hour, watts, kwh_rate, labor_minutes,
                        labor_per_hour, failure_pct, packaging, other_cost,
                        setup_minutes, quantity)
    unit_cost = parts["unit_cost"]

    suggested = _price_for_margin(ch, rates, unit_cost, shipping_cost,
                                  shipping_charged, target_margin_pct)
    gross = suggested + shipping_charged
    fees = _fees(ch, rates, gross)
    net = _r(gross - sum(fees.values()) - unit_cost - shipping_cost)

    ladder = {}
    for m in (20, 30, 40, 50, 60):
        try:
            ladder[f"{m}%_margin"] = _price_for_margin(
                ch, rates, unit_cost, shipping_cost, shipping_charged, m)
        except ValueError:
            ladder[f"{m}%_margin"] = None

    qty_table = []
    for q in QTY_BREAKS:
        p = _cost_parts(grams, filament_per_kg, print_hours,
                        machine_per_hour, watts, kwh_rate, labor_minutes,
                        labor_per_hour, failure_pct, packaging, other_cost,
                        setup_minutes, q)
        try:
            sp = _price_for_margin(ch, rates, p["unit_cost"], shipping_cost,
                                   shipping_charged, target_margin_pct)
        except ValueError:
            sp = None
        qty_table.append({"quantity": q, "unit_cost": p["unit_cost"],
                          "suggested_unit_price": sp,
                          "order_total_at_suggested":
                              _r(sp * q) if sp is not None else None})

    warnings = []
    if labor_minutes == 0 and setup_minutes == 0:
        warnings.append("labor is $0 — hands-on time (load, remove, "
                        "inspect, pack) is usually the biggest hidden cost")
    if print_hours == 0:
        warnings.append("print_hours is 0 — machine time and power are $0")
    if failure_pct == 0:
        warnings.append("failure_pct is 0 — one failed print in 20 is 5%")
    if machine_per_hour == 0:
        warnings.append("machine_per_hour is $0 — printer wear/replacement "
                        "is not in this quote (see machine_rate tool)")

    out = {
        "label": label,
        "channel": ch,
        "quantity": quantity,
        "cost_breakdown": parts,
        "unit_cost": unit_cost,
        "suggested_price": suggested,
        "target_margin_pct": target_margin_pct,
        "at_suggested_price": {
            "gross": _r(gross), "fees": fees,
            "total_fees": _r(sum(fees.values())),
            "shipping_cost": _r(shipping_cost),
            "net_per_unit": net,
            "margin_pct": _r(net / gross * 100) if gross else 0.0,
        },
        "price_ladder": ladder,
        "quantity_table": qty_table,
        "assumptions": {
            "grams": grams, "filament_per_kg": filament_per_kg,
            "print_hours": print_hours,
            "machine_per_hour": machine_per_hour, "watts": watts,
            "kwh_rate": kwh_rate, "labor_minutes": labor_minutes,
            "labor_per_hour": labor_per_hour, "failure_pct": failure_pct,
            "packaging": packaging, "other_cost": other_cost,
            "setup_minutes": setup_minutes,
            "shipping_cost": shipping_cost,
            "shipping_charged": shipping_charged,
        },
        "warnings": warnings,
        "fee_rates_as_of": RATES_AS_OF,
        "note": _note(),
    }
    if current_price is not None:
        out["current_price_check"] = price_check(
            current_price=current_price, unit_cost=unit_cost,
            channel=ch, custom=custom, shipping_cost=shipping_cost,
            shipping_charged=shipping_charged,
            target_margin_pct=target_margin_pct)
    return out


def price_check(current_price=None, unit_cost=None, channel="etsy",
                custom=None, shipping_cost=0.0, shipping_charged=0.0,
                target_margin_pct=40.0, proposed_discount_pct=None):
    """Verdict on a price you already charge: net, margin, discount room."""
    current_price = _num("current_price", current_price, 0, 1000000,
                         required=True)
    unit_cost = _num("unit_cost", unit_cost, 0, 1000000, required=True)
    shipping_cost = _num("shipping_cost", shipping_cost, 0, 100000)
    shipping_charged = _num("shipping_charged", shipping_charged, 0, 100000)
    target_margin_pct = _num("target_margin_pct", target_margin_pct, 0, 95)
    ch, rates = _channel(channel, custom)
    gross = current_price + shipping_charged
    fees = _fees(ch, rates, gross)
    net = _r(gross - sum(fees.values()) - unit_cost - shipping_cost)
    margin = _r(net / gross * 100) if gross else 0.0
    break_even = _price_for_margin(ch, rates, unit_cost, shipping_cost,
                                   shipping_charged, 0)
    target_price = _price_for_margin(ch, rates, unit_cost, shipping_cost,
                                     shipping_charged, target_margin_pct)
    if net < 0:
        verdict = "losing_money"
    elif margin < target_margin_pct:
        verdict = "below_target_margin"
    else:
        verdict = "meets_target"
    out = {
        "channel": ch, "current_price": _r(current_price),
        "unit_cost": _r(unit_cost), "gross": _r(gross), "fees": fees,
        "total_fees": _r(sum(fees.values())), "net_per_unit": net,
        "margin_pct": margin, "target_margin_pct": target_margin_pct,
        "break_even_price": break_even,
        "price_for_target_margin": target_price,
        "verdict": verdict,
        "max_discount_pct_to_stay_at_target":
            _r(max(0.0, (current_price - target_price) / current_price * 100))
            if current_price else 0.0,
        "fee_rates_as_of": RATES_AS_OF, "note": _note(),
    }
    if proposed_discount_pct is not None:
        d = _num("proposed_discount_pct", proposed_discount_pct, 0, 100)
        sale = _r(current_price * (1 - d / 100))
        g2 = sale + shipping_charged
        f2 = sum(_fees(ch, rates, g2).values())
        net2 = _r(g2 - f2 - unit_cost - shipping_cost)
        out["discount_check"] = {
            "proposed_discount_pct": d, "sale_price": sale,
            "net_per_unit": net2,
            "margin_pct": _r(net2 / g2 * 100) if g2 else 0.0,
            "still_meets_target": bool(
                g2 and net2 / g2 * 100 >= target_margin_pct),
        }
    return out


def filament_grams(material="pla", length_m=None, diameter_mm=1.75,
                   volume_cm3=None, density_g_cm3=None,
                   filament_per_kg=20.0, spool_remaining_g=None):
    """Grams from slicer length or part volume, + cost and spool yield."""
    mat = str(material or "pla").lower()
    if density_g_cm3 is not None:
        density = _num("density_g_cm3", density_g_cm3, 0.1, 20)
        mat_label = mat + " (custom density)"
    elif mat in MATERIALS:
        density = MATERIALS[mat]
        mat_label = mat
    else:
        raise ValueError(f"material must be one of {sorted(MATERIALS)} or "
                         f"pass density_g_cm3; got {material!r}")
    filament_per_kg = _num("filament_per_kg", filament_per_kg, 0, 10000)
    if length_m is not None and volume_cm3 is not None:
        raise ValueError("pass length_m OR volume_cm3, not both")
    if length_m is not None:
        length_m = _num("length_m", length_m, 0, 1000000)
        diameter_mm = _num("diameter_mm", diameter_mm, 0.1, 10)
        area_cm2 = math.pi * (diameter_mm / 10 / 2) ** 2
        vol = area_cm2 * length_m * 100
        basis = f"{length_m} m of {diameter_mm} mm filament"
    elif volume_cm3 is not None:
        vol = _num("volume_cm3", volume_cm3, 0, 1000000)
        basis = f"{vol} cm3 of material (slicer volume, incl. infill)"
    else:
        raise ValueError("pass length_m (slicer filament length) or "
                         "volume_cm3")
    grams = vol * density
    out = {
        "material": mat_label, "density_g_cm3": density, "basis": basis,
        "volume_cm3": _r(vol), "grams": _r(grams),
        "material_cost": _r(grams / 1000 * filament_per_kg),
        "filament_per_kg": filament_per_kg,
        "known_materials": MATERIALS,
        "note": _note(),
    }
    if spool_remaining_g is not None:
        spool = _num("spool_remaining_g", spool_remaining_g, 0, 1000000)
        out["spool_remaining_g"] = spool
        out["parts_per_spool_remaining"] = (
            int(spool // grams) if grams > 0 else None)
        out["grams_left_after"] = (
            _r(spool - int(spool // grams) * grams) if grams > 0 else None)
    return out


def machine_rate(printer_price=None, lifetime_hours=5000.0,
                 maintenance_per_year=50.0, hours_per_year=1000.0,
                 watts=120.0, kwh_rate=0.17, resale_value=0.0):
    """Honest $/hour to charge for printer time (wear + upkeep + power)."""
    printer_price = _num("printer_price", printer_price, 0, 1000000,
                         required=True)
    lifetime_hours = _num("lifetime_hours", lifetime_hours, 1, 1000000)
    maintenance_per_year = _num("maintenance_per_year",
                                maintenance_per_year, 0, 1000000)
    hours_per_year = _num("hours_per_year", hours_per_year, 1, 8760)
    watts = _num("watts", watts, 0, 100000)
    kwh_rate = _num("kwh_rate", kwh_rate, 0, 100)
    resale_value = _num("resale_value", resale_value, 0, 1000000)
    if resale_value > printer_price:
        raise ValueError("resale_value cannot exceed printer_price")
    depreciation = (printer_price - resale_value) / lifetime_hours
    maintenance = maintenance_per_year / hours_per_year
    power = watts / 1000 * kwh_rate
    total = depreciation + maintenance + power
    return {
        "machine_per_hour": _r(total),
        "machine_per_hour_excluding_power": _r(depreciation + maintenance),
        "breakdown_per_hour": {
            "depreciation": _r(depreciation),
            "maintenance": _r(maintenance), "power": _r(power)},
        "assumptions": {
            "printer_price": printer_price,
            "lifetime_hours": lifetime_hours,
            "maintenance_per_year": maintenance_per_year,
            "hours_per_year": hours_per_year, "watts": watts,
            "kwh_rate": kwh_rate, "resale_value": resale_value},
        "how_to_use": "Pass machine_per_hour_excluding_power as "
                      "machine_per_hour in print_quote (it adds power "
                      "itself), or machine_per_hour with watts=0.",
        "note": _note(),
    }


def batch_quote(items=None, channel="etsy", custom=None,
                target_margin_pct=40.0, defaults=None):
    """Quote up to 50 parts in one call; ranked by net at suggested price.

    Each item is a print_quote argument object (label recommended).
    `defaults` applies shop-wide assumptions (filament price, labor rate…)
    that per-item values override. One bad item never kills the batch.
    """
    if not isinstance(items, list) or not items:
        raise ValueError("items must be a non-empty array of quote objects "
                         "(max 50)")
    if len(items) > MAX_BATCH:
        raise ValueError(f"items max {MAX_BATCH} per call; split the batch")
    if defaults is not None and not isinstance(defaults, dict):
        raise ValueError("defaults must be an object of print_quote fields")
    allowed = {"grams", "filament_per_kg", "print_hours",
               "machine_per_hour", "watts", "kwh_rate", "labor_minutes",
               "labor_per_hour", "failure_pct", "packaging", "other_cost",
               "setup_minutes", "quantity", "shipping_cost",
               "shipping_charged", "target_margin_pct", "current_price",
               "label"}
    results, errors = [], []
    for idx, item in enumerate(items):
        if not isinstance(item, dict):
            errors.append({"index": idx, "error": "item must be an object"})
            continue
        merged = dict(defaults or {})
        merged.update(item)
        unknown = sorted(set(merged) - allowed)
        if unknown:
            errors.append({"index": idx, "label": merged.get("label"),
                           "error": f"unknown fields {unknown}; allowed: "
                                    f"{sorted(allowed)}"})
            continue
        try:
            r = print_quote(channel=channel, custom=custom,
                            target_margin_pct=merged.pop(
                                "target_margin_pct", target_margin_pct),
                            **merged)
            results.append({
                "index": idx, "label": r["label"],
                "unit_cost": r["unit_cost"],
                "suggested_price": r["suggested_price"],
                "net_per_unit_at_suggested":
                    r["at_suggested_price"]["net_per_unit"],
                "margin_pct": r["at_suggested_price"]["margin_pct"],
                "current_price_verdict":
                    (r.get("current_price_check") or {}).get("verdict"),
                "warnings": r["warnings"],
            })
        except Exception as e:  # per-item isolation is the point
            errors.append({"index": idx, "label": item.get("label"),
                           "error": str(e)})
    if not results:
        raise ValueError(f"every item failed; first error: "
                         f"{errors[0]['error'] if errors else 'unknown'}")
    ranked = sorted(results,
                    key=lambda r: r["net_per_unit_at_suggested"],
                    reverse=True)
    losing = [r["label"] or f"item {r['index']}" for r in results
              if r["current_price_verdict"] == "losing_money"]
    return {
        "channel": str(channel).lower(), "quoted": len(results),
        "failed": len(errors), "errors": errors,
        "ranked_by_net_per_unit": ranked,
        "losing_money_at_current_price": losing,
        "total_unit_cost_all_items": _r(sum(r["unit_cost"]
                                            for r in results)),
        "fee_rates_as_of": RATES_AS_OF, "note": _note(),
    }


TOOLS = {
    "print_quote": (print_quote,
                    "True cost + suggested selling price for one 3D-printed "
                    "part: filament, machine time, power, labor, failure "
                    "allowance, packaging, then marketplace fees solved "
                    "exactly for your target margin. Includes price ladder "
                    "and quantity-break table."),
    "batch_quote": (batch_quote,
                    "Quote up to 50 printed parts in one call with shared "
                    "shop defaults; ranked by net per unit, flags parts "
                    "losing money at their current price."),
    "price_check": (price_check,
                    "Check a price you already charge against true unit "
                    "cost: net, margin, break-even, max safe discount."),
    "filament_grams": (filament_grams,
                       "Convert slicer filament length or part volume to "
                       "grams and material cost (PLA/PETG/ABS/ASA/TPU/"
                       "nylon densities); parts per remaining spool."),
    "machine_rate": (machine_rate,
                     "Honest printer $/hour from purchase price, lifetime "
                     "hours, maintenance, and power — feed it into "
                     "print_quote."),
}


def call_tool(name, args):
    if name not in TOOLS:
        raise ValueError(f"unknown tool {name!r}; tools: {sorted(TOOLS)}")
    if args is None:
        args = {}
    if not isinstance(args, dict):
        raise ValueError("arguments must be an object")
    fn, _ = TOOLS[name]
    return fn(**args)
