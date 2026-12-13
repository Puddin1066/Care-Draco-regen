"""Track verifiable approval assets without conferring regulatory readiness."""
from .regen_judge import sourced

CORE = (
    "target_product_profile",
    "clinical_evidence_and_gcp",
    "safety_exposure_review",
    "clinical_synopsis_and_feasibility",
    "quality_and_supply_gap_analysis",
    "regulatory_path_and_agency_questions",
)
ROUTE_ASSETS = {
    "repurposing": ("listed_drug_and_bridge_map", "regen_evidence_package"),
    "licensing": ("us_rights_and_dossier_access", "foreign_to_us_product_bridge"),
    "co_development": ("sponsor_and_data_access", "foreign_to_us_product_bridge"),
}
VALUE_ASSETS = (
    "protection_and_fto_review", "payer_and_adoption_case",
    "agency_feedback_record",
)
STATES = {"draft", "reviewed", "blocked"}


def asset_book(route, scope, records, as_of):
    expected = CORE + ROUTE_ASSETS[route] + VALUE_ASSETS
    received = {}
    for record in records:
        if record.get("scope") != scope or not sourced(record, as_of):
            continue
        asset = record.get("asset")
        if asset not in expected:
            raise ValueError(f"Unknown approval asset for route: {asset}")
        status = record.get("status")
        if not isinstance(status, str) or status not in STATES:
            raise ValueError(f"Invalid approval asset status: {status}")
        received.setdefault(asset, []).append(record)
    result = {}
    for asset in expected:
        entries = received.get(asset, [])
        states = {r["status"] for r in entries}
        status = ("blocked" if "blocked" in states else
                  "reconcile" if len(states) > 1 else
                  next(iter(states)) if states else "missing")
        result[asset] = {
            "status": status,
            "sources": sorted({u for r in entries for u in r["sources"]}),
        }
    return result
