"""Recover registry outcome comparisons without inferring clinical efficacy."""
import argparse
from collections import defaultdict
from decimal import Decimal, InvalidOperation
import hashlib
import json
from pathlib import Path

from .inventory import private_destination, write_jsonl
from .trial_results import NCT, get_id


def norm(text):
    return " ".join((text or "").casefold().split())


def finite(value):
    try:
        return Decimal(str(value)).is_finite()
    except InvalidOperation:
        return False


def extract(study, reviews):
    trial = get_id(study)
    protocol = study["protocolSection"]
    if protocol.get("designModule", {}).get("designInfo", {}).get("allocation") != "RANDOMIZED":
        return []
    arms = defaultdict(list)
    for arm in protocol.get("armsInterventionsModule", {}).get("armGroups", []):
        if arm.get("label"):
            arms[norm(arm["label"])].append(arm)
    rows = []
    outcomes = study.get("resultsSection", {}).get("outcomeMeasuresModule", {}).get("outcomeMeasures", [])
    for index, outcome in enumerate(outcomes):
        if outcome.get("type") != "PRIMARY":
            continue
        group_list = outcome.get("groups", [])
        groups = {g["id"]: g for g in group_list}
        if len(groups) != len(group_list):
            raise ValueError("Duplicate outcome-group ID")
        review = reviews.get((trial, index))
        if review is not None:
            if review["endpoint"] != outcome.get("title") or not review["basis"].strip():
                raise ValueError("Review endpoint or basis invalid")
            mappings = review["groups"]
            if set(mappings) != set(groups):
                raise ValueError("Review must cover precisely the reported groups")
            if any(v["title"] != groups[k].get("title") or not v["arms"] for k,v in mappings.items()):
                raise ValueError("Review group title or arm mismatch")
            keys = [norm(a) for v in mappings.values() for a in v["arms"]]
            if len(set(keys)) != len(keys) or any(len(arms.get(a, [])) != 1 for a in keys):
                raise ValueError("Nonunique or unknown protocol arms")
            linked = {g:[arms[norm(a)][0] for a in v["arms"]] for g,v in mappings.items()}
        else:
            linked = {g:arms[norm(v.get("title"))] for g,v in groups.items()
                      if len(arms.get(norm(v.get("title")), [])) == 1}
            counts = defaultdict(int)
            for v in linked.values():
                counts[norm(v[0]["label"])] += 1
            linked = {g:v for g,v in linked.items() if counts[norm(v[0]["label"])] == 1}
        # Keep categories separate. Do not infer a comparative estimate
        # from rows that have one arm each or duplicate group measurements.
        for cls in outcome.get("classes", []):
            for cat in cls.get("categories", []):
                ms = [m for m in cat.get("measurements", []) if m["groupId"] in linked
                      and finite(m.get("value"))]
                ids = {m["groupId"] for m in ms}
                if len(ids) < 2 or len(ids) != len(ms):
                    continue
                rows.append({
                    "trial_id": trial, "outcome_index": index, "endpoint": outcome.get("title"),
                    "time_frame": outcome.get("timeFrame"), "units": outcome.get("unitOfMeasure"),
                    "parameter_type": outcome.get("paramType"),
                    "class": cls.get("title"), "category": cat.get("title"),
                    "groups": {g: {"reported": groups[g], "protocol_arms": linked[g]} for g in sorted(ids)},
                    "measurements": ms,
                    "reported_analyses": [a for a in outcome.get("analyses", []) if
                        len(set(a.get("groupIds", []))) >= 2 and set(a["groupIds"]) <= ids],
                    "linkage": "reviewed" if review is not None else "exact_unique_label",
                    "review_basis": review["basis"] if review is not None else None,
                    "source": "https://clinicaltrials.gov/study/"+trial+"?tab=results",
                    "efficacy_adjudication": "not_assessed",
                })
    return rows


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--snapshot", type=Path, action="append", required=True)
    parser.add_argument("--review", type=Path, help="Private JSON array of trial-local outcome mappings.")
    parser.add_argument("--out", type=Path, required=True, help="New directory outside repository.")
    args = parser.parse_args()
    out = private_destination(args.out)
    study_index, reviews, input_hashes = {}, {}, []
    review_raw = args.review.read_bytes() if args.review else None
    for r in json.loads(review_raw) if review_raw else []:
        key = (r["trial_id"], r["outcome_index"])
        if key in reviews or not NCT.fullmatch(key[0]) or type(key[1]) is not int or key[1] < 0:
            raise ValueError("Invalid or duplicate review key")
        reviews[key] = r
    for path in args.snapshot:
        raw = path.read_bytes()
        digest = hashlib.sha256(raw).hexdigest()
        input_hashes.append(digest)
        obj = json.loads(raw)
        for page in obj.get("pages", [obj]):
            for study in page.get("studies", []):
                key = get_id(study)
                if not NCT.fullmatch(key):
                    raise ValueError("Invalid study ID")
                if key in study_index and study_index[key][0] != study:
                    raise ValueError("Conflicting trial snapshots")
                study_index.setdefault(key, (study, digest))
    if not study_index:
        raise ValueError("No study records in supplied snapshots")
    rows = []
    for trial, (study, digest) in sorted(study_index.items()):
        rows.extend(dict(row, snapshot_sha256=digest) for row in extract(study, reviews))
    if reviews.keys() - {(r["trial_id"],r["outcome_index"]) for r in rows if r["linkage"]=="reviewed"}:
        raise ValueError("Some reviewed mappings did not produce numeric comparisons")
    out.mkdir(mode=0o700, parents=True, exist_ok=False)
    data_path = out/"open-trial-comparisons.jsonl"
    write_jsonl(data_path, rows)
    manifest = {
        "input_sha256": input_hashes,
        "review_sha256": hashlib.sha256(review_raw).hexdigest() if review_raw else None,
        "output_sha256": hashlib.sha256(data_path.read_bytes()).hexdigest(),
        "registry_ids_read": len(study_index),
        "registry_ids_with_comparisons": len({r["trial_id"] for r in rows}),
        "reviewed_registry_ids": len({r["trial_id"] for r in rows if r["linkage"]=="reviewed"}),
        "comparison_rows": len(rows),
    }
    (out/"manifest.json").write_text(json.dumps(manifest,indent=2)+"\n")
    print(json.dumps(manifest))


if __name__ == "__main__":
    main()
