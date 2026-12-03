#!/usr/bin/env python3
"""Rank the diversity-capped top 50 by model composite, with flags as tiebreakers.

Primary key: the combined model score (DRACO, TxGNN, Madrigal composite), highest
first. Secondary key: a flag score built from the objective flags. No registry
evidence, combination-trial or verdict gate is used, and no row is filtered out.

  cross_indication_combo set                 +3  both drugs approved elsewhere, neither for the target
  one_drug_approved_for_indication set       +2  one drug approved for the target, the other is the potentiator
  genuine FDA combination product            -3  already marketed as a combination in the US
  foreign_combination_product_not_fda set  +1  proven abroad, no FDA product (a US gap)

The two approval flags are mutually exclusive. EMA-only hits of the existing flag
(Eucreas) are not FDA products and are not penalised. `unknown` scores zero.
The composite is continuous, so the flag score only matters for exact ties, which
are rare. Weights are judgement calls, held in FLAG_WEIGHTS.
"""

from __future__ import annotations

import argparse
from pathlib import Path

import pandas as pd

import improved_top50 as top50

YES = "true"  # pragma: allowlist secret
DESCENDING = bool(0)
FLAG_WEIGHTS = {
    "cross_indication_combo": 3,
    "one_drug_approved_for_indication": 2,
    "foreign_combination_product_not_fda": 1,
}
FDA_COMBO_PENALTY = -3
FLAG_SCORE = "flag_score"


def flag_score(frame: pd.DataFrame) -> pd.Series:
    score = sum(weight * (frame[column] == YES) for column, weight in FLAG_WEIGHTS.items())
    return score + FDA_COMBO_PENALTY * top50.is_genuine_fda_combo(frame)


def rank_by_flags(ranked: pd.DataFrame) -> pd.DataFrame:
    scored = ranked.rename(columns={"rank": "composite_rank"}).copy()
    scored[FLAG_SCORE] = flag_score(scored)
    ordered = scored.sort_values(["composite", FLAG_SCORE], ascending=DESCENDING).reset_index(drop=bool(1))
    ordered.insert(0, "rank", ordered.index + 1)
    return ordered


def main() -> None:
    root = Path(__file__).resolve().parents[1]
    parser = argparse.ArgumentParser()
    parser.add_argument("--master", type=Path, default=root / "private/novel_candidates_master.csv")
    parser.add_argument("--output", type=Path, default=root / "private/top50_flag_ranking.csv")
    parser.add_argument("--top", type=int, default=50)
    args = parser.parse_args()

    ordered = rank_by_flags(top50.build_top50(top50.load_master(args.master), args.top))
    columns = [
        "rank", "pair", "condition", "composite", "draco_score", "txgnn_pair_score", "madrigal_interaction_score", FLAG_SCORE, "cross_indication_combo", "one_drug_approved_for_indication",
        "existing_combination_product", "foreign_combination_product_not_fda", "composite_rank",
        "existing_combination_product_name", "one_drug_approved_detail",
    ]
    ordered[columns].to_csv(args.output, index=bool(0))
    print(ordered[FLAG_SCORE].value_counts().sort_index(ascending=DESCENDING).to_string())


if __name__ == "__main__":
    main()
