"""Classify commercial defensibility from dated evidence, not efficacy or FTO."""
from datetime import date

# Each type answers one question. Data access on its own is not product protection.
TYPES = {
    "administration_gap": "gap",
    "foreign_product_gap": "gap",
    "comparative_care_gap": "gap",
    "formulation_advantage": "advantage",
    "administration_advantage": "advantage",
    "clinical_advantage": "advantage",
    "exclusive_product_rights": "protection",
    "issued_relevant_claims": "protection",
    "regulatory_exclusivity_in_force": "protection",
    "documented_buyer_preference": "adoption",
    "documented_payer_preference": "adoption",
    "data_option": "execution",
    "trial_data_rights": "execution",
    "direct_generic_substitute": "risk",
    "broad_use_prior_art": "risk",
}
NEEDS = ("gap", "advantage", "adoption")


def assess(review, cutoff):
    usable, ignored = [], []
    for item in review.get("defensibility", []):
        kind, status = item.get("kind"), item.get("status")
        if kind not in TYPES or status not in {"verified", "hypothesis"}:
            raise ValueError("Unknown defensibility signal kind or evidence status")
        sources = item.get("sources")
        try:
            available = date.fromisoformat(item.get("available_on", ""))
            verified = date.fromisoformat(item.get("verified_on", ""))
            dated = available <= cutoff and available <= verified
        except (ValueError, TypeError):
            dated = False
        if not (dated and isinstance(sources, list) and sources and
                all(isinstance(url, str) and url.startswith("https://") for url in sources)
                and all(isinstance(item.get(k), str) and item[k].strip()
                        for k in ("product_scope", "market", "comparator", "finding"))):
            ignored.append(kind)
            continue
        usable.append(item)
    # Never assemble a commercial story by mixing products, countries or comparators.
    groups = {}
    for item in usable:
        k = tuple(" ".join(item[f].casefold().split())
                  for f in ("market","product_scope","comparator"))
        groups.setdefault(k, []).append(item)
    paths = []
    for k, items in sorted(groups.items()):
        verified = {TYPES[i["kind"]] for i in items if i["status"] == "verified"}
        present = {TYPES[i["kind"]] for i in items}
        missing = [x for x in NEEDS if x not in verified]
        substitute = any(i["kind"] == "direct_generic_substitute" and i["status"] == "verified" for i in items)
        if not missing and not substitute:
            state = "supported_with_protection" if "protection" in verified else "supported_differentiation"
        elif substitute:
            state = "generic_substitution_risk"
        elif present & {"gap","advantage","protection","adoption"}:
            state = "hypothesis_needs_validation"
        elif "execution" in present:
            state = "execution_advantage_only"
        else:
            state = "no_supported_thesis"
        paths.append({"scope":k, "state":state, "missing_verified":missing,
                      "signals":sorted(items,key=lambda i:(i["kind"],i["status"],i["finding"]))})
    # A live generic substitute conflicts with a supported claim in that same scope;
    # a distinct, truly non-interchangeable product can still support its own path.
    levels = {"supported_with_protection": 0, "supported_differentiation": 1,
              "generic_substitution_risk": 2, "hypothesis_needs_validation": 3,
              "execution_advantage_only": 4, "no_supported_thesis": 5}
    best = min(paths,key=lambda x:levels[x["state"]])["state"] if paths else "unassessed"
    return {"state":best, "paths":paths,"ignored_unverified_or_late_signals":sorted(ignored)}
