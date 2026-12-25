"""Seller Math Tollbooth — pure-math transforms only.
No scraping, no network, no PII needed. This code keeps no copy of inputs;
the hosting platform's run records/datasets/logs may retain them per its
own retention rules, so callers should send IDs and numbers only.
Built with AI assistance; every result shows its math and rate date.
Rates are estimates from published pages as of RATES_AS_OF; verify in your account.
Not tax/financial advice.
"""
import math, re
from datetime import date
RATES_AS_OF = "2026-12-24"
NOTE = "Estimate from published rates; verify in your account. Not tax/financial advice."
CHANNELS = {  # transaction %, processing %, processing fixed, listing fixed
 "etsy":  {"transaction_pct":6.5,"processing_pct":3.0,"processing_fixed":0.25,"listing_fixed":0.20},
 # eBay: most categories 13.6% up to $7,500/item, 2.35% above; per-order
 # $0.30 (order <=$10) / $0.40 (>$10) — applied dynamically below, so
 # processing_fixed here is only the >$10 default used by price solvers.
 "ebay":  {"transaction_pct":13.6,"processing_pct":0.0,"processing_fixed":0.40,"listing_fixed":0.0},
 # Gumroad direct: 10% + $0.50 platform, plus card 2.9% + $0.30;
 # processing_fixed 0.80 = 0.50 platform fixed + 0.30 card fixed.
 "gumroad_direct": {"transaction_pct":10.0,"processing_pct":2.9,"processing_fixed":0.80,"listing_fixed":0.0},
 "gumroad_discover": {"transaction_pct":30.0,"processing_pct":0.0,"processing_fixed":0.0,"listing_fixed":0.0},
}
def _num(v,name,lo=0.0,hi=1e7):
    if isinstance(v,bool) or not isinstance(v,(int,float)): raise ValueError(f"{name} must be a number")
    if not math.isfinite(v) or v<lo or v>hi: raise ValueError(f"{name} out of range {lo}..{hi}")
    return float(v)
def _r(x): return round(x+1e-9,2)
def _clean(v,cap=64):
    """Echo-safe id/label: stringify scalars only, strip control chars, cap."""
    if isinstance(v,(dict,list)): v="?"
    return re.sub(r"[\x00-\x1f\x7f]","",str(v))[:cap]
def _note():
    try: age=(date.today()-date.fromisoformat(RATES_AS_OF)).days
    except Exception: age=0
    return NOTE+(f" WARNING: fee rates are {age} days old; re-verify before relying." if age>90 else "")

def _channel(channel):
    return channel.strip().lower() if isinstance(channel,str) else channel
def marketplace_profit(channel="etsy", price=0, shipping_charged=0, item_cost=0, shipping_cost=0,
                       offsite_ads_pct=0, custom=None):
    price=_num(price,"price"); ship=_num(shipping_charged,"shipping_charged")
    ic=_num(item_cost,"item_cost"); sc=_num(shipping_cost,"shipping_cost")
    oa=_num(offsite_ads_pct,"offsite_ads_pct",0,100); channel=_channel(channel)
    if oa and channel!="etsy" and custom is None:
        raise ValueError("offsite_ads_pct applies to Etsy only; remove it or use channel=etsy")
    if custom is not None:
        if not isinstance(custom,dict): raise ValueError("custom must be an object of fee rates")
        unknown=set(custom)-{"transaction_pct","processing_pct","processing_fixed","listing_fixed"}
        if unknown: raise ValueError(f"unknown custom rate fields {sorted(unknown)}")
        r={k:_num(custom.get(k,0),k,0,100 if k.endswith("_pct") else 1e4) for k in
           ("transaction_pct","processing_pct","processing_fixed","listing_fixed")}
        ch="custom"
    elif channel in CHANNELS: r=CHANNELS[channel]; ch=channel
    else: raise ValueError(f"unknown channel {channel!r}; use {sorted(CHANNELS)} or custom rates")
    gross=price+ship
    if ch=="ebay":
        # Tiered final-value fee + per-order fee by order size.
        txn=min(gross,7500)*13.6/100+max(gross-7500,0)*2.35/100
        per_order=0.30 if gross<=10 else 0.40
        fees={"transaction":_r(txn),
              "processing":_r(per_order) if gross else 0.0,
              "listing":0.0,
              "offsite_ads":_r(min(gross*oa/100,100.0)) if oa else 0.0}
    else:
        fees={"transaction":_r(gross*r["transaction_pct"]/100),
              "processing":_r(gross*r["processing_pct"]/100+r["processing_fixed"]) if gross else 0.0,
              "listing":_r(r["listing_fixed"]),
              "offsite_ads":_r(min(gross*oa/100,100.0)) if oa else 0.0}
    total=_r(sum(fees.values())); net=_r(gross-total-ic-sc)
    return {"channel":ch,"gross":_r(gross),"fees":fees,"total_fees":total,
            "item_cost":_r(ic),"shipping_cost":_r(sc),"net":net,
            "margin_pct":_r(net/gross*100) if gross else 0.0,
            "fee_rates_as_of":RATES_AS_OF,"note":_note()}

def _lowest_price_for_margin(channel,ship,ic,sc,oa,target_pct,hi):
    """Lowest cent price whose checked margin >= target (binary search;
    margin is monotonic in price). hi must already satisfy target."""
    lo=0
    hi_c=int(round(hi*100))
    bumps=0
    while marketplace_profit(channel,hi_c/100,ship,ic,sc,oa)["margin_pct"]<target_pct-0.005 and bumps<100000:
        hi_c+=1; bumps+=1  # cent-rounding of fees can leave algebra price a hair under
    while lo<hi_c:
        mid=(lo+hi_c)//2
        if marketplace_profit(channel,mid/100,ship,ic,sc,oa)["margin_pct"]>=target_pct-0.005: hi_c=mid
        else: lo=mid+1
    # eBay per-order fee jumps $0.30->$0.40 above $10 gross: margin dips
    # there, so a cheaper price at/under $10 may also meet target.
    if channel=="ebay":
        boundary=int(round((10-ship)*100))
        if 0<=boundary<hi_c and marketplace_profit(channel,boundary/100,ship,ic,sc,oa)["margin_pct"]>=target_pct-0.005:
            lo2,hi2=0,boundary
            while lo2<hi2:
                mid=(lo2+hi2)//2
                if marketplace_profit(channel,mid/100,ship,ic,sc,oa)["margin_pct"]>=target_pct-0.005: hi2=mid
                else: lo2=mid+1
            return hi2/100
    return hi_c/100

def required_price(channel="etsy", item_cost=0, shipping_cost=0, shipping_charged=0,
                   target_margin_pct=30, offsite_ads_pct=0):
    ic=_num(item_cost,"item_cost"); sc=_num(shipping_cost,"shipping_cost")
    ship=_num(shipping_charged,"shipping_charged"); tm=_num(target_margin_pct,"target_margin_pct",0,95)
    oa=_num(offsite_ads_pct,"offsite_ads_pct",0,100)
    channel=_channel(channel)
    if channel not in CHANNELS: raise ValueError(f"unknown channel {channel!r}")
    r=CHANNELS[channel]; pct=(r["transaction_pct"]+r["processing_pct"]+oa)/100
    # net = gross*(1-pct) - fixed - ic - sc ; want net = gross*tm/100
    denom=(1-pct-tm/100)
    if denom<=0.01: raise ValueError("target margin unreachable at these fee rates")
    gross=(r["processing_fixed"]+r["listing_fixed"]+ic+sc)/denom
    price=max(math.ceil((gross-ship)*100-1e-9)/100,0)  # ceil to cent: rounding down breaks the margin
    price=_lowest_price_for_margin(channel,ship,ic,sc,oa,tm,price)
    check=marketplace_profit(channel,price,ship,ic,sc,oa)
    return {"channel":channel,"required_price":_r(price),"gross_at_price":_r(price+ship),
            "target_margin_pct":tm,"check":check,"fee_rates_as_of":RATES_AS_OF,"note":_note()}

def dim_weight(length_in=0,width_in=0,height_in=0,actual_lb=0,divisor=139):
    L=_num(length_in,"length_in",0,1000); W=_num(width_in,"width_in",0,1000)
    H=_num(height_in,"height_in",0,1000); a=_num(actual_lb,"actual_lb",0,10000)
    d=_num(divisor,"divisor",1,10000)
    dim=L*W*H/d; bill=max(dim,a)
    return {"dim_lb":_r(dim),"actual_lb":_r(a),"billable_lb":_r(bill),
            "billable_rounded_up_lb":math.ceil(bill) if bill else 0,
            "winner":"dim" if dim>a else "actual","divisor":d,
            "math":f"{L}x{W}x{H}/{d} = {dim:.2f} lb DIM vs {a} lb actual","note":_note()}

def print_cost(grams=0,filament_per_kg=20,print_hours=0,machine_per_hour=0.50,
               labor_minutes=0,labor_per_hour=0,failure_pct=10,packaging=0):
    g=_num(grams,"grams",0,1e6); fk=_num(filament_per_kg,"filament_per_kg")
    h=_num(print_hours,"print_hours",0,1e5); mh=_num(machine_per_hour,"machine_per_hour")
    lm=_num(labor_minutes,"labor_minutes",0,1e5); lh=_num(labor_per_hour,"labor_per_hour")
    fp=_num(failure_pct,"failure_pct",0,99); pk=_num(packaging,"packaging")
    material=g/1000*fk; machine=h*mh; labor=lm/60*lh
    sub=material+machine+labor; fail=sub*fp/(100-fp) if fp else 0
    return {"material":_r(material),"machine":_r(machine),"labor":_r(labor),
            "failure_allowance":_r(fail),"packaging":_r(pk),
            "true_cost":_r(sub+fail+pk),"note":_note()}

def title_cleanup(title="",max_len=140):
    if not isinstance(title,str) or len(title)>2000: raise ValueError("title must be string <=2000 chars")
    ml=int(_num(max_len,"max_len",10,1000))
    words=title.split(); seen=set(); kept=[]; dupes=[]
    for w in words:
        k=re.sub(r"[^a-z0-9]","",w.lower())
        if k and k in seen: dupes.append(w); continue
        seen.add(k); kept.append(w)
    cleaned=" ".join(kept)
    cut=cleaned[:ml]
    if len(cleaned)>ml and " " in cut: cut=cut.rsplit(" ",1)[0]  # never end mid-word
    return {"original_len":len(title),"cleaned":cut,"truncated":len(cleaned)>ml,
            "cleaned_len":len(cut),
            "over_by":max(len(cleaned)-ml,0),"duplicate_words_removed":dupes,"note":_note()}

LISTING_FIELDS={"id","title","tags","photos","price","views_30d","sales_30d","age_days"}
def listing_health(listings):
    """Batch score listing records the caller supplies. No fetching/scraping.
    One bad record returns an error row; the rest still score. Raises only
    if every record is bad (so a paid call that delivered nothing is free)."""
    if not isinstance(listings,list) or not (1<=len(listings)<=100):
        raise ValueError("listings must be a list of 1..100 records")
    out=[]; ignored=set()
    for i,l in enumerate(listings):
        try:
            if not isinstance(l,dict): raise ValueError(f"listings[{i}] must be an object")
            ignored|=set(l)-LISTING_FIELDS
            title=l.get("title","")
            if not isinstance(title,str): raise ValueError(f"listings[{i}].title must be a string")
            title=title[:2000]; tags=l.get("tags",[])
            if not isinstance(tags,list) or len(tags)>100 or not all(isinstance(t,str) and len(t)<=100 for t in tags):
                raise ValueError(f"listings[{i}].tags must be a list of <=100 strings, each <=100 chars")
            photos=_num(l.get("photos",0),"photos",0,100)
            if photos!=int(photos): raise ValueError(f"listings[{i}].photos must be a whole number")
            photos=int(photos)
            price=_num(l.get("price",0),"price"); views=_num(l.get("views_30d",0),"views_30d",0,1e9)
            sales=_num(l.get("sales_30d",0),"sales_30d",0,1e9); age=_num(l.get("age_days",0),"age_days",0,1e5)
            score=100; flags=[]
            if len(title)<40: score-=15; flags.append("title_short")
            if len(title)>140: score-=10; flags.append("title_over_140")
            if len(tags)<13: score-=15; flags.append(f"tags_{len(tags)}_of_13")
            if len(tags)>13: score-=5; flags.append(f"tags_{len(tags)}_over_13_max")
            if photos<5: score-=15; flags.append(f"photos_{photos}_under_5")
            if price<=0: score-=20; flags.append("no_price")
            conv=(sales/views*100) if views else 0
            if age>=60 and views<50: flags.append("stale_low_views"); score-=10
            if views>=200 and sales==0: flags.append("traffic_no_sales_check_price_photos"); score-=10
            verdict=("fix" if score<60 else "reprice_or_refresh" if flags else "leave")
            if age>=180 and views<20 and sales==0: verdict="retire_candidate"
            out.append({"index":i,"id":_clean(l.get("id",i)),"ok":True,"score":max(score,0),
                        "flags":flags,"conversion_pct":_r(conv),"verdict":verdict})
        except ValueError as e:
            out.append({"index":i,"id":_clean(l.get("id",i)) if isinstance(l,dict) else str(i),
                        "ok":False,"error":str(e)})
    ok=[x for x in out if x["ok"]]
    if not ok: raise ValueError(f"all {len(out)} listings invalid; first error: {out[0]['error']}")
    flag_counts={}
    for x in ok:
        for f in x["flags"]: flag_counts[f]=flag_counts.get(f,0)+1
    return {"count":len(out),"ok_count":len(ok),"error_count":len(out)-len(ok),
            "avg_score":_r(sum(x["score"] for x in ok)/len(ok)),"flag_counts":flag_counts,
            "ignored_fields":sorted(ignored)[:20],"results":out,
            "verdict_counts":{v:sum(1 for x in ok if x["verdict"]==v) for v in
                              ("leave","reprice_or_refresh","fix","retire_candidate")},"note":_note()}

ROW_FIELDS={"id","price","shipping_charged","item_cost","shipping_cost","offsite_ads_pct",
 "length_in","width_in","height_in","actual_lb","billed_lb","rate_per_lb","label_id","divisor"}
def batch_audit(rows, channel="etsy", divisor=139):
    """Audit up to 100 order/shipment rows caller supplies. Flags DIM + duplicates.
    Row: id, price, shipping_charged, item_cost, shipping_cost,
         length_in,width_in,height_in,actual_lb, billed_lb(optional), label_id(optional)
    Recoverable estimate = only when billed_lb > billable and rate_per_lb given per row.
    One bad row returns an error row; totals cover ok rows only. Raises only
    if every row is bad (so a paid call that delivered nothing is free)."""
    if not isinstance(rows,list) or not (1<=len(rows)<=100):
        raise ValueError("rows must be a list of 1..100 records")
    if channel not in CHANNELS: raise ValueError(f"unknown channel {channel!r}; use {sorted(CHANNELS)}")
    seen_labels={}; out=[]; ignored=set(); tot_net=0; tot_rec=0; dim_flags=0; dup_flags=0
    for i,row in enumerate(rows):
        try:
            if not isinstance(row,dict): raise ValueError(f"rows[{i}] must be an object")
            ignored|=set(row)-ROW_FIELDS
            if "price" not in row: raise ValueError(f"rows[{i}].price is required (use 0 for a free order)")
            p=marketplace_profit(channel,row.get("price",0),row.get("shipping_charged",0),
                                 row.get("item_cost",0),row.get("shipping_cost",0),
                                 row.get("offsite_ads_pct",0))
            d=dim_weight(row.get("length_in",0),row.get("width_in",0),row.get("height_in",0),
                         row.get("actual_lb",0),row.get("divisor",divisor))
            flags=[]; rec=0.0
            billed=row.get("billed_lb")
            if billed is not None:
                billed=_num(billed,"billed_lb",0,10000)
                if billed>0 and d["billable_lb"]==0:
                    flags.append("missing_weight_data_cannot_judge_billed")
                elif billed>d["billable_rounded_up_lb"]:
                    flags.append("billed_over_billable"); dim_flags+=1
                    rate=_num(row.get("rate_per_lb",0),"rate_per_lb")
                    rec=_r((billed-d["billable_rounded_up_lb"])*rate)
            elif d["winner"]=="dim":
                flags.append("dim_weight_wins_check_billed_weight"); dim_flags+=1
            lab=row.get("label_id")
            if lab is not None and str(lab)!="":
                key=str(lab)[:512]
                if key in seen_labels: flags.append(f"duplicate_label_of_row_{seen_labels[key]}"); dup_flags+=1
                else: seen_labels[key]=i
            if p["net"]<0: flags.append("negative_net")
            tot_net+=p["net"]; tot_rec+=rec
            out.append({"index":i,"id":_clean(row.get("id",i)),"ok":True,"net":p["net"],
                        "margin_pct":p["margin_pct"],"dim_lb":d["dim_lb"],
                        "billable_lb":d["billable_lb"],"flags":flags,
                        "recoverable_estimate":rec})
        except ValueError as e:
            out.append({"index":i,"id":_clean(row.get("id",i)) if isinstance(row,dict) else str(i),
                        "ok":False,"error":str(e)})
    ok=[x for x in out if x["ok"]]
    if not ok: raise ValueError(f"all {len(out)} rows invalid; first error: {out[0]['error']}")
    return {"count":len(out),"ok_count":len(ok),"error_count":len(out)-len(ok),
            "channel":channel,"total_net":_r(tot_net),
            "avg_net":_r(tot_net/len(ok)),
            "negative_net_count":sum(1 for x in ok if x["net"]<0),
            "dim_flag_count":dim_flags,"duplicate_label_count":dup_flags,
            "recoverable_estimate_total":_r(tot_rec),
            "ignored_fields":sorted(ignored)[:20],"results":out,
            "fee_rates_as_of":RATES_AS_OF,"note":_note()}

def fee_compare(price=0, shipping_charged=0, item_cost=0, shipping_cost=0, channels=None):
    """Same sale priced on every channel, ranked best-net first.
    Answers 'where does this item keep the most?' in one call."""
    chans = list(CHANNELS) if channels is None else list(dict.fromkeys(channels)) if isinstance(channels,list) else channels
    if not isinstance(chans,list) or not (1<=len(chans)<=len(CHANNELS)):
        raise ValueError(f"channels must be a list of 1..{len(CHANNELS)} channel names")
    rows=[]
    for ch in chans:
        ch=_channel(ch)
        if ch not in CHANNELS: raise ValueError(f"unknown channel {ch!r}; use {sorted(CHANNELS)}")
        r=marketplace_profit(ch,price,shipping_charged,item_cost,shipping_cost)
        rows.append({"channel":ch,"net":r["net"],"total_fees":r["total_fees"],
                     "margin_pct":r["margin_pct"],"fees":r["fees"]})
    rows.sort(key=lambda x: x["net"], reverse=True)
    return {"ranked":rows,"best_channel":rows[0]["channel"],
            "worst_channel":rows[-1]["channel"],
            "spread_best_minus_worst":_r(rows[0]["net"]-rows[-1]["net"]),
            "fee_rates_as_of":RATES_AS_OF,"note":_note()}

def break_even(net_per_unit=0, fixed_monthly_cost=0, target_monthly_profit=0):
    """Units/month needed to cover fixed costs (+ optional profit target)."""
    npu=_num(net_per_unit,"net_per_unit",-1e7,1e7)
    fixed=_num(fixed_monthly_cost,"fixed_monthly_cost")
    target=_num(target_monthly_profit,"target_monthly_profit")
    if npu<=0: raise ValueError("net_per_unit must be > 0; at a loss no volume breaks even")
    if fixed+target<=0: raise ValueError("fixed_monthly_cost and/or target_monthly_profit must be > 0; nothing to break even against")
    units=math.ceil((fixed+target)/npu) if (fixed+target)>0 else 0
    return {"net_per_unit":_r(npu),"fixed_monthly_cost":_r(fixed),
            "target_monthly_profit":_r(target),"units_needed":units,
            "units_per_day_30d":_r(units/30),
            "profit_at_units":_r(units*npu-fixed),
            "note":_note()}

def discount_guardrail(channel="etsy", price=0, shipping_charged=0, item_cost=0,
                       shipping_cost=0, min_margin_pct=10, proposed_discount_pct=None):
    """Deepest discount on the item price (shipping unchanged) that still
    holds a margin floor, plus a verdict on a proposed discount if given.
    Stops a sale event from quietly selling below the floor."""
    price=_num(price,"price"); ship=_num(shipping_charged,"shipping_charged")
    ic=_num(item_cost,"item_cost"); sc=_num(shipping_cost,"shipping_cost")
    floor=_num(min_margin_pct,"min_margin_pct",0,95)
    if price<=0: raise ValueError("price must be > 0")
    channel=_channel(channel)
    if channel not in CHANNELS: raise ValueError(f"unknown channel {channel!r}")
    r=CHANNELS[channel]; pct=(r["transaction_pct"]+r["processing_pct"])/100
    denom=(1-pct-floor/100)
    if denom<=0.01: raise ValueError("margin floor unreachable at these fee rates")
    gross_needed=(r["processing_fixed"]+r["listing_fixed"]+ic+sc)/denom
    price_needed=max(math.ceil((gross_needed-ship)*100-1e-9)/100,0)  # ceil: floor must hold at a real cent price
    price_needed=_lowest_price_for_margin(channel,ship,ic,sc,0,floor,price_needed)
    max_disc=(price-price_needed)/price*100
    out={"channel":channel,"price":_r(price),"min_margin_pct":floor,
         "lowest_price_at_floor":_r(price_needed),
         "max_discount_pct":_r(max(max_disc,0.0)),
         "already_below_floor":max_disc<0,
         "check_at_lowest_price":marketplace_profit(channel,price_needed,ship,ic,sc),
         "fee_rates_as_of":RATES_AS_OF,"note":_note()}
    if proposed_discount_pct is not None:
        pd=_num(proposed_discount_pct,"proposed_discount_pct",0,100)
        sale_price=_r(price*(1-pd/100))
        chk=marketplace_profit(channel,sale_price,ship,ic,sc)
        out["proposed"]={"discount_pct":pd,"sale_price":sale_price,
                         "margin_pct":chk["margin_pct"],"net":chk["net"],
                         "holds_floor":chk["margin_pct"]>=floor-0.05}
    return out

TOOLS={
 "marketplace_profit":(marketplace_profit,"Net + fee breakdown for one sale (etsy/ebay/gumroad/custom)."),
 "required_price":(required_price,"Price needed to hit a target margin after fees."),
 "dim_weight":(dim_weight,"Dimensional vs actual billable weight."),
 "print_cost":(print_cost,"True 3D-print cost incl. failure allowance."),
 "title_cleanup":(title_cleanup,"Dedupe/length-check a listing title."),
 "listing_health":(listing_health,"Batch-score up to 100 listings: fix/reprice/retire/leave."),
 "batch_audit":(batch_audit,"Batch-audit up to 100 orders: net, DIM flags, duplicate labels."),
 "fee_compare":(fee_compare,"Same sale on Etsy/eBay/Gumroad ranked by net kept."),
 "break_even":(break_even,"Units/month to cover fixed costs plus a profit target."),
 "discount_guardrail":(discount_guardrail,"Deepest sale discount that still holds a margin floor."),
}
def call_tool(name,args):
    if name not in TOOLS: raise ValueError(f"unknown tool {name!r}")
    if not isinstance(args,dict): raise ValueError("args must be an object")
    fn=TOOLS[name][0]
    try:
        if name in ("listing_health",): return fn(args.get("listings"))
        if name in ("batch_audit",): return fn(args.get("rows"),args.get("channel","etsy"),args.get("divisor",139))
        return fn(**args)
    except TypeError as e:
        import inspect
        valid=sorted(inspect.signature(fn).parameters)
        raise ValueError(f"bad arguments for {name}: {e}. Valid fields: {valid}") from e

# ---------------- v0.5 consistent-use wedge (Dec 24, 2026) ----------------
# Stateless by design: no accounts, no stored profiles, no scraping, no PII.
# Repeat use comes from (1) CSV paste instead of hand-built JSON,
# (2) a caller-owned profile echoed back as a saveable next-run template
# (Apify Task / MCP prompt), (3) dollar-ranked alerts + claim evidence,
# (4) week-over-week delta from a summary the caller pastes back.
# We store nothing; the caller's saved Task/template is the memory.
import csv as _csv, io as _io, hashlib as _hashlib, json as _json
VERSION = "0.7.0"
_PII_COLS = {"name","buyer","buyer_name","customer","customer_name","address",
 "street","city","state","zip","zipcode","postal_code","email","phone",
 "telephone","recipient","ship_to","tracking_number"}
_ALIASES = {"order_id":"id","sku":"id","sale_price":"price","item_price":"price",
 "shipping":"shipping_charged","ship_charged":"shipping_charged",
 "cost":"item_cost","cogs":"item_cost","label_cost":"shipping_cost",
 "postage":"shipping_cost","length":"length_in","width":"width_in",
 "height":"height_in","weight_lb":"actual_lb","weight":"actual_lb",
 "billed_weight_lb":"billed_lb","billed_weight":"billed_lb",
 "per_lb":"rate_per_lb","label":"label_id","views":"views_30d",
 "sales":"sales_30d","age":"age_days","photo_count":"photos"}
_PII_TOKENS={"name","email","phone","telephone","address","street","city",
 "state","zip","zipcode","postal","recipient","buyer","customer","tracking",
 "ship_to","ssn","passport"}
def _is_pii(key):
    return key in _PII_COLS or bool(set(key.split("_")) & _PII_TOKENS) or "address" in key
def _csv_number(val, eu=False):
    v=val.strip().replace("$","").replace("£","").replace("€","").replace("%","")
    v=re.sub(r"(?i)\s*(usd|gbp|eur)$","",v).strip()
    neg=v.startswith("(") and v.endswith(")")
    if neg: v=v[1:-1].strip()
    if eu:
        # Semicolon-delimited = EU Excel: dot=thousands, comma=decimal.
        # 1.234,56 -> 1234.56 ; 12,99 -> 12.99 ; 1.234 -> 1234
        if re.fullmatch(r"-?\d{1,3}(\.\d{3})+(,\d+)?",v): v=v.replace(".","").replace(",",".")
        elif re.fullmatch(r"-?\d+,\d+",v): v=v.replace(",",".")
        # plain 12.99 / 20 fall through unchanged
    elif "," in v and "." not in v and re.fullmatch(r"-?\d+,\d{1,2}",v):
        v=v.replace(",",".")  # lone comma decimal (12,50)
    else: v=v.replace(",","")  # US thousands 1,234.56
    n=float(v)
    return -n if neg else n
def _parse_csv(csv_text, allowed):
    if not isinstance(csv_text,str) or len(csv_text)>200_000:
        raise ValueError("csv_text must be a string <=200000 chars")
    text=csv_text.strip().lstrip("\ufeff")
    if not text: raise ValueError("csv_text is empty")
    first=text.splitlines()[0]
    delim=max([",",";","\t"], key=lambda d: first.count(d))  # EU Excel uses ;
    try: raw_rows=list(_csv.reader(_io.StringIO(text), delimiter=delim))
    except _csv.Error as e: raise ValueError(f"csv_text could not be parsed ({e}); check quoting/field sizes") from e
    header, data = raw_rows[0], raw_rows[1:]
    data=[r for r in data if any(str(c).strip() for c in r)]  # skip blank rows
    if not data: raise ValueError("csv_text has a header but no data rows")
    if len(data)>100: raise ValueError("csv_text max 100 data rows per call; split the file")
    keys=[]
    for h in header:
        key=re.sub(r"[^a-z0-9]+","_",str(h).strip().lower()).strip("_")
        keys.append(key)
    if not any(k for k in keys): raise ValueError("csv_text header row is empty")
    seen={}
    for k in keys:  # two columns mapping to one field must not silently pick a winner
        if not k or _is_pii(k): continue
        mapped=_ALIASES.get(k,k)
        if mapped not in allowed: continue
        if mapped in seen: raise ValueError(
            f"csv_text columns {seen[mapped]!r} and {k!r} both map to {mapped!r}; keep only one of them")
        seen[mapped]=k
    out=[]; dropped=set(); ignored=set()
    for raw in data:
        if len(raw)>len(keys): ignored.add("extra_columns_beyond_header")
        rec={}
        for key,v in zip(keys,raw):
            if not key: continue
            if _is_pii(key): dropped.add(key); continue  # values never echoed
            key=_ALIASES.get(key,key)
            if key not in allowed: ignored.add(key); continue
            if key in rec: continue  # duplicate/aliased column: first wins
            if v is None or str(v).strip()=="": continue
            val=str(v).strip()
            if key=="tags": rec[key]=[t.strip() for t in re.split(r"[;|]",val) if t.strip()][:100]
            elif key in ("id","label_id","title"): rec[key]=val[:2000]
            else:
                try: rec[key]=_csv_number(val, eu=(delim==";"))
                except ValueError: rec[key]=val  # per-row error isolation names it
        out.append(rec)
    return out, sorted(dropped), sorted(ignored)
_PROFILE_FIELDS={"channel","divisor","rate_per_lb","offsite_ads_pct",
 "margin_floor_pct","alert_recoverable_min","label"}
def _profile(profile):
    if profile is None: return {}
    if not isinstance(profile,dict): raise ValueError("profile must be an object")
    unknown=set(profile)-_PROFILE_FIELDS
    if unknown: raise ValueError(f"unknown profile fields {sorted(unknown)}; valid {sorted(_PROFILE_FIELDS)}")
    p={}
    if "channel" in profile:
        profile={**profile,"channel":_channel(profile["channel"])}
        if profile["channel"] not in CHANNELS: raise ValueError(f"profile.channel unknown; use {sorted(CHANNELS)}")
        p["channel"]=profile["channel"]
    for k,lo,hi in (("divisor",1,10000),("rate_per_lb",0,1e4),
                    ("offsite_ads_pct",0,100),("margin_floor_pct",0,95),
                    ("alert_recoverable_min",0,1e6)):
        if k in profile: p[k]=_num(profile[k],f"profile.{k}",lo,hi)
    if "label" in profile: p["label"]=_clean(profile["label"],64)
    return p
def _prev(previous_summary, fields):
    if previous_summary is None: return None
    if not isinstance(previous_summary,dict):
        raise ValueError("previous_summary must be the summary_for_next_run object from your last run")
    return {k:_num(previous_summary[k],f"previous_summary.{k}",-1e9,1e9)
            for k in fields if k in previous_summary and k!="fee_rates_as_of"}
def _fingerprint(obj):
    return _hashlib.sha256(_json.dumps(obj,sort_keys=True,default=str).encode()).hexdigest()[:16]

_batch_audit_v04=batch_audit
def batch_audit(rows=None, channel=None, divisor=139, profile=None,
                previous_summary=None, csv_text=None):
    """Weekly seller audit. rows[] OR csv_text (<=100). Optional profile
    {channel,divisor,rate_per_lb,offsite_ads_pct,margin_floor_pct,
    alert_recoverable_min,label} supplies defaults and is echoed back in
    next_run_template to save as an Apify Task / agent prompt. Optional
    previous_summary (last run's summary_for_next_run) adds week-over-week
    delta. Nothing is stored server-side; send IDs/numbers only."""
    p=_profile(profile)
    channel=_channel(channel) if channel is not None else p.get("channel","etsy"); divisor=p.get("divisor",divisor)
    dropped=[]; csv_ignored=[]
    if csv_text is not None:
        if rows: raise ValueError("send rows or csv_text, not both")
        rows,dropped,csv_ignored=_parse_csv(csv_text,ROW_FIELDS)
    if isinstance(rows,list):
        rows=[({**{k:p[k] for k in ("rate_per_lb","offsite_ads_pct") if k in p},**r}
               if isinstance(r,dict) else r) for r in rows]
    r=_batch_audit_v04(rows,channel,divisor)
    floor=p.get("margin_floor_pct"); rec_min=p.get("alert_recoverable_min",1.0)
    alerts=[]; claim=[]
    src=rows if isinstance(rows,list) else []
    for x in r["results"]:
        if not x["ok"]: continue
        i=x["index"]; raw=src[i] if i<len(src) and isinstance(src[i],dict) else {}
        if "billed_over_billable" in x["flags"] and x["recoverable_estimate"]>=rec_min:
            alerts.append({"severity":"high","type":"recoverable_overbill","row_id":x["id"],
              "dollars_at_stake":x["recoverable_estimate"],
              "action":"File a carrier/label-provider adjustment with the claim_evidence line."})
            claim.append(f"Row {x['id']}: billed {raw.get('billed_lb')} lb vs billable "
              f"{x['billable_lb']} lb (DIM {x['dim_lb']} lb, divisor {raw.get('divisor',divisor)}); "
              f"recoverable est. ${x['recoverable_estimate']:.2f} at ${raw.get('rate_per_lb',0)}/lb. Estimate, not a guarantee.")
        if any(f.startswith("duplicate_label") for f in x["flags"]):
            alerts.append({"severity":"high","type":"duplicate_label","row_id":x["id"],
              "dollars_at_stake":_r(raw.get("shipping_cost",0) if isinstance(raw.get("shipping_cost",0),(int,float)) else 0),
              "action":"Check for a double-bought label; void/refund the unused one if eligible."})
        if x["net"]<0:
            alerts.append({"severity":"high","type":"negative_net","row_id":x["id"],
              "dollars_at_stake":_r(abs(x["net"])),
              "action":"This order lost money after fees/costs; reprice, raise shipping, or cut cost."})
        elif floor is not None and x["margin_pct"]<floor:
            alerts.append({"severity":"medium","type":"below_margin_floor","row_id":x["id"],
              "dollars_at_stake":0.0,
              "action":f"Margin {x['margin_pct']}% is under your {floor}% floor; see discount_guardrail/required_price."})
        if "dim_weight_wins_check_billed_weight" in x["flags"]:
            alerts.append({"severity":"medium","type":"dim_weight_wins","row_id":x["id"],
              "dollars_at_stake":0.0,
              "action":"DIM beats actual weight; add billed_lb + rate_per_lb next run to price any overbill."})
    alerts.sort(key=lambda a:(-a["dollars_at_stake"],a["type"]))
    summary={"count":r["count"],"ok_count":r["ok_count"],"total_net":r["total_net"],
      "avg_net":r["avg_net"],"negative_net_count":r["negative_net_count"],
      "dim_flag_count":r["dim_flag_count"],"duplicate_label_count":r["duplicate_label_count"],
      "recoverable_estimate_total":r["recoverable_estimate_total"],
      "fee_rates_as_of":RATES_AS_OF}
    prev=_prev(previous_summary,tuple(summary))
    r.update({"version":VERSION,"profile":p,"alerts":alerts[:50],
      "claim_evidence":claim,"summary_for_next_run":summary,
      "pii_columns_dropped":dropped,
      "ignored_fields":sorted(set(r["ignored_fields"])|set(csv_ignored))[:20],
      "run_fingerprint":_fingerprint({"rows":src,"profile":p,"channel":channel}),
      "action_summary":(f"{len(alerts)} alert(s); ${r['recoverable_estimate_total']:.2f} "
        f"recoverable est.; {r['negative_net_count']} negative-net row(s); "
        f"total net ${r['total_net']:.2f} over {r['ok_count']} ok row(s)."),
      "next_run_template":{"tool":"batch_audit","args":{"channel":channel,
        "profile":p,"previous_summary":summary,
        "csv_text":"<paste next week's CSV here, same columns>"}},
      "weekly_habit_tip":"Save next_run_template as an Apify Task (or agent prompt), "
        "schedule it weekly, paste fresh rows + keep previous_summary for the delta."})
    if prev:
        r["delta_vs_previous"]={k:_r(summary[k]-prev[k]) for k in prev
                                if k in summary and isinstance(summary[k],(int,float))}
    return r

_listing_health_v04=listing_health
def listing_health(listings=None, previous_summary=None, csv_text=None):
    """Weekly listing triage. listings[] OR csv_text (tags separated by ;).
    previous_summary adds delta. Stateless; IDs/titles/numbers only."""
    dropped=[]; csv_ignored=[]
    if csv_text is not None:
        if listings: raise ValueError("send listings or csv_text, not both")
        listings,dropped,csv_ignored=_parse_csv(csv_text,LISTING_FIELDS)
    r=_listing_health_v04(listings)
    alerts=[{"severity":"high" if x["verdict"] in ("fix","retire_candidate") else "medium",
             "type":x["verdict"],"row_id":x["id"],"score":x["score"],"flags":x["flags"],
             "action":{"fix":"Fix flags first (title/tags/photos/price), then re-run next week.",
               "retire_candidate":"No traction in 180+ days; retire or fully relist.",
               "reprice_or_refresh":"Refresh/reprice; traffic or staleness flags present.",
               "leave":"Leave it; re-check next week."}[x["verdict"]]}
            for x in r["results"] if x["ok"] and x["verdict"]!="leave"]
    alerts.sort(key=lambda a:a["score"])
    summary={"count":r["count"],"ok_count":r["ok_count"],"avg_score":r["avg_score"],
             **{f"verdict_{k}":v for k,v in r["verdict_counts"].items()}}
    prev=_prev(previous_summary,tuple(summary))
    r.update({"version":VERSION,"alerts":alerts[:50],"summary_for_next_run":summary,
      "pii_columns_dropped":dropped,
      "ignored_fields":sorted(set(r["ignored_fields"])|set(csv_ignored))[:20],
      "run_fingerprint":_fingerprint({"listings":listings}),
      "next_run_template":{"tool":"listing_health","args":{"previous_summary":summary,
        "csv_text":"<paste next week's CSV here, same columns>"}}})
    if prev:
        r["delta_vs_previous"]={k:_r(summary[k]-prev[k]) for k in prev if k in summary}
    return r

TOOLS["batch_audit"]=(batch_audit,"WEEKLY AUDIT: up to 100 orders (rows or CSV) -> net, DIM overbill + recoverable-$, duplicate labels, dollar-ranked alerts, claim evidence, week-over-week delta, saveable next-run template.")
TOOLS["listing_health"]=(listing_health,"WEEKLY TRIAGE: up to 100 listings (records or CSV) -> fix/reprice/retire/leave, alerts, week-over-week delta, saveable next-run template.")
_orig_call_tool=call_tool
def _is_num(v): return isinstance(v,(int,float)) and not isinstance(v,bool)
def _zero_guard(name,args):
    """Zero-garbage singles must error (uncharged), not charge for $0 math.
    Internal callers (batch free orders, solvers) bypass call_tool, so
    legit zeros there still work."""
    def n(k,d=0): return args[k] if _is_num(args.get(k)) else d
    if name in ("marketplace_profit","fee_compare") and _is_num(args.get("price",0)) \
            and n("price")+n("shipping_charged")<=0:
        raise ValueError("price (plus any shipping_charged) must be > 0; a $0 sale has no profit to calculate")
    if name=="dim_weight":
        dims=[n(k) for k in ("length_in","width_in","height_in")]
        if any(d>0 for d in dims) and not all(d>0 for d in dims):
            raise ValueError("length_in, width_in and height_in must all be > 0 to compute DIM weight")
        if not any(d>0 for d in dims) and n("actual_lb")<=0:
            raise ValueError("give length_in/width_in/height_in (all > 0) and/or actual_lb > 0; all-zero has no weight to calculate")
    if name=="print_cost" and _is_num(args.get("grams",0)) and n("grams")<=0:
        raise ValueError("grams must be > 0; a 0-gram print has no material cost")
    if name=="title_cleanup" and isinstance(args.get("title",""),str) and not args.get("title","").strip():
        raise ValueError("title must be non-empty text to clean up")
def call_tool(name,args):
    if not isinstance(name,str): raise ValueError(f"tool name must be a string, got {type(name).__name__}")
    if name not in TOOLS: raise ValueError(f"unknown tool {name!r}")
    if not isinstance(args,dict): raise ValueError("args must be an object")
    import inspect as _inspect
    _valid=sorted(_inspect.signature(TOOLS[name][0]).parameters)
    _unknown=sorted(set(args)-set(_valid))
    if _unknown: raise ValueError(f"bad arguments for {name}: unknown field(s) {_unknown}. Valid fields: {_valid}")
    _zero_guard(name,args)
    if name in ("batch_audit","listing_health"):
        fn=TOOLS[name][0]
        try: return fn(**args)
        except TypeError as e:
            import inspect
            raise ValueError(f"bad arguments for {name}: {e}. Valid fields: {sorted(inspect.signature(fn).parameters)}") from e
    return _orig_call_tool(name,args)
