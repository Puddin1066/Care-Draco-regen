"""Shared vocabulary for missingness and decision states.

Two different meanings of "missing" are kept apart everywhere in the hypothesis
ranking layer:

* DATA state: the value is unknown / not computed. It is never imputed as zero
  and never described as "no effect".
* DECISION state: for wet-lab prioritization, a missing support line means the
  candidate lacks that support and is not advanced as evidence-backed.
"""
from __future__ import annotations

UNKNOWN = "unknown"
UNKNOWN_NOT_COMPUTED = "unknown:not_computed"

WETLAB_ADVANCE = "ADVANCE_EVIDENCE_BACKED"
WETLAB_EXPLORATORY = "EXPLORATORY_ONLY"
WETLAB_NOT_ADVANCED = "NOT_ADVANCED"

SUPPORTIVE = "supportive"
NOT_SUPPORTIVE = "not_supportive"

RANKING_LABEL = "hypothesis_ranking (NOT an efficacy ranking)"
RANKING_DISCLAIMER = (
    "Ordering reflects strength of computational and registry-derived hypotheses for "
    "repositioning review. It is not a prediction of efficacy and not a treatment "
    "recommendation. Probability of success is not computed (pending calibration)."
)


def unknown(reason: str) -> str:
    """Explicit unknown marker carrying the reason the value is not available."""
    return f"{UNKNOWN_NOT_COMPUTED} ({reason})"


def is_unknown(value) -> bool:
    return isinstance(value, str) and value.startswith(UNKNOWN)
