"""Link attributed drug names to source-registered arms without claiming efficacy."""
import argparse
from collections import Counter
from datetime import date
import gzip
import json
from pathlib import Path
import re

from .inventory import private_destination
from .product_scope import filehash, registry, render
from .protection_strategy import normalize

STRENGTH=re.compile(r"\s+\d+(?:\.\d+)?\s*(?:mcg|mg|g|%)$")
CONTROL={"ACTIVE_COMPARATOR","PLACEBO_COMPARATOR","SHAM_COMPARATOR","NO_INTERVENTION"}
def same(a,b):
    return bool(b) and STRENGTH.sub("",normalize(a))==normalize(b)

def drugmatch(drug, name):
    return drug.get("type")=="DRUG" and any(same(label,name) for label in
        [drug.get("name",""),*drug.get("otherNames",[])])

def audit(scope, p, meta, nct):
    name=scope.get("ingredient_lookup") or ""
    am=p.get("armsInterventionsModule",{})
    interventions=am.get("interventions",[])
    arms=am.get("armGroups",[])
    matches=[drug for drug in interventions if drugmatch(drug,name)]
    assigned=[]
    ambiguous=False
    controls=[]
    for arm in arms:
        label=arm.get("label")
        if not label:
            continue
        typed={normalize(i) for i in arm.get("interventionNames",[])}
        # Require both structured cross references; don't infer assignment from prose.
        bound=[i for i in interventions if label in i.get("armGroupLabels",[])
            and normalize(i.get("type","")+": "+i.get("name","")) in typed]
        if arm.get("type") in CONTROL:
            controls.append({"label":label,"type":arm["type"],
                             "contains_target":any(i in matches for i in bound),
                             "assignment_complete":len(bound)==len(typed),
                             "description":arm.get("description")})
        targeted=[i for i in bound if i in matches]
        if targeted:
            assigned.append({"label":label,"type":arm.get("type"),"description":arm.get("description"),
                 "other_drugs":[i["name"] for i in bound if i not in matches and i.get("type")=="DRUG"],
                 "other_interventions":[i["name"] for i in bound if i.get("type")!="DRUG"],
                 "assignment_complete":len(bound)==len(typed)})
        elif any(label in i.get("armGroupLabels",[]) for i in matches):
            ambiguous=True
    condition_exact=normalize(scope["proposed_use"]) in {
        normalize(x) for x in p.get("conditionsModule",{}).get("conditions",[])}
    exp=[x for x in assigned if x["type"]=="EXPERIMENTAL"]
    identifiable=any(c["assignment_complete"] and not c["contains_target"] for c in controls)
    if not matches: state="no_exact_intervention_name"
    elif not assigned: state="assignment_unresolved"
    elif not exp: state="target_assigned_no_experimental_arm"
    elif ambiguous or any(x["other_drugs"] or x["other_interventions"] or not x["assignment_complete"] for x in exp):
        state="review_combination_or_incomplete_assignment"
    elif not condition_exact: state="experimental_assignment_condition_not_exact"
    elif not identifiable: state="experimental_assignment_no_clean_control_identified"
    else: state="experimental_and_control_arms_identified"
    return {"candidate_key":scope["candidate_key"],"nct_id":nct,"state":state,
            "condition_exact":condition_exact,"target_arms":assigned,"control_arms":controls,
            "primary_outcomes":p.get("outcomesModule",{}).get("primaryOutcomes",[]),
            "eligibility":p.get("eligibilityModule",{}),
            "study_status":p.get("statusModule",{}).get("overallStatus"),
            "allocation":p.get("designModule",{}).get("designInfo",{}).get("allocation"),
            "registry_source":"https://clinicaltrials.gov/study/"+nct,"snapshot_sha256":meta["sha256"],
            "retrieved_at":meta["retrieved_at"],"clinical_effect":"not_adjudicated",
            "exact_formulation_equivalence":"not_adjudicated"}

def main():
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--scopes",type=Path,required=True)
    ap.add_argument("--as-of",type=date.fromisoformat,required=True)
    ap.add_argument("--registry",type=Path,action="append",required=True)
    ap.add_argument("--out",type=Path,required=True)
    a=ap.parse_args()
    catalog=registry(a.registry,a.as_of)
    out=private_destination(a.out); out.mkdir(mode=0o700,parents=True,exist_ok=False)
    states=Counter(); pairs=set()
    dest=out/"CARE-registry-arm-audit.jsonl.gz"
    with gzip.open(a.scopes,"rt") as source,dest.open("wb") as raw,gzip.GzipFile(filename="",fileobj=raw,mode="wb",mtime=0) as f:
        for l in source:
            scope=json.loads(l)
            for nct in sorted(set(scope["linked_trial_ids"]) & catalog.keys()):
                row=audit(scope,*catalog[nct],nct)
                states[row["state"]]+=1
                pairs.add(tuple(scope["candidate_key"]))
                f.write((render(row)+"\n").encode())
    manifest=dict(as_of=a.as_of.isoformat(),counts=dict(states),pairs_with_snapshots=len(pairs),
        registry_count=len(catalog),scopes_sha256=filehash(a.scopes),output_sha256=filehash(dest),
        registry_manifests_sha256=[filehash(f/"snapshot-manifest.json") for f in a.registry])
    (out/"CARE-registry-arm-manifest.json").write_text(render(manifest)+"\n")
    print(render(manifest))

if __name__=="__main__":
    main()
