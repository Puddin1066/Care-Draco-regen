"""Evidence-gated trial decisions and execution readiness, not authorization."""
import argparse
from datetime import date
import json
import math
from pathlib import Path
from statistics import NormalDist
from .regen_judge import sourced
from .inventory import private_destination
from .screen_and_rank import read_jsonl

GATES = {
    "scientific": ("exact_product","population_defined","differentiating_question",
        "meaningful_threshold","estimand","effect_variability_inputs","feasible_recruitment"),
    "regulatory": ("acceptable_exposure_and_safety","ind_path_confirmed",
        "product_quality_and_supply","sponsor_accountable","irb_approval",
        "informed_consent_approved","site_ready","safety_monitoring_ready",
        "registration_requirements_addressed","funding_confirmed"),
}
ACTIONS = {
    "stop_current_scope": "Record the failed endpoint or gate and stop this specific proposal.",
    "wait_for_controlled_readout": "Monitor the matching trial; grade its applicability before designing a duplicate.",
    "review_existing_data": "Confirm data rights, comparability and whether existing evidence answers the decision.",
    "resolve_exposure_safety": "Verify exact regimen, population safety and prior human exposure; seek expert regulatory review of any bridge.",
    "clarify_trial_question": "Define the precise clinical decision, comparator and patient-relevant benefit.",
    "feasibility_only": "Check sites, recruitment and evidence inputs without opening a trial.",
    "protocol_concept": "Draft a protocol and SAP for sponsor, statistical, clinical and regulatory review.",
    "ready_for_sponsor_decision": "Record readiness for authorized sponsor review; do not initiate operations automatically.",
}
def scoped(record, cutoff):
    scope=record.get("scope")
    return {k:v["value"] for k,v in record.get("facts",{}).items()
            if scope and isinstance(v,dict) and v.get("scope")==scope and
            "value" in v and sourced(v,cutoff)}

def scenario(x):
    """Equal allocation, independent continuous outcome normal approximation only."""
    if not x or x.get("model")!="parallel_continuous_superiority":
        return None
    try:
        delta,sd,alpha,power,loss=(x[k] for k in ("meaningful_delta","sd","alpha","power","dropout"))
        if not all(type(v) in (int,float) and math.isfinite(v) for v in (delta,sd,alpha,power,loss)):
            return None
        if not (delta>0 and sd>0 and 0<alpha<0.5 and 0.5<power<1 and 0<=loss<1):
            return None
        g=NormalDist().inv_cdf
        evaluable=math.ceil(2*((g(1-alpha/2)+g(power))*sd/delta)**2)
        per_arm=math.ceil(evaluable/(1-loss))
        return {"evaluable_per_arm":evaluable,"randomized_per_arm":per_arm,
                "total_randomized":2*per_arm,"not_powered_protocol":True,
                "assumptions":dict(x)}
    except (KeyError,TypeError,ValueError,OverflowError):
        return None

def budget(x, n):
    if not isinstance(x, dict) or not n:
        return None
    fields=("fixed_usd","per_randomized_usd","contingency_fraction")
    values=[x.get(k) for k in fields]
    if not all(type(v) in (int,float) and math.isfinite(v) and v>=0 for v in values):
        return None
    if not x.get("basis") or values[-1] > 1:
        return None
    base=values[0]+values[1]*n
    return {"base_usd":round(base,2),"with_contingency_usd":round(base*(1+values[2]),2),
            "basis":x["basis"],"not_a_vendor_quote":True}

BURDEN={"remote_patient_report":0,"routine_clinical_scale":1,"routine_blood":2,
        "specialty_assay":3,"advanced_imaging":4}
READOUT_ROLES={"patient_relevant_endpoint","accepted_surrogate"}

def readout_options(record,cutoff):
    scope=record.get("scope")
    rows=[]
    for evidence in record.get("readouts",[]):
        if not scope or evidence.get("scope")!=scope or not sourced(evidence,cutoff):
            continue
        row=evidence.get("option",{})
        kind,role,name=(row.get(k) for k in ("kind","role","name"))
        if kind not in BURDEN or not isinstance(name,str) or not name.strip():
            continue
        size=scenario(row.get("sample_size_inputs"))
        primary=(role in READOUT_ROLES and row.get("fit_for_decision") is True)
        rows.append(dict(name=name,kind=kind,role=role,primary_candidate=primary,
             burden_tier=BURDEN[kind],sample_size_scenario=size,sources=evidence["sources"],
             reason=None if primary else "not validated as the primary readout for this decision"))
    def order(r):
        n=r["sample_size_scenario"]
        return (not r["primary_candidate"],n is None,n["total_randomized"] if n else 0,
                r["burden_tier"],r["name"])
    return sorted(rows,key=order)

def choose(record, cutoff):
    f=scoped(record,cutoff)
    missing={k:[g for g in vv if f.get(g) is not True] for k,vv in GATES.items()}
    if f.get("documented_failure") is True:
        stage="stop_current_scope"
    elif f.get("matching_controlled_readout_pending") is True:
        stage="wait_for_controlled_readout"
    elif f.get("existing_dataset_may_answer") is True:
        stage="review_existing_data"
    elif f.get("acceptable_exposure_and_safety") is not True:
        stage="resolve_exposure_safety"
    elif any(f.get(k) is not True for k in ("exact_product","population_defined","differentiating_question")):
        stage="clarify_trial_question"
    elif missing["scientific"]:
        stage="feasibility_only"
    elif missing["regulatory"]:
        stage="protocol_concept"
    else:
        stage="ready_for_sponsor_decision"
    comparator=("matched_placebo_on_same_standard_care" if f.get("question")=="incremental_benefit" else
                "active_standard_care" if f.get("question")=="comparative_benefit" else
                "dose_or_exposure_comparison_for_regulatory_review" if f.get("question")=="exposure_bridge" else None)
    # Exact estimand inputs still needed; do not turn a pilot arm into dosing advice.
    sized=scenario(f.get("sample_size_inputs"))
    options=readout_options(record,cutoff)
    package=[{"owner":owner,"deliverable":item,"complete":not any(k in missing[group] for k in keys)}
      for owner,item,group,keys in (
        ("clinical/statistics","protocol and analysis plan","scientific",GATES["scientific"]),
        ("regulatory/sponsor","documented IND pathway and accountable sponsor","regulatory",("ind_path_confirmed","sponsor_accountable")),
        ("pharmacy/quality","qualified product and documented supply","regulatory",("product_quality_and_supply",)),
        ("site/ethics/safety","IRB, consent, site and monitoring readiness","regulatory",("irb_approval","informed_consent_approved","site_ready","safety_monitoring_ready")),
        ("operations/finance","registration requirements and committed budget","regulatory",("registration_requirements_addressed","funding_confirmed")))]
    return {"scope":record.get("scope"),"next_stage":stage,"action":ACTIONS[stage],
        "draft_comparator":comparator,"missing":missing,"sample_size_scenario":sized,
        "budget_scenario":budget(f.get("budget_inputs"),sized["total_randomized"] if sized else None),
        "work_packages":package,"readout_options":options,
        "best_supported_readout":next((o["name"] for o in options if o["primary_candidate"]),None),
        "decision_thresholds":f.get("go_no_go_rules"),"design_only":True,"may_enroll_or_dose":False}

def main():
    a=argparse.ArgumentParser(description=__doc__)
    a.add_argument("--reviews",required=True,type=Path);a.add_argument("--out",required=True,type=Path)
    a.add_argument("--as-of",required=True,type=date.fromisoformat)
    args=a.parse_args();root=private_destination(args.out)
    root.mkdir(mode=0o700,parents=True,exist_ok=False)
    rows=[choose(r,args.as_of) for r in read_jsonl(args.reviews)]
    (root/"trial-decisions.json").write_text(json.dumps(rows,sort_keys=True,indent=2)+"\n")
    print(json.dumps({"decisions":len(rows),"stages":[r["next_stage"] for r in rows]},sort_keys=True))
if __name__=="__main__": main()
