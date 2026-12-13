"""CARE Dev Program: independent ReGen and commercial next decisions."""
import argparse
from collections import Counter
from datetime import date
from hashlib import sha256
import json
from pathlib import Path

from .approval_assets import asset_book
from .inventory import private_destination
from .regen_program import ACTION, index_unique, read_rows
from .regen_judge import sourced

COMMON = (
    "current_care_advantage", "us_market_review", "regulatory_path",
    "development_feasibility", "safety_exposure", "fto_review",
)
ROUTES = {
    "repurposing": (),
    "licensing": ("us_rights", "dossier_access", "supply"),
    "co_development": ("qualified_partner", "dossier_access"),
}
PROTECTIONS = (
    "five_year_nce", "seven_year_orphan", "three_year_new_investigations",
    "defensible_patent", "exclusive_product_license",
)
HARD_STOPS = {"stop_for_safety", "stop_for_futility"}


def assess(row, review, as_of):
    scope = row["scope"]
    route = row["commercial_route"]
    if not isinstance(scope, str) or not scope.strip():
        raise ValueError("A nonempty exact scope is required")
    if review is not None and review["scope"] != scope:
        raise ValueError("ReGen audit scope mismatch")
    gates = COMMON + ROUTES[route]
    statuses = {}
    for key in gates + PROTECTIONS:
        facts = [f for f in row.get("facts", []) if
                 f.get("gate") == key and f.get("scope") == scope and
                 sourced(f, as_of)]
        states = {f["state"] for f in facts}
        if not states <= {"pass", "fail", "potential"}:
            raise ValueError(f"Invalid state for {key}")
        state = (next(iter(states)) if len(states) == 1 else
                 "conflict" if states else "unknown")
        statuses[key] = {
            "status": state,
            "sources": sorted({source for f in facts for source in f["sources"]}),
        }
    passed = [key for key in PROTECTIONS if statuses[key]["status"] == "pass"]
    pending = [key for key in gates if statuses[key]["status"] != "pass"]
    failures = [key for key in gates if statuses[key]["status"] == "fail"]
    regen = review["decision"] if review is not None else "not_assessed"
    if regen not in ACTION and regen != "not_assessed":
        raise ValueError("Unknown upstream ReGen decision")
    if regen in HARD_STOPS or failures:
        commercial = "hold_for_documented_barrier"
    elif pending or not passed:
        commercial = "diligence_only"
    else:
        commercial = "ready_for_human_investment_review"
    return {
        "program_id": row["program_id"], "scope": scope,
        "commercial_route": route, "commercial_decision": commercial,
        "regen_decision": regen, "regen_next_action": ACTION.get(regen),
        "commercial_gates_unresolved": pending,
        "commercial_gates_failed": failures,
        "documented_protection_routes": passed, "gate_evidence": statuses,
        "approval_assets": asset_book(route, scope, row.get("approval_assets", []), as_of),
        "action_authorized": False,
    }


def run(args):
    programs = index_unique(read_rows(args.programs), "program_id")
    audit = index_unique(json.loads(args.regen_audit.read_text(encoding="utf-8")),
                         "program_id")
    if not set(audit) <= set(programs):
        raise ValueError("ReGen audit contains unmatched program IDs")
    rows = [assess(row, audit.get(key), args.as_of)
            for key, row in sorted(programs.items())]
    out = private_destination(args.out)
    out.mkdir(mode=0o700, parents=True, exist_ok=False)
    data = {"as_of": args.as_of.isoformat(), "programs": rows,
            "commercial_counts": dict(Counter(x["commercial_decision"] for x in rows)),
            "regen_counts": dict(Counter(x["regen_decision"] for x in rows)),
            "input_sha256": {"programs": sha256(args.programs.read_bytes()).hexdigest(),
                             "regen_audit": sha256(args.regen_audit.read_bytes()).hexdigest()},
            "official_determination": False}
    (out / "care-dev-program.json").write_text(
        json.dumps(data, indent=2, sort_keys=True) + "\n", encoding="utf-8")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("programs", "regen-audit", "out"):
        parser.add_argument("--" + name, required=True, type=Path)
    parser.add_argument("--as-of", required=True, type=date.fromisoformat)
    run(parser.parse_args())


if __name__ == "__main__":
    main()
