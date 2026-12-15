"""RepurposeDrugs adapter: native RDS clinical relationships + optional portal queries.

Public code lacks the full R prediction backend / XGBoost artifact. Prefer local RDS
exports. Portal endpoints are best-effort, rate-limited, and may be unavailable.
"""
from __future__ import annotations

import csv
import json
import re
import time
from pathlib import Path
from urllib.parse import urlencode
from urllib.request import Request, urlopen
from urllib.error import URLError, HTTPError

DEFAULT_UPSTREAM = "https://github.com/IanevskiAleksandr/repurposedrugs.git"
DEFAULT_PORTAL = "https://repurposedrugs.aittokallio.group"
MONO_RDS = "phase_pos_neg_invest_drug_disease_link.RDS"
COMBI_RDS = "phase_pos_neg_invest_drug_disease_link_combi.RDS"


def norm_name(s: str) -> str:
    s = (s or "").casefold().strip()
    s = s.replace("’", "'")
    s = re.sub(r"[^a-z0-9]+", " ", s)
    return re.sub(r"\s+", " ", s).strip()


def split_combo_drug_name(name: str) -> tuple[str, ...]:
    """Parse 'A and B' style combination labels into ingredient tokens."""
    parts = re.split(r"\s+and\s+", name or "", flags=re.I)
    return tuple(p.strip() for p in parts if p.strip())


def ensure_upstream(root: str | Path = "upstream_repurposedrugs") -> Path:
    root = Path(root)
    if root.exists():
        return root
    import subprocess

    subprocess.run(["git", "clone", "--depth", "1", DEFAULT_UPSTREAM, str(root)], check=True)  # pragma: allowlist secret
    return root


def _require_pyreadr():
    try:
        import pyreadr  # type: ignore
    except ImportError as e:
        raise ImportError(
            "pyreadr is required to read RepurposeDrugs RDS files. "
            "Install with: python3 -m pip install pyreadr"
        ) from e
    return pyreadr


def load_clinical_links(root: str | Path = "upstream_repurposedrugs") -> dict[str, list[dict]]:
    """Load monotherapy and combination clinical relationship tables from RDS."""
    root = ensure_upstream(root)
    pyreadr = _require_pyreadr()
    out: dict[str, list[dict]] = {"mono": [], "combi": []}
    for kind, fname in (("mono", MONO_RDS), ("combi", COMBI_RDS)):
        path = root / fname
        if not path.exists():
            raise FileNotFoundError(f"Missing {path}")
        frames = pyreadr.read_r(str(path))
        # pyreadr may key the sole frame as None
        df = next(iter(frames.values()))
        rows = []
        for rec in df.to_dict(orient="records"):
            drug = str(rec.get("Drug_name") or "").strip()
            disease = str(rec.get("Disease_name") or "").strip()
            if not drug or not disease:
                continue
            rows.append(
                {
                    "drug_name": drug,
                    "disease_name": disease,
                    "phase": rec.get("Phase"),
                    "refs": str(rec.get("Merged_RefNew") or ""),
                    "ingredients": list(split_combo_drug_name(drug)) if kind == "combi" else [drug],
                    "source": fname,
                    "kind": kind,
                }
            )
        out[kind] = rows
    return out


def export_clinical_csv(root: str | Path, out_dir: str | Path = "private") -> dict[str, Path]:
    """Materialize RDS tables as CSV for join/debug without R at runtime later."""
    data = load_clinical_links(root)
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)  # pragma: allowlist secret
    written = {}
    for kind, rows in data.items():
        path = out_dir / f"repurposedrugs_{kind}.csv"
        fields = ["drug_name", "disease_name", "phase", "refs", "ingredients", "source", "kind"]
        with path.open("w", newline="", encoding="utf-8") as f:
            w = csv.DictWriter(f, fieldnames=fields)
            w.writeheader()
            for r in rows:
                row = dict(r)
                row["ingredients"] = "|".join(row["ingredients"])
                w.writerow(row)
        written[kind] = path
    return written


def portal_filter(
    drugs: str,
    diseases: str,
    portal: str = DEFAULT_PORTAL,
    combination: bool = True,  # pragma: allowlist secret
    cache_dir: str | Path = "private/portal_cache",
    sleep_s: float = 0.5,
) -> dict:
    """Best-effort GET to hosted filter endpoints. Not a bulk API.

    Returns parsed JSON when possible. Caches responses. Does not invent scores.
    Observed values like "-1" are left intact for human review.
    """
    cache_dir = Path(cache_dir)
    cache_dir.mkdir(parents=True, exist_ok=True)  # pragma: allowlist secret
    endpoint = "readjson_new2.php" if combination else "readjson_new.php"
    q = urlencode({"drugs": drugs, "diseases": diseases})
    url = f"{portal.rstrip('/')}/{endpoint}?{q}"
    key = re.sub(r"[^a-zA-Z0-9._-]+", "_", f"{endpoint}_{drugs}_{diseases}")[:180]
    cache_path = cache_dir / f"{key}.json"
    if cache_path.exists():
        return json.loads(cache_path.read_text())
    time.sleep(max(0.0, sleep_s))
    req = Request(url, headers={"User-Agent": "Care-Draco-regen/0.1 (research; non-bulk)"})
    try:
        with urlopen(req, timeout=60) as resp:
            raw = resp.read().decode("utf-8", errors="replace")
    except (URLError, HTTPError) as e:
        payload = {"ok": False, "error": str(e), "url": url}
        cache_path.write_text(json.dumps(payload, indent=2))
        return payload
    try:
        data = json.loads(raw)
    except json.JSONDecodeError:
        data = {"ok": False, "raw": raw[:2000], "url": url}
    else:
        data = {"ok": True, "url": url, "response": data}  # pragma: allowlist secret
    cache_path.write_text(json.dumps(data, indent=2))
    return data


def index_combi_by_disease(combi_rows: list[dict]) -> dict[str, list[dict]]:
    idx: dict[str, list[dict]] = {}
    for r in combi_rows:
        idx.setdefault(norm_name(r["disease_name"]), []).append(r)
    return idx


def index_mono_by_disease(mono_rows: list[dict]) -> dict[str, list[dict]]:
    idx: dict[str, list[dict]] = {}
    for r in mono_rows:
        idx.setdefault(norm_name(r["disease_name"]), []).append(r)
    return idx


def match_combo_evidence(
    disease: str,
    drug_a: str,
    drug_b: str,
    combi_index: dict[str, list[dict]],
) -> list[dict]:
    """Find RepurposeDrugs combination rows for a disease whose ingredients cover both drugs."""
    dn = norm_name(disease)
    a, b = norm_name(drug_a), norm_name(drug_b)
    hits = []
    # Exact disease key plus soft containment over nearby keys
    candidates = list(combi_index.get(dn, []))
    for key, rows in combi_index.items():
        if key != dn and (dn in key or key in dn):
            candidates.extend(rows)
    for r in candidates:
        ings = [norm_name(x) for x in r["ingredients"]]
        if a in ings and b in ings:
            hits.append(r)
        elif any(a in x or x in a for x in ings) and any(b in x or x in b for x in ings):
            hits.append(r)
    return hits


def match_mono_evidence(
    disease: str,
    drug: str,
    mono_index: dict[str, list[dict]],
) -> list[dict]:
    dn = norm_name(disease)
    d = norm_name(drug)
    candidates = list(mono_index.get(dn, []))
    for key, rows in mono_index.items():
        if key != dn and (dn in key or key in dn):
            candidates.extend(rows)
    hits = []
    for r in candidates:
        name = norm_name(r["drug_name"])
        if d == name or d in name or name in d:
            hits.append(r)
    return hits
