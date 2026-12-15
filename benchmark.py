"""Reference benchmarks for dual-model sanity checks.

Commercial seven cohort must be recovered exactly from the originating project
before scoring. This module refuses silent substitution.
"""
from __future__ import annotations

from pathlib import Path
import json

PLACEHOLDER_NOTE = (
    "Commercial-seven combination cohort not pinned in Care-Draco-regen yet. "
    "Do not substitute alternate products. Recover exact drug–drug–indication "
    "triplets from the original project before enabling benchmark scoring."
)


def load_commercial_seven(path: str | Path = "private/commercial_seven.json") -> dict:
    path = Path(path)
    if not path.exists():
        return {"ok": False, "blockers": [PLACEHOLDER_NOTE], "triplets": []}
    data = json.loads(path.read_text())
    triplets = data.get("triplets") or []
    if not triplets:
        return {"ok": False, "blockers": [PLACEHOLDER_NOTE, "empty triplets list"], "triplets": []}
    return {"ok": True, "blockers": [], "triplets": triplets, "source": str(path)}  # pragma: allowlist secret


def status() -> dict:
    return load_commercial_seven()
