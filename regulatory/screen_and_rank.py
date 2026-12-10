"""Deterministic ranking of individually adjudicated CARE discovery pairs."""
import argparse
import collections
from datetime import date
import json
import math
from pathlib import Path
from .eligibility import classify
from .defensibility import assess
from .protection_strategy import evaluate, orange_book
from .claim_decision import choose
from .inventory import private_destination


def read_jsonl(path):
    with path.open() as f:
        for line in f:
            if line.strip():
                yield json.loads(line)


def key(row):
    return row["drug_id"], row["disease_id"]


def order(row):
    return (row["proof_of_concept_base_usd"], -row["clinical_evidence_grade"],
            -row["unmet_need_grade"], tuple(row["candidate_key"]))


def grade(review, cutoff):
    rank = review.get("rank_inputs", {})
    fields = ("proof_of_concept_base_usd", "clinical_evidence_grade", "unmet_need_grade")
    output = {}
    for name in fields:
        a = rank.get(name, {})
        score = a.get("value")
        if (type(score) not in (int,float) or not math.isfinite(score) or score < 0 or
                not a.get("method") or not a.get("as_of") or date.fromisoformat(a["as_of"]) > cutoff or
                not isinstance(a.get("sources"), list) or not a["sources"] or
                not all(isinstance(url,str) and url.startswith("https://") for url in a["sources"])):
            return None
        if name == fields[0] and score == 0:
            return None
        if name != fields[0] and (type(score) is not int or not 1 <= score <= 5):
            return None
        output[name] = score
    return output


def screen(pairs, reviews, cutoff, protection_context=None):
    indexed = {}
    for row in reviews:
        k = key(row)
        if k in indexed:
            raise ValueError(f"Duplicate review key: {k}")
        indexed[k] = row
    seen = set()
    decisions, eligible = [], []
    for pair in pairs:
        k = key(pair)
        if k in seen:
            raise ValueError(f"Duplicate candidate key: {k}")
        seen.add(k)
        review = indexed.get(k, {})
        dec = classify({"id":list(k), "adjudication":review.get("adjudication",{})},cutoff)
        defense = assess(review, cutoff)
        protection = evaluate(pair,review,cutoff,protection_context)
        result = {"defensibility":defense, "protection_strategy":protection,
                  "claim_decision":choose(review,defense,protection,dec,cutoff),"candidate_key":list(k),"state":dec["state"],"open_gates":dec["open_gates"],
                  "failed_gates":dec["failed_gates"],"fda_authorization":dec["fda_authorization"],
                  "review_present":k in indexed,"cohort":pair.get("cohort","us_anda_repurposing")}
        if dec["state"] == "predicted_phase_ii_feasibility_not_fda_authorization":
            values = grade(review, cutoff)
            if values is None or not pair["attributable_trial_ids"]:
                result["state"] = "hold_missing_rank_inputs_or_attributable_record"
            elif defense["state"] not in {"supported_with_protection","supported_differentiation"}:
                result["state"] = "hold_missing_supported_defensibility"
            else:
                result["state"] = "eligible_for_ranking_not_fda_authorization"
                eligible.append({**result,**values})
        decisions.append(result)
    if set(indexed) - seen:
        raise ValueError("Reviews contain keys not present in the discovery queue")
    return decisions, [dict(entry, rank=index) for index,entry in enumerate(sorted(eligible,key=order),1)]


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--pairs",type=Path,required=True)
    p.add_argument("--reviews",type=Path,required=True)
    p.add_argument("--as-of",type=date.fromisoformat,required=True)
    p.add_argument("--out",type=Path,required=True)
    p.add_argument("--orange-book", type=Path, help="Pinned FDA Orange Book ZIP; contextual signals only")
    args = p.parse_args()
    out = private_destination(args.out)
    decisions, ranked = screen(read_jsonl(args.pairs),read_jsonl(args.reviews),args.as_of,
                               orange_book(args.orange_book,args.as_of) if args.orange_book else None)
    out.mkdir(mode=0o700,parents=True,exist_ok=False)
    with (out/"decisions.jsonl").open("w") as f:
        for row in decisions:
            f.write(json.dumps(row,sort_keys=True)+"\n")
    (out/"top-20.json").write_text(json.dumps(ranked[:20],sort_keys=True,indent=2)+"\n")
    result = {"pairs":len(decisions),"reviewed":sum(d["review_present"] for d in decisions),
              "statuses":dict(collections.Counter(d["state"] for d in decisions)),
              "defensibility_states":dict(collections.Counter(d["defensibility"]["state"] for d in decisions)),
              "claim_decision_states":dict(collections.Counter(d["claim_decision"]["state"] for d in decisions)),
              "rankable":len(ranked),"feature_cutoff":args.as_of.isoformat(),
              "cohort_totals":dict(collections.Counter(d["cohort"] for d in decisions))}
    (out/"counts.json").write_text(json.dumps(result,sort_keys=True,indent=2)+"\n")
    print(json.dumps(result,sort_keys=True))


if __name__ == "__main__":
    main()
