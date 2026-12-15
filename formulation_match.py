"""Marketed-product matching: does a proposed use change the marketed product?

A drug-disease proposal is NOT a reformulation just because it differs from the label
in some way. Only a change to the product itself counts: route of administration,
dosage-form family, or release profile (e.g. modified-release). A new dose, regimen,
duration, or patient population on an already-marketed product is a labeling change,
not a reformulation, and is reported as a note rather than a failure.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field

from evidence_states import unknown

MATCHES = "matches_marketed_product"
CHANGES = "changes_marketed_product"

_ROUTES = {
    "ORAL": r"\boral(ly)?\b|\btablets?\b|\bcapsules?\b|\bby mouth\b|\bsyrup\b|\bchewable\b",
    "SUBLINGUAL": r"\bsublingual\b",
    "INTRAVENOUS": r"\bintravenous(ly)?\b|\bi\.?v\.?\b|\binfusion\b",
    "SUBCUTANEOUS": r"\bsubcutaneous(ly)?\b|\bs\.?c\.?\b injection",
    "INTRAMUSCULAR": r"\bintramuscular(ly)?\b|\bi\.?m\.?\b injection",
    "INTRATHECAL": r"\bintrathecal(ly)?\b",
    "TOPICAL": r"\btopical(ly)?\b|\bcream\b|\bointment\b|\bgel\b|\blotion\b",
    "TRANSDERMAL": r"\btransdermal\b|\bpatch(es)?\b",
    "OPHTHALMIC": r"\bophthalmic\b|\beye ?drops?\b|\bintravitreal\b",
    "INHALATION": r"\binhal(ed|ation|er)\b|\bnebuli[sz]",
    "NASAL": r"\bnasal(ly)?\b|\bintranasal\b",
    "RECTAL": r"\brectal(ly)?\b|\bsuppositor",
}
_FORMS = {
    "TABLET": r"\btablets?\b",
    "CAPSULE": r"\bcapsules?\b",
    "ORAL_LIQUID": r"\boral (solution|suspension)\b|\bsyrup\b|\belixir\b",
    "INJECTABLE": r"\binjection\b|\binjectable\b|\binfusion\b",
}
_MODIFIED_RELEASE = r"extended[- ]release|\bxr\b|\ber\b|sustained[- ]release|\bsr\b|controlled[- ]release|delayed[- ]release|depot"

_DF_FAMILY = {
    "TABLET": "TABLET",
    "CAPSULE": "CAPSULE",
    "SOLUTION": "ORAL_LIQUID",
    "SUSPENSION": "ORAL_LIQUID",
    "SYRUP": "ORAL_LIQUID",
    "ELIXIR": "ORAL_LIQUID",
    "INJECTABLE": "INJECTABLE",
}


@dataclass(frozen=True)  # pragma: allowlist secret
class ProposedUse:
    routes: frozenset
    forms: frozenset
    modified_release: bool


@dataclass(frozen=True)  # pragma: allowlist secret
class MarketedProduct:
    df: str
    routes: frozenset
    family: str
    modified_release: bool


@dataclass
class FormulationVerdict:
    status: str
    detail: str = ""
    notes: list[str] = field(default_factory=lambda: [
        "dose, regimen, duration and population changes are not treated as reformulation"
    ])


def parse_use(text: str) -> ProposedUse:
    t = (text or "").lower()
    return ProposedUse(
        frozenset(r for r, p in _ROUTES.items() if re.search(p, t)),
        frozenset(f for f, p in _FORMS.items() if re.search(p, t)),
        bool(re.search(_MODIFIED_RELEASE, t)),
    )


def parse_marketed(df_route: str) -> MarketedProduct:
    df, _, route = (df_route or "").upper().partition(";")
    family = next((fam for key, fam in _DF_FAMILY.items() if key in df), "OTHER")
    routes = frozenset(x.strip() for x in route.split(",") if x.strip())
    return MarketedProduct(df.strip(), routes, family, bool(re.search(_MODIFIED_RELEASE, df, re.I)))


def check_use_against_marketed(use_text: str, marketed_df_routes: list[str] | None, drug: str = "") -> FormulationVerdict:
    """Per-drug verdict on whether the proposed use changes the marketed product."""
    if not marketed_df_routes:
        return FormulationVerdict(unknown(f"no marketed product found for {drug or 'drug'}"))
    use = parse_use(use_text)
    if not use.routes and not use.forms:
        return FormulationVerdict(unknown("route/dosage form of the proposed use not stated in the evidence"))
    products = [parse_marketed(x) for x in marketed_df_routes]
    marketed_routes = set().union(*(p.routes for p in products))
    if use.routes and not (use.routes & marketed_routes):
        return FormulationVerdict(
            f"{CHANGES}:route",
            f"use route {sorted(use.routes)} not marketed (marketed: {sorted(marketed_routes)})",
        )
    route_products = [p for p in products if not use.routes or (p.routes & use.routes)]
    if use.forms and not any(p.family in use.forms for p in route_products):
        return FormulationVerdict(
            f"{CHANGES}:dosage_form",
            f"use form {sorted(use.forms)} not marketed on that route (marketed: {sorted({p.df for p in route_products})})",
        )
    if use.modified_release and not any(p.modified_release for p in route_products):
        return FormulationVerdict(f"{CHANGES}:release_profile", "modified-release use but only immediate-release product marketed")
    return FormulationVerdict(MATCHES, f"route {sorted(use.routes) or 'unstated'} and form within marketed products")


def aggregate_verdicts(verdicts: list[FormulationVerdict]) -> FormulationVerdict:
    """Any evidence-bearing use that fits the marketed product keeps the drug eligible."""
    if any(v.status == MATCHES for v in verdicts):
        return FormulationVerdict(MATCHES, "at least one evidence-bearing use fits the marketed product")
    changes = [v for v in verdicts if v.status.startswith(CHANGES)]
    if changes and len(changes) == len(verdicts):
        return changes[0]
    return verdicts[0] if verdicts else FormulationVerdict(unknown("no evidence-bearing use to compare"))
