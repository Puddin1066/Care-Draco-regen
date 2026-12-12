from datetime import date
import unittest

from regulatory.indication_burden import load_burden, lookup_burden
from regulatory.regen_pool import judge

CUT = date(2026, 12, 12)
S = {"candidate_key": ["x", "y"], "proposed_use": "Example condition", "linked_trial_ids": []}
R = dict(indication=S["proposed_use"], verified=True, available_on="2025-01-01",
         sources=["https://example.org/spending"], geography="US",
         measure="annual_healthcare_cost_usd", estimate_year=2024,
         method="direct_exact", annual_cost_usd="1200000000")

def lookup(**changes):
    return lookup_burden(load_burden([{**R, **changes}]), S["proposed_use"], CUT)


class BurdenTests(unittest.TestCase):
    def test_exact_only_and_no_efficacy_credit(self):
        idx = load_burden([R])
        out = judge(S, None, [set()] * 3, {}, CUT, idx)
        self.assertNotIn("priority_or_cost_documented", out["missing"])
        self.assertIn("human_efficacy_signal", out["missing"])
        self.assertIsNone(lookup_burden(idx, "Severe example condition", CUT))
        mismatch = judge(S, {"scope": "Other use"}, [set()] * 3, {}, CUT, idx)
        self.assertIn("priority_or_cost_documented", mismatch["missing"])

    def test_threshold_and_review_provenance(self):
        for changes in [{"annual_cost_usd": "1000000000"}, {"geography": "AU"},
                        {"verified": False}, {"available_on": "2027-01-01"},
                        {"estimate_year": 2026}, {"annual_cost_usd": "NaN"},
                        {"measure": "lost_productivity_usd"}]:
            with self.subTest(changes=changes):
                self.assertIsNone(lookup(**changes))
        self.assertIsNotNone(lookup())

    def test_allocation_must_be_documented_and_clear_threshold(self):
        a = dict(method="documented_allocation", parent_indication="Parent scope",
                 allocation_rationale="Separate attributable cost analysis",
                 sources=["https://example.org/spending", "https://example.org/allocation"],
                 annual_cost_usd=10_000_000_000)
        self.assertIsNone(lookup(**a, indication_share=".10"))
        self.assertIsNotNone(lookup(**a, indication_share=".20"))
        a["allocation_rationale"] = ""
        self.assertIsNone(lookup(**a, indication_share=".20"))

    def test_duplicate_indications_rejected(self):
        with self.assertRaises(ValueError):
            load_burden([R, {**R, "indication": "example condition"}])
