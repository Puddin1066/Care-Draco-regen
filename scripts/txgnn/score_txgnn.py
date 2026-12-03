#!/usr/bin/env python3
"""Score table drugs against mapped diseases using Harvard TxGNN (Python 3.8 + DGL 0.5.2).

Loads the pretrained TxGNN model (`config.pkl` + `model.pt`) via `TxGNN.load_pretrained`,
computes `indication` and `contraindication` scores for every mapped `(drug_id, disease_id)`
pair in `private/txgnn_known_edges.csv`, flags drugs that already appear as known edges in
PrimeKG, leaves unmapped drugs blank, and writes `private/txgnn_drug_scores.csv`.
"""

from __future__ import annotations

import argparse
import csv
import os
import sys
from pathlib import Path

import pandas as pd
import torch


def graph_node_id(raw: str) -> str:
    """Match TxGNN's convert2str so numeric node ids join as '5086.0'.

    DrugBank ids stay as written. Underscore-joined grouped disease ids stay as written.
    """
    text = raw.strip()
    if "_" in text:
        return text
    try:
        return str(float(text))
    except ValueError:
        return text


def id_to_idx(idx_to_id: dict) -> dict:
    """Invert TxGNN's idx->id maps. retrieve_id_mapping does not return id->idx."""
    out = {}
    for idx, node_id in idx_to_id.items():
        key = str(node_id)
        mapped = int(idx)
        previous = out.get(key)
        if previous is not None and previous != mapped:
            raise ValueError(f"node id {key} maps to both graph index {previous} and {mapped}")
        out[key] = mapped
    return out


def validate_checkpoint_dir(ckpt_dir: Path) -> None:
    config_path = ckpt_dir / "config.pkl"
    weights_path = ckpt_dir / "model.pt"
    missing = [str(p) for p in (config_path, weights_path) if not p.exists()]
    if missing:
        raise FileNotFoundError(
            "Pretrained TxGNN checkpoint files missing: "
            + ", ".join(missing)
            + ". Harvard's Google Drive links (1fxTFkjo2jvmz9k6vesDbCeucQjGRojLj and "
            "1BPHKejmUpERhLTY4negB4e6ZLmoE7dwq) currently return HTTP 401 / Google Sign-In "
            "required. Download model_ckpt.zip via an authenticated browser session, unzip "
            "config.pkl and model.pt into --checkpoint-dir, and re-run this script."
        )


def score_with_txgnn(
    known_edges_csv: Path,
    data_dir: Path,
    ckpt_dir: Path,
    output_csv: Path,
    split: str = "complex_disease",
    seed: int = 42,
    device: str = "cpu",
) -> None:
    validate_checkpoint_dir(ckpt_dir)

    from txgnn import TxData, TxGNN

    effective_device = device if (device.startswith("cuda") and torch.cuda.is_available()) else "cpu"
    tx_data = TxData(data_folder_path=str(data_dir))
    tx_data.prepare_split(split=split, seed=seed)

    model = TxGNN(data=tx_data, weight_bias_track=False, device=effective_device)  # pragma: allowlist secret
    model.load_pretrained(str(ckpt_dir))

    # TxGNN.retrieve_id_mapping returns idx2id_*, not id2idx_*. Invert those.
    id_mapping = tx_data.retrieve_id_mapping()
    try:
        drug_id2idx = id_to_idx(id_mapping["idx2id_drug"])
        disease_id2idx = id_to_idx(id_mapping["idx2id_disease"])
    except KeyError as exc:
        raise KeyError(
            "TxGNN retrieve_id_mapping() did not return idx2id_drug and idx2id_disease; "
            f"got keys {sorted(id_mapping)}"
        ) from exc

    with open(known_edges_csv, newline="", encoding="utf-8") as fh:
        pairs = list(csv.DictReader(fh))

    query_rows = []
    valid_pair_keys = []
    for r in pairs:
        did = graph_node_id(r["drug_id"])
        dis_id = graph_node_id(r["txgnn_disease_id"])
        if did in drug_id2idx and dis_id in disease_id2idx:
            d_idx = drug_id2idx[did]
            dis_idx = disease_id2idx[dis_id]
            query_rows.append({"x_idx": d_idx, "relation": "indication", "y_idx": dis_idx})
            query_rows.append({"x_idx": d_idx, "relation": "contraindication", "y_idx": dis_idx})
            valid_pair_keys.append((r["drug_id"].strip(), r["mesh_id"].strip()))

    pred_df = pd.DataFrame(query_rows)
    with torch.no_grad():
        raw_preds = model.predict(pred_df)

    ind_scores = torch.sigmoid(raw_preds[("drug", "indication", "disease")]).detach().cpu().numpy().reshape(-1)
    con_scores = torch.sigmoid(raw_preds[("drug", "contraindication", "disease")]).detach().cpu().numpy().reshape(-1)

    score_map = {}
    for i, key in enumerate(valid_pair_keys):
        score_map[key] = (float(ind_scores[i]), float(con_scores[i]))

    fieldnames = [
        "drug_id",
        "drug_name",
        "mesh_id",
        "condition",
        "txgnn_disease_id",
        "txgnn_drug_in_graph",
        "txgnn_known_edge",
        "txgnn_indication_score",
        "txgnn_contraindication_score",
    ]
    out_rows = []
    for r in pairs:
        key = (r["drug_id"].strip(), r["mesh_id"].strip())
        ind_s, con_s = score_map.get(key, (None, None))
        out_rows.append(
            {
                **r,
                "txgnn_indication_score": f"{ind_s:.6f}" if ind_s is not None else "",
                "txgnn_contraindication_score": f"{con_s:.6f}" if con_s is not None else "",
            }
        )

    output_csv.parent.mkdir(parents=True, exist_ok=True)  # pragma: allowlist secret
    with open(output_csv, "w", newline="", encoding="utf-8") as fh:
        writer = csv.DictWriter(fh, fieldnames=fieldnames)
        writer.writeheader()
        writer.writerows(out_rows)
    scored_rows = sum(1 for row in out_rows if row["txgnn_indication_score"])
    print(
        f"Wrote {output_csv} with {scored_rows}/{len(pairs)} scored (drug, disease) pairs "
        f"({len(score_map)} unique drug-condition keys). Unscored rows are left blank."
    )


def main() -> None:
    parser = argparse.ArgumentParser(description="Run Harvard TxGNN per-drug scoring")
    parser.add_argument("--known-edges-csv", type=Path, default=Path("/workspace/private/txgnn_known_edges.csv"))
    parser.add_argument("--data-dir", type=Path, default=Path("/tmp/txgnn_data/kg_data"))
    parser.add_argument("--checkpoint-dir", type=Path, default=Path("/tmp/txgnn_data/pretrained/model_ckpt"))
    parser.add_argument("--output-csv", type=Path, default=Path("/workspace/private/txgnn_drug_scores.csv"))
    parser.add_argument("--split", default="complex_disease")
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument("--device", default="cpu")
    args = parser.parse_args()
    score_with_txgnn(
        args.known_edges_csv,
        args.data_dir,
        args.checkpoint_dir,
        args.output_csv,
        args.split,
        args.seed,
        args.device,
    )


if __name__ == "__main__":
    main()
