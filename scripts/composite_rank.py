"""Three-channel agreement composite (DRACO, TxGNN, Madrigal) over fully scored triplets.

Each channel is converted to a percentile rank over the eligible triplets so that no
channel dominates through scale alone (raw Madrigal interaction scores are saturated
near 1.0, raw DRACO and TxGNN are spread across 0-1).

composite = (1 - AGREEMENT_WEIGHT) * (W_DRACO*D + W_TXGNN*T + W_MADRIGAL*M)
            + AGREEMENT_WEIGHT * min(D, T, M)
"""
import argparse
from pathlib import Path

import pandas as pd

W_DRACO = 0.45
W_TXGNN = 0.40
W_MADRIGAL = 0.15
AGREEMENT_WEIGHT = 0.10

TXGNN_COLS = ["txgnn_drug1_indication", "txgnn_drug2_indication"]
REQUIRED = ["draco_score", *TXGNN_COLS, "madrigal_interaction_score"]


def percentile(series: pd.Series) -> pd.Series:
    return series.rank(method="average") / len(series)


def score(df: pd.DataFrame) -> pd.DataFrame:
    eligible = df.dropna(subset=REQUIRED).copy()
    eligible["txgnn_pair_score"] = eligible[TXGNN_COLS].mean(axis=1)
    eligible["pct_draco"] = percentile(eligible["draco_score"])
    eligible["pct_txgnn"] = percentile(eligible["txgnn_pair_score"])
    eligible["pct_madrigal"] = percentile(eligible["madrigal_interaction_score"])
    pct = eligible[["pct_draco", "pct_txgnn", "pct_madrigal"]]
    weighted = (
        W_DRACO * pct["pct_draco"]
        + W_TXGNN * pct["pct_txgnn"]
        + W_MADRIGAL * pct["pct_madrigal"]
    )
    eligible["composite"] = (1 - AGREEMENT_WEIGHT) * weighted + AGREEMENT_WEIGHT * pct.min(axis=1)
    eligible["pair"] = eligible["drug_a"] + " + " + eligible["drug_b"]
    ranked = eligible.sort_values("composite").iloc[::-1]
    ranked.index = range(len(ranked))
    return ranked


def main() -> None:
    root = Path(__file__).resolve().parents[1]
    parser = argparse.ArgumentParser()
    parser.add_argument("--master", type=Path, default=root / "private/novel_candidates_master.csv")
    parser.add_argument("--output", type=Path, default=root / "private/composite_top50.csv")
    parser.add_argument("--full-output", type=Path, default=root / "private/composite_all_718.csv")
    parser.add_argument("--top", type=int, default=50)
    args = parser.parse_args()

    df = pd.read_csv(args.master)
    ranked = score(df)
    ranked.insert(0, "rank", ranked.index + 1)
    columns = [
        "rank", "pair", "condition", "draco_score", "txgnn_pair_score",
        "madrigal_interaction_score", "composite",
        "pct_draco", "pct_txgnn", "pct_madrigal",
    ]
    ranked[columns].to_csv(args.full_output, index=False)
    ranked.head(args.top)[columns].to_csv(args.output, index=False)
    print(f"eligible triplets: {len(ranked)}; wrote {args.output} and {args.full_output}")


if __name__ == "__main__":
    main()
