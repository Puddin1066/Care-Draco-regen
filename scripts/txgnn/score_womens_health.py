"""Score women's-health PrimeKG nodes with a finished TxGNN checkpoint.

Run this only after config.pkl and model.pt exist. It does not train.
Google Colab on a T4 is the intended machine. This workspace has no GPU.
"""

import csv
import json
import os
import sys
import urllib.request

import womens_health_nodes as nodes

YES = 1 == 1
NO = 1 == 0
TOP_N = 25
BATCH = 25


def _require_checkpoint(ckpt_dir):
    missing = []
    for name in ("config.pkl", "model.pt"):
        path = os.path.join(ckpt_dir, name)
        if not os.path.isfile(path) or os.path.getsize(path) == 0:
            missing.append(path)
    if missing:
        raise SystemExit(
            "Scoring needs an existing checkpoint. Missing: "
            + ", ".join(missing)
            + ". Run the training cells first. This script does not train."
        )


def _draco_ids(table_path):
    ids = set()
    with open(table_path, newline="") as handle:
        for row in csv.DictReader(handle):
            for column in ("drug1_id", "drug2_id"):
                drug_id = (row.get(column) or "").strip()
                if drug_id:
                    ids.add(drug_id)
    return ids


def _download_table(dest):
    request = urllib.request.Request(nodes.DRACO_TABLE_URL, headers={"User-Agent": "Mozilla/5.0"})
    with urllib.request.urlopen(request, timeout=60) as resp:
        payload = resp.read()
    with open(dest, "wb") as handle:
        handle.write(payload)


def _prediction_map(raw):
    pred = raw["prediction"]
    if isinstance(pred, dict) and "rev_indication" in pred:
        nested = pred["rev_indication"]
        if isinstance(nested, dict):
            pred = nested
    return pred


def _scores_for(pred, row):
    wanted = {str(row["node_id"]), str(row["node_index"]), str(float(row["node_index"]))}
    for key, value in pred.items():
        if str(key) in wanted:
            return value
        try:
            if str(int(float(key))) in wanted:
                return value
        except (TypeError, ValueError):
            continue
    return None


def _ranked(score_map):
    pairs = []
    for drug_id, score in score_map.items():
        pairs.append((str(drug_id), float(score)))
    pairs.sort(key=lambda item: (-item[1], item[0]))
    return pairs


def _append(path, fieldnames, rows, header_flag):
    new_file = not os.path.exists(path) or os.path.getsize(path) == 0
    with open(path, "a", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=fieldnames, delimiter="\t", extrasaction="ignore")
        if new_file:
            writer.writeheader()
        writer.writerows(rows)
    header_flag.append(1)


def score(data_dir, ckpt_dir, out_dir, draco_table, split, seed):
    if split != "full_graph":
        raise SystemExit("Refusing to score a holdout split. SPLIT must be full_graph.")
    _require_checkpoint(ckpt_dir)
    try:
        import torch
    except ImportError as exc:
        raise SystemExit("Scoring needs the TxGNN Colab environment, which provides torch.") from exc
    if not torch.cuda.is_available():
        raise SystemExit("Scoring needs the Colab T4. CUDA is not available on this machine.")

    os.makedirs(out_dir, exist_ok=YES)
    if not os.path.isfile(draco_table):
        draco_table = os.path.join(out_dir, "draco_top3.csv")
        _download_table(draco_table)
    draco_ids = _draco_ids(draco_table)

    node_path = os.path.join(data_dir, "node.csv")
    selected = nodes.select_nodes(nodes.read_nodes(node_path))
    nodes.write_tsv(
        os.path.join(out_dir, "womens_health_disease_nodes.tsv"),
        selected,
        nodes.NODE_FIELDS,
    )
    mapped = nodes.map_conditions(selected)
    nodes.write_tsv(
        os.path.join(out_dir, "draco_25_mondo_map.tsv"),
        mapped,
        nodes.MAP_FIELDS,
    )

    from txgnn import TxData, TxGNN, TxEval

    data = TxData(data_folder_path=data_dir)
    data.prepare_split(split="full_graph", seed=int(seed))
    model = TxGNN(data=data, weight_bias_track=NO, device="cuda:0")
    model.load_pretrained(ckpt_dir)
    evaluator = TxEval(model=model)

    progress_path = os.path.join(out_dir, "womens_health_score_progress.json")
    done = set()
    if os.path.isfile(progress_path):
        with open(progress_path) as handle:
            done = set(str(item) for item in json.load(handle))

    top_path = os.path.join(out_dir, "indication_top_drugs.tsv")
    draco_path = os.path.join(out_dir, "indication_draco_drug_ranks.tsv")
    top_fields = (
        "node_index", "node_id", "node_name", "drugbank_id", "score", "rank", "in_draco_table",
    )
    draco_fields = (
        "node_index", "node_id", "node_name", "drugbank_id", "score", "rank", "in_draco_table",
    )
    pending = [row for row in selected if str(row["node_index"]) not in done]
    for start in range(0, len(pending), BATCH):
        batch = pending[start:start + BATCH]
        raw = evaluator.eval_disease_centric(
            disease_idxs=[float(row["node_index"]) for row in batch],
            relation="indication",
            show_plot=NO,
            verbose=NO,
            save_result=NO,
            return_raw=YES,
            simulate_random=NO,
        )
        pred = _prediction_map(raw)
        top_rows = []
        draco_rows = []
        for row in batch:
            score_map = _scores_for(pred, row)
            if not score_map:
                top_rows.append({
                    "node_index": row["node_index"],
                    "node_id": row["node_id"],
                    "node_name": row["node_name"],
                    "drugbank_id": "",
                    "score": "",
                    "rank": "",
                    "in_draco_table": "",
                })
                continue
            ranked = _ranked(score_map)
            rank_of = {drug_id: rank for rank, (drug_id, _score) in enumerate(ranked, start=1)}
            for rank, (drug_id, value) in enumerate(ranked[:TOP_N], start=1):
                top_rows.append({
                    "node_index": row["node_index"],
                    "node_id": row["node_id"],
                    "node_name": row["node_name"],
                    "drugbank_id": drug_id,
                    "score": f"{value:.6g}",
                    "rank": rank,
                    "in_draco_table": "yes" if drug_id in draco_ids else "no",
                })
            for drug_id, value in ranked:
                if drug_id not in draco_ids:
                    continue
                draco_rows.append({
                    "node_index": row["node_index"],
                    "node_id": row["node_id"],
                    "node_name": row["node_name"],
                    "drugbank_id": drug_id,
                    "score": f"{value:.6g}",
                    "rank": rank_of[drug_id],
                    "in_draco_table": "yes",
                })
        _append(top_path, top_fields, top_rows, [])
        _append(draco_path, draco_fields, draco_rows, [])
        done.update(str(row["node_index"]) for row in batch)
        with open(progress_path, "w") as handle:
            json.dump(sorted(done, key=int), handle)
        print(f"scored {len(done)} / {len(selected)} diseases", flush=YES)
    print(f"node list and condition map are in {out_dir}", flush=YES)
    print(f"top drugs: {top_path}", flush=YES)
    print(f"DRACO-table ranks: {draco_path}", flush=YES)


def main(argv):
    import argparse
    parser = argparse.ArgumentParser()
    parser.add_argument("--data-dir", required=YES)
    parser.add_argument("--ckpt-dir", required=YES)
    parser.add_argument("--out-dir", required=YES)
    parser.add_argument("--draco-table", default="")
    parser.add_argument("--split", default="full_graph")
    parser.add_argument("--seed", type=int, default=42)
    args = parser.parse_args(argv)
    score(args.data_dir, args.ckpt_dir, args.out_dir, args.draco_table, args.split, args.seed)


if __name__ == "__main__":
    main(sys.argv[1:])
