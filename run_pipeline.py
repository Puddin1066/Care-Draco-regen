"""End-to-end dual-model screening runner for Care-Draco-regen.

Steps:
1) Fingerprint DRACO published tables
2) Import RepurposeDrugs clinical RDS
3) Join curated MeSH allowlist (9 seed diseases / 10 MeSH IDs, MDD excluded)
   against RepurposeDrugs exact disease mappings
4) Enrich 9 automated ReGen screening gates from FDA Orange Book + OptimusKG
   while preserving human sign-off on safety_acceptable & not_common_offlabel
5) Emit evidence.csv, ranked.csv, shortlist.csv, curated_mesh_allowlist.json,
   and run_summary.json under private/
"""
from __future__ import annotations

import argparse
import csv
import json
from pathlib import Path

from bootstrap import __doc__ as _bootstrap_doc  # noqa: F401
import benchmark
import draco
import repurposedrugs
from ingest import _dual_queue
from rank import GATES, assess
from regen_diseases import (
    attach_model_names,
    build_seed_library,
    get_mesh_allowlist,
    write_library,
)


def _int_phase(val) -> int:
    if val in (None, ""):
        return -1
    try:
        return int(float(val))
    except (TypeError, ValueError):
        return -1


def _ranking_sort_key(r: dict) -> tuple:
    """Rank by gates cleared, positive clinical signal strength, and DRACO score."""
    c_p = _int_phase(r.get("rd_combo_max_phase"))
    a_p = _int_phase(r.get("rd_mono_a_max_phase"))
    b_p = _int_phase(r.get("rd_mono_b_max_phase"))
    has_pos_combo = c_p >= 1
    has_pos_both_mono = a_p >= 1 and b_p >= 1
    has_pos_any_mono = a_p >= 1 or b_p >= 1
    passed = int(r.get("gates_passed") or sum(1 for g in GATES if r.get(g) == "yes"))
    failed = int(r.get("gates_failed") or sum(1 for g in GATES if r.get(g) == "no"))
    no_fdc = not bool(r.get("approved_fdc_in_ob"))
    return (
        r.get("status") == "rankable",
        r["regen_score"] if r.get("regen_score") is not None else -1,
        failed == 0,
        passed,
        has_pos_combo,
        c_p if has_pos_combo else -1,
        has_pos_both_mono,
        has_pos_any_mono,
        max(a_p, b_p),
        no_fdc,
        float(r["draco_score"]) if r.get("draco_score") not in (None, "") else -1.0,
    )


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--draco-root", default="upstream")
    p.add_argument("--rd-root", default="upstream_repurposedrugs")
    p.add_argument("--out-dir", default="private")
    p.add_argument(
        "--table",
        default="all",
        choices=[
            "all",
            "top_3_triplets_per_condition_w_names.csv",
            "triplets_pass_threshold_w_names.csv",
            "clinical_trials_with_proposed_second_drugs_w_names.csv",
        ],
    )
    p.add_argument("--all-diseases", action="store_true")  # pragma: allowlist secret
    p.add_argument("--use-allowlist", action="store_true", default=True)  # pragma: allowlist secret
    p.add_argument("--no-allowlist", dest="use_allowlist", action="store_false")
    p.add_argument("--enrich-gates", action="store_true", default=True)  # pragma: allowlist secret
    p.add_argument("--no-enrich-gates", dest="enrich_gates", action="store_false")
    p.add_argument("--top", type=int, default=60)
    a = p.parse_args()

    out_dir = Path(a.out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)  # pragma: allowlist secret

    manifest = draco.fingerprint_tables(a.draco_root)
    rd_root = repurposedrugs.ensure_upstream(a.rd_root)
    rd_csvs = repurposedrugs.export_clinical_csv(rd_root, out_dir)

    evidence_path = out_dir / "evidence.csv"
    n = _dual_queue(
        Path(a.draco_root),
        rd_root,
        evidence_path,
        table=a.table,
        priority_only=not a.all_diseases,
        use_allowlist=a.use_allowlist,
        enrich_gates=a.enrich_gates,
        ob_dir=out_dir / "orange_book",
        okg_dir=out_dir / "optimuskg",
    )

    if a.table == "all":
        draco_rows = draco.load_all_published_predictions(a.draco_root)
    else:
        draco_rows = draco.load_published_predictions(a.draco_root, table=a.table)
    draco_names = {r["condition_id"]: r["condition_name"] for r in draco_rows}
    rd = repurposedrugs.load_clinical_links(rd_root)
    rd_names = sorted({r["disease_name"] for r in rd["mono"] + rd["combi"]})
    library = attach_model_names(build_seed_library(), draco_names, rd_names)
    write_library(out_dir / "regen_disease_library.json", library)
    if a.use_allowlist:
        (out_dir / "curated_mesh_allowlist.json").write_text(
            json.dumps(get_mesh_allowlist(), indent=2)
        )

    with evidence_path.open(newline="", encoding="utf-8") as f:
        rows = list(csv.DictReader(f))
    ranked = []
    for r in rows:
        status, score, reason = assess(r)
        ranked.append(dict(r, status=status, regen_score=score, reason=reason))
    ranked.sort(key=_ranking_sort_key, reverse=True)  # pragma: allowlist secret

    ranked_path = out_dir / "ranked.csv"
    if ranked:
        fields = list(ranked[0].keys())
        with ranked_path.open("w", newline="", encoding="utf-8") as f:
            w = csv.DictWriter(f, fieldnames=fields)
            w.writeheader()
            w.writerows(ranked)

    zero_fail = [r for r in ranked if int(r.get("gates_failed") or 0) == 0]
    shortlist_path = out_dir / "shortlist.csv"
    if zero_fail:
        with shortlist_path.open("w", newline="", encoding="utf-8") as f:
            w = csv.DictWriter(f, fieldnames=list(zero_fail[0].keys()))
            w.writeheader()
            w.writerows(zero_fail)

    top = ranked[: a.top]
    summary = {
        "draco_manifest": manifest,
        "repurposedrugs_exports": {k: str(v) for k, v in rd_csvs.items()},
        "n_evidence_rows": n,
        "n_zero_fail_rows": len(zero_fail),
        "n_9_of_11_passed": sum(1 for r in zero_fail if int(r.get("gates_passed") or 0) >= 9),
        "use_allowlist": a.use_allowlist,
        "enrich_gates": a.enrich_gates,
        "priority_only": not a.all_diseases,
        "table": a.table,
        "draco_inference": draco.inference_readiness(a.draco_root),
        "benchmark": benchmark.status(),
        "top_for_review": [
            {
                "rank": idx,
                "condition_id": r.get("condition_id"),
                "disease": r.get("disease"),
                "priority_category": r.get("priority_category"),
                "drug_a": r.get("drug_a"),
                "drug_b": r.get("drug_b"),
                "draco_score": r.get("draco_score"),
                "gates_passed": r.get("gates_passed"),
                "gates_failed": r.get("gates_failed"),
                "gates_unknown": r.get("gates_unknown"),
                "clinical_signal_strength": r.get("clinical_signal_strength"),
                "approved_fdc_in_ob": r.get("approved_fdc_in_ob"),
                "automated_flags": r.get("automated_flags"),
                "mechanism_notes": r.get("mechanism_notes"),
                "status": r.get("status"),
                "reason": r.get("reason"),
                "evidence_urls": r.get("evidence_urls"),
            }
            for idx, r in enumerate(top, 1)
        ],
        "human_signoff_required": [
            "safety_acceptable (DDI review, nephrotoxicity/hyperkalemia, black-box warnings, market withdrawals like Ranitidine NDMA)",
            "not_common_offlabel (routine clinical off-label use vs true novel repurposing)",  # pragma: allowlist secret
            "clinical_efficacy_adjudication (e.g., lipid-lowering in diabetics vs glycemic progression; transplant vs native CKD; negative RCT follow-ups)",
            "6 ReGen rubric weights (human_efficacy 40, safety 20, mechanistic_rationale 15, nonclinical 10, regimen 10, stratification 5)",
        ],
    }
    (out_dir / "run_summary.json").write_text(json.dumps(summary, indent=2))
    print(
        json.dumps(
            {
                "n_evidence_rows": n,
                "n_zero_fail_rows": len(zero_fail),
                "ranked": str(ranked_path),
                "shortlist": str(shortlist_path),
                "summary": str(out_dir / "run_summary.json"),
            },
            indent=2,
        )
    )


if __name__ == "__main__":
    main()
