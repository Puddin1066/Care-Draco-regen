"""ReGen cost-burden documentation label for a target condition.

The ReGen rule is a per-condition test: a condition that is not a named priority
category must cost the US healthcare system over $1B per year, with citations. This
module only LABELS a condition. It is never used to drop or reorder rows.

Categories (documented wins over priority if a condition qualifies for both):

  documented_over_1b  a sourced >$1B US annual cost figure exists in this repo: the
                      master list's `billion_dollar` evidence (with citation) or
                      catalog/group_profiles.json with status verified_over_1b
  priority_category   the condition falls under a named ReGen priority category
                      (regen_diseases.classify_priority; no cost citation needed)
  unverified          neither; a cost citation still has to be found

Cost figures come from existing repo notes only. Nothing is looked up or estimated
here. `verified_over_1b_group` (dermatology) does not count at row level: the repo
notes themselves say the psoriasis figure does not transfer to acne or urticaria.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Dict, Optional, Tuple

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from regen_diseases import classify_priority  # noqa: E402

PROFILES = ROOT / "catalog" / "group_profiles.json"

DOCUMENTED = "documented_over_1b"
PRIORITY = "priority_category"
UNVERIFIED = "unverified"
ROW_LEVEL_DOCUMENTED_STATUS = "verified_over_1b"

# Condition (as named in the ranking) -> key in catalog/group_profiles.json.
CONDITION_PROFILE: Dict[str, str] = {
    "glaucoma": "glaucoma",
    "glaucoma, open-angle": "glaucoma",
    "retinal diseases": "retinal",
    "keratitis": "corneal",
    "acne vulgaris": "dermatology",
    "urticaria": "dermatology",
}

# What the repo notes say about each unverified condition, to seed later research.
UNVERIFIED_LEADS: Dict[str, str] = {
    "diabetic retinopathy": "repo notes say it may roll into the Diabetes priority category; no standalone >$1B citation",
    "retinal diseases": "umbrella MeSH node not cited >$1B; sub-figures exist (late-stage AMD ~$49.4B/yr, JAMA Ophthalmology 2024; diabetic retinopathy rolls into Diabetes)",
    "keratitis": "no US national >$1B corneal-disease citation found",
    "acne vulgaris": "no row-level >$1B citation; only a psoriasis figure on file, which does not transfer",
    "urticaria": "no row-level >$1B citation; only a psoriasis figure on file, which does not transfer",
}


def load_profiles() -> Dict[str, dict]:
    return json.loads(PROFILES.read_text())["profiles"]


def documented_basis(profile: dict) -> str:
    cdc = next((s["note"] for s in profile.get("sources", []) if "cdc.gov" in s.get("url", "")), "")
    return cdc or profile.get("eligibility_rationale", "")


def classify_condition(condition: str, profiles: Dict[str, dict], master_citations: Dict[str, str]) -> Tuple[str, str]:
    """`master_citations` maps lower-cased condition -> citation where the master list holds one."""
    key = condition.lower()
    if key in master_citations:
        return DOCUMENTED, master_citations[key]
    profile: Optional[dict] = profiles.get(CONDITION_PROFILE.get(key, ""))
    if profile and profile.get("regen_eligibility_status") == ROW_LEVEL_DOCUMENTED_STATUS:
        return DOCUMENTED, documented_basis(profile)
    priority = classify_priority(condition)
    if priority:
        return PRIORITY, priority
    return UNVERIFIED, UNVERIFIED_LEADS.get(key, "no cost figure found in repo notes")
