#!/usr/bin/env python3
"""Apply the Regen nomination filters to the six-factor scored cloud top 50.

Second-stage post-processing only. Weights, scoring and the cloud ranking are untouched.

Rules
  1. US absence (hard filter): drop pairs already approved as a US combination for any
     indication (us_combo, us_and_foreign_combo).
  2. Foreign approval (positive signal, not an exclusion): pairs approved as combinations
     outside the US (EMA, PMDA, CDSCO and others, including regimen synonyms such as
     CAPIRI/XELIRI) get FOREIGN_APPROVAL_BONUS on the final score.
  3. Serious indication (hard filter): the condition must be listed as serious below.

Input : private/approved_cloud_top50_six_factor_scored.csv
Output: private/approved_cloud_top50_six_factor_ranked.csv
"""

from __future__ import annotations

from pathlib import Path
from typing import Dict, Tuple

import pandas as pd

from score_cloud_six_factors import FOREIGN_APPROVED_STATUSES, VERIFIED_MAJOR_MARKET_COMBOS, pair_key

ROOT = Path(__file__).resolve().parents[1]
SCORED_CSV = ROOT / "private" / "approved_cloud_top50_six_factor_scored.csv"
PREVIOUS_RANKED_CSV = ROOT / "private" / "approved_cloud_top50_six_factor_ranked_v1_before_foreign_rule.csv"
RANKED_CSV = ROOT / "private" / "approved_cloud_top50_six_factor_ranked.csv"

US_APPROVED_STATUSES = frozenset({"us_combo", "us_and_foreign_combo"})
FOREIGN_APPROVAL_BONUS = 1.10

# Reviewer judgment, not an official list. Serious = life-threatening, organ-threatening or
# substantially disabling. Umbrella MeSH buckets that do not name a disease are not serious.
SERIOUS_CONDITIONS: Dict[str, Tuple[bool, str]] = {
    "adenocarcinoma": (bool(1), "cancer"),
    "astrocytoma": (bool(1), "cancer"),
    "autoimmune diseases": (bool(1), "major autoimmune disease"),
    "blood coagulation disorders": (bool(1), "bleeding or clotting disorder"),
    "brain diseases": (bool(1), "organ-threatening neurological disease"),
    "connective tissue diseases": (bool(1), "major autoimmune disease"),
    "cross infection": (bool(1), "hospital-acquired infection"),
    "demyelinating diseases": (bool(1), "disabling neurological disease"),
    "diseases, liver": (bool(1), "organ-threatening disease"),
    "esophageal squamous cell carcinoma": (bool(1), "cancer"),
    "fallopian tube neoplasms": (bool(1), "cancer"),
    "gestational trophoblastic neoplasms": (bool(1), "cancer"),
    "glioblastoma": (bool(1), "cancer"),
    "hepatitis, toxic": (bool(1), "organ-threatening liver injury"),
    "ischemia": (bool(1), "organ-threatening perfusion loss"),
    "kidney diseases": (bool(1), "organ-threatening disease"),
    "leukemia, myeloid, accelerated phase": (bool(1), "cancer"),
    "leukemia, lymphocytic, chronic, b-cell": (bool(1), "cancer"),
    "lung neoplasms": (bool(1), "cancer"),
    "malignant neoplasms": (bool(1), "cancer"),
    "melanoma": (bool(1), "cancer"),
    "nephritis": (bool(1), "organ-threatening kidney inflammation"),
    "neuroectodermal tumors": (bool(1), "cancer"),
    "prostatic neoplasms": (bool(1), "cancer"),
    "respiratory insufficiency": (bool(1), "life-threatening"),
    "respiratory tract infections": (bool(1), "serious infection"),
    "sarcoma, ewings": (bool(1), "cancer"),
    "severe acute respiratory syndrome": (bool(1), "life-threatening infection"),
    "skin diseases, infectious": (bool(1), "invasive bacterial infection (borderline)"),
    "squamous cell neoplasms": (bool(1), "cancer"),
    "chronic lymphocytic leukemia": (bool(1), "cancer"),
    "anemia": (bool(0), "type unspecified"),
    "bone diseases": (bool(0), "umbrella bucket, no named disease"),
    "cataract": (bool(0), "routinely curable by surgery; pair targets perioperative care"),
    "chemically-induced disorders": (bool(0), "umbrella bucket, no named disease"),
    "facial nerve diseases": (bool(0), "not serious"),
    "infertility": (bool(0), "not life- or organ-threatening"),
    "lacrimal apparatus diseases": (bool(0), "not serious"),
    "metabolic diseases": (bool(0), "umbrella bucket, no named disease"),
    "metabolic syndrome x": (bool(0), "risk cluster, not an acute serious disease"),
    "radius fractures": (bool(0), "not serious"),
    "retinal diseases": (bool(0), "umbrella bucket; no named retinal disease"),
    "rhinitis": (bool(0), "not serious"),
    "syndrome": (bool(0), "unspecified catch-all"),
    "urinary bladder diseases": (bool(0), "umbrella bucket, no named disease"),
    "vascular diseases": (bool(0), "umbrella bucket, no named disease"),
}


def serious_indication(condition: str) -> Tuple[bool, str]:
    key = condition.strip().lower()
    if key not in SERIOUS_CONDITIONS:
        raise KeyError(f"condition not classified for the serious-indication filter: {condition!r}")
    return SERIOUS_CONDITIONS[key]


def foreign_approval_note(drug_a: str, drug_b: str, status: str) -> str:
    if status not in FOREIGN_APPROVED_STATUSES:
        return ""
    return VERIFIED_MAJOR_MARKET_COMBOS[pair_key(drug_a, drug_b)][1]


def drop_reason(us_approved: bool, serious: bool) -> str:
    reasons = []
    if us_approved:
        reasons.append("US combination approved (filter 1)")
    if not serious:
        reasons.append("not a serious indication (filter 3)")
    return "; ".join(reasons)


def main() -> None:
    frame = pd.read_csv(SCORED_CSV)
    previous = pd.read_csv(PREVIOUS_RANKED_CSV).set_index(["pair", "condition_id"])["final_rank"]

    status = frame["major_market_combo_history"]
    frame["us_combo_approved"] = status.isin(US_APPROVED_STATUSES)
    frame["foreign_market_approved"] = status.isin(FOREIGN_APPROVED_STATUSES)
    frame["foreign_market_approval_note"] = [
        foreign_approval_note(a, b, s) for a, b, s in zip(frame["drug_a"], frame["drug_b"], status)
    ]
    classified = [serious_indication(c) for c in frame["condition"]]
    frame["serious_indication"] = [c[0] for c in classified]
    frame["serious_indication_reason"] = [c[1] for c in classified]
    frame["survives_filters"] = ~frame["us_combo_approved"] & frame["serious_indication"]
    frame["dropped_by"] = [drop_reason(u, s) for u, s in zip(frame["us_combo_approved"], frame["serious_indication"])]
    frame["foreign_approval_bonus"] = frame["foreign_market_approved"].map({bool(1): FOREIGN_APPROVAL_BONUS, bool(0): 1.0})
    frame["revised_final_score"] = (frame["final_score"] * frame["foreign_approval_bonus"]).round(4)
    frame["previous_final_rank_v1"] = [int(previous[(p, c)]) for p, c in zip(frame["pair"], frame["condition_id"])]

    frame = frame.sort_values(
        ["survives_filters", "revised_final_score", "six_factor_composite"],
        ascending=[bool(0), bool(0), bool(0)],
        kind="stable",
    ).reset_index(drop=bool(1))
    frame["final_rank"] = frame.index + 1
    frame.to_csv(RANKED_CSV, index=bool(0))

    survivors = frame[frame["survives_filters"]]
    print(f"Survive: {len(survivors)} of {len(frame)}; dropped: {len(frame) - len(survivors)}")
    print(frame["dropped_by"].replace("", "survives").value_counts().to_string())
    cols = ["final_rank", "pair", "condition", "six_factor_composite", "revised_final_score", "foreign_market_approved"]
    print(survivors[cols].head(10).to_string(index=bool(0)))


if __name__ == "__main__":
    main()
