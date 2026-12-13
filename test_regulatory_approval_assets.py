from datetime import date
import unittest

from regulatory.approval_assets import asset_book
from regulatory.care_dev_program import assess

NOW = date(2026, 12, 13)
SCOPE = "synthetic-scope"


def item(status="draft", **changes):
    return {
        "scope": SCOPE, "asset": "target_product_profile", "status": status,
        "available_on": "2026-12-12", "verified": True,
        "sources": ["https://example.org/synthetic"], **changes,
    }


class ApprovalAssetsTests(unittest.TestCase):
    def test_route_and_drafts_remain_distinct(self):
        output = asset_book("licensing", SCOPE, [item()], NOW)
        self.assertEqual(output["target_product_profile"]["status"], "draft")
        self.assertEqual(output["us_rights_and_dossier_access"]["status"], "missing")
        self.assertNotIn("regen_evidence_package", output)

    def test_out_of_scope_future_and_unverified_records_do_not_count(self):
        for anchor in [item(scope="different"), item(available_on="2027-01-01"),
                       item(verified=False), item(sources=[])]:
            output = asset_book("repurposing", SCOPE, [anchor], NOW)
            self.assertEqual(output["target_product_profile"]["status"], "missing")

    def test_conflict_and_blocker_preserve_diligence_status(self):
        mixed = asset_book("repurposing", SCOPE, [item(), item("reviewed")], NOW)
        self.assertEqual(mixed["target_product_profile"]["status"], "reconcile")
        row = dict(program_id="example", scope=SCOPE, commercial_route="repurposing",
                   approval_assets=[item("reviewed"), item("blocked")])
        result = assess(row, None, NOW)
        self.assertEqual(result["approval_assets"]["target_product_profile"]["status"], "blocked")
        self.assertFalse(result["action_authorized"])
