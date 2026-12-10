"""Conservative, reproducible CARE interpretation of the NIH ReGen rubric."""
from datetime import date

# Screening rules, not official NIH points. Keep unresolved distinct from failed.
GATES=("eligible_us_product","unexpired_protection_absent","existing_formulation",
       "priority_or_cost_documented","cross_class_new_use","human_efficacy_signal",
       "evidence_beyond_single_institution")
AXES=("clinical_rwe","safety","regimen_interactions","rationale_risk_benefit",
      "nonclinical","stratification","participant_evidence")
SOURCE="https://www.nih.gov/challenges/repurposing-generic-regen-drugs-evidence-package-challenge"
FAQ="https://regendrugschallenge.org/faqs/"

def sourced(fact, as_of):
    try:
        urls=fact["sources"]
        return (fact["verified"] is True and date.fromisoformat(fact["available_on"])<=as_of
                and isinstance(urls,list) and bool(urls)
                and all(isinstance(u,str) and u.startswith("https://") for u in urls))
    except (TypeError,ValueError,KeyError):
        return False

def evaluate(record, as_of):
    # Evidence must be for the exact submitted product(s) and use, not name overlaps.
    scope=record.get("scope")
    def valid(fact):
        return bool(scope) and fact.get("scope")==scope and sourced(fact,as_of)
    gates={}
    for key in GATES:
        f=record.get("gates",{}).get(key,{})
        gates[key]=f["state"] if valid(f) and f.get("state") in {"pass","fail"} else "unknown"
    failed=[k for k in GATES if gates[k]=="fail"]
    open_=[k for k in GATES if gates[k]=="unknown"]
    axes={}
    for key in AXES:
        f=record.get("axes",{}).get(key,{})
        g=f.get("grade")
        axes[key]=g if valid(f) and type(g) is int and 0<=g<=3 else None
    # 3 = compelling, 2 = supportive with important limitations, 1 = preliminary,
    # 0 = reviewed and weak/negative. Unknown is None. Participant evidence is
    # a tie-breaker, not a substitute for efficacy; stratification may be N/A.
    priority={}
    for key in ("listed_priority","uncommon_off_label","underused_rwe_signal"):
        f=record.get("priority",{}).get(key,{})
        priority[key]=f["value"] if valid(f) and type(f.get("value")) is bool else None
    state="do_not_submit" if failed else "eligibility_review" if open_ else "eligible_to_compare_not_nih_determination"
    return dict(state=state,failed=failed,missing=open_,axes=axes,priority=priority,
                action="resolve first missing gate" if open_ and not failed else
                       "review clinically meaningful benefit and package quality" if not failed else
                       "document exclusion",
                patent_strategy_changes_score=False,clinical_signal_required=True)

def eligible_sort(review):
    """Clinical first; completeness never turns a failed gate into a rank."""
    if review["state"]!="eligible_to_compare_not_nih_determination":
        raise ValueError("Cannot rank candidates that have unresolved or failed gates")
    axis=review["axes"]
    # Preserve qualitative NIH assessment rather than suggesting prize odds.
    mandatory=("clinical_rwe","safety","regimen_interactions","rationale_risk_benefit","nonclinical")
    return tuple(-(axis[k] if axis[k] is not None else -1) for k in mandatory)
