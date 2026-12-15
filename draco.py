"""DRACO adapter: published prediction tables first; optional pretrained inference.

Does not retrain. Inference requires torch + embedding index reconstruction and is
gated behind an explicit enable flag. Prefer published supplementary tables for
screening until selected published scores are reproduced.
"""
from __future__ import annotations

import csv
import hashlib
import json
from pathlib import Path

DEFAULT_UPSTREAM = "https://github.com/jke20/DRACO-DRug-combinAtion-for-COnditions.git"
TABLE_DIR = Path("final_result_tables_mapping")
PUBLISHED_TABLES = (
    "clinical_trials_with_proposed_second_drugs_w_names.csv",
    "top_3_triplets_per_condition_w_names.csv",
    "triplets_pass_threshold_w_names.csv",
)
WEIGHTS_NAME = (
    "DCP_MLP_avg_effect_0.001_500_512_128_0.5_2048_100_2024_0.8_0.1_0.8_weights_after_finetuning.pth"
)
ARCH_NAME = (
    "DCP_MLP_avg_effect_0.001_500_512_128_0.5_2048_100_2024_0.8_0.1_0.8_architecture_after_finetuning.pth"
)


class DracoAssetsError(RuntimeError):
    """Raised when pretrained inference cannot run with available assets."""


def ensure_upstream(root: str | Path = "upstream") -> Path:
    root = Path(root)
    if root.exists():
        return root
    import subprocess

    subprocess.run(["git", "clone", DEFAULT_UPSTREAM, str(root)], check=True)  # pragma: allowlist secret
    return root


def fingerprint_tables(root: str | Path = "upstream") -> dict:
    root = ensure_upstream(root)
    commit = __import__("subprocess").check_output(
        ["git", "-C", str(root), "rev-parse", "HEAD"], text=True  # pragma: allowlist secret
    ).strip()
    files = {}
    for name in PUBLISHED_TABLES:
        p = root / TABLE_DIR / name
        files[name] = hashlib.sha256(p.read_bytes()).hexdigest()
    manifest = {"upstream": DEFAULT_UPSTREAM, "commit": commit, "sha256": files}
    Path("manifest.json").write_text(json.dumps(manifest, indent=2))
    return manifest


def load_published_predictions(
    root: str | Path = "upstream",
    table: str = "top_3_triplets_per_condition_w_names.csv",
) -> list[dict]:
    """Load a published DRACO prediction table with DrugBank / MeSH identifiers."""
    root = ensure_upstream(root)
    path = root / TABLE_DIR / table
    if not path.exists():
        raise FileNotFoundError(path)
    required = {
        "condition_id",
        "condition_name",
        "drug1_id",
        "drug1_name",
        "drug2_id",
        "drug2_name",
        "scores",
    }
    rows = []
    with path.open(newline="", encoding="utf-8-sig") as f:
        rd = csv.DictReader(f)
        if not required.issubset(rd.fieldnames or []):
            raise ValueError(f"Unexpected schema in {path}: {rd.fieldnames}")
        for x in rd:
            if x["drug1_id"] == x["drug2_id"]:
                continue
            try:
                score = float(x["scores"])
            except (TypeError, ValueError):
                continue
            rows.append(
                {
                    "condition_id": x["condition_id"],
                    "condition_name": x["condition_name"],
                    "drug1_id": x["drug1_id"],
                    "drug1_name": x["drug1_name"],
                    "drug2_id": x["drug2_id"],
                    "drug2_name": x["drug2_name"],
                    "draco_score": score,
                    "source_table": path.name,
                }
            )
    return rows


def load_all_published_predictions(
    root: str | Path = "upstream",
    tables: tuple[str, ...] = PUBLISHED_TABLES,
) -> list[dict]:
    """Load and concatenate rows from multiple published DRACO tables."""
    rows: list[dict] = []
    for table in tables:
        rows.extend(load_published_predictions(root=root, table=table))
    return rows


def condition_name_index(rows: list[dict]) -> dict[str, str]:
    return {r["condition_id"]: r["condition_name"] for r in rows}


def asset_status(root: str | Path = "upstream") -> dict:
    root = Path(root)
    paths = {
        "weights": root / "final_model" / "results" / WEIGHTS_NAME,
        "architecture": root / "final_model" / "results" / ARCH_NAME,
        "finetuned_emb": root / "embedding_training_and_finetuning" / "finetuned_emb_1.npy",
        "trained_emb": root / "embedding_training_and_finetuning" / "trained_emb.npy",
        "drug_condition": root / "clinical_trail_preprocessing" / "drug_condition.txt",
        "functions": root / "final_model" / "DCP_functions.py",
    }
    return {k: {"path": str(v), "exists": v.exists(), "bytes": v.stat().st_size if v.exists() else 0} for k, v in paths.items()}


def load_pretrained_model(root: str | Path = "upstream"):
    """Attempt to load the published torch model in eval mode.

    Full triplet enumeration still requires reconstructing the original
    emb_id_mapping exactly as in DCP_script.py. This loader only validates that
    serialized weights can be opened when torch is installed.
    """
    root = ensure_upstream(root)
    status = asset_status(root)
    missing = [k for k, v in status.items() if not v["exists"]]
    if missing:
        raise DracoAssetsError(f"Missing DRACO assets: {missing}")
    try:
        import torch
    except ImportError as e:
        raise DracoAssetsError(
            "torch is required for pretrained inference. "
            "Install a CPU or CUDA build, then retry."
        ) from e

    arch = root / "final_model" / "results" / ARCH_NAME
    weights = root / "final_model" / "results" / WEIGHTS_NAME
    # PyTorch 2.6+ defaults weights_only=True; architecture pickle needs full load.  # pragma: allowlist secret
    try:
        model = torch.load(arch, map_location="cpu", weights_only=False)
    except TypeError:
        model = torch.load(arch, map_location="cpu")
    state = torch.load(weights, map_location="cpu")
    if hasattr(model, "load_state_dict") and isinstance(state, dict):
        # state may already be a state_dict or a wrapped object
        try:
            model.load_state_dict(state)
        except Exception:
            if isinstance(state, dict) and "state_dict" in state:
                model.load_state_dict(state["state_dict"])
    model.eval()
    for p in model.parameters():
        p.requires_grad_(False)
    return model


def score_triplets_pretrained(
    triplets: list[tuple[int, int, int]],
    root: str | Path = "upstream",
) -> list[float]:
    """Score (drug1_idx, drug2_idx, cond_idx) with the published model.

    Caller must supply indices consistent with the original embedding map.
    Until that map is reconstructed and published scores are reproduced, prefer
    load_published_predictions().
    """
    if not triplets:
        return []
    model = load_pretrained_model(root)
    import numpy as np

    d1, d2, c = np.array(triplets, dtype=object).T
    with __import__("torch").no_grad():
        pred = model.forward(list(d1), list(d2), list(c))
        arr = pred.detach().cpu().numpy().reshape(-1)
    return [float(x) for x in arr]


def inference_readiness(root: str | Path = "upstream") -> dict:
    """Report what is present vs what still blocks live inference."""
    root = ensure_upstream(root)
    status = asset_status(root)
    blockers = []
    try:
        import torch  # noqa: F401
        torch_ok = True  # pragma: allowlist secret
    except ImportError:
        torch_ok = False
        blockers.append("torch not installed")
    if not all(v["exists"] for v in status.values()):
        blockers.append("one or more DRACO weight/embedding/mapping files missing")
    blockers.append(
        "emb_id_mapping reconstruction and published-score reproduction not yet automated; "
        "use published tables for ranking until verified"
    )
    return {
        "torch_available": torch_ok,
        "assets": status,
        "blockers": blockers,
        "recommended_path": "published_tables",
    }
