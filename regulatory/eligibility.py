"""Evidence-aware triage: the screen cannot authorize an IND."""
import argparse
import json
from datetime import date
from pathlib import Path

from .inventory import GATES, private_destination

BASES = {"primary_regulator_record", "primary_human_results", "verified_primary_document",
         "documented_analysis_with_primary_sources"}
GATE_BASES = {"human_efficacy": {"primary_human_results", "primary_regulator_record"}}


def classify(record, as_of):
    excluded, review = [], []
    for gate in GATES:
        item = record.get("adjudication", {}).get(gate, {})
        if not isinstance(item, dict):
            raise ValueError(f"{gate}: expected typed evidence object")
        status = item.get("status", "unknown")
        if status not in {"pass", "fail", "unknown"}:
            raise ValueError(f"{gate}: unrecognized decision")
        available = item.get("available_on")
        verified = item.get("verified_on")
        sources = item.get("sources")
        credible = (item.get("basis") in GATE_BASES.get(gate, BASES) and
                    isinstance(sources, list) and bool(sources) and
                    all(isinstance(url, str) and url.startswith("https://") for url in sources) and
                    bool(available) and bool(verified) and
                    date.fromisoformat(available) <= as_of and
                    date.fromisoformat(available) <= date.fromisoformat(verified))
        if not credible or status == "unknown":
            review.append(gate)
        elif status == "fail":
            excluded.append(gate)
    if excluded:
        state = "excluded_by_documented_gate"
    elif review:
        state = "review_required"
    else:
        state = "predicted_phase_ii_feasibility_not_fda_authorization"
    return {"id": record["id"], "state": state, "failed_gates": excluded, "open_gates": review,
            "fda_authorization": "not_determined_by_this_screen", "feature_cutoff": as_of.isoformat()}


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--input", type=Path, required=True, help="Private, explicitly adjudicated JSONL")
    p.add_argument("--output", type=Path, required=True, help="New private output file")
    p.add_argument("--as-of", type=date.fromisoformat, required=True)
    args = p.parse_args()
    with args.input.open() as src:
        work = [classify(json.loads(line), args.as_of) for line in src if line.strip()]
    with private_destination(args.output).open("x") as target:
        for row in work:
            target.write(json.dumps(row, sort_keys=True) + "\n")


if __name__ == "__main__":
    main()
