"""TagForge — Etsy listing SEO + shop cannibalization audit.

Deterministic, no scraping/network/PII. Caller supplies titles/tags/target
phrases. Rules checked (Etsy Help, Dec 2026): title <=140 chars, guidance
<15 words; up to 13 tags, each <=20 chars, letters/numbers/spaces plus
apostrophe/hyphen not first. Scores are our heuristic, NOT Etsy ranking or
search-volume data. Not affiliated with Etsy.
"""
import re, unicodedata
from collections import Counter, defaultdict

RULES_AS_OF="2026-12-24"
NOTE="Heuristic audit of format/coverage only; no search-volume or ranking data. Not affiliated with Etsy."
STOP={"the","a","an","for","and","with","of","to","in","on","by","your","you","gift","gifts"}
SUBJECTIVE={"perfect","best","amazing","beautiful","stunning","ultimate","incredible","awesome","cute"}

def _clean(s,cap=2000):
    if not isinstance(s,str): raise ValueError("expected string")
    return re.sub(r"[\x00-\x1f\x7f]"," ",s).strip()[:cap]
def _norm(s):
    s=unicodedata.normalize("NFKD",s.lower())
    s="".join(c for c in s if not unicodedata.combining(c))
    return re.sub(r"\s+"," ",re.sub(r"[^a-z0-9' -]"," ",s)).strip(" '-")
def _words(s): return [w for w in _norm(s).replace("-"," ").split() if w]
def _phrases(v,name,cap=50):
    if v is None: return []
    if not isinstance(v,list) or len(v)>cap or not all(isinstance(x,str) and len(x)<=200 for x in v):
        raise ValueError(f"{name} must be list of <= {cap} strings <=200 chars")
    out=[]
    for x in v:
        n=_norm(_clean(x,200))
        if n and n not in out: out.append(n)
    return out

def validate_tag(tag):
    t=_clean(tag,200); issues=[]
    if not t: issues.append("empty")
    if len(t)>20: issues.append(f"over_20_chars_by_{len(t)-20}")
    if t[:1] in ("'","-"): issues.append("starts_with_apostrophe_or_hyphen")
    if re.search(r"[^A-Za-zÀ-ÖØ-öø-ÿ0-9 '\-]",t): issues.append("invalid_characters")
    if t and len(_words(t))==1: issues.append("single_word_tag_wastes_phrase_slot")
    return {"tag":t,"chars":len(t),"valid":not [i for i in issues if not i.startswith("single_word")],
            "issues":issues}

def audit_listing_seo(title="",tags=None,description="",target_keywords=None):
    title=_clean(title); desc=_clean(description,20000)
    if tags is None: tags=[]
    if not isinstance(tags,list) or len(tags)>100 or not all(isinstance(t,str) and len(t)<=200 for t in tags):
        raise ValueError("tags must be list of <=100 strings <=200 chars")
    targets=_phrases(target_keywords,"target_keywords")
    tag_rows=[validate_tag(t) for t in tags]
    norm_tags=[_norm(t) for t in tags if _norm(t)]
    dup_tags=[t for t,c in Counter(norm_tags).items() if c>1]
    words=_words(title); word_counts=Counter(w for w in words if w not in STOP)
    repeated=[w for w,c in word_counts.items() if c>1]
    subjective=sorted(set(words)&SUBJECTIVE)
    hay=" "+_norm(title+" "+" ".join(tags)+" "+desc[:2000])+" "
    covered=[t for t in targets if f" {t} " in hay or t in _norm(title+" "+" ".join(tags))]
    missing=[t for t in targets if t not in covered]
    score=100; flags=[]; fixes=[]
    def hit(points,flag,fix):
        nonlocal score; score-=points; flags.append(flag); fixes.append({"priority":points,"fix":fix})
    if not title: hit(30,"missing_title","Add a title naming the item first.")
    if len(title)>140: hit(20,"title_over_140",f"Cut title by {len(title)-140} characters to Etsy's 140 limit.")
    if len(words)>=15: hit(8,"title_15_plus_words","Etsy guidance is fewer than 15 words; cut filler/repeats.")
    if title and len(title)<40: hit(10,"title_under_40_chars","Add material, size, use, or recipient traits buyers search.")
    if repeated: hit(min(12,4*len(repeated)),"repeated_title_words:"+",".join(repeated[:5]),
                      "Remove repeated title words; spend characters on new traits.")
    if subjective: hit(5,"subjective_words:"+",".join(subjective),
                       "Swap subjective words for searchable traits (size/material/use).")
    if len(tags)<13: hit(2*(13-len(tags)),f"tags_{len(tags)}_of_13",
                          f"Fill {13-len(tags)} empty tag slots with distinct buyer phrases.")
    if len(tags)>13: hit(15,f"tags_{len(tags)}_over_13","Etsy allows 13 tags; keep the 13 most distinct phrases.")
    invalid=[r for r in tag_rows if not r["valid"]]
    if invalid: hit(min(24,8*len(invalid)),f"invalid_tags_{len(invalid)}",
                    "Fix tags over 20 chars / bad characters / leading ' or - : "+", ".join(r['tag'] for r in invalid[:5]))
    single=[r for r in tag_rows if any(i.startswith("single_word") for i in r["issues"])]
    if single: hit(min(10,2*len(single)),f"single_word_tags_{len(single)}",
                   "Expand single-word tags into multi-word buyer phrases (<=20 chars).")
    if dup_tags: hit(min(15,5*len(dup_tags)),"duplicate_tags:"+",".join(dup_tags[:5]),
                     "Replace duplicate tags with phrases covering new searches.")
    if missing: hit(min(20,5*len(missing)),f"target_keywords_missing_{len(missing)}",
                    "Work missing target phrases into title/tags where truthful: "+", ".join(missing[:5]))
    if desc and len(desc)<200: hit(5,"description_under_200_chars",
                                   "Expand description: what it is, size, material, use, shipping.")
    fixes.sort(key=lambda x:-x["priority"])
    return {"score":max(score,0),"grade":"A" if score>=90 else "B" if score>=75 else "C" if score>=60 else "D",
      "title":{"chars":len(title),"words":len(words),"first_60":title[:60],
               "repeated_words":repeated,"subjective_words":subjective},
      "tags":{"count":len(tags),"slots_unused":max(13-len(tags),0),
              "valid_count":sum(r["valid"] for r in tag_rows),"rows":tag_rows,
              "duplicates":dup_tags},
      "target_keywords":{"covered":covered,"missing":missing,
        "coverage_pct":round(100*len(covered)/len(targets),1) if targets else None},
      "flags":flags,"fixes_ranked":fixes,"rules_as_of":RULES_AS_OF,"note":NOTE}

def audit_shop_seo(listings,target_keywords=None):
    """Shop-wide: cannibalization = same exact tag on many listings / same
    title opening competing for one search. Up to 100 listings, per-row errors."""
    if not isinstance(listings,list) or not (1<=len(listings)<=100):
        raise ValueError("listings must be list of 1..100")
    targets=_phrases(target_keywords,"target_keywords",100)
    rows=[]; tag_owners=defaultdict(list); opening_owners=defaultdict(list)
    for i,l in enumerate(listings):
        try:
            if not isinstance(l,dict): raise ValueError("listing must be object")
            lid=re.sub(r"[\x00-\x1f\x7f]","",str(l.get("id",i)))[:64] if not isinstance(l.get("id"),(dict,list)) else str(i)
            r=audit_listing_seo(l.get("title",""),l.get("tags",[]),l.get("description",""),targets)
            rows.append({"index":i,"id":lid,"ok":True,"score":r["score"],"flags":r["flags"],
                         "top_fix":r["fixes_ranked"][0]["fix"] if r["fixes_ranked"] else None})
            for t in {_norm(t) for t in l.get("tags",[]) if isinstance(t,str) and _norm(t)}:
                tag_owners[t].append(lid)
            opening=" ".join(_words(l.get("title",""))[:3])
            if opening: opening_owners[opening].append(lid)
        except ValueError as e:
            rows.append({"index":i,"id":str(i),"ok":False,"error":str(e)})
    ok=[r for r in rows if r["ok"]]
    if not ok: raise ValueError(f"all listings invalid; first: {rows[0]['error']}")
    shared=[{"tag":t,"listing_count":len(ids),"listing_ids":ids[:20]}
            for t,ids in sorted(tag_owners.items(),key=lambda kv:-len(kv[1])) if len(ids)>=3]
    openings=[{"opening":o,"listing_count":len(ids),"listing_ids":ids[:20]}
              for o,ids in sorted(opening_owners.items(),key=lambda kv:-len(kv[1])) if len(ids)>=3]
    flag_counts=Counter(f.split(":")[0] for r in ok for f in r["flags"])
    worst=sorted(ok,key=lambda r:r["score"])[:10]
    return {"count":len(rows),"ok_count":len(ok),"error_count":len(rows)-len(ok),
      "avg_score":round(sum(r["score"] for r in ok)/len(ok),1),
      "shared_tags_3plus_listings":shared[:25],
      "shared_title_openings_3plus":openings[:25],
      "cannibalization_note":"Same exact tag/opening on 3+ listings may split one search across your own listings; differentiate by use/size/recipient. Heuristic, not Etsy ranking data.",
      "flag_counts":dict(flag_counts.most_common()),
      "fix_first_10_worst":worst,"results":rows,"rules_as_of":RULES_AS_OF,"note":NOTE}

def build_tag_set(seed_phrases=None,product="",audiences=None,uses=None,existing_tags=None):
    """Generate up to 13 valid (<=20 char) distinct tags from caller phrases.
    No invented demand: ranking is coverage/diversity only."""
    seeds=_phrases(seed_phrases,"seed_phrases",100)
    aud=_phrases(audiences,"audiences",30); use=_phrases(uses,"uses",30)
    prod=_norm(_clean(product,200)) if product else ""
    existing={_norm(t) for t in (existing_tags or []) if isinstance(t,str)}
    candidates=[]
    def add(p,why):
        p=_norm(p)
        if p and len(p)<=20 and p not in existing and p not in [c["tag"] for c in candidates]:
            candidates.append({"tag":p,"chars":len(p),"source":why,
                               "words":len(p.split())})
    for s in seeds: add(s,"seed")
    for a in aud:
        if prod: add(f"{prod} {a}","product+audience"); add(f"{a} {prod}","audience+product")
    for u in use:
        if prod: add(f"{prod} {u}","product+use"); add(f"{u} {prod}","use+product")
    for s in seeds:
        for a in aud: add(f"{s} {a}","seed+audience")
    # Prefer multi-word, longer (more specific) phrases; keep seed order tiebreak.
    ranked=sorted(enumerate(candidates),
                  key=lambda kv:(-min(kv[1]["words"],3),-kv[1]["chars"],kv[0]))
    chosen=[]; used_words=Counter()
    for _,c in ranked:  # diversity pass: avoid 13 tags all sharing one word
        if len(chosen)>=13: break
        if chosen and all(used_words[w]>=6 for w in c["tag"].split()): continue
        chosen.append(c); used_words.update(c["tag"].split())
    if len(chosen)<13:
        for _,c in ranked:
            if len(chosen)>=13: break
            if c not in chosen: chosen.append(c)
    rejected=[s for s in seeds if len(s)>20]
    return {"tags":[c["tag"] for c in chosen],"count":len(chosen),
      "slots_unfilled":13-len(chosen),"detail":chosen,
      "seed_phrases_too_long_for_tag":rejected,
      "all_valid":all(validate_tag(c["tag"])["valid"] for c in chosen),
      "note":"Generated from your phrases only; no search-volume claim. "+NOTE}

TOOLS={
 "audit_listing_seo":(audit_listing_seo,"Score one Etsy listing title/tags vs rules + target keywords, ranked fixes."),
 "audit_shop_seo":(audit_shop_seo,"Audit up to 100 listings: shared-tag cannibalization, worst-first fix list."),
 "build_tag_set":(build_tag_set,"Build 13 valid <=20-char tags from seed/product/audience/use phrases."),
}
def call_tool(name,args):
    if name not in TOOLS: raise ValueError(f"unknown tool {name!r}; use {sorted(TOOLS)}")
    if not isinstance(args,dict): raise ValueError("args must be object")
    fn=TOOLS[name][0]
    try:
        if name=="audit_shop_seo": return fn(args.get("listings"),args.get("target_keywords"))
        return fn(**args)
    except TypeError as e:
        import inspect
        raise ValueError(f"bad arguments for {name}: valid fields {sorted(inspect.signature(fn).parameters)}") from e
