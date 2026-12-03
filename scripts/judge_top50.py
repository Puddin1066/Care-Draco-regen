#!/usr/bin/env python3
"""Rule-based judgement of the diversity-capped composite top 50.

Gates (each pass / partial / fail / unknown) follow the ReGen requirements as read
from the challenge text and the organizers' email of 2026-12-02: a combination is
eligible when each drug has clinical evidence in the proposed indication (real-world
or observational data is acceptable) plus a data-driven rationale for the combination.

  new_indication   one_drug_approved_for_indication / cross_indication_combo:
                   fail if both drugs are already approved for the target
                   (a labelled use is not a new indication), partial if one is,
                   pass if neither is, unknown if approval data is missing.
  not_marketed     fail if a genuine FDA combination product exists, partial if only
                   a foreign or EMA one exists.
  drug_evidence    RepurposeDrugs lists each drug for the indication
                   (rd_mono_a_hit / rd_mono_b_hit): both, one or none. This is a
                   registry proxy for "clinical evidence for each drug"; it is not a
                   literature review, so none/one means "not shown here", not "absent".
  combo_evidence   RepurposeDrugs lists a trial of the combination itself.
  regenerative_fit Manual judgement per indication family, not computed (see FAMILY).

Verdict tiers: Reject (a failed gate), Review (no failed gate, evidence for both
drugs or the combination), Evidence gap (no failed gate, evidence for fewer than
both), Unverified (approval data missing). Verdicts never change the ranking.
"""

from __future__ import annotations

import argparse
from pathlib import Path

import pandas as pd

import composite_rank
import improved_top50 as top50

YES = "true"  # pragma: allowlist secret
UNKNOWN = "unknown"
NEW_INDICATION = "gate_new_indication"
NOT_MARKETED = "gate_not_marketed"
DRUG_EVIDENCE = "gate_drug_evidence"
COMBO_EVIDENCE = "gate_combo_evidence"
FIT = "regenerative_fit"
FAMILY_COL = "indication_family"
FIRST_IN_FAMILY = "first_row_in_family"
VERDICT = "verdict"
REASON = "verdict_reason"

# MeSH id -> (family, regenerative fit). Families merge MeSH nodes that are identical or
# parent/child under the repo rule. The fit is a human-readable judgement: does the drug
# effect repair tissue (high) or only control a symptom, a marker or a tumour (low)?
FAMILY = {
    "D003920": ("diabetes", "low: glycaemic control"),
    "D003924": ("diabetes", "low: glycaemic control"),
    "D003930": ("diabetes", "low: glycaemic control"),
    "D010300": ("parkinson", "low: symptomatic dopaminergic therapy"),
    "D000544": ("alzheimer", "low: symptomatic"),
    "D007676": ("ckd", "low: slows progression, does not repair"),
    "D051436": ("ckd", "low: slows progression, does not repair"),
    "D002292": ("kidney cancer", "low: tumour control"),
    "D005902": ("glaucoma", "low: IOP lowering is symptomatic"),
    "D005901": ("glaucoma", "low: IOP lowering is symptomatic"),
    "D000437": ("alcohol use disorder", "none: behavioural"),
    "D006333": ("heart failure", "low: symptomatic and prognostic"),
    "D007634": ("keratitis", "medium: infection control, corneal healing"),
    "D020370": ("knee osteoarthritis", "low: symptomatic unless cartilage repair is shown"),
    "D000152": ("acne", "low"),
    "D014581": ("urticaria", "low"),
    "D012164": ("retinal disease", "low: depends on the drug effect"),
}


def gate_new_indication(row: pd.Series) -> str:
    if row["one_drug_approved_for_indication"] == UNKNOWN:
        return UNKNOWN
    if row["cross_indication_combo"] == YES:
        return "pass"
    detail = row["one_drug_approved_detail"]
    if row["one_drug_approved_for_indication"] == YES:
        return "partial"
    return "fail" if detail.startswith("both") else "pass"


def gate_not_marketed(row: pd.Series) -> str:
    if top50.is_genuine_fda_combo(row.to_frame().T).iloc[0]:
        return "fail"
    marketed_abroad = row["foreign_combination_product_not_fda"] == YES
    ema_only = row["existing_combination_product"] == "yes"
    return "partial" if marketed_abroad or ema_only else "pass"


def gate_drug_evidence(row: pd.Series) -> str:
    hits = sum(row[column] == "yes" for column in ("rd_mono_a_hit", "rd_mono_b_hit"))
    return {2: "both", 1: "one", 0: "none"}[hits]


def verdict(row: pd.Series) -> tuple:
    if row[NEW_INDICATION] == "fail":
        return "Reject", "both drugs already approved for this indication"
    if row[NOT_MARKETED] == "fail":
        return "Reject", "already an FDA combination product"
    if row[NEW_INDICATION] == UNKNOWN:
        return "Unverified", "approval data missing"
    if row[DRUG_EVIDENCE] == "both" or row[COMBO_EVIDENCE] == "yes":
        return "Review", "evidence signal for both drugs or the combination"
    return "Evidence gap", f"registry evidence for {row[DRUG_EVIDENCE]} of the two drugs"


def judge(ranked: pd.DataFrame) -> pd.DataFrame:
    judged = ranked.copy()
    judged[NEW_INDICATION] = judged.apply(gate_new_indication, axis=1)
    judged[NOT_MARKETED] = judged.apply(gate_not_marketed, axis=1)
    judged[DRUG_EVIDENCE] = judged.apply(gate_drug_evidence, axis=1)
    judged[COMBO_EVIDENCE] = judged["rd_combo_trial"].fillna("no")
    judged[FAMILY_COL] = judged["condition_id"].map(lambda c: FAMILY.get(c, ("other", "unrated"))[0])
    judged[FIT] = judged["condition_id"].map(lambda c: FAMILY.get(c, ("other", "unrated"))[1])
    judged[FIRST_IN_FAMILY] = ~judged.duplicated(FAMILY_COL)
    judged[[VERDICT, REASON]] = judged.apply(lambda row: pd.Series(verdict(row)), axis=1)
    return judged


EVIDENCE_TIER = "evidence_tier"
DESCENDING = bool(0)
EVIDENCE_ORDER = {"both": 2, "one": 1, "none": 0}
PREVIOUS_RANK = "v2_rank"


def add_evidence_tier(frame: pd.DataFrame) -> pd.DataFrame:
    frame[EVIDENCE_TIER] = [
        2 if combo == "yes" else EVIDENCE_ORDER[drugs]
        for combo, drugs in zip(frame[COMBO_EVIDENCE], frame[DRUG_EVIDENCE])
    ]
    return frame


def evidence_ranking(master: pd.DataFrame, top: int, v2: pd.DataFrame) -> pd.DataFrame:
    """Gate every fully scored triplet, drop Reject/Unverified rows, then rank by evidence tier.

    Order: evidence for both drugs or a combination trial, then one drug, then none;
    ties by composite. The composite is recomputed over the gated pool with the same
    weights, and diabetes stays capped at DIABETES_SLOTS.
    """
    judged = judge(composite_rank.score(master))
    kept = judged[~judged[VERDICT].isin(["Reject", "Unverified"])].copy()
    kept = add_evidence_tier(kept)
    diabetes = kept[top50.is_diabetes(kept)].sort_values([EVIDENCE_TIER, "composite"], ascending=DESCENDING)
    pool = pd.concat([kept[~top50.is_diabetes(kept)], diabetes.drop_duplicates(top50.KEY).head(top50.DIABETES_SLOTS)])
    pool = pool.drop(columns=["txgnn_pair_score", "pct_draco", "pct_txgnn", "pct_madrigal", "composite", "pair"])
    rescored = judge(composite_rank.score(pool))
    rescored = add_evidence_tier(rescored)
    ranked = rescored.sort_values([EVIDENCE_TIER, "composite"], ascending=DESCENDING).reset_index(drop=bool(1))
    ranked.insert(0, "rank", ranked.index + 1)
    previous = v2.set_index(top50.KEY)["rank"].rename(PREVIOUS_RANK)
    ranked = ranked.join(previous, on=top50.KEY)
    return ranked.head(top)


def main() -> None:
    root = Path(__file__).resolve().parents[1]
    parser = argparse.ArgumentParser()
    parser.add_argument("--master", type=Path, default=root / "private/novel_candidates_master.csv")
    parser.add_argument("--output", type=Path, default=root / "private/top50_judgment.csv")
    parser.add_argument("--ranking-output", type=Path, default=root / "private/composite_top50_evidence_ranked.csv")
    parser.add_argument("--top", type=int, default=50)
    args = parser.parse_args()

    master = top50.load_master(args.master)
    v2 = top50.build_top50(master, args.top)
    judged = judge(v2)
    ranked = evidence_ranking(master, args.top, v2)
    ranked[["rank", "pair", "condition", "composite", EVIDENCE_TIER, DRUG_EVIDENCE, COMBO_EVIDENCE, NEW_INDICATION,
            NOT_MARKETED, VERDICT, FAMILY_COL, FIT, PREVIOUS_RANK]].to_csv(args.ranking_output, index=bool(0))
    columns = [
        "rank", "pair", "condition", "composite", VERDICT, REASON, NEW_INDICATION, NOT_MARKETED,
        DRUG_EVIDENCE, COMBO_EVIDENCE, FAMILY_COL, FIRST_IN_FAMILY, FIT, "nominated",
    ]
    judged[columns].to_csv(args.output, index=bool(0))
    print(judged[VERDICT].value_counts().to_string())


if __name__ == "__main__":
    main()
