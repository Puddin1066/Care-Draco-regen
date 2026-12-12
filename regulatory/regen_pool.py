"""Run the ReGen rubric on the frozen candidate pool and order evidence review."""
import argparse
from collections import defaultdict, Counter
from datetime import date
import gzip
import json
from pathlib import Path
from .inventory import private_destination
from .protection_strategy import orange_book, normalize, listing_date, SOURCE as ORANGE
from .product_scope import filehash, render
from .regen_judge import evaluate, SOURCE
from .indication_burden import load_burden, lookup_burden
from .screen_and_rank import read_jsonl

# Conservative literal subset of NIH priority conditions. An unmatched concept
# is unresolved, not below the financial threshold. No fuzzy mapping.
PRIORITY_NAMES=frozenset("""
alzheimer disease
alzheimer's disease
chronic kidney disease
osteoarthritis
alcohol dependence
alcohol abuse
alcohol use disorder
substance use disorder
type 2 diabetes mellitus
type 1 diabetes mellitus
major depressive disorder
hypertension
parkinson disease
""".strip().splitlines())
CLEAN="experimental_and_control_arms_identified"

def read_gzip(path):
    with gzip.open(path,"rt") as f:
        for line in f: yield json.loads(line)

def snapshot_flags(products,name,cutoff):
    rows=products.get(normalize(name or ""),[])
    anda={tuple(p["key"]) for p in rows if p["key"][0]=="A" and p["market_status_code"]!="DISCN"}
    patents={z["number"] for p in rows for z in p["patents"] if z["expiry"]
             and not z["delist"] and listing_date(z["expiry"])>=cutoff}
    exclusivities={z["code"] for p in rows for z in p["exclusivities"] if z["expiry"]
                   and listing_date(z["expiry"])>=cutoff}
    return {"generic_listings_not_discontinued":len(anda),
            "ingredient_linked_unexpired_patent_numbers":sorted(patents),
            "ingredient_linked_unexpired_exclusivity_codes":sorted(exclusivities),
            "no_linked_signal_is_not_clearance":True}

def audit_index(rows,posted):
    index=defaultdict(lambda: [set(),set(),set()])
    for a in rows:
        entry=index[tuple(a["candidate_key"])]
        nct=a["nct_id"]; entry[0].add(nct)
        if a["state"]==CLEAN:
            entry[1].add(nct)
            if a["allocation"]=="RANDOMIZED" and nct in posted:
                entry[2].add(nct)
    return index

def judge(scope, known, arms, flags, cutoff, burden=None):
    use=scope["proposed_use"]
    priority_alias=normalize(use) in PRIORITY_NAMES
    canonical_scope=render([scope.get("ingredient_lookup"),use,scope.get("product_state")])
    if known:
        record={**known,"gates":dict(known.get("gates",{}))}
    else:
        record={"scope":canonical_scope,"gates":{}}
    cost = lookup_burden(burden or {}, use, cutoff)
    # Preserve exact-use human review. A generated indication fact is not attached
    # to an override whose product/use scope cannot be reconciled here.
    if (priority_alias or cost) and record["scope"]==canonical_scope and "priority_or_cost_documented" not in record["gates"]:
        record["gates"]["priority_or_cost_documented"]={
            "scope":record["scope"],"state":"pass","verified":True,"sources":[SOURCE] if priority_alias else cost["sources"],
            "available_on":cutoff.isoformat() if priority_alias else cost["available_on"]}
    dec=evaluate(record,cutoff)
    dec.update({"candidate_key":scope["candidate_key"],"drug":scope.get("ingredient_lookup") or
                (scope.get("foreign_reference") or {}).get("name"),"proposed_use":use,"explicit_review_scope":known.get("scope") if known else None,
                "priority_name_exact":priority_alias,"exact_indication_burden":cost,
                "listed_product_context":flags,
                "arm_records":len(arms[0]),"clean_control_trial_ids":sorted(arms[1]),
                "randomized_clean_control_posted_primary_ids":sorted(arms[2]),
                "human_evidence_reviewed":bool(known and known.get("axes",{}).get("clinical_rwe")),
                "source_scope":record["scope"],"trial_links":len(scope["linked_trial_ids"])})
    if dec["failed"]:
        next_step="verify documented blocker before reconsidering"
    elif dec["axes"]["clinical_rwe"] is not None:
        next_step="resolve missing eligibility and judge evidence for exact reviewed scope"
    elif arms[2]:
        next_step="read posted primary results; verify population, formulation, and clinical importance"
    elif arms[1]:
        next_step="find trial outcome publication and verify studied product"
    elif scope["linked_trial_ids"]:
        next_step="retrieve linked trial records and verify indication and intervention assignment"
    else:
        next_step="find attributable human evidence; do not treat index association as efficacy"
    dec["next_evidence_action"]=next_step
    return dec

def review_order(x):
    clinical=x["axes"]["clinical_rwe"]
    flags=x["listed_product_context"]
    prioritized=x["priority_name_exact"] or x["gates_priority_pass"]
    return (not prioritized, -(clinical if clinical is not None else -1),
            -len(x["randomized_clean_control_posted_primary_ids"]),-len(x["clean_control_trial_ids"]),
            bool(flags["ingredient_linked_unexpired_patent_numbers"] or flags["ingredient_linked_unexpired_exclusivity_codes"]),
            not flags["generic_listings_not_discontinued"],tuple(x["candidate_key"]))

def main():
    p=argparse.ArgumentParser(description=__doc__)
    for name in ("scopes","arm-audit","orange-book","out"):
        p.add_argument("--"+name,type=Path,required=True)
    p.add_argument("--as-of",type=date.fromisoformat,required=True)
    p.add_argument("--trial-results",type=Path,action="append",default=[])
    p.add_argument("--reviewed",type=Path)
    p.add_argument("--indication-burden",type=Path,help="Private, reviewed indication-level cost JSONL")
    a=p.parse_args()
    burden=load_burden(read_jsonl(a.indication_burden)) if a.indication_burden else {}
    out=private_destination(a.out);out.mkdir(mode=0o700,parents=True,exist_ok=False)
    posted={x["nct_id"] for f in a.trial_results for x in read_jsonl(f)
            if x.get("posted_primary_result_blocks") and
            x.get("provenance",{}).get("retrieved_at","")[:10]<=a.as_of.isoformat()}
    arms=audit_index(read_gzip(a.arm_audit),posted)
    products,ob_sha=orange_book(a.orange_book,a.as_of)
    overrides={}
    if a.reviewed:
        for row in read_jsonl(a.reviewed):
            key=tuple(row["candidate_key"])
            if key in overrides: raise ValueError("Duplicate reviewed pair")
            overrides[key]=row["evidence"]
    seen=set(); counts=Counter(); queue=[]; catalog={}
    file=out/"CARE-ReGen-pool.jsonl.gz"
    with file.open("wb") as raw,gzip.GzipFile(filename="",fileobj=raw,mode="wb",mtime=0) as gz:
        for s in read_gzip(a.scopes):
            key=tuple(s["candidate_key"])
            if key in seen: raise ValueError("Duplicate scoped pair")
            seen.add(key)
            name=s.get("ingredient_lookup")
            if name not in catalog: catalog[name]=snapshot_flags(products,name,a.as_of)
            x=judge(s,overrides.get(key),arms.get(key,[set(),set(),set()]),catalog[name],a.as_of,burden)
            x["gates_priority_pass"]="priority_or_cost_documented" not in x["missing"]+x["failed"]
            counts[x["state"]]+=1
            counts["priority_evidence"]+=x["gates_priority_pass"]
            counts["scoped_human_evidence_review"]+=x["human_evidence_reviewed"]
            counts["any_structured_experimental_and_control"]+=bool(x["clean_control_trial_ids"])
            counts["randomized_structured_control_and_posted_primary"]+=bool(x["randomized_clean_control_posted_primary_ids"])
            counts["ingredient_linked_unexpired_ob_signal"]+=bool(
                x["listed_product_context"]["ingredient_linked_unexpired_patent_numbers"] or
                x["listed_product_context"]["ingredient_linked_unexpired_exclusivity_codes"])
            if x["state"]!="do_not_submit" and x["gates_priority_pass"] and (
                x["axes"]["clinical_rwe"] is not None and x["axes"]["clinical_rwe"]>0 or
                x["axes"]["clinical_rwe"] is None and x["randomized_clean_control_posted_primary_ids"]):
                queue.append(x)
            gz.write((render(x)+"\n").encode())
    if overrides.keys()-seen: raise ValueError("Reviewed key outside pool")
    q=sorted(queue,key=review_order)
    counts["evidence_review_queue"]=len(q)
    (out/"CARE-ReGen-review-queue.json").write_text(render(q)+"\n")
    info={"candidate_pairs":len(seen),"counts":dict(counts),"as_of":a.as_of.isoformat(),
          "scopes_sha256":filehash(a.scopes),"arm_input_sha256":filehash(a.arm_audit),
          "reviews_sha256":filehash(a.reviewed) if a.reviewed else None,
          "indication_burden_sha256":filehash(a.indication_burden) if a.indication_burden else None,
          "results_sha256":[filehash(f) for f in a.trial_results],
          "output_sha256":filehash(file),"orange_book":{"url":ORANGE,"sha256":ob_sha},
          "official_prize_rank":False}
    (out/"CARE-ReGen-pool-manifest.json").write_text(render(info)+"\n")
    print(render(info))

if __name__=="__main__": main()
