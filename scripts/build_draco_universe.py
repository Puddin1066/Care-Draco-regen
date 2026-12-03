#!/usr/bin/env python3
"""Build the unfiltered triplet universe from the three raw DRACO tables.

Every (condition, drug pair) in

  top_3_triplets_per_condition_w_names.csv
  triplets_pass_threshold_w_names.csv
  clinical_trials_with_proposed_second_drugs_w_names.csv

becomes one row. A pair is unordered, so (A, B) and (B, A) for the same condition
are one triplet. No eligibility filter is applied: no ReGen priority list, no
approval requirement, no score cutoff, no model-coverage requirement.

Rows from the earlier curated master list (private/novel_candidates_master.csv) that
are not in any DRACO table (RepurposeDrugs-only and benchmark rows) are kept so the
new list is a superset of the old one.

Output columns match what the TxGNN, Madrigal and flag scripts read from the master
list, plus provenance columns.
"""

from __future__ import annotations

import sys
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parent.parent
TABLE_DIR = ROOT / "upstream" / "final_result_tables_mapping"
MASTER = ROOT / "private" / "novel_candidates_master.csv"
OUT = ROOT / "private" / "draco_universe_all_tables.csv"

TABLES = {
    "top3": "top_3_triplets_per_condition_w_names.csv",
    "pass_threshold": "triplets_pass_threshold_w_names.csv",
    "clinical_trials": "clinical_trials_with_proposed_second_drugs_w_names.csv",
}
KEY = ["condition_id", "pair_low", "pair_high"]


def load_tables() -> pd.DataFrame:
    frames = []
    for tag, name in TABLES.items():
        table = pd.read_csv(TABLE_DIR / name, dtype=str)
        table = table.rename(columns={"drug1_id": "drug_a_id", "drug1_name": "drug_a", "drug2_id": "drug_b_id",
                                      "drug2_name": "drug_b", "condition_name": "condition", "scores": "draco_score"})
        table["draco_score"] = table["draco_score"].astype(float)
        table["draco_table"] = tag
        frames.append(table[["condition_id", "condition", "drug_a_id", "drug_a", "drug_b_id", "drug_b", "draco_score", "draco_table"]])
    return pd.concat(frames, ignore_index=bool(1))


def add_pair_key(frame: pd.DataFrame) -> pd.DataFrame:
    frame = frame.copy()
    frame["pair_low"] = frame[["drug_a_id", "drug_b_id"]].min(axis=1)
    frame["pair_high"] = frame[["drug_a_id", "drug_b_id"]].max(axis=1)
    return frame


def collapse(raw: pd.DataFrame) -> pd.DataFrame:
    raw = add_pair_key(raw)
    first = raw.drop_duplicates(KEY).set_index(KEY)
    grouped = raw.groupby(KEY)
    first["draco_score"] = grouped["draco_score"].max()
    first["draco_tables"] = grouped["draco_table"].agg(lambda s: "+".join(sorted(set(s))))
    return first.drop(columns=["draco_table"]).reset_index()


def main() -> None:
    raw = load_tables()
    universe = collapse(raw)
    universe["in_raw_draco_tables"] = "yes"

    previous = add_pair_key(pd.read_csv(MASTER, dtype=str))
    previous["in_previous_947"] = "yes"
    keep = previous[KEY + ["in_previous_947"]]
    universe = universe.merge(keep, on=KEY, how="left")
    universe["in_previous_947"] = universe["in_previous_947"].fillna("no")

    extra = previous[~previous.set_index(KEY).index.isin(universe.set_index(KEY).index)].copy()
    extra["draco_tables"] = "not in raw DRACO tables (RepurposeDrugs-only or benchmark row)"
    extra["in_raw_draco_tables"] = "no"
    extra["draco_score"] = pd.to_numeric(extra["draco_score"], errors="coerce")
    columns = ["condition_id", "condition", "drug_a_id", "drug_a", "drug_b_id", "drug_b", "draco_score",
               "draco_tables", "in_raw_draco_tables", "in_previous_947", "pair_low", "pair_high"]
    universe = pd.concat([universe[columns], extra[columns]], ignore_index=bool(1))
    universe = universe.sort_values(["condition_id", "pair_low", "pair_high"]).reset_index(drop=bool(1))
    assert universe[KEY].drop_duplicates().shape[0] == len(universe)
    universe.drop(columns=["pair_low", "pair_high"]).to_csv(OUT, index=bool(0))

    print(f"raw rows across 3 tables: {len(raw)}")
    print(f"unique triplets in raw DRACO tables: {int((universe.in_raw_draco_tables == 'yes').sum())}")
    print(f"non-DRACO rows kept from previous list: {len(extra)}")
    print(f"universe rows: {len(universe)}; conditions: {universe.condition_id.nunique()}; "
          f"unique drugs: {len(set(universe.drug_a_id) | set(universe.drug_b_id))}; "
          f"unique unordered pairs: {universe[['drug_a_id', 'drug_b_id']].apply(lambda r: tuple(sorted(r)), axis=1).nunique()}")
    print(f"previous 947 found in universe: {int((universe.in_previous_947 == 'yes').sum())} of {len(previous)}")
    sys.stdout.flush()


if __name__ == "__main__":
    main()
