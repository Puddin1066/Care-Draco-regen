"""Build an evidence-review queue from published DRACO predictions.

Default mode (legacy): DRACO top-3 table only.
Dual mode (--dual): join DRACO published scores with RepurposeDrugs clinical RDS,
with optional curated MeSH allowlist (--use-allowlist) and FDA Orange Book +
OptimusKG automated gate enrichment (--enrich-gates).

No inference of efficacy or safety from a model score.
"""
from __future__ import annotations

import argparse
import csv
from pathlib import Path

from rank import GATES, WEIGHTS


def _legacy_draco_queue(input_path: Path, out_path: Path) -> int:
    required = {
        "condition_id",
        "condition_name",
        "drug1_id",
        "drug1_name",
        "drug2_id",
        "drug2_name",
        "scores",
    }
    fields = [
        "condition_id",
        "disease",
        "drug_a_id",
        "drug_a",
        "drug_b_id",
        "drug_b",
        "source",
        "draco_score",
        "evidence_urls",
        *GATES,
        *WEIGHTS,
    ]
    rows = {}
    with input_path.open(newline="", encoding="utf-8-sig") as f:
        rd = csv.DictReader(f)
        if not required.issubset(rd.fieldnames or []):
            raise ValueError("Unexpected upstream schema")
        for x in rd:
            if x["drug1_id"] == x["drug2_id"]:
                continue
            key = (x["condition_id"], *sorted([x["drug1_id"], x["drug2_id"]]))
            row = dict(
                condition_id=x["condition_id"],
                disease=x["condition_name"],
                drug_a_id=x["drug1_id"],
                drug_a=x["drug1_name"],
                drug_b_id=x["drug2_id"],
                drug_b=x["drug2_name"],
                source=input_path.name,
                draco_score=x["scores"],
                evidence_urls="",
                **dict.fromkeys(GATES, "unknown"),
                **dict.fromkeys(WEIGHTS, ""),
            )
            if key not in rows or float(row["draco_score"]) > float(rows[key]["draco_score"]):
                rows[key] = row
    with out_path.open("w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=fields)
        w.writeheader()
        w.writerows(rows.values())
    return len(rows)


def _dual_queue(
    draco_root: Path,
    rd_root: Path,
    out_path: Path,
    table: str,
    priority_only: bool,
    use_allowlist: bool = False,
    enrich_gates: bool = False,
    ob_dir: Path = Path("private/orange_book"),
    okg_dir: Path = Path("private/optimuskg"),
) -> int:
    from draco import load_all_published_predictions, load_published_predictions
    from harmonize import join_dual_model
    from regen_diseases import get_mesh_allowlist
    from repurposedrugs import load_clinical_links

    if table == "all":
        draco_rows = load_all_published_predictions(draco_root)
    else:
        draco_rows = load_published_predictions(draco_root, table=table)
    rd = load_clinical_links(rd_root)
    allowlist = get_mesh_allowlist() if use_allowlist else None
    joined = join_dual_model(
        draco_rows,
        rd["mono"],
        rd["combi"],
        priority_only=priority_only,
        mesh_allowlist=allowlist,
    )
    rows = []
    for j in joined:
        row = {**j, **dict.fromkeys(GATES, "unknown"), **dict.fromkeys(WEIGHTS, "")}
        rows.append(row)

    if enrich_gates:
        from gates_enrichment import OptimusKGIndex, OrangeBookIndex, enrich_rows_with_gates

        ob_index = OrangeBookIndex(ob_dir)
        okg_index = OptimusKGIndex(okg_dir)
        rows = enrich_rows_with_gates(rows, ob_index, okg_index, allowlist=allowlist)

    base_fields = [
        "condition_id",
        "disease",
        "priority_category",
        "drug_a_id",
        "drug_a",
        "drug_b_id",
        "drug_b",
        "source",
        "draco_score",
        "rd_combo_hit",
        "rd_combo_phase",
        "rd_combo_max_phase",
        "rd_combo_refs",
        "rd_mono_a_hit",
        "rd_mono_a_max_phase",
        "rd_mono_b_hit",
        "rd_mono_b_max_phase",
        "rd_mono_refs",
        "evidence_urls",
        "join_key_disease",
        "join_key_drugs",
        *GATES,
        *WEIGHTS,
    ]
    extra_fields = [
        "approved_fdc_in_ob",
        "clinical_signal_strength",
        "automated_flags",
        "mechanism_notes",
        "gates_passed",
        "gates_failed",
        "gates_unknown",
    ]
    fields = base_fields + (extra_fields if enrich_gates else [])
    with out_path.open("w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=fields, extrasaction="ignore")
        w.writeheader()
        w.writerows(rows)
    return len(rows)


def main():
    p = argparse.ArgumentParser()
    p.add_argument(
        "--input",
        default="upstream/final_result_tables_mapping/top_3_triplets_per_condition_w_names.csv",
    )
    p.add_argument("--out", default="evidence.csv")
    p.add_argument("--dual", action="store_true", help="Join DRACO tables with RepurposeDrugs RDS")  # pragma: allowlist secret
    p.add_argument("--draco-root", default="upstream")
    p.add_argument("--rd-root", default="upstream_repurposedrugs")
    p.add_argument(
        "--table",
        default="top_3_triplets_per_condition_w_names.csv",
        choices=[
            "all",
            "top_3_triplets_per_condition_w_names.csv",
            "triplets_pass_threshold_w_names.csv",
            "clinical_trials_with_proposed_second_drugs_w_names.csv",
        ],
    )
    p.add_argument(
        "--all-diseases",
        action="store_true",  # pragma: allowlist secret
        help="In dual mode, do not restrict to ReGen priority keyword matches",
    )
    p.add_argument(
        "--use-allowlist",
        action="store_true",  # pragma: allowlist secret
        help="Use curated 9-seed / 10-MeSH ID allowlist (excludes MDD)",
    )
    p.add_argument(
        "--enrich-gates",
        action="store_true",  # pragma: allowlist secret
        help="Enrich automated gates from FDA Orange Book + OptimusKG",
    )
    a = p.parse_args()
    out = Path(a.out)
    if a.dual:
        n = _dual_queue(
            Path(a.draco_root),
            Path(a.rd_root),
            out,
            table=a.table,
            priority_only=not a.all_diseases,
            use_allowlist=a.use_allowlist,
            enrich_gates=a.enrich_gates,
        )
        print(
            f"{n} dual-model predictions queued for evidence review; "
            "human sign-off required on safety_acceptable and not_common_offlabel"
        )
    else:
        n = _legacy_draco_queue(Path(a.input), out)
        print(f"{n} unique predictions queued; eligibility unverified")


if __name__ == "__main__":
    main()
