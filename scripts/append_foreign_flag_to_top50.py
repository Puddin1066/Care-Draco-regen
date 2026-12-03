#!/usr/bin/env python3
"""Append the combination-product flags to the existing composite top-50 table.

Joins on drug pair (order-insensitive) and condition. Does not re-rank or add rows.
"""

from __future__ import annotations

import argparse
from pathlib import Path

import pandas as pd

FLAG = "foreign_combination_product_not_fda"
DETAIL = "foreign_combination_product_detail"
EXISTING_FLAG = "existing_combination_product"
EXISTING_NAME = "existing_combination_product_name"
APPENDED = (EXISTING_FLAG, EXISTING_NAME, FLAG, DETAIL)


def pair_key(first: str, second: str) -> frozenset:
    return frozenset((first.strip().lower(), second.strip().lower()))


def append_flag(top: pd.DataFrame, master: pd.DataFrame) -> pd.DataFrame:
    lookup = {}
    for _, row in master.iterrows():
        lookup[(pair_key(row["drug_a"], row["drug_b"]), row["condition"].strip().lower())] = row
    values = {column: [] for column in APPENDED}
    for _, row in top.iterrows():
        first, second = row["pair"].split(" + ")
        source = lookup[(pair_key(first, second), row["condition"].strip().lower())]
        for column in APPENDED:
            values[column].append(source[column])
    result = top.drop(columns=[c for c in APPENDED if c in top.columns]).copy()
    for column in APPENDED:
        result[column] = values[column]
    return result


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--top50", type=Path, default=Path("/workspace/private/composite_top50.csv"))
    parser.add_argument("--master-csv", type=Path, default=Path("/workspace/private/novel_candidates_master.csv"))
    args = parser.parse_args()
    top = pd.read_csv(args.top50, dtype=str, keep_default_na=bool(0))
    master = pd.read_csv(args.master_csv, dtype=str, keep_default_na=bool(0))
    updated = append_flag(top, master)
    updated.to_csv(args.top50, index=bool(0))
    counts = updated[EXISTING_FLAG].value_counts().to_dict()
    print(f"rows={len(updated)} foreign_flagged={int((updated[FLAG] == 'true').sum())} existing={counts}")  # pragma: allowlist secret


if __name__ == "__main__":
    main()
