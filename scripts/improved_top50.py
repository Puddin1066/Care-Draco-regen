#!/usr/bin/env python3
"""Diversity-capped composite top 50 (v2), built on composite_rank.score.

Changes against the original top 50 (composite_rank.py over every fully scored triplet):

  1. Diabetes indications are capped at DIABETES_SLOTS rows. The slots go to the
     pairs the nomination rules pick (not a genuine FDA combination product,
     foreign-approved combination preferred, best v1 composite, one row per pair).
  2. Only rows with DRACO, TxGNN and Madrigal scores are eligible.
  3. The composite is recomputed with the same weights over the filtered pool, so
     percentile ranks change slightly.
  4. Both combination-product flags and both approval-structure flags are shown
     on every row; flags never remove or demote a row.
  5. Nominated rows (the nomination rules applied to the v1 top 50) are marked.
"""

from __future__ import annotations

import argparse
from pathlib import Path
import pandas as pd

import composite_rank

DIABETES_CONDITIONS = {"D003920", "D003924", "D003930"}
DIABETES_SLOTS = 3
NOMINATION_SLOTS = 12
KEY = ["condition_id", "drug_a_id", "drug_b_id"]
FLAG_COLUMNS = [
    "existing_combination_product", "existing_combination_product_name",
    "foreign_combination_product_not_fda",
    "cross_indication_combo", "one_drug_approved_for_indication",
    "cross_indication_detail", "one_drug_approved_detail", "foreign_combination_product_detail",
]
OUTPUT_COLUMNS = [
    "rank", "pair", "condition", "draco_score", "txgnn_pair_score", "madrigal_interaction_score",
    "composite", "existing_combination_product", "foreign_combination_product_not_fda",
    "cross_indication_combo", "one_drug_approved_for_indication", "nominated",
    "previous_rank", "previous_composite", "existing_combination_product_name",
    "foreign_combination_product_detail", "cross_indication_detail", "one_drug_approved_detail",
]


def load_master(path: Path) -> pd.DataFrame:
    header = pd.read_csv(path, nrows=0).columns
    text_columns = {column: str for column in FLAG_COLUMNS if column in header}
    master = pd.read_csv(path, dtype=text_columns)
    master[list(text_columns)] = master[list(text_columns)].fillna("")
    return master


def is_diabetes(frame: pd.DataFrame) -> pd.Series:
    return frame["condition_id"].isin(DIABETES_CONDITIONS)


def is_genuine_fda_combo(frame: pd.DataFrame) -> pd.Series:
    """Existing-combination hits that are FDA products (EMA-only hits such as Eucreas are not)."""
    named_ema = frame["existing_combination_product_name"].str.endswith("(EMA)")
    return (frame["existing_combination_product"] == "yes") & ~named_ema


def pair_key(frame: pd.DataFrame) -> pd.Series:
    return frame.apply(lambda row: frozenset((row["drug_a_id"], row["drug_b_id"])), axis=1)


def pick_diabetes_rows(previous: pd.DataFrame) -> pd.DataFrame:
    """Best-scoring eligible diabetes row per pair, foreign-approved combinations first."""
    candidates = previous[is_diabetes(previous) & ~is_genuine_fda_combo(previous)].copy()
    candidates["foreign"] = candidates["foreign_combination_product_not_fda"] == "true"  # pragma: allowlist secret
    candidates["pair_key"] = pair_key(candidates)
    candidates = candidates.sort_values(["foreign", "composite"], ascending=[False, False])
    return candidates.drop_duplicates("pair_key").head(DIABETES_SLOTS).drop(columns=["foreign", "pair_key"])


def build_pool(previous: pd.DataFrame) -> pd.DataFrame:
    non_diabetes = previous[~is_diabetes(previous)]
    return pd.concat([non_diabetes, pick_diabetes_rows(previous)])


def nominate(previous: pd.DataFrame, top: int) -> set:
    """Nomination rules applied to the v1 top rows: no genuine FDA combination, diabetes capped."""
    pool = build_pool(previous.head(top)).sort_values("composite", ascending=False)
    eligible = pool[~is_genuine_fda_combo(pool)].head(NOMINATION_SLOTS)
    return set(zip(eligible["condition_id"], eligible["drug_a_id"], eligible["drug_b_id"]))


def build_top50(master: pd.DataFrame, top: int) -> pd.DataFrame:
    previous = composite_rank.score(master)
    previous["previous_rank"] = previous.index + 1
    ranked = composite_rank.score(build_pool(previous).drop(columns="previous_rank"))
    ranked.insert(0, "rank", ranked.index + 1)

    lookup = previous.set_index(KEY)[["previous_rank", "composite"]].rename(columns={"composite": "previous_composite"})
    ranked = ranked.join(lookup, on=KEY)
    ranked["previous_rank"] = ranked["previous_rank"].where(ranked["previous_rank"] <= top).astype("Int64")
    chosen = nominate(previous, top)
    ranked["nominated"] = [("yes" if key in chosen else "no") for key in zip(*(ranked[c] for c in KEY))]
    return ranked.head(top)


def main() -> None:
    root = Path(__file__).resolve().parents[1]
    parser = argparse.ArgumentParser()
    parser.add_argument("--master", type=Path, default=root / "private/novel_candidates_master.csv")
    parser.add_argument("--output", type=Path, default=root / "private/composite_top50_v2.csv")
    parser.add_argument("--top", type=int, default=50)
    args = parser.parse_args()

    top50 = build_top50(load_master(args.master), args.top)
    top50[OUTPUT_COLUMNS].to_csv(args.output, index=bool(0))
    print(f"wrote {args.output}: {len(top50)} rows; diabetes rows={int(is_diabetes(top50).sum())}")


if __name__ == "__main__":
    main()
