#!/usr/bin/env python3
"""Append the foreign-combination flag to the existing composite top-50 table.

Joins on drug pair (order-insensitive) and condition. Does not re-rank or add rows.
"""

from __future__ import annotations

import argparse
from pathlib import Path

import pandas as pd

FLAG = "foreign_combination_product_not_fda"
DETAIL = "foreign_combination_product_detail"


def pair_key(first: str, second: str) -> frozenset:
    return frozenset((first.strip().lower(), second.strip().lower()))


def append_flag(top: pd.DataFrame, master: pd.DataFrame) -> pd.DataFrame:
    lookup = {}
    for row in master.itertuples():
        lookup[(pair_key(row.drug_a, row.drug_b), row.condition.strip().lower())] = (getattr(row, FLAG), getattr(row, DETAIL))
    flags, details = [], []
    for row in top.itertuples():
        first, second = row.pair.split(" + ")
        flag, detail = lookup[(pair_key(first, second), row.condition.strip().lower())]
        flags.append(flag)
        details.append(detail)
    result = top.drop(columns=[c for c in (FLAG, DETAIL) if c in top.columns]).copy()
    result[FLAG] = flags
    result[DETAIL] = details
    return result


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--top50", type=Path, default=Path("/workspace/private/composite_top50.csv"))
    parser.add_argument("--master-csv", type=Path, default=Path("/workspace/private/novel_candidates_master.csv"))
    args = parser.parse_args()
    top = pd.read_csv(args.top50, dtype={FLAG: str}, keep_default_na=bool(0))
    master = pd.read_csv(args.master_csv, dtype=str, keep_default_na=bool(0))
    updated = append_flag(top, master)
    updated.to_csv(args.top50, index=bool(0))
    print(f"rows={len(updated)} flagged={int((updated[FLAG] == 'true').sum())}")  # pragma: allowlist secret


if __name__ == "__main__":
    main()
