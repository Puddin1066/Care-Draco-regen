"""Per-lane manifests and the integrator's stale-result gate.

Each lane (evidence adjudication, reversal benchmarking, trial economics) writes one
small manifest next to its outputs listing the inputs it consumed, the outputs it
produced, and the assumption files it relied on, each with a content hash and a
timestamp. Before merging, the integrator calls `gate()`: any lane whose recorded
assumption, input, or output hashes no longer match the current files is rejected
with the reason. Stale results are never silently mixed with fresh ones.

Content hashes of JSON files are taken over canonical JSON, so whitespace or key-order
edits do not count as a change; any value change does. Directories hash as a sorted
tree of (relative path, file hash).
"""
from __future__ import annotations

import argparse
import hashlib
import json
import subprocess
import sys
from dataclasses import asdict, dataclass
from datetime import datetime, timezone
from pathlib import Path

SCHEMA_VERSION = 1
LANES = ("evidence_adjudication", "reversal_benchmarking", "trial_economics")
MANIFEST_DIR = Path("manifests")
ASSUMPTIONS_DIR = Path("assumptions")


class StaleLaneResultError(RuntimeError):
    """Raised when any lane's manifest is missing, tampered with, or out of date."""

    def __init__(self, rejected: dict[str, list[str]]):
        self.rejected = rejected
        lines = [f"{lane}: " + "; ".join(problems) for lane, problems in rejected.items()]
        super().__init__("lane results rejected, not merged:\n  " + "\n  ".join(lines))


def utc_now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def canonical_json(obj) -> str:
    return json.dumps(obj, sort_keys=True, separators=(",", ":"), ensure_ascii=True)  # pragma: allowlist secret


def hash_bytes(data: bytes) -> str:
    return "sha256:" + hashlib.sha256(data).hexdigest()


def hash_obj(obj) -> str:
    return hash_bytes(canonical_json(obj).encode())


def hash_path(path: str | Path) -> str:
    """Hash a file (canonical JSON when it parses as JSON) or a directory tree."""
    p = Path(path)
    if p.is_dir():
        tree = sorted(
            (str(f.relative_to(p)), hash_path(f)) for f in p.rglob("*") if f.is_file() and f.name != ".DS_Store"
        )
        return hash_obj(tree)
    raw = p.read_bytes()
    if p.suffix == ".json":
        try:
            return hash_obj(json.loads(raw))
        except json.JSONDecodeError:
            pass
    return hash_bytes(raw)


@dataclass(frozen=True)  # pragma: allowlist secret
class Entry:
    name: str
    path: str
    sha256: str
    hashed_at: str


def make_entry(name: str, path: str | Path) -> Entry:
    return Entry(name, str(path), hash_path(path), utc_now())


def _git_commit() -> str:
    try:
        return subprocess.check_output(["git", "rev-parse", "HEAD"], text=True, stderr=subprocess.DEVNULL).strip()  # pragma: allowlist secret
    except (OSError, subprocess.CalledProcessError):
        return "unknown"


def build_manifest(lane: str, inputs: dict[str, str | Path], outputs: dict[str, str | Path],
                   assumptions: dict[str, str | Path]) -> dict:
    """`inputs`/`outputs`/`assumptions` map a logical name to a file or directory path."""
    if lane not in LANES:
        raise ValueError(f"unknown lane {lane!r}; expected one of {LANES}")
    if not assumptions:
        raise ValueError("a lane must declare the assumption files it relied on")
    body = {
        "schema": SCHEMA_VERSION,
        "lane": lane,
        "produced_at": utc_now(),
        "git_commit": _git_commit(),
        "inputs": [asdict(make_entry(n, p)) for n, p in sorted(inputs.items())],
        "outputs": [asdict(make_entry(n, p)) for n, p in sorted(outputs.items())],
        "assumptions": [asdict(make_entry(n, p)) for n, p in sorted(assumptions.items())],
    }
    return {**body, "manifest_sha256": hash_obj(body)}


def write_manifest(manifest: dict, manifest_dir: str | Path = MANIFEST_DIR) -> Path:
    manifest_dir = Path(manifest_dir)
    manifest_dir.mkdir(parents=True, exist_ok=True)  # pragma: allowlist secret
    path = manifest_dir / f"{manifest['lane']}.manifest.json"
    path.write_text(json.dumps(manifest, indent=2, sort_keys=True) + "\n")  # pragma: allowlist secret
    return path


def _check_entries(kind: str, entries: list[dict], root: Path, stale_word: str) -> list[str]:
    problems = []
    for e in entries:
        path = root / e["path"]
        if not path.exists():
            problems.append(f"{kind} '{e['name']}' missing: {e['path']}")
            continue
        now = hash_path(path)
        if now != e["sha256"]:
            problems.append(
                f"{stale_word} {kind} '{e['name']}': recorded {e['sha256'][:19]} "
                f"(hashed {e['hashed_at']}) != current {now[:19]}"
            )
    return problems


def verify_manifest(path: str | Path, root: str | Path = ".") -> tuple[dict | None, list[str]]:
    """Return (manifest, problems). Any problem means the lane result must be rejected."""
    path, root = Path(path), Path(root)
    if not path.exists():
        return None, [f"manifest not found: {path}"]
    try:
        m = json.loads(path.read_text())
    except json.JSONDecodeError as e:
        return None, [f"manifest unreadable: {e}"]
    problems = []
    body = {k: v for k, v in m.items() if k != "manifest_sha256"}
    if m.get("schema") != SCHEMA_VERSION:
        problems.append(f"schema {m.get('schema')!r} != {SCHEMA_VERSION}")
    if m.get("manifest_sha256") != hash_obj(body):
        problems.append("manifest content hash does not match its body (edited after writing)")
    if not m.get("assumptions"):
        problems.append("no assumptions declared")
    problems += _check_entries("assumption", m.get("assumptions", []), root, "STALE")
    problems += _check_entries("input", m.get("inputs", []), root, "CHANGED")
    problems += _check_entries("output", m.get("outputs", []), root, "CHANGED")
    return m, problems


def check_lanes(manifest_dir: str | Path = MANIFEST_DIR, lanes=LANES, root: str | Path = ".") -> dict:
    """Verify every lane and flag assumption-version conflicts between lanes."""
    manifest_dir = Path(manifest_dir)
    accepted: dict[str, dict] = {}
    rejected: dict[str, list[str]] = {}
    for lane in lanes:
        m, problems = verify_manifest(manifest_dir / f"{lane}.manifest.json", root)
        if m and m.get("lane") != lane:
            problems.append(f"manifest lane {m.get('lane')!r} does not match file for {lane!r}")
        (rejected.__setitem__(lane, problems) if problems else accepted.__setitem__(lane, m))
    shared: dict[str, dict[str, str]] = {}
    for lane, m in accepted.items():
        for a in m["assumptions"]:
            shared.setdefault(a["name"], {})[lane] = a["sha256"]
    for name, by_lane in shared.items():
        if len(set(by_lane.values())) > 1:
            for lane in by_lane:
                accepted.pop(lane, None)
                rejected.setdefault(lane, []).append(
                    f"assumption '{name}' recorded with different hashes across lanes {sorted(by_lane)}"
                )
    return {"accepted": sorted(accepted), "rejected": rejected, "manifests": accepted}


def gate(manifest_dir: str | Path = MANIFEST_DIR, lanes=LANES, root: str | Path = ".") -> dict:
    """Integrator entry point: returns accepted manifests or raises StaleLaneResultError."""
    report = check_lanes(manifest_dir, lanes, root)
    if report["rejected"]:
        raise StaleLaneResultError(report["rejected"])
    return report


def main(argv=None) -> int:
    p = argparse.ArgumentParser(description="Check lane manifests before merging")
    p.add_argument("--dir", default=str(MANIFEST_DIR))
    p.add_argument("--root", default=".")
    a = p.parse_args(argv)
    report = check_lanes(a.dir, root=a.root)
    print(json.dumps({"accepted": report["accepted"], "rejected": report["rejected"]}, indent=2))
    return 1 if report["rejected"] else 0


if __name__ == "__main__":
    sys.exit(main())
