#!/usr/bin/env python3
"""Write small, browsable summary extracts of the large private CSV files.

Read-only on the sources. Output goes to extracts/ as Markdown (opens anywhere)
plus a 20-row sample CSV. Nothing here is mocked: every number is computed from
the source files at run time.
"""

from __future__ import annotations

from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parent.parent
OUT_DIR = ROOT / "extracts"
SIX_FACTOR = ROOT / "private" / "approved_cloud_top50_six_factor_ranked.csv"
APPROVED = ROOT / "private" / "approved_triplets_draco_rescored.csv"
FULL_RANKING = ROOT / "private" / "full_ranking_all_draco_triplets.csv"
SAMPLE_ROWS = 20
CATEGORICAL_MAX_LEVELS = 12


def markdown_table(frame: pd.DataFrame) -> str:
    header = "| " + " | ".join(map(str, frame.columns)) + " |"
    divider = "| " + " | ".join("---" for _ in frame.columns) + " |"
    body = ["| " + " | ".join(str(v).replace("|", "/") for v in row) + " |" for row in frame.itertuples(index=bool(0))]
    return "\n".join([header, divider, *body])


def column_profile(frame: pd.DataFrame) -> pd.DataFrame:
    rows = []
    for column in frame.columns:
        series = frame[column]
        rows.append({
            "column": column,
            "dtype": str(series.dtype),
            "non_null": int(series.notna().sum()),
            "null": int(series.isna().sum()),
            "unique": int(series.nunique()),
        })
    return pd.DataFrame(rows)


def numeric_ranges(frame: pd.DataFrame) -> pd.DataFrame:
    numeric = frame.select_dtypes("number")
    if numeric.empty:
        return pd.DataFrame()
    described = numeric.describe(percentiles=[0.25, 0.5, 0.75]).T
    described = described[["count", "min", "25%", "50%", "75%", "max", "mean", "std"]].round(4)
    described.insert(0, "column", described.index)
    described["count"] = described["count"].astype(int)
    return described.reset_index(drop=bool(1))


def categorical_counts(frame: pd.DataFrame) -> str:
    blocks = []
    for column in frame.select_dtypes(exclude="number").columns:
        levels = frame[column].nunique()
        if 1 < levels <= CATEGORICAL_MAX_LEVELS:
            counts = frame[column].value_counts(dropna=False).rename_axis(column).reset_index(name="rows")
            blocks.append(f"**{column}**\n\n{markdown_table(counts)}")
    return "\n\n".join(blocks)


def summary_markdown(title: str, source: Path, frame: pd.DataFrame, notes: str = "") -> str:
    parts = [
        f"# {title}",
        f"Source: `{source.relative_to(ROOT)}` (read-only). Rows: **{len(frame):,}**. Columns: **{frame.shape[1]}**.",
    ]
    if notes:
        parts.append(notes)
    parts += ["## Columns", markdown_table(column_profile(frame))]
    ranges = numeric_ranges(frame)
    if not ranges.empty:
        parts += ["## Numeric score ranges and distribution", markdown_table(ranges)]
    categories = categorical_counts(frame)
    if categories:
        parts += ["## Category counts (columns with 2 to 12 levels)", categories]
    return "\n\n".join(parts) + "\n"


def sample_extract(frame: pd.DataFrame) -> str:
    wide = frame.head(SAMPLE_ROWS)
    blocks = [
        f"# Six-factor ranked top 50: first {SAMPLE_ROWS} rows, all {frame.shape[1]} columns",
        f"Source: `{SIX_FACTOR.relative_to(ROOT)}` (read-only). Full file has {len(frame)} rows. "
        "The same 20 rows are in `01_six_factor_top20_sample.csv`.",
        "## Scores (one row per candidate)",
        markdown_table(wide[[c for c in frame.columns if not c.endswith("_detail") and c not in ("market_note",)]]),
        "## Evidence detail text for the same rows",
    ]
    detail_cols = [c for c in frame.columns if c.endswith("_detail")]
    for row in wide.itertuples(index=bool(0)):
        record = row._asdict()
        lines = [f"- **#{record['final_rank']} {record['pair']} | {record['condition']}**"]
        lines += [f"  - {c}: {record[c]}" for c in detail_cols]
        blocks.append("\n".join(lines))
    return "\n\n".join(blocks) + "\n"


def main() -> None:
    OUT_DIR.mkdir(exist_ok=bool(1))

    six = pd.read_csv(SIX_FACTOR)
    six.head(SAMPLE_ROWS).to_csv(OUT_DIR / "01_six_factor_top20_sample.csv", index=bool(0))
    (OUT_DIR / "01_six_factor_top20_sample.md").write_text(sample_extract(six))

    approved = pd.read_csv(APPROVED, low_memory=bool(0))
    approved_notes = (
        f"Unique drug pairs: **{approved['pair_id'].nunique()}**. Unique conditions: **{approved['condition_id'].nunique()}**. "
        f"Rows with both a fresh DRACO score and a TxGNN pair score: "
        f"**{int((approved['draco_fresh_score'].notna() & approved['txgnn_pair_score'].notna()).sum()):,}**."
    )
    (OUT_DIR / "02_approved_triplets_summary.md").write_text(
        summary_markdown("Approved triplets (DRACO rescored): summary", APPROVED, approved, approved_notes)
    )

    full = pd.read_csv(FULL_RANKING, low_memory=bool(0))
    drug_ids = set(full["drug_a_id"].dropna().astype(str)) | set(full["drug_b_id"].dropna().astype(str))
    full_notes = (
        f"Unique drugs (by DrugBank id): **{len(drug_ids):,}**. Unique conditions: **{full['condition_id'].nunique():,}**."
    )
    (OUT_DIR / "03_full_draco_ranking_summary.md").write_text(
        summary_markdown("Full DRACO ranking table: summary", FULL_RANKING, full, full_notes)
    )

    index = (
        "# Extracts for John\n\n"
        "Small summaries of the large source CSVs. Source files are not modified.\n\n"
        "- `01_six_factor_top20_sample.md` / `.csv`: first 20 rows of the six-factor ranked list, every column\n"
        "- `02_approved_triplets_summary.md`: approved triplets, counts, score ranges, column list\n"
        "- `03_full_draco_ranking_summary.md`: full DRACO ranking (all triplets), column list and distributions\n"
    )
    (OUT_DIR / "README.md").write_text(index)
    for path in sorted(OUT_DIR.iterdir()):
        print(f"{path.relative_to(ROOT)}  {path.stat().st_size:,} bytes")


if __name__ == "__main__":
    main()
