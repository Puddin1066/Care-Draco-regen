#!/usr/bin/env python3
"""Rank every triplet in the three raw DRACO tables by combined model score.

Input is private/draco_universe_all_tables.csv (build_draco_universe.py): 1,769
conditions, no eligibility filter. Model scores and flags are joined on, all computed
by the same code paths as the earlier 947-row list:

  TxGNN     scripts/txgnn/score_txgnn.py   -> private/txgnn_drug_scores_full.csv
  Madrigal  scripts/madrigal/score_madrigal.py -> private/madrigal_pair_scores_full.csv
  Flags     flag_approval_combos (cross-indication, one-sided approval),
            flag_combination_products (FDA / EMA), flag_foreign_combination_products,
            cost_burden_flag (label only)

Rank = composite_rank.score() over every triplet all three models scored. Flags and
the cost-burden label are columns only. Triplets a model could not score are kept and
appended after the ranked rows with an empty rank, as in full_ranking.py.

Percentiles are computed over the larger pool, so composite scores and ranks of the
earlier 718 scored rows are not comparable with the earlier list.
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path
from typing import Dict, Tuple

import pandas as pd

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))

import composite_rank as cr  # noqa: E402
import flag_approval_combos as approval  # noqa: E402
import flag_combination_products as fda  # noqa: E402
import flag_foreign_combination_products as foreign  # noqa: E402
import full_ranking as base  # noqa: E402
from cost_burden_flag import classify_condition, load_profiles  # noqa: E402

KEY = ["condition_id", "drug_a_id", "drug_b_id"]
OUTPUT_COLUMNS = [
    "rank", "pair", "condition", "composite", "draco_score", "txgnn_pair_score",
    "madrigal_interaction_score", "cost_burden_flag", *base.APPROVAL_FLAGS,
    "scoring_coverage", "partial_score", "cost_burden_basis",
    "condition_id", "drug_a_id", "drug_b_id", "draco_tables", "in_raw_draco_tables",
    "in_previous_947", "previous_status", "newly_scored",
]


def pair_key(a: pd.Series, b: pd.Series) -> pd.Series:
    return pd.Series(list(zip(*[a.where(a <= b, b), b.where(a <= b, a)])), index=a.index)


def join_txgnn(frame: pd.DataFrame, scores_csv: Path) -> pd.DataFrame:
    scores = pd.read_csv(scores_csv, dtype={"drug_id": str, "mesh_id": str}, low_memory=bool(0))
    scores = scores.dropna(subset=["txgnn_indication_score"]).drop_duplicates(["drug_id", "mesh_id"])
    lookup: Dict[Tuple[str, str], float] = {(d, m): s for d, m, s in zip(scores["drug_id"], scores["mesh_id"], scores["txgnn_indication_score"])}
    frame = frame.copy()
    frame["txgnn_drug1_indication"] = [lookup.get((d, c)) for d, c in zip(frame["drug_a_id"], frame["condition_id"])]
    frame["txgnn_drug2_indication"] = [lookup.get((d, c)) for d, c in zip(frame["drug_b_id"], frame["condition_id"])]
    return frame


def join_madrigal(frame: pd.DataFrame, scores_csv: Path) -> pd.DataFrame:
    scores = pd.read_csv(scores_csv, dtype=str)
    scores = scores[scores["madrigal_status"] == "scored"]
    scores["pair_key"] = pair_key(scores["drug_a_id"], scores["drug_b_id"])
    lookup = dict(zip(scores["pair_key"], scores["madrigal_interaction_score"].astype(float)))
    frame = frame.copy()
    frame["pair_key"] = pair_key(frame["drug_a_id"], frame["drug_b_id"])
    frame["madrigal_interaction_score"] = frame["pair_key"].map(lookup)
    return frame


def add_product_flags(frame: pd.DataFrame, orange_book: Path, ema_csv: Path) -> pd.DataFrame:
    """Combination-product flags depend only on the drug pair, so compute once per pair."""
    all_products = fda.load_orange_book(orange_book)
    fda_products = [item for item in all_products if item["authority"] == "FDA"]
    ema, curated = foreign.ema_products(ema_csv), foreign.curated_products()
    pairs = frame.drop_duplicates("pair_key")[["pair_key", "drug_a", "drug_b"]]
    existing, foreign_flag = {}, {}
    for key, a, b in zip(pairs["pair_key"], pairs["drug_a"], pairs["drug_b"]):
        existing[key] = fda.flag_for(a, b, fda.match_pair(a, b, all_products))[0]
        ema_hits, curated_hits = fda.match_pair(a, b, ema), fda.match_pair(a, b, curated)
        blocked = fda.match_pair(a, b, fda_products)
        foreign_flag[key] = foreign.YES if (ema_hits or curated_hits) and not blocked else foreign.NO
    frame = frame.copy()
    frame["existing_combination_product"] = frame["pair_key"].map(existing)
    frame["foreign_combination_product_not_fda"] = frame["pair_key"].map(foreign_flag)
    return frame


def add_approval_flags(frame: pd.DataFrame, kg: Path, mapping: Path) -> pd.DataFrame:
    graph, targets = approval.load_graph(kg), approval.load_target_nodes(mapping)
    rows = frame[["condition_id", "condition", "drug_a_id", "drug_a", "drug_b_id", "drug_b"]].to_dict("records")
    results = [approval.classify(row, graph, targets) for row in rows]
    frame = frame.copy()
    frame[approval.CROSS] = [r[approval.CROSS] for r in results]
    frame[approval.ONE_DRUG] = [r[approval.ONE_DRUG] for r in results]
    return frame


def add_cost_burden(frame: pd.DataFrame, previous_master: pd.DataFrame) -> pd.DataFrame:
    profiles, citations = load_profiles(), base.master_citations(previous_master)
    labels = {c: classify_condition(c, profiles, citations) for c in frame["condition"].str.lower().unique()}
    frame = frame.copy()
    frame["cost_burden_flag"] = frame["condition"].str.lower().map(lambda c: labels[c][0])
    frame["cost_burden_basis"] = frame["condition"].str.lower().map(lambda c: labels[c][1])
    return frame


def missing_models(row: pd.Series) -> str:
    """Name what blocks a composite. The composite needs TxGNN for both drugs."""
    missing = []
    if pd.isna(row["draco_score"]):
        missing.append("DRACO")
    both, one = row[cr.TXGNN_COLS].notna().all(), row[cr.TXGNN_COLS].notna().any()
    if not both:
        missing.append("TxGNN (one drug only)" if one else "TxGNN")
    if pd.isna(row["madrigal_interaction_score"]):
        missing.append("Madrigal")
    return "not scored by: " + ", ".join(missing)


def rank_all(frame: pd.DataFrame) -> pd.DataFrame:
    ranked = cr.score(frame).sort_values("composite", ascending=bool(0), kind="stable").reset_index(drop=bool(1))
    ranked["rank"] = ranked.index + 1
    ranked["scoring_coverage"] = "all three models"
    scored_keys = set(map(tuple, ranked[KEY].values))
    rest = frame[[tuple(k) not in scored_keys for k in frame[KEY].values]]
    unscored = base.partial_scores(base.add_pair_and_txgnn(rest), ranked)
    unscored["scoring_coverage"] = unscored.apply(missing_models, axis=1)
    unscored = unscored.sort_values("partial_score", ascending=bool(0), na_position="last", kind="stable")
    return pd.concat([ranked, unscored], ignore_index=bool(1))


def add_previous_status(combined: pd.DataFrame, previous_master: pd.DataFrame) -> pd.DataFrame:
    old_scored = set(map(tuple, cr.score(previous_master)[KEY].values))
    old_all = set(map(tuple, previous_master[KEY].values))
    old_pair = {(c, *sorted((a, b))) for c, a, b in old_all}
    old_pair_scored = {(c, *sorted((a, b))) for c, a, b in old_scored}
    keys = [(c, *sorted((a, b))) for c, a, b in combined[KEY].values]
    combined = combined.copy()
    combined["previous_status"] = [
        "not in previous list" if k not in old_pair else ("scored" if k in old_pair_scored else "unscored") for k in keys
    ]
    is_scored = combined["rank"].notna()
    combined["newly_scored"] = ["yes" if s and p != "scored" else "no" for s, p in zip(is_scored, combined["previous_status"])]
    return combined


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--universe", type=Path, default=ROOT / "private/draco_universe_all_tables.csv")
    parser.add_argument("--txgnn", type=Path, default=ROOT / "private/txgnn_drug_scores_full.csv")
    parser.add_argument("--madrigal", type=Path, default=ROOT / "private/madrigal_pair_scores_full.csv")
    parser.add_argument("--mapping", type=Path, default=ROOT / "private/txgnn_disease_mapping_full.csv")
    parser.add_argument("--kg", type=Path, default=Path("/tmp/txgnn_data/kg_data/kg.csv"))
    parser.add_argument("--orange-book", type=Path, default=Path("/tmp/combo_sources/products.txt"))
    parser.add_argument("--ema-csv", type=Path, default=Path("/tmp/combo_sources/drugs_ema_2023.csv"))
    parser.add_argument("--previous-master", type=Path, default=ROOT / "private/novel_candidates_master.csv")
    parser.add_argument("--output", type=Path, default=ROOT / "private/full_ranking_all_draco_triplets.csv")
    args = parser.parse_args()

    universe = pd.read_csv(args.universe, dtype=str)
    universe["draco_score"] = universe["draco_score"].astype(float)
    previous = pd.read_csv(args.previous_master, low_memory=bool(0))

    frame = join_madrigal(join_txgnn(universe, args.txgnn), args.madrigal)
    frame = add_approval_flags(frame, args.kg, args.mapping)
    frame = add_product_flags(frame, args.orange_book, args.ema_csv)
    frame = add_cost_burden(frame, previous)

    combined = add_previous_status(rank_all(frame), previous)
    assert len(combined) == len(universe), "a row was dropped"
    assert combined[KEY].drop_duplicates().shape[0] == len(universe), "rows were duplicated or lost"
    combined[OUTPUT_COLUMNS].to_csv(args.output, index=bool(0))

    scored = combined["rank"].notna()
    print(f"wrote {args.output}")
    print(f"total rows {len(combined)}; ranked {int(scored.sum())}; unscored {int((~scored).sum())}")
    print("previous_status of ranked rows:\n" + combined[scored]["previous_status"].value_counts().to_string())
    print("previous_status of unscored rows:\n" + combined[~scored]["previous_status"].value_counts().to_string())
    print("newly_scored:", int((combined["newly_scored"] == "yes").sum()))
    print("unscored coverage:\n" + combined[~scored]["scoring_coverage"].value_counts().to_string())
    print(combined["cost_burden_flag"].value_counts().to_string())


if __name__ == "__main__":
    main()
