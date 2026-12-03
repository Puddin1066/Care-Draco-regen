#!/usr/bin/env python3
"""Apply the Regen nomination filters to the six-factor scored cloud table.

Second-stage post-processing only. Weights, scoring and the cloud ranking are untouched.
There is NO seriousness / serious-indication filter: no triplet is dropped for its condition.

Rules
  1. US absence (hard filter): drop pairs already approved as a US combination for any
     indication (us_combo, us_and_foreign_combo, and foreign-flag rows later found to be
     FDA-approved, see FDA_APPROVED_DESPITE_FOREIGN_FLAG).
  2. Foreign approval (positive signal, not an exclusion): pairs approved as combinations
     outside the US (EMA, PMDA, CDSCO and others, including regimen synonyms such as
     CAPIRI/XELIRI) get FOREIGN_APPROVAL_BONUS on the final score and are placed in
     nomination group B (foreign-proven). Survivors without foreign approval are group A (novel).

Input : private/cloud_full_six_factor_scored.csv   (default, full 27,498-triplet table)
        private/approved_cloud_top50_six_factor_scored.csv   (--top50)
Output: private/cloud_full_six_factor_ranked.csv
        private/approved_cloud_top50_six_factor_ranked.csv   (--top50)
"""

from __future__ import annotations

import argparse
from pathlib import Path
from typing import Dict, Tuple

import pandas as pd

from score_cloud_six_factors import FOREIGN_APPROVED_STATUSES, VERIFIED_MAJOR_MARKET_COMBOS, pair_key

ROOT = Path(__file__).resolve().parents[1]
FULL_SCORED_CSV = ROOT / "private" / "cloud_full_six_factor_scored.csv"
FULL_RANKED_CSV = ROOT / "private" / "cloud_full_six_factor_ranked.csv"
TOP50_SCORED_CSV = ROOT / "private" / "approved_cloud_top50_six_factor_scored.csv"
TOP50_RANKED_CSV = ROOT / "private" / "approved_cloud_top50_six_factor_ranked.csv"

US_APPROVED_STATUSES = frozenset({"us_combo", "us_and_foreign_combo"})
FOREIGN_ONLY_MARKET_STATUS = "approved outside the US only"
FOREIGN_APPROVAL_BONUS = 1.10

# Rows flagged foreign_combination_product_not_fda in the Draco table that are in fact FDA-approved
# combination products (checked against the FDA Orange Book / BLA records).
FDA_APPROVED_DESPITE_FOREIGN_FLAG: Dict[Tuple[str, str], str] = {
    ("nivolumab", "relatlimab"): "FDA-approved as Opdualag (BLA 761234, 2022-03-18)",
    ("fluticasone", "salmeterol"): "FDA-approved as Advair (Orange Book)",
}

GROUP_NOVEL = "A_novel"
GROUP_FOREIGN_PROVEN = "B_foreign_proven"


def foreign_approval_note(row: pd.Series) -> str:
    key = pair_key(row["drug_a"], row["drug_b"])
    if row["major_market_combo_history"] in FOREIGN_APPROVED_STATUSES:
        return VERIFIED_MAJOR_MARKET_COMBOS[key][1]
    if row["market_status"] == FOREIGN_ONLY_MARKET_STATUS:
        return str(row["market_note"])
    return ""


def fda_override_note(drug_a: str, drug_b: str) -> str:
    return FDA_APPROVED_DESPITE_FOREIGN_FLAG.get(pair_key(drug_a, drug_b), "")


def apply_filters(frame: pd.DataFrame) -> pd.DataFrame:
    frame = frame.copy()
    override = [fda_override_note(a, b) for a, b in zip(frame["drug_a"], frame["drug_b"])]
    status = frame["major_market_combo_history"]

    frame["us_combo_approved"] = status.isin(US_APPROVED_STATUSES) | pd.Series([bool(o) for o in override], index=frame.index)
    frame["foreign_market_approved"] = (
        status.isin(FOREIGN_APPROVED_STATUSES) | (frame["market_status"] == FOREIGN_ONLY_MARKET_STATUS)
    ) & ~frame["us_combo_approved"]
    frame["foreign_market_approval_note"] = [
        foreign_approval_note(r) if f else "" for (_, r), f in zip(frame.iterrows(), frame["foreign_market_approved"])
    ]
    frame["us_filter_note"] = [
        o if o else ("US combination approved" if u else "") for o, u in zip(override, frame["us_combo_approved"])
    ]
    frame["survives_filters"] = ~frame["us_combo_approved"]
    frame["dropped_by"] = frame["us_filter_note"].map(lambda n: f"US combination approved (filter 1): {n}" if n else "")
    frame["nomination_group"] = [
        (GROUP_FOREIGN_PROVEN if f else GROUP_NOVEL) if s else ""
        for f, s in zip(frame["foreign_market_approved"], frame["survives_filters"])
    ]
    frame["foreign_approval_bonus"] = frame["foreign_market_approved"].map({bool(1): FOREIGN_APPROVAL_BONUS, bool(0): 1.0})
    frame["revised_final_score"] = (frame["final_score"] * frame["foreign_approval_bonus"]).round(4)

    frame = frame.sort_values(
        ["survives_filters", "revised_final_score", "six_factor_composite"],
        ascending=[bool(0), bool(0), bool(0)],
        kind="stable",
    ).reset_index(drop=bool(1))
    frame["final_rank"] = frame.index + 1
    return frame


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--top50", action=argparse.BooleanOptionalAction, help="filter the six-factor scored top 50 instead of the full table")
    return parser.parse_args()


def main() -> None:
    scored_csv, ranked_csv = (TOP50_SCORED_CSV, TOP50_RANKED_CSV) if parse_args().top50 else (FULL_SCORED_CSV, FULL_RANKED_CSV)
    frame = apply_filters(pd.read_csv(scored_csv))
    frame.to_csv(ranked_csv, index=bool(0))

    survivors = frame[frame["survives_filters"]]
    print(f"Input rows: {len(frame)}; survivors: {len(survivors)}; dropped: {len(frame) - len(survivors)}")
    print(frame["dropped_by"].replace("", "survives").value_counts().to_string())
    print(survivors["nomination_group"].value_counts().to_string())
    cols = ["final_rank", "pair", "condition", "nomination_group", "six_factor_composite", "revised_final_score"]
    print(survivors[cols].head(20).to_string(index=bool(0)))


if __name__ == "__main__":
    main()
