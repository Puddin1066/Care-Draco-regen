"""ReGen review queue for curated evidence. No model inference or treatment recommendations."""
import argparse
import json
import math

from rank import WEIGHTS

LANES = ("human", "foreign_registry", "pair_model")
CORE = ("burden_verified", "no_reformulation", "not_common_offlabel", "safety_acceptable")
LEVELS = {"controlled": 3, "comparative_rwe": 2, "noncomparative": 1}
NO = "no"
MECHANISM_LEVELS = {"measured_interaction": 3, "experimental_pair_response": 2, "predicted_complementarity": 1}


def mechanism_profile(row, clinical_flag):
    record = row.get("mechanism") or {}
    kind = record.get("kind")
    # An animal combination response does not establish supra-additivity.
    if len(row["drugs"]) != 2 or not record.get("sources") or not record.get("context"):
        return {"level": 0, "kind": "unassessed", "clinical_flag": clinical_flag}
    level = MECHANISM_LEVELS.get(kind, 0)
    if kind == "measured_interaction" and not record.get("interaction_reference"):
        level, kind = 0, "unassessed"
    return {**record, "level": level, "kind": kind if level else "unassessed",
            "clinical_flag": clinical_flag}



def evaluate(row):
    drugs = row["drugs"]
    ids = [d["id"] for d in drugs]
    if len(ids) not in (1, 2) or len(set(ids)) != len(ids) or not all(ids):
        raise ValueError("Expected one active ingredient or two distinct mapped ingredients")
    lanes = row["lanes"]
    if not lanes or not set(lanes) <= set(LANES):
        raise ValueError("Invalid discovery lane")
    gates = dict(row.get("gates", {}))
    expected = list(CORE)
    for drug in drugs:
        for key in ("generic", "patent_free", "cross_class"):
            field = drug["id"] + ":" + key
            gates[field] = drug.get(key)
            expected.append(field)
    failed = [k for k in expected if gates.get(k) == NO]
    unknown = [k for k in expected if gates.get(k) != "yes" and k not in failed]
    clinical = row.get("clinical", {})
    level = LEVELS.get(clinical.get("design"), 0)
    exact = clinical.get("exact_regimen_and_indication") is True
    compares = clinical.get("incremental_comparison") is True and bool(clinical.get("comparator"))
    traceable = bool(clinical.get("sources"))
    result = clinical.get("outcome")
    human_outcome = result if exact and traceable and level else "missing_or_unverified"
    out = {"indication": row["indication"], "drugs": sorted(ids), "lanes": sorted(set(lanes)),
           "clinical": clinical, "evidence_tier": level if traceable and exact else 0,
           "model": row.get("model"), "regulatory_precedent": row.get("regulatory_precedent"),
           "review_score": None, "human_outcome": human_outcome,
           "mechanism_assessment": mechanism_profile(row, human_outcome)}

    def finish(status, reasons):
        return {**out, "status": status, "reasons": reasons}

    if failed:
        return finish("excluded", failed)
    if exact and traceable and result in ("negative", "harm") and level >= 2:
        return finish("research", ["contrary comparative human evidence"])
    if not (exact and traceable and level >= 2 and result == "positive"):
        return finish("research", ["no reviewable positive comparative human evidence for the proposed use"])
    if len(ids) == 2 and not compares:
        return finish("research", ["incremental benefit over a relevant comparator is unknown"])
    if unknown:
        return finish("eligibility_review", unknown)
    ratings = row.get("ratings", {})
    if any(not isinstance(ratings.get(k), (int, float)) or isinstance(ratings[k], bool)
           or not math.isfinite(ratings[k]) or not 0 <= ratings[k] <= 5 for k in WEIGHTS):
        return finish("evidence_review", ["missing or invalid rubric ratings"])
    out["review_score"] = sum(ratings[k] * weight / 5 for k, weight in WEIGHTS.items())
    return finish("shortlist", [])


def run(payload):
    rows = [evaluate(row) for row in payload["candidates"]]
    keys = [(r["indication"], tuple(r["drugs"])) for r in rows]
    if len(set(keys)) != len(keys):
        raise ValueError("Merge discovery lanes for duplicate drug–indication records before review")
    ranked = sorted((r for r in rows if r["status"] == "shortlist"),
                    key=lambda r: (-r["evidence_tier"], -r["review_score"], r["indication"], r["drugs"]))
    baseline = {key for key, r in zip(keys, rows) if r["status"] == "shortlist" and "human" in r["lanes"]}
    minutes = payload.get("review_minutes", {})
    observed = set(payload.get("completed_lanes", ())) | {lane for row in rows for lane in row["lanes"]}
    comparison = {}
    for lane in LANES:
        found = {key for key, r in zip(keys, rows) if lane in r["lanes"] and r["status"] == "shortlist"}
        duration = minutes.get(lane)
        if lane not in observed:
            comparison[lane] = {"status": "not_run"}
            continue
        comparison[lane] = {"status": "observed", "shortlisted": len(found),
                            "additional_vs_human": None if lane == "human" else len(found - baseline),
                            "shortlisted_per_review_hour": len(found) * 60 / duration
                            if isinstance(duration, (int, float)) and math.isfinite(duration) and duration > 0 else None}
    mechanism_queue = sorted((r for r in rows if r["mechanism_assessment"]["level"] > 0),
                             key=lambda r: (r["human_outcome"] == "harm",
                                            r["human_outcome"] == "negative",
                                            -r["mechanism_assessment"]["level"],
                                            r["indication"], r["drugs"]))
    return {"shortlist": ranked, "mechanism_queue": mechanism_queue, "review_queue": sorted((r for r in rows if r["status"] != "shortlist"),
             key=lambda r: (r["indication"], r["drugs"])), "lane_comparison": comparison}


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("input")
    cli.add_argument("--out", required=True)
    args = cli.parse_args()
    with open(args.input, encoding="utf-8") as inp:
        result = run(json.load(inp))
    with open(args.out, "w", encoding="utf-8") as out:
        json.dump(result, out, indent=2)
        out.write("\n")
