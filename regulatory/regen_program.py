"""ReGen evidence decisions from private, curated exports of CARE's four pools."""
import argparse
from collections import Counter, defaultdict
from datetime import date
import hashlib
import json
import math
from pathlib import Path

from .inventory import private_destination
from .regen_judge import evaluate, eligible_sort, sourced

SCOPE_FIELDS = ("indication_id", "population_id", "background_id", "comparator_id", "endpoint_id")
STATES = {"clinical", "surrogate", "mechanistic"}
DESIGNS = {"randomized", "systematic_rwe", "uncontrolled"}
STATUSES = {"reported", "not_reported", "stopped_no_results"}
ACTION = {
    "stop_for_regen": "Document the failed ReGen condition; keep commercial assessment separate.",
    "stop_for_safety": "Do not advance this regimen; resolve the documented safety concern.",
    "stop_for_futility": "Do not repeat this exact program without a credible explanation for precise negative evidence.",
    "resolve_conflict": "Reconcile conflicting independent results, comparators, populations, and biases.",
    "retrieve_results": "Retrieve outcomes for the exact completed or stopped study before commissioning another trial.",
    "verify_exact_regimen": "Find human results for the exact regimen, comparator, population, and endpoint.",
    "resolve_clinical_signal": "Obtain a clinically interpretable estimate and uncertainty for the prespecified endpoint.",
    "resolve_safety_or_exposure": "Review exact-regimen human exposure, interactions, and safety before selecting a study.",
    "resolve_component_contribution": "Find or design the comparison that isolates what the second component adds.",
    "resolve_regen_rules": "Resolve the listed ReGen evidence gates before preparing an entry.",
    "advance_package_review": "Compare evidence-package strength and obtain final human review; do not submit automatically.",
}

def identity(x, field):
    if not isinstance(x, str) or not x.strip() or x != x.strip():
        raise ValueError(f"Invalid {field}")
    return x

def regimen(items):
    if not isinstance(items,list) or not items:
        raise ValueError("regimen must contain at least one component")
    r = tuple(sorted(tuple(identity(i[f], f) for f in
        ("generic_id", "formulation_id", "route_id", "dose_schedule_id")) for i in items))
    if len({i[0] for i in r}) != len(r):
        raise ValueError("Repeated generic in regimen")
    return r

def scope(row):
    return tuple(identity(row[f], f) for f in SCOPE_FIELDS), regimen(row["regimen"])

def scope_token(row):
    return json.dumps(scope(row), ensure_ascii=False, separators=(",",":"))

def number(value, field):
    if isinstance(value, bool) or not isinstance(value,(float,int)) or not math.isfinite(value):
        raise ValueError(f"{field} must be a finite numeric value")
    return value

def classification(row, cutoff, minimum):
    if row["status"] not in STATUSES or row["design"] not in DESIGNS or row["outcome_kind"] not in STATES:
        raise ValueError("Invalid trial status, design, or outcome_kind")
    if not sourced(row, cutoff):
        return "unverified_or_after_cutoff"
    if row["status"] != "reported":
        return row["status"]
    if row["design"] == "uncontrolled" or row["outcome_kind"] != "clinical" or row.get("prespecified") is not True:
        return "context_only"
    if any(row.get(k) is None for k in ("effect","ci_low","ci_high")):
        return "reported_insufficient"
    lo, pe, hi = (number(row[k], k) for k in ("ci_low","effect","ci_high"))
    if not lo <= pe <= hi:
        raise ValueError("Effect estimate must fall inside its interval")
    if row.get("credible_for_decision") is not True:
        return "reported_insufficient"
    # Effects are harmonized so positive favors treatment; CIs are on the same
    # additive scale as the prespecified minimum. Not a pooled meta-analysis.
    if lo >= minimum:
        return "meaningful_supported"
    if hi < minimum:
        return "meaningful_excluded"
    if lo > 0:
        return "positive_uncertain_magnitude"
    return "inconclusive"

def exact_fact(fact, token, cutoff):
    return (isinstance(fact,dict) and fact.get("scope") == token and
            sourced(fact, cutoff) and fact.get("state") in ("supported","concern"))

def index_unique(rows, key):
    found = {}
    for row in rows:
        k=identity(row[key],key)
        if k in found:
            raise ValueError(f"Duplicate {key}")
        found[k]=row
    return found

def decide(program, trials, generic_pool, indication_pool, enhancer_pool, cutoff, related=()):
    token=scope_token(program)
    terms, components = scope(program)
    indication=indication_pool.get(terms[0])
    minimum=number(program["minimum_worthwhile_effect"],"minimum_worthwhile_effect")
    if minimum <= 0:
        raise ValueError("Minimum must be positive on a benefit-oriented effect scale")
    scale=identity(program["effect_scale_id"],"effect_scale_id")
    regen=program.get("regen_review",{})
    regen=evaluate(regen if regen.get("scope")==token else {}, cutoff)
    generic_rows=[generic_pool.get(c[0],{}) for c in components]
    discovery_missing=[]
    if not indication or not sourced(indication,cutoff):
        discovery_missing.append("indication profile")
    if any(not sourced(g,cutoff) for g in generic_rows):
        discovery_missing.append("at least one generic profile")
    if len(components)>1 and not any(sourced(x,cutoff) for x in enhancer_pool):
        discovery_missing.append("exact partner mechanism review")
    by_cohort=defaultdict(list)
    for x in trials:
        if x.get("effect_scale_id")!=scale:
            continue
        by_cohort[identity(x["cohort_id"],"cohort_id")].append(
            (classification(x,cutoff,minimum),x))
    groups=defaultdict(list)
    reported={"meaningful_supported","meaningful_excluded","positive_uncertain_magnitude","inconclusive","reported_insufficient","context_only"}
    for cohort, rows in sorted(by_cohort.items()):
        seen={k for k,x in rows}
        informative=seen & {"meaningful_supported","meaningful_excluded","positive_uncertain_magnitude","inconclusive"}
        if len(informative)>1:
            groups["conflicting_reports_same_cohort"].append({"cohort_id":cohort,"sources":sorted({u for k,x in rows if k in informative for u in x["sources"]})})
            continue
        order=("meaningful_supported","meaningful_excluded","positive_uncertain_magnitude","inconclusive","reported_insufficient","context_only","stopped_no_results","not_reported","unverified_or_after_cutoff")
        cat=next(k for k in order if k in seen)
        # Prefer replicated randomization for interpretation, never count copies.
        x=min((x for k,x in rows if k==cat),key=lambda x:(x["design"]!="randomized",x["study_id"]))
        groups[cat].append({k:x.get(k) for k in ("study_id","cohort_id","design","sources","effect","ci_low","ci_high")})
    pos=groups["meaningful_supported"]
    neg=groups["meaningful_excluded"]
    randomized_positive=sum(x["design"]=="randomized" for x in pos)
    randomized_negative=sum(x["design"]=="randomized" for x in neg)
    facts=program.get("development_evidence",{})
    flags={k:(facts[k]["state"] if exact_fact(facts.get(k),token,cutoff) else "unknown")
           for k in ("exposure","safety","component_contribution","target_engagement")}
    if flags["safety"]=="concern":
        decision="stop_for_safety"
    elif regen["failed"]:
        decision="stop_for_regen"
    elif (groups["conflicting_reports_same_cohort"] or
          neg and (pos or groups["positive_uncertain_magnitude"])):
        decision="resolve_conflict"
    elif randomized_negative >= 2 and not pos:
        decision="stop_for_futility"
    elif not pos:
        if groups["not_reported"] or groups["stopped_no_results"]:
            decision="retrieve_results"
        elif any(groups[k] for k in reported):
            decision="resolve_clinical_signal"
        else:
            decision="verify_exact_regimen"
    elif flags["safety"]!="supported" or flags["exposure"]!="supported":
        decision="resolve_safety_or_exposure"
    elif len(components)>1 and flags["component_contribution"]!="supported":
        decision="resolve_component_contribution"
    elif regen["missing"]:
        decision="resolve_regen_rules"
    else:
        decision="advance_package_review"
    return dict(program_id=program["program_id"],scope=token,decision=decision,next_action=ACTION[decision],
        positive_cohorts=pos,contrary_cohorts=neg,randomized_positive=randomized_positive,
        randomized_negative=randomized_negative,cohort_evidence=dict(groups),development_flags=flags,
        discovery_context_missing=discovery_missing,regen=regen,
        related_nonmatching_human_studies=list(related),
        indication_context={k:indication.get(k) for k in ("current_standard_of_care","australia_feasibility")
            if k in indication} if indication and sourced(indication,cutoff) else {},
        verified_generic_profiles=sum(sourced(x,cutoff) for x in generic_rows),
        sourced_exact_partner_context_count=sum(sourced(x,cutoff) for x in enhancer_pool))

def read_rows(path):
    with path.open(encoding="utf-8") as f:
        return [json.loads(line) for line in f if line.strip()]

def run(args):
    files = {k:getattr(args,k) for k in ("programs","trials","generics","indications","enhancers")}
    src = {k:read_rows(path) for k,path in files.items()}
    programs=index_unique(src["programs"],"program_id")
    generics=index_unique(src["generics"],"generic_id")
    indications=index_unique(src["indications"],"indication_id")
    trials=defaultdict(list)
    study_cohorts={}
    nearby=defaultdict(list)
    for t in src["trials"]:
        study_id=identity(t["study_id"],"study_id")
        cohort_id=identity(t["cohort_id"],"cohort_id")
        if study_cohorts.setdefault(study_id,cohort_id)!=cohort_id:
            raise ValueError("One study identifier maps to multiple cohort identifiers")
        tscope=scope(t)
        trials[tscope].append(t)
        if sourced(t,args.as_of):
            for component in tscope[1]:
                nearby[tscope[0][0],component[0]].append((tscope,t))
    enhancers=defaultdict(list)
    for e in src["enhancers"]:
        ids=e["generic_ids"]
        if not isinstance(ids,list) or len(ids)<2 or len(set(ids))!=len(ids):
            raise ValueError("Enhancer evidence requires distinct named partners")
        enhancers[tuple(sorted(ids))].append(e)
    reviews=[]
    seen=set()
    for p in programs.values():
        s=scope(p)
        if s in seen:
            raise ValueError("Duplicate exact program scope")
        seen.add(s)
        close={}
        for component in s[1]:
            for other,t in nearby[s[0][0],component[0]]:
                if other==s:
                    continue
                differences=[field for field,a,b in zip(SCOPE_FIELDS,s[0],other[0]) if a!=b]
                if s[1]!=other[1]:
                    differences.append("regimen")
                k=(t["study_id"],tuple(differences),t["status"])
                close[k]=dict(study_id=t["study_id"],differences=differences,
                              status=t["status"],sources=t["sources"])
        reviews.append(decide(p,trials[s],generics,indications,
            enhancers[tuple(c[0] for c in s[1])],args.as_of,
            (close[k] for k in sorted(close))))
    shortlist=sorted((r for r in reviews if r["decision"]=="advance_package_review"),key=lambda r:
        (-r["randomized_positive"],-len(r["positive_cohorts"]),eligible_sort(r["regen"]),r["program_id"]))
    out=private_destination(args.out)
    out.mkdir(mode=0o700,parents=True,exist_ok=False)
    def write(name, data):
        target=out/name
        target.write_text(json.dumps(data,ensure_ascii=False,allow_nan=False,sort_keys=True,indent=2)+"\n",encoding="utf-8")
        return hashlib.sha256(target.read_bytes()).hexdigest()
    shortlist_hash=write("shortlist.json",shortlist[:6])
    audit_hash=write("audit.json",sorted(reviews,key=lambda r:r["program_id"]))
    return write("manifest.json",dict(as_of=args.as_of.isoformat(),counts=dict(Counter(r["decision"] for r in reviews)),
        shortlist_count=min(6,len(shortlist)),additional_advance_rows=max(0,len(shortlist)-6),
        input_sha256={k:hashlib.sha256(p.read_bytes()).hexdigest() for k,p in files.items()},
        output_sha256={"shortlist.json":shortlist_hash,"audit.json":audit_hash},official_nih_decision=False))

def main():
    p=argparse.ArgumentParser(description=__doc__)
    for name in ("programs","trials","generics","indications","enhancers","out"):
        p.add_argument("--"+name,type=Path,required=True)
    p.add_argument("--as-of",type=date.fromisoformat,required=True)
    run(p.parse_args())

if __name__=="__main__":
    main()
