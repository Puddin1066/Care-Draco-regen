#!/usr/bin/env python3
"""Full, unfiltered ranking of every candidate triplet in the master list.

Source: private/novel_candidates_master.csv, which holds every triplet DRACO scored
for the DRACO-defined indications (drug A + drug B + condition).

Rank = combined model score, highest first: the DRACO / TxGNN / Madrigal percentile
composite from composite_rank.score(), computed over every triplet that all three
models scored. Nothing else affects order.

Cost-burden label and approval flags (cross-indication, one-sided approval,
combination product, foreign combination product) are carried as columns only. No
row is dropped, filtered or reordered because of them.

Triplets that one or more models could not score (mostly drugs Madrigal could not
map) have no combined score. They are NOT dropped: they are appended after the ranked
rows with `rank` empty and `scoring_coverage` naming the missing models. Their order
is a partial score (same weights, renormalised over the models that did score them)
and is informational only.
"""

from __future__ import annotations

import sys
from pathlib import Path
from typing import Dict

import pandas as pd

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))

import composite_rank as cr  # noqa: E402
from cost_burden_flag import classify_condition, load_profiles  # noqa: E402

MASTER = ROOT / "private" / "novel_candidates_master.csv"
OUT = ROOT / "private" / "full_ranking_all_scored.csv"

APPROVAL_FLAGS = [
    "cross_indication_combo",
    "one_drug_approved_for_indication",
    "existing_combination_product",
    "foreign_combination_product_not_fda",
]
CHANNEL_WEIGHTS = {"pct_draco": cr.W_DRACO, "pct_txgnn": cr.W_TXGNN, "pct_madrigal": cr.W_MADRIGAL}
CHANNEL_NAMES = {"pct_draco": "DRACO", "pct_txgnn": "TxGNN", "pct_madrigal": "Madrigal"}
OUTPUT_COLUMNS = [
    "rank", "pair", "condition", "composite", "draco_score", "txgnn_pair_score",
    "madrigal_interaction_score", "cost_burden_flag", *APPROVAL_FLAGS,
    "scoring_coverage", "partial_score", "cost_burden_basis",
]


def master_citations(master: pd.DataFrame) -> Dict[str, str]:
    """Condition -> cost citation, for conditions the master list marks as >$1B with a source."""
    sourced = master[(master["billion_dollar"] == "yes") & master["billion_dollar_citation"].notna()]
    return sourced.groupby(sourced["condition"].str.lower())["billion_dollar_citation"].first().to_dict()


def add_pair_and_txgnn(master: pd.DataFrame) -> pd.DataFrame:
    master = master.copy()
    master["pair"] = master["drug_a"] + " + " + master["drug_b"]
    master["txgnn_pair_score"] = master[cr.TXGNN_COLS].mean(axis=1)
    return master


def partial_scores(unscored: pd.DataFrame, scored: pd.DataFrame) -> pd.DataFrame:
    """Percentile each available channel against the fully scored pool; renormalise weights."""
    channels = {
        "pct_draco": ("draco_score", scored["draco_score"]),
        "pct_txgnn": ("txgnn_pair_score", scored["txgnn_pair_score"]),
        "pct_madrigal": ("madrigal_interaction_score", scored["madrigal_interaction_score"]),
    }
    weighted, weight_used = pd.Series(0.0, index=unscored.index), pd.Series(0.0, index=unscored.index)
    missing = pd.Series("", index=unscored.index)
    for pct_name, (column, reference) in channels.items():
        available = unscored[column].notna()
        pct = unscored[column].map(lambda v: (reference <= v).mean() if pd.notna(v) else float("nan"))
        weighted += pct.fillna(0) * CHANNEL_WEIGHTS[pct_name]
        weight_used += available * CHANNEL_WEIGHTS[pct_name]
        missing = missing.where(available, missing + CHANNEL_NAMES[pct_name] + " ")
    unscored = unscored.copy()
    unscored["partial_score"] = (weighted / weight_used.where(weight_used > 0)).round(6)
    unscored["scoring_coverage"] = "not scored by: " + missing.str.strip().str.replace(" ", ", ")
    return unscored


def main() -> None:
    raw = pd.read_csv(MASTER, low_memory=bool(0))
    ranked = cr.score(raw).sort_values("composite", ascending=bool(0), kind="stable").reset_index(drop=bool(1))
    ranked["rank"] = ranked.index + 1
    ranked["scoring_coverage"] = "all three models"

    key = ["condition_id", "drug_a_id", "drug_b_id"]
    scored_keys = set(map(tuple, ranked[key].values))
    unscored_raw = add_pair_and_txgnn(raw[[tuple(k) not in scored_keys for k in raw[key].values]])
    unscored = partial_scores(unscored_raw, ranked)
    unscored = unscored.sort_values("partial_score", ascending=bool(0), na_position="last", kind="stable")

    combined = pd.concat([ranked, unscored], ignore_index=bool(1))
    profiles, citations = load_profiles(), master_citations(raw)
    classified = combined["condition"].map(lambda c: classify_condition(c, profiles, citations))
    combined["cost_burden_flag"] = classified.map(lambda t: t[0])
    combined["cost_burden_basis"] = classified.map(lambda t: t[1])
    assert len(combined) == len(raw), "a row was dropped"
    assert combined[key].drop_duplicates().shape[0] == len(raw), "rows were duplicated or lost"
    combined[OUTPUT_COLUMNS].to_csv(OUT, index=bool(0))
    print(f"wrote {OUT}")
    print(f"master rows {len(raw)}; ranked (all three models) {len(ranked)}; appended unscored {len(unscored)}; output rows {len(combined)}")
    print(combined["cost_burden_flag"].value_counts().to_string())


if __name__ == "__main__":
    main()
