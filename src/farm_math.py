"""Print Farm Queue + Material Planner — pure math, stdlib only.
NOT a single-job quote (that's the existing Print Quote API): this plans
MANY jobs across MANY printers — who prints what, when it finishes, which
jobs miss their due time, whether spools cover the queue, and what to
reorder. Caller supplies slicer hours/grams; no printer control, no login.
AI-assisted code.
"""
import math
from collections import defaultdict

MAX_JOBS, MAX_PRINTERS, MAX_SPOOLS = 200, 50, 200

def _num(v, name, lo=0.0, hi=1e7, allow_zero=True):
    if isinstance(v, bool) or not isinstance(v, (int, float)) or not math.isfinite(v):
        raise ValueError(f"{name} must be a finite number")
    if v < lo or (not allow_zero and v == 0) or v > hi:
        raise ValueError(f"{name} must be {'>' if not allow_zero else '>='} {lo} and <= {hi}")
    return float(v)

def _r(x, d=2): return round(x + 1e-9, d)

def _jobs(a):
    jobs = a.get("jobs")
    if not isinstance(jobs, list) or not (1 <= len(jobs) <= MAX_JOBS):
        raise ValueError(f"jobs must be a list of 1..{MAX_JOBS}")
    out, seen = [], set()
    for i, j in enumerate(jobs):
        if not isinstance(j, dict):
            raise ValueError(f"jobs[{i}] must be an object")
        name = str(j.get("name", f"job-{i+1}"))[:60]
        if name in seen:
            raise ValueError(f"duplicate job name {name!r}; names must be unique")
        seen.add(name)
        qty = j.get("quantity", 1)
        if isinstance(qty, bool) or not isinstance(qty, int) or not (1 <= qty <= 1000):
            raise ValueError(f"{name}.quantity must be an integer 1..1000")
        out.append({"name": name, "quantity": qty,
                    "hours_each": _num(j.get("hours_each"), f"{name}.hours_each", allow_zero=False, hi=1000),
                    "grams_each": _num(j.get("grams_each", 0), f"{name}.grams_each", hi=1e6),
                    "material": str(j.get("material", "PLA"))[:30],
                    "color": str(j.get("color", "any"))[:30],
                    "due_in_hours": (_num(j["due_in_hours"], f"{name}.due_in_hours", hi=1e5)
                                     if j.get("due_in_hours") is not None else None),
                    "priority": _num(j.get("priority", 0), f"{name}.priority", lo=-100, hi=100)})
    return out

def _printers(a):
    ps = a.get("printers")
    if not isinstance(ps, list) or not (1 <= len(ps) <= MAX_PRINTERS):
        raise ValueError(f"printers must be a list of 1..{MAX_PRINTERS}")
    out, seen = [], set()
    for i, p in enumerate(ps):
        if not isinstance(p, dict):
            raise ValueError(f"printers[{i}] must be an object")
        name = str(p.get("name", f"printer-{i+1}"))[:60]
        if name in seen:
            raise ValueError(f"duplicate printer name {name!r}")
        seen.add(name)
        mats = p.get("materials")
        if mats is not None and (not isinstance(mats, list) or not all(isinstance(m, str) for m in mats)):
            raise ValueError(f"{name}.materials must be a list of strings (omit = prints anything)")
        out.append({"name": name, "materials": [m.lower() for m in mats] if mats else None,
                    "available_in_hours": _num(p.get("available_in_hours", 0), f"{name}.available_in_hours", hi=1e5),
                    "speed_factor": _num(p.get("speed_factor", 1.0), f"{name}.speed_factor", allow_zero=False, hi=10)})
    return out

def schedule_queue(a):
    """Greedy earliest-finish assignment. Order: priority desc, due asc,
    longest first (packs better). Each unit goes to the compatible printer
    that finishes it soonest; ties break by printer name (deterministic)."""
    jobs, printers = _jobs(a), _printers(a)
    setup_h = _num(a.get("setup_minutes_per_job", 5), "setup_minutes_per_job", hi=1440) / 60
    fail_pct = _num(a.get("failure_buffer_pct", 0), "failure_buffer_pct", hi=200)
    units = []
    for j in jobs:
        for u in range(j["quantity"]):
            units.append({**j, "unit": u + 1})
    units.sort(key=lambda u: (-u["priority"],
                              u["due_in_hours"] if u["due_in_hours"] is not None else 1e18,
                              -u["hours_each"], u["name"], u["unit"]))
    free = {p["name"]: p["available_in_hours"] for p in printers}
    busy = defaultdict(float); plan = defaultdict(list); late, unassigned = [], []
    for u in units:
        compat = [p for p in printers if p["materials"] is None or u["material"].lower() in p["materials"]]
        if not compat:
            unassigned.append({"job": u["name"], "unit": u["unit"],
                               "reason": f"no printer lists material {u['material']!r}"})
            continue
        dur = {p["name"]: u["hours_each"] * (1 + fail_pct / 100) / p["speed_factor"] + setup_h for p in compat}
        # Tie-break: most specialized printer first, so flexible printers
        # stay free for jobs only they can run.
        pick = min(compat, key=lambda p: (free[p["name"]] + dur[p["name"]],
                                           len(p["materials"]) if p["materials"] else 999,
                                           p["name"]))
        start, finish = free[pick["name"]], free[pick["name"]] + dur[pick["name"]]
        free[pick["name"]] = finish; busy[pick["name"]] += dur[pick["name"]]
        entry = {"job": u["name"], "unit": u["unit"], "material": u["material"], "color": u["color"],
                 "start_h": _r(start), "finish_h": _r(finish), "due_in_hours": u["due_in_hours"],
                 "late_by_h": _r(finish - u["due_in_hours"]) if u["due_in_hours"] is not None and finish > u["due_in_hours"] else 0}
        plan[pick["name"]].append(entry)
        if entry["late_by_h"] > 0:
            late.append({"job": u["name"], "unit": u["unit"], "printer": pick["name"],
                         "finish_h": entry["finish_h"], "due_in_hours": u["due_in_hours"],
                         "late_by_h": entry["late_by_h"]})
    makespan = max(free.values()) if plan else 0.0
    total_grams = sum(u["grams_each"] * (1 + fail_pct / 100) for u in units)
    return {"makespan_hours": _r(makespan), "makespan_days_24h": _r(makespan / 24),
            "units_scheduled": sum(len(v) for v in plan.values()),
            "total_filament_grams_with_buffer": _r(total_grams, 1),
            "failure_buffer_pct": fail_pct, "setup_minutes_per_job": setup_h * 60,
            "printers": [{"name": p["name"], "busy_hours": _r(busy[p["name"]]),
                          "utilization_pct_of_makespan": _r(busy[p["name"]] / makespan * 100, 1) if makespan else 0,
                          "queue": plan[p["name"]]} for p in printers],
            "late_units": sorted(late, key=lambda x: -x["late_by_h"]),
            "unassigned": unassigned,
            "verdict": (f"{len(late)} unit(s) miss due time; add a printer, raise priority, or move due dates."
                        if late else "All scheduled units meet their due times." if not unassigned
                        else f"{len(unassigned)} unit(s) have no compatible printer.")}

def material_plan(a):
    """Does spool stock cover the queue (+buffer)? What to reorder, and how
    many days of cover at a stated daily usage? Keyed by material+color."""
    jobs = _jobs(a)
    spools = a.get("spools", [])
    if not isinstance(spools, list) or len(spools) > MAX_SPOOLS:
        raise ValueError(f"spools must be a list of up to {MAX_SPOOLS}")
    buffer_pct = _num(a.get("buffer_pct", 10), "buffer_pct", hi=500)
    spool_g = _num(a.get("spool_grams", 1000), "spool_grams", allow_zero=False, hi=1e6)
    lead_days = _num(a.get("lead_time_days", 3), "lead_time_days", hi=365)
    need = defaultdict(float)
    for j in jobs:
        need[(j["material"], j["color"])] += j["quantity"] * j["grams_each"] * (1 + buffer_pct / 100)
    have = defaultdict(float)
    for i, s in enumerate(spools):
        if not isinstance(s, dict):
            raise ValueError(f"spools[{i}] must be an object")
        key = (str(s.get("material", "PLA"))[:30], str(s.get("color", "any"))[:30])
        have[key] += _num(s.get("grams_left"), f"spools[{i}].grams_left", hi=1e7)
    usage = a.get("daily_usage_grams") or {}
    if not isinstance(usage, dict):
        raise ValueError("daily_usage_grams must be an object like {\"PLA/black\": 120}")
    rows = []
    for key in sorted(set(need) | set(have)):
        n, h = need.get(key, 0.0), have.get(key, 0.0)
        short = max(0.0, n - h)
        daily = usage.get(f"{key[0]}/{key[1]}")
        daily = _num(daily, "daily_usage_grams value", hi=1e6) if daily is not None else None
        cover = (h - n) / daily if daily else None  # days left AFTER this queue
        rows.append({"material": key[0], "color": key[1], "needed_g": _r(n, 1),
                     "on_hand_g": _r(h, 1), "shortfall_g": _r(short, 1),
                     "spools_to_order": math.ceil(short / spool_g) if short > 0 else 0,
                     "leftover_after_queue_g": _r(h - n, 1),
                     "days_cover_after_queue": _r(cover, 1) if cover is not None else None,
                     "reorder_now": bool(short > 0 or (cover is not None and cover <= lead_days))})
    return {"buffer_pct": buffer_pct, "spool_grams": spool_g, "lead_time_days": lead_days,
            "materials": rows,
            "total_spools_to_order": sum(r["spools_to_order"] for r in rows),
            "verdict": ("Order now: " + ", ".join(f"{r['spools_to_order']}x {r['material']}/{r['color']}"
                        for r in rows if r["spools_to_order"]) if any(r["spools_to_order"] for r in rows)
                        else "Stock covers this queue with buffer.")}

def capacity_whatif(a):
    """Throughput now vs +1 printer / more hours per day, from avg job size."""
    printers = _num(a.get("printer_count"), "printer_count", allow_zero=False, hi=MAX_PRINTERS)
    if printers != int(printers):
        raise ValueError("printer_count must be a whole number")
    avg_h = _num(a.get("avg_job_hours"), "avg_job_hours", allow_zero=False, hi=1000)
    avg_g = _num(a.get("avg_job_grams", 0), "avg_job_grams", hi=1e6)
    hours_day = _num(a.get("print_hours_per_day", 16), "print_hours_per_day", allow_zero=False, hi=24)
    util = _num(a.get("utilization_pct", 80), "utilization_pct", allow_zero=False, hi=100) / 100
    def cap(n_printers, h_day):
        jobs_week = n_printers * h_day * 7 * util / avg_h
        return {"printers": int(n_printers), "hours_per_day": h_day,
                "jobs_per_week": _r(jobs_week, 1), "jobs_per_month": _r(jobs_week * 52 / 12, 1),
                "filament_kg_per_month": _r(jobs_week * 52 / 12 * avg_g / 1000, 2)}
    return {"assumptions": {"avg_job_hours": avg_h, "avg_job_grams": avg_g, "utilization_pct": util * 100},
            "now": cap(printers, hours_day),
            "plus_one_printer": cap(printers + 1, hours_day),
            "plus_4h_per_day": cap(printers, min(24, hours_day + 4)),
            "note": "Capacity ceiling, not demand. Utilization below 100% covers failures, swaps, idle gaps."}

TOOLS = {
    "schedule_queue": (schedule_queue, "Assign up to 200 print units across up to 50 printers; finish times, late jobs, utilization."),
    "material_plan": (material_plan, "Check spool stock (material+color) against the queue; shortfalls, spools to order, days of cover."),
    "capacity_whatif": (capacity_whatif, "Jobs/week now vs +1 printer vs +4 print-hours/day."),
}

def call_tool(name, args):
    if name not in TOOLS:
        raise ValueError(f"unknown tool {name!r}; choose from {sorted(TOOLS)}")
    if not isinstance(args, dict):
        raise ValueError("arguments must be a JSON object")
    return TOOLS[name][0](args)
