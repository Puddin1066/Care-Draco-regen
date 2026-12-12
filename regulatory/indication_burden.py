"""Exact-scope, reviewed US health-care costs for ReGen discovery."""
from datetime import date
from decimal import Decimal, InvalidOperation
from .protection_strategy import normalize
from .regen_judge import sourced

THRESHOLD = Decimal("1000000000")


def _amount(value):
    if isinstance(value, bool) or not isinstance(value, (str, int)):
        raise ValueError("Cost values must be integer USD or decimal strings")
    amount = Decimal(value)
    if not amount.is_finite() or amount <= 0:
        raise ValueError("Cost values must be positive and finite")
    return amount


def load_burden(rows):
    """Reject duplicate indications; never infer subtype matches from synonyms."""
    index = {}
    for row in rows:
        name = row.get("indication")
        if not isinstance(name, str) or not normalize(name):
            raise ValueError("Indication burden evidence needs an exact indication")
        key = normalize(name)
        if key in index:
            raise ValueError("Duplicate normalized indication in burden evidence")
        index[key] = row
    return index


def lookup_burden(index, indication, as_of):
    row = index.get(normalize(indication or ""))
    if not row or not sourced(row, as_of):
        return None
    if row.get("geography") != "US" or row.get("measure") != "annual_healthcare_cost_usd":
        return None
    year = row.get("estimate_year")
    if type(year) is not int or not 1900 <= year <= as_of.year:
        return None
    try:
        available = date.fromisoformat(row["available_on"])
        if year > available.year:
            return None
        amount = _amount(row["annual_cost_usd"])
        method = row.get("method")
        if method == "documented_allocation":
            share = _amount(row["indication_share"])
            parent = row["parent_indication"]
            rationale = row["allocation_rationale"]
            if (share > 1 or not isinstance(parent, str) or not normalize(parent)
                or normalize(parent) == normalize(indication)
                or not isinstance(rationale, str) or not rationale.strip()
                or len(set(row["sources"])) < 2):
                return None
            amount *= share
        elif method != "direct_exact":
            return None
    except (TypeError, KeyError, ValueError, InvalidOperation):
        return None
    if amount <= THRESHOLD:
        return None
    return {"indication": row["indication"], "method": method, "estimate_year": year,
            "attributed_annual_cost_usd": str(amount), "sources": row["sources"],
            "available_on": row["available_on"]}
