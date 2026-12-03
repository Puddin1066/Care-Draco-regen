"""Coverage and power report for the evidence gate: what it tested, what evidence was missing, why the top held or moved.

A ranking that did not change under the gate is not evidence the gate is fine; it may mean the gate saw nothing.
This report states the pool tested, the evidence that failed each required field, and per top-N candidate whether it
cleared the gate on complete evidence or survived on other grounds.
"""
from __future__ import annotations

import argparse
import csv
import json
from collections import Counter
from pathlib import Path

from evidence_tagging import (
    CIRCUMSTANTIAL, INCOMPLETE, QUALIFIED, REQUIRED_FIELDS, TAGS_PATH,
    EVIDENCE_COLUMNS, load_tags, nct_ids, rank_rows, row_verdicts, gate_row, gated_ranking,
)

LOW_COVERAGE_SHARE = 0.5
Key = tuple[str, str, str]


def row_key(r: dict) -> Key:
    return (r.get("condition_id", ""), r.get("drug_a", ""), r.get("drug_b", ""))


def _reason_bucket(reason: str) -> str:
    if reason == "untagged":
        return "untagged (no tag on file)"
    if reason.startswith("tag lacks drug"):
        return "tag lacks a drug of the pair"
    if reason.startswith("tag indication"):
        return "tag indication does not match the row"
    return reason


def coverage(rows: list[dict], tags: dict) -> dict:
    """Pool size, how many candidates the gate could evaluate, and per-NCT verdicts broken down by failing field."""
    verdicts = [(r, row_verdicts(r, tags)) for r in rows]
    with_ncts = [r for r, v in verdicts if v]
    cited = {n for _, v in verdicts for n in v}
    labels = Counter(x.label for _, v in verdicts for x in v.values())
    citations = sum(len(v) for _, v in verdicts)
    incomplete_by_field = Counter(
        f for _, v in verdicts for x in v.values() if x.label == INCOMPLETE for f in x.tag.missing_fields
    )
    circumstantial_by_reason = Counter(
        _reason_bucket(x.reason) for _, v in verdicts for x in v.values() if x.label == CIRCUMSTANTIAL
    )
    rows_with_qualified = sum(1 for _, v in verdicts if any(x.qualified for x in v.values()))
    return {
        "pool_size": len(rows),
        "evaluated_with_cited_ncts": len(with_ncts),
        "no_ncts_cited_nothing_to_test": len(rows) - len(with_ncts),
        "rows_with_a_qualified_nct": rows_with_qualified,
        "distinct_ncts_cited": len(cited),
        "nct_citations": citations,
        "citations_by_label": {k: labels.get(k, 0) for k in (QUALIFIED, CIRCUMSTANTIAL, INCOMPLETE)},
        "incomplete_by_failed_field": {f: incomplete_by_field.get(f, 0) for f in REQUIRED_FIELDS},
        "circumstantial_by_reason": dict(circumstantial_by_reason),
        "tags_on_file": len(tags),
        "tags_complete": sum(1 for t in tags.values() if not t.missing_fields),
    }


def _credit_lost(before: dict, after: dict) -> list[str]:
    cols = ("rd_combo_max_phase", "rd_mono_a_max_phase", "rd_mono_b_max_phase")
    return [f"{c.replace('_max_phase', '')} P{before[c]}->{after[c] or 'none'}" for c in cols if before.get(c) and before[c] != after[c]]


def top_explanations(rows: list[dict], tags: dict, n: int = 10) -> list[dict]:
    """For each of the top-n gated candidates: gate outcome, qualified evidence kept, and movement against the ungated ranking."""
    legacy_rank = {row_key(r): i for i, r in enumerate(rank_rows(rows), 1)}
    gated_input = {row_key(r): r for r in rows}
    out = []
    for i, r in enumerate(gated_ranking(rows, tags)[:n], 1):
        raw = gated_input[row_key(r)]
        verdicts = row_verdicts(raw, tags)
        qualified = [f"{x.nct_id} ({x.reason})" for x in verdicts.values() if x.qualified]
        gated = gate_row(raw, tags)
        out.append({
            "gated_rank": i,
            "ungated_rank": legacy_rank[row_key(r)],
            "candidate": f"{r.get('drug_a')} + {r.get('drug_b')} on {r.get('disease')} ({r.get('condition_id')})",
            "passed_gate_with_complete_evidence": bool(qualified),
            "ncts_cited": len(verdicts),
            "qualified_evidence": qualified,
            "ncts_excluded": {
                "circumstantial": sum(x.label == CIRCUMSTANTIAL for x in verdicts.values()),
                "incomplete": sum(x.label == INCOMPLETE for x in verdicts.values()),
            },
            "trial_credit_removed": _credit_lost(raw, gated),
            "held_up_by_other_grounds": {
                "draco_score": r.get("draco_score"),
                "gates_passed": r.get("gates_passed"), "gates_failed": r.get("gates_failed"), "gates_unknown": r.get("gates_unknown"),
                "status": r.get("status"),
            },
        })
    return out


def displaced(rows: list[dict], tags: dict, n: int = 10) -> list[dict]:
    """Where the ungated top-n candidates land once only qualified evidence counts."""
    gated_rank = {row_key(r): i for i, r in enumerate(gated_ranking(rows, tags), 1)}
    return [
        {"ungated_rank": i, "gated_rank": gated_rank[row_key(r)], "ncts_cited": len(nct_ids(*(r.get(c, "") for c in EVIDENCE_COLUMNS))),
         "candidate": f"{r.get('drug_a')} + {r.get('drug_b')} on {r.get('disease')} ({r.get('condition_id')})"}
        for i, r in enumerate(rank_rows(rows)[:n], 1)
    ]


def warnings(cov: dict, top: list[dict]) -> list[str]:
    out = []
    if not cov["pool_size"]:
        return ["EMPTY POOL: the gate tested nothing."]
    share = cov["evaluated_with_cited_ncts"] / cov["pool_size"]
    if share < LOW_COVERAGE_SHARE:
        out.append(f"LOW COVERAGE: only {cov['evaluated_with_cited_ncts']} of {cov['pool_size']} candidates cite any NCT, so the gate could test {share:.0%} of the pool.")
    cites = cov["nct_citations"]
    qualified = cov["citations_by_label"][QUALIFIED]
    if cites and qualified / cites < LOW_COVERAGE_SHARE:
        out.append(f"MOST EVIDENCE MISSING: {cites - qualified} of {cites} NCT citations failed the gate ({qualified} qualified). Stability of the ranking is not a positive result at this coverage.")
    if cov["tags_complete"] == 0:
        out.append("NO COMPLETE TAGS: the registry holds no four-field record, so no trial evidence can move rank and every ranking change is vacuous.")
    no_trials = [t["gated_rank"] for t in top if t["ncts_cited"] == 0]
    if no_trials:
        out.append(f"ZERO-TRIAL TOP: gated ranks {no_trials} cite no NCT at all; the gate had nothing to test for them, so their position rests on DRACO score and non-trial gates, not on cleared evidence.")
    unsupported = [t["gated_rank"] for t in top if not t["passed_gate_with_complete_evidence"]]
    if unsupported:
        out.append(f"{len(unsupported)} of the top {len(top)} (gated ranks {unsupported}) have no qualified NCT and survive on other grounds only.")
    return out


def render(cov: dict, top: list[dict], warns: list[str], moved: list[dict] | None = None) -> str:
    lines = ["GATE COVERAGE AND POWER", ""]
    lines += [f"WARNING: {w}" for w in warns] + ([""] if warns else [])
    lines += [
        "1. What the gate tested",
        f"   Candidate pool: {cov['pool_size']}. Evaluated against the four-field requirement (cite at least one NCT): {cov['evaluated_with_cited_ncts']}. "
        f"No NCT cited, nothing to test: {cov['no_ncts_cited_nothing_to_test']}. Candidates with a qualified NCT: {cov['rows_with_a_qualified_nct']}.",
        f"   Distinct NCTs cited: {cov['distinct_ncts_cited']} ({cov['nct_citations']} candidate-NCT citations). Tags on file: {cov['tags_on_file']}, complete: {cov['tags_complete']}.",
        "2. Evidence missing (candidate-NCT citations)",
        "   " + ", ".join(f"{k}: {v}" for k, v in cov["citations_by_label"].items()),
        "   Incomplete, by failed field: " + ", ".join(f"{k}: {v}" for k, v in cov["incomplete_by_failed_field"].items()),
        "   Circumstantial, by reason: " + (", ".join(f"{k}: {v}" for k, v in cov["circumstantial_by_reason"].items()) or "none"),
        "3. Top candidates after the gate",
    ]
    for t in top:
        basis = ("PASSED with complete evidence: " + "; ".join(t["qualified_evidence"])) if t["passed_gate_with_complete_evidence"] else "NO qualified NCT, survives on other grounds"
        g = t["held_up_by_other_grounds"]
        lines.append(f"   #{t['gated_rank']} (ungated #{t['ungated_rank']}, {t['ncts_cited']} NCTs cited) {t['candidate']}: {basis}")
        lines.append(f"      NCTs excluded {t['ncts_excluded']}; trial credit removed: {', '.join(t['trial_credit_removed']) or 'none'}; "
                     f"DRACO {g['draco_score']}, gates passed/failed/unknown {g['gates_passed']}/{g['gates_failed']}/{g['gates_unknown']}, status {g['status']}")
    if moved:
        lines.append("   Ungated top candidates and where they land under the gate:")
        lines += [f"   ungated #{m['ungated_rank']} -> gated #{m['gated_rank']} ({m['ncts_cited']} NCTs cited) {m['candidate']}" for m in moved]
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description="Report what the evidence gate tested and why the top held or moved.")
    p.add_argument("--evidence", default="private/evidence.csv")
    p.add_argument("--tags", default=str(TAGS_PATH))
    p.add_argument("--top", type=int, default=10)
    p.add_argument("--json", action="store_true")  # pragma: allowlist secret
    a = p.parse_args(argv)
    with open(a.evidence, newline="", encoding="utf-8") as f:
        rows = list(csv.DictReader(f))
    tags = load_tags(Path(a.tags))
    cov, top, moved = coverage(rows, tags), top_explanations(rows, tags, a.top), displaced(rows, tags, a.top)
    warns = warnings(cov, top)
    if a.json:
        print(json.dumps({"coverage": cov, "top": top, "ungated_top_displaced": moved, "warnings": warns}, indent=2))
    else:
        print(render(cov, top, warns, moved))
    return 1 if warns else 0


if __name__ == "__main__":
    raise SystemExit(main())
