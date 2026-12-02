"""Fingerprint of repository work outside collab/, used for progress and role-violation checks."""
from __future__ import annotations

import hashlib
import subprocess
from pathlib import Path

EXCLUDED_PREFIX = "collab/"


def _git(args: list[str], cwd: Path) -> str:
    return subprocess.run(["git", *args], cwd=cwd, capture_output=True, text=True).stdout  # pragma: allowlist secret


def head(cwd: str | Path = ".") -> str:
    return _git(["rev-parse", "--short", "HEAD"], Path(cwd)).strip()


def work_digest(cwd: str | Path = ".") -> str:
    """Digest of committed tree plus uncommitted/untracked files, ignoring everything under collab/."""
    root = Path(cwd)
    h = hashlib.sha256()
    for line in _git(["ls-tree", "-r", "HEAD"], root).splitlines():
        if not line.split("\t", 1)[-1].startswith(EXCLUDED_PREFIX):
            h.update(line.encode())
    status = _git(["status", "--porcelain", "-z", "--untracked-files=all"], root)
    for rec in sorted(r for r in status.split("\0") if len(r) > 3):
        path = rec[3:]
        if path.startswith(EXCLUDED_PREFIX):
            continue
        h.update(rec.encode())
        f = root / path
        h.update(f.read_bytes() if f.is_file() else b"<absent>")
    return h.hexdigest()
