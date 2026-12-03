"""Drug-name normalization shared by every module that matches names across sources."""
from __future__ import annotations

import re

SALT_TOKENS = {
    "HCL",
    "HYDROCHLORIDE",
    "SODIUM",
    "POTASSIUM",
    "CALCIUM",
    "MAGNESIUM",
    "SULFATE",
    "TARTRATE",
    "MALEATE",
    "FUMARATE",
    "SUCCINATE",
    "BESYLATE",
    "MESYLATE",
    "ACETATE",
    "PHOSPHATE",
    "CITRATE",
    "BROMIDE",
    "CHLORIDE",
    "MONOHYDRATE",
    "DIHYDRATE",
    "HYDRATE",
    "DIHYDROCHLORIDE",
    "DISODIUM",
    "DIPROPIONATE",
    "VALERATE",
    "PROPIONATE",
    "HEMISUCCINATE",
    "PAMOATE",
    "TOSYLATE",
    "NITRATE",
    "OXALATE",
    "GLUCOPHAGE",
}


def normalize(name: str) -> str:
    """Lowercase alphanumeric tokens joined by single spaces."""
    return re.sub(r"[^a-z0-9]+", " ", (name or "").lower()).strip()


def strip_salts(name: str) -> str:
    """Drop trailing salt/hydrate words so 'metformin hydrochloride' -> 'metformin'."""
    tokens = normalize(name).split()
    while len(tokens) > 1 and tokens[-1].upper() in SALT_TOKENS:
        tokens.pop()
    return " ".join(tokens)
