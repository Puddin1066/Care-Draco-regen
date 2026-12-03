#!/usr/bin/env python3
"""Flag pairs by how each drug's existing approvals relate to the nominated indication.

Two columns are added to the master list (plus a detail column each):

  cross_indication_combo
      Neither drug is approved for the target indication Z, both drugs are approved
      for something else, and the two drugs share no approved indication (X != Y != Z).

  one_drug_approved_for_indication
      Exactly one drug is approved for Z; the other is not (the potentiator).

Approval data is a PROXY, not a label-by-label regulatory check. It is the set of
`indication` edges in PrimeKG (DrugBank / DrugCentral label indications, mapped to
MONDO diseases), which is what TxGNN trains on. It is region-agnostic, so it does
not distinguish FDA from EMA or PMDA approval, and it can be incomplete or noisy.
Missing data is reported as `unknown`, never as a negative.

"Approved for Z" means an indication edge to the target disease node or to a node
one hop away in the MONDO hierarchy (parent or child), so a drug approved for
type 2 diabetes counts as approved for diabetes mellitus.

Does not change ranking. Adds:
  cross_indication_combo, cross_indication_detail
  one_drug_approved_for_indication, one_drug_approved_detail
"""

from __future__ import annotations

import argparse
from collections import defaultdict
from dataclasses import dataclass, field
from pathlib import Path
from typing import Dict, List, Optional, Set

import pandas as pd

import flag_combination_products as fda

YES = "true"  # pragma: allowlist secret
NO = "false"  # pragma: allowlist secret
UNKNOWN = "unknown"

CROSS = "cross_indication_combo"
CROSS_DETAIL = "cross_indication_detail"
ONE_DRUG = "one_drug_approved_for_indication"
ONE_DRUG_DETAIL = "one_drug_approved_detail"
COLUMN_SPECS = [
    (CROSS, "Cross-indication combo", "cat"),
    (CROSS_DETAIL, "Cross-indication detail", "text"),
    (ONE_DRUG, "One drug approved for indication", "cat"),
    (ONE_DRUG_DETAIL, "One-drug-approved detail", "text"),
]

KG_COLUMNS = ["relation", "x_index", "x_id", "x_type", "x_name", "y_index", "y_type", "y_name"]
DRUG_EVIDENCE_RELATIONS = {"indication", "contraindication", "off-label use", "drug_protein", "drug_effect"}
MAX_NAMES = 3

# (drug DrugBank id, condition MeSH id) -> reason. Pairs where the PrimeKG indication
# edge is a known artefact of an indication that only exists as a symptom of the
# target disease, so the drug is not approved for the disease itself.
LABEL_OVERRIDES: Dict[tuple, str] = {
    ("DB06262", "D010300"): "droxidopa label is neurogenic orthostatic hypotension, not Parkinson disease itself",
}


@dataclass
class ApprovalGraph:
    indications: Dict[str, Set[int]] = field(default_factory=lambda: defaultdict(set))
    neighbors: Dict[int, Set[int]] = field(default_factory=lambda: defaultdict(set))
    disease_names: Dict[int, str] = field(default_factory=dict)
    drugs_in_graph: Set[str] = field(default_factory=set)

    def related(self, nodes: Set[int]) -> Set[int]:
        expanded = set(nodes)
        for node in nodes:
            expanded |= self.neighbors.get(node, set())
        return expanded

    def label(self, nodes: Set[int]) -> str:
        """Most general approved diseases first (more hierarchy links means broader)."""
        ranked = sorted(nodes, key=lambda n: (-len(self.neighbors.get(n, ())), self.disease_names.get(n, "")))
        names: List[str] = []
        for node in ranked:
            name = self.disease_names.get(node, str(node)).replace(" (disease)", "")
            if name not in names:
                names.append(name)
        shown = names[:MAX_NAMES]
        return "; ".join(shown) + (f" (+{len(names) - MAX_NAMES} more)" if len(names) > MAX_NAMES else "")


def load_graph(kg_path: Path) -> ApprovalGraph:
    kg = pd.read_csv(kg_path, usecols=KG_COLUMNS, low_memory=False)
    graph = ApprovalGraph()

    drug_rows = kg[(kg["x_type"] == "drug") & kg["relation"].isin(DRUG_EVIDENCE_RELATIONS)]
    graph.drugs_in_graph = set(drug_rows["x_id"].astype(str))

    indication = drug_rows[drug_rows["relation"] == "indication"]
    for drug_id, node in zip(indication["x_id"].astype(str), indication["y_index"]):
        graph.indications[drug_id].add(int(node))
    graph.disease_names = dict(zip(indication["y_index"].astype(int), indication["y_name"]))

    hierarchy = kg[kg["relation"] == "disease_disease"]
    for left, right in zip(hierarchy["x_index"], hierarchy["y_index"]):
        graph.neighbors[int(left)].add(int(right))
        graph.neighbors[int(right)].add(int(left))
    named = pd.concat([hierarchy[["x_index", "x_name"]].rename(columns={"x_index": "i", "x_name": "n"}),
                       hierarchy[["y_index", "y_name"]].rename(columns={"y_index": "i", "y_name": "n"})])
    for node, name in zip(named["i"].astype(int), named["n"]):
        graph.disease_names.setdefault(node, name)
    return graph


def load_target_nodes(mapping_path: Path) -> Dict[str, int]:
    mapping = pd.read_csv(mapping_path, usecols=["mesh_id", "txgnn_node_index"], dtype=str).fillna("")
    return {row.mesh_id: int(row.txgnn_node_index) for row in mapping.itertuples() if row.txgnn_node_index}


def approvals(graph: ApprovalGraph, drug_id: str, condition_id: str) -> Set[int]:
    if (drug_id, condition_id) in LABEL_OVERRIDES:
        return set()
    return graph.indications.get(drug_id, set())


def classify(row: dict, graph: ApprovalGraph, targets: Dict[str, int]) -> Dict[str, str]:
    blank = {CROSS: UNKNOWN, CROSS_DETAIL: "", ONE_DRUG: UNKNOWN, ONE_DRUG_DETAIL: ""}
    target = targets.get(row["condition_id"])
    ids = (row["drug_a_id"], row["drug_b_id"])
    names = (row["drug_a"], row["drug_b"])
    if target is None:
        blank[CROSS_DETAIL] = blank[ONE_DRUG_DETAIL] = "target indication not mapped to the knowledge graph"
        return blank
    missing = [name for name, drug_id in zip(names, ids) if drug_id not in graph.drugs_in_graph]
    if missing:
        blank[CROSS_DETAIL] = blank[ONE_DRUG_DETAIL] = f"no approval data for {', '.join(missing)}"
        return blank

    target_zone = graph.related({target})
    approved = [approvals(graph, drug_id, row["condition_id"]) for drug_id in ids]
    on_target = [bool(nodes & target_zone) for nodes in approved]
    return {**one_drug_columns(row, graph, approved, on_target, target_zone),
            **cross_columns(row, graph, approved, on_target, target_zone)}


def one_drug_columns(row, graph, approved, on_target, target_zone) -> Dict[str, str]:
    names = (row["drug_a"], row["drug_b"])
    if on_target[0] != on_target[1]:
        index = 0 if on_target[0] else 1
        matched = approved[index] & target_zone
        detail = f"approved: {names[index]} ({graph.label(matched)}); potentiator: {names[1 - index]}"
        return {ONE_DRUG: YES, ONE_DRUG_DETAIL: detail}
    reason = "both drugs approved for the indication" if all(on_target) else "neither drug approved for the indication"
    return {ONE_DRUG: NO, ONE_DRUG_DETAIL: reason}


def cross_columns(row, graph, approved, on_target, target_zone) -> Dict[str, str]:
    names = (row["drug_a"], row["drug_b"])
    if any(on_target):
        return {CROSS: NO, CROSS_DETAIL: "a drug is already approved for the target indication"}
    if not all(approved):
        empty = [name for name, nodes in zip(names, approved) if not nodes]
        return {CROSS: NO, CROSS_DETAIL: f"no approved indication found for {', '.join(empty)}"}
    if approved[0] & graph.related(approved[1]):
        shared = approved[0] & graph.related(approved[1])
        return {CROSS: NO, CROSS_DETAIL: f"drugs share an approved indication ({graph.label(shared)})"}
    detail = (
        f"{names[0]}: {graph.label(approved[0])} | {names[1]}: {graph.label(approved[1])}"
        f" | target: {row['condition']}"
    )
    return {CROSS: YES, CROSS_DETAIL: detail}


def flag_rows(rows: List[dict], graph: ApprovalGraph, targets: Dict[str, int]) -> Dict[str, Dict[str, int]]:
    counts: Dict[str, Dict[str, int]] = {CROSS: defaultdict(int), ONE_DRUG: defaultdict(int)}
    for row in rows:
        result = classify(row, graph, targets)
        row.update(result)
        for column in counts:
            counts[column][result[column]] += 1
    return counts


def main(argv: Optional[List[str]] = None) -> None:
    root = Path(__file__).resolve().parents[1]
    parser = argparse.ArgumentParser()
    parser.add_argument("--master-csv", type=Path, default=root / "private/novel_candidates_master.csv")
    parser.add_argument("--master-html", type=Path, default=root / "private/master_table_view.html")
    parser.add_argument("--mapping", type=Path, default=root / "private/txgnn_disease_mapping.csv")
    parser.add_argument("--kg", type=Path, default=Path("/tmp/txgnn_data/kg_data/kg.csv"))
    args = parser.parse_args(argv)

    graph = load_graph(args.kg)
    targets = load_target_nodes(args.mapping)
    fieldnames, rows = fda.load_master(args.master_csv, COLUMN_SPECS)
    counts = flag_rows(rows, graph, targets)
    fda.save_master(args.master_csv, args.master_html, fieldnames, rows, COLUMN_SPECS)
    print(f"rows={len(rows)}")
    for column, tally in counts.items():
        print(column, dict(tally))


if __name__ == "__main__":
    main()
