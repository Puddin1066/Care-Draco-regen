#!/usr/bin/env python3
"""Replace broad MeSH ontology labels with the most specific supported source condition.

For each (drug pair, broad condition) row:
  1. Candidate specific terms are Draco-universe MeSH conditions whose TxGNN/PrimeKG disease node is a
     descendant of the broad label's node (PrimeKG disease_disease parent-child edges).
  2. A candidate is supported when the Draco trial table
     (upstream/cdcdb_triplets_preprocessing/drugcombo_max2_drugs_conditions_MeSH_IDs.txt) has trials
     for that MeSH code that include drug A and/or drug B (matched on DrugBank id).
  3. Among supported candidates, drop any that has a supported descendant (keep the leaves), prefer
     terms supported by both drugs, then the largest trial count.

Outcomes (resolution_status):
  replaced          broad label swapped for a more specific supported term
  already_specific  no narrower condition exists in the source data, label kept
  UNRESOLVED        narrower conditions exist but none is supported for this pair, or the label has no
                    TxGNN node; the broad label is NOT used as the specific term
No data is mocked: all inputs are real workspace files.
"""

from __future__ import annotations

import json
from collections import defaultdict
from functools import lru_cache
from pathlib import Path
from typing import Dict, List, Set, Tuple

import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
TRIALS_TXT = ROOT / "upstream" / "cdcdb_triplets_preprocessing" / "drugcombo_max2_drugs_conditions_MeSH_IDs.txt"
MAPPING_JSON = ROOT / "private" / "txgnn_disease_mapping_full.json"
FULL_RANKING_CSV = ROOT / "private" / "full_ranking_all_draco_triplets.csv"
PRIMEKG_DIR = Path("/tmp/txgnn_data/kg_data")
PRIMEKG_KG_CSV = PRIMEKG_DIR / "kg.csv"
PRIMEKG_DIRECTED_CSV = PRIMEKG_DIR / "kg_directed.csv"
PRIMEKG_NODE_CSV = PRIMEKG_DIR / "node.csv"
HIERARCHY_CSV = ROOT / "private" / "primekg_disease_parent_child.csv"

TRIAL_SOURCE = "Draco trial table (cdcdb drugcombo_max2 MeSH) + PrimeKG MONDO hierarchy"


def _disease_edges(path: Path, columns: List[str], names: Dict[str, str], by_name: bool) -> pd.DataFrame:
    chunks = []
    for chunk in pd.read_csv(path, usecols=columns, chunksize=500_000, dtype=str):
        chunks.append(chunk[chunk["relation"] == "disease_disease"])
    edges = pd.concat(chunks, ignore_index=bool(1))
    if by_name:
        return edges.rename(columns={"x_name": "parent", "y_name": "child"})[["parent", "child"]]
    for col in ("x_id", "y_id"):
        edges[col] = edges[col].str.replace(r"\.0$", "", regex=bool(1)).map(names)
    return edges.rename(columns={"x_id": "parent", "y_id": "child"})[["parent", "child"]].dropna()


def load_hierarchy() -> pd.DataFrame:
    """PrimeKG disease parent->child edges, cached after first build.

    kg_directed.csv carries the parent->child orientation but omits edges of grouped (MONDO_grouped) nodes.
    Those edges come from the symmetric kg.csv and are oriented by neighbour count (the broader term has
    more neighbours).
    """
    if HIERARCHY_CSV.exists():
        return pd.read_csv(HIERARCHY_CSV)
    nodes = pd.read_csv(PRIMEKG_NODE_CSV, sep="\t", dtype=str)
    names = dict(zip(nodes.loc[nodes["node_type"] == "disease", "node_id"], nodes.loc[nodes["node_type"] == "disease", "node_name"]))
    directed = _disease_edges(PRIMEKG_DIRECTED_CSV, ["relation", "x_id", "y_id"], names, by_name=bool(0))
    symmetric = _disease_edges(PRIMEKG_KG_CSV, ["relation", "x_name", "y_name"], names, by_name=bool(1))
    degree = symmetric["parent"].value_counts()
    known = set(zip(directed["parent"], directed["child"])) | set(zip(directed["child"], directed["parent"]))
    extra = {
        (a, b) if degree.get(a, 0) >= degree.get(b, 0) else (b, a)
        for a, b in zip(symmetric["parent"], symmetric["child"])
        if (a, b) not in known and degree.get(a, 0) != degree.get(b, 0)
    }
    edges = pd.concat([directed, pd.DataFrame(sorted(extra), columns=["parent", "child"])], ignore_index=bool(1)).drop_duplicates()
    edges.to_csv(HIERARCHY_CSV, index=bool(0))
    return edges


class ConditionResolver:
    def __init__(self) -> None:
        mappings = json.loads(MAPPING_JSON.read_text())["mappings"]
        self.node_by_mesh: Dict[str, str] = {
            m["mesh_id"]: m["txgnn_node_name"] for m in mappings if m.get("txgnn_node_name")
        }
        self.name_by_mesh: Dict[str, str] = {m["mesh_id"]: m["table_condition"] for m in mappings}
        edges = load_hierarchy()
        self.children: Dict[str, Set[str]] = defaultdict(set)
        for parent, child in zip(edges["parent"], edges["child"]):
            self.children[parent].add(child)
        trials = pd.read_csv(TRIALS_TXT, sep="\t", dtype=str)
        trials["drugs"] = trials["drugbank_identifiers"].str.split(";")
        self.drug_trials: Dict[Tuple[str, str], Set[str]] = defaultdict(set)
        for drugs, nct, code in zip(trials["drugs"], trials["nct_id"], trials["MESH_CODE"]):
            for drug in drugs:
                self.drug_trials[(drug, code)].add(nct)
        self.mesh_by_node: Dict[str, List[str]] = defaultdict(list)
        for mesh, node in self.node_by_mesh.items():
            self.mesh_by_node[node].append(mesh)

    @lru_cache(maxsize=None)
    def descendant_nodes(self, node: str) -> frozenset:
        seen: Set[str] = set()
        stack = [node]
        while stack:
            for child in self.children.get(stack.pop(), ()):
                if child not in seen:
                    seen.add(child)
                    stack.append(child)
        return frozenset(seen)

    def candidate_meshes(self, broad_mesh: str) -> List[str]:
        node = self.node_by_mesh[broad_mesh]
        return [m for d in self.descendant_nodes(node) for m in self.mesh_by_node.get(d, []) if m != broad_mesh]

    def support(self, mesh: str, drug_a_id: str, drug_b_id: str) -> Tuple[int, int, int]:
        trials_a = self.drug_trials.get((drug_a_id, mesh), set())
        trials_b = self.drug_trials.get((drug_b_id, mesh), set())
        return len(trials_a), len(trials_b), len(trials_a & trials_b)

    def resolve(self, broad_mesh: str, broad_label: str, drug_a_id: str, drug_b_id: str) -> dict:
        base = {
            "condition_broad_label": broad_label,
            "condition_broad_mesh_id": broad_mesh,
            "condition_specific_term": "",
            "condition_specific_mesh_id": "",
            "condition_trials_drug_a": 0,
            "condition_trials_drug_b": 0,
            "condition_trials_both": 0,
            "condition_alternate_terms": "",
            "condition_narrower_terms_in_source": 0,
            "condition_resolution_source": TRIAL_SOURCE,
        }
        if broad_mesh not in self.node_by_mesh:
            return {**base, "resolution_status": "UNRESOLVED", "resolution_note": "broad label has no TxGNN/PrimeKG node, cannot trace to narrower terms"}
        candidates = self.candidate_meshes(broad_mesh)
        base["condition_narrower_terms_in_source"] = len(candidates)
        if not candidates:
            return {
                **base,
                "condition_specific_term": broad_label,
                "condition_specific_mesh_id": broad_mesh,
                "resolution_status": "already_specific",
                "resolution_note": "no narrower condition exists under this label in the source data",
            }
        supported = {m: self.support(m, drug_a_id, drug_b_id) for m in candidates}
        supported = {m: s for m, s in supported.items() if s[0] or s[1]}
        if not supported:
            return {
                **base,
                "resolution_status": "UNRESOLVED",
                "resolution_note": f"{len(candidates)} narrower conditions exist but no trial pairs either drug with any of them",
            }
        supported_nodes = {self.node_by_mesh[m] for m in supported}
        leaves = {
            m: s
            for m, s in supported.items()
            if not ((self.descendant_nodes(self.node_by_mesh[m]) - {self.node_by_mesh[m]}) & supported_nodes)
        } or supported
        ranked = sorted(leaves.items(), key=lambda kv: (kv[1][0] > 0 and kv[1][1] > 0, kv[1][2], kv[1][0] + kv[1][1]), reverse=bool(1))
        best, (n_a, n_b, n_both) = ranked[0]
        alternates = "; ".join(f"{self.name_by_mesh[m]} ({m})" for m, _ in ranked[1:4])
        both = n_a > 0 and n_b > 0
        return {
            **base,
            "condition_specific_term": self.name_by_mesh[best],
            "condition_specific_mesh_id": best,
            "condition_trials_drug_a": n_a,
            "condition_trials_drug_b": n_b,
            "condition_trials_both": n_both,
            "condition_alternate_terms": alternates,
            "resolution_status": "replaced",
            "resolution_note": "supported by trials of both drugs" if both else "supported by trials of one drug only",
        }


def drugbank_ids(frame: pd.DataFrame) -> pd.DataFrame:
    """Attach drug_a_id / drug_b_id from the full Draco ranking table by (condition_id, unordered pair)."""
    def key(pair: str) -> str:
        return "|".join(sorted(x.strip().lower() for x in pair.split("+")))

    ranking = pd.read_csv(FULL_RANKING_CSV, usecols=["pair", "condition_id", "drug_a_id", "drug_b_id"])
    ranking["pair_key"] = ranking["pair"].map(key)
    ranking = ranking.drop(columns="pair").drop_duplicates(subset=["pair_key", "condition_id"])
    framed = frame.assign(pair_key=frame["pair"].map(key))
    merged = framed.merge(ranking, on=["pair_key", "condition_id"], how="left")
    merged[["drug_a_id", "drug_b_id"]] = merged[["drug_a_id", "drug_b_id"]].fillna("")
    return merged.drop(columns="pair_key")


def add_specific_conditions(frame: pd.DataFrame) -> pd.DataFrame:
    """Append condition_specific_term and resolution columns for every row of a ranked frame."""
    resolver = ConditionResolver()
    with_ids = drugbank_ids(frame)
    resolved = [
        resolver.resolve(str(r["condition_id"]), str(r["condition"]), str(r["drug_a_id"]), str(r["drug_b_id"]))
        for _, r in with_ids.iterrows()
    ]
    extra = pd.DataFrame(resolved, index=with_ids.index).drop(columns=["condition_broad_mesh_id"])
    return pd.concat([with_ids, extra], axis=1)


RANKED_CSV = ROOT / "private" / "cloud_full_six_factor_ranked.csv"
SPECIFIC_CSV = ROOT / "private" / "cloud_full_six_factor_ranked_specific_conditions.csv"


def main() -> None:
    ranked = pd.read_csv(RANKED_CSV, low_memory=bool(0))
    survivors = ranked[ranked["survives_filters"]].reset_index(drop=bool(1))
    out = add_specific_conditions(survivors)
    out.to_csv(SPECIFIC_CSV, index=bool(0))
    print(f"Wrote {len(out)} survivor rows to {SPECIFIC_CSV}")
    print(out["resolution_status"].value_counts().to_string())
    cols = ["final_rank", "pair", "condition_broad_label", "condition_specific_term", "resolution_status"]
    print(out[cols].head(20).to_string(index=bool(0)))


if __name__ == "__main__":
    main()
