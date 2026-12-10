from datetime import date
import unittest
from regulatory.claim_decision import choose
from regulatory.defensibility import assess
from regulatory.protection_strategy import evaluate

TODAY = date(2026,12,10)
SCOPE = "Specific product for specified use"
URL = "https://example.org/evidence"

def run(names, *, failed=(), has_scope=True, late=None):
    facts = [dict(fact=name,scope=SCOPE,verified=True,sources=[URL],
                  available_on="2027-01-01" if name==late else "2026-12-01")
             for name in names]
    review = dict(protection_scope=SCOPE if has_scope else None,protection_facts=facts)
    return choose(review,assess(review,TODAY),evaluate({},review,TODAY),
                  dict(failed_gates=failed),TODAY)

class ClaimDecisionTests(unittest.TestCase):
    def test_no_scope_no_route(self):
        self.assertEqual(run([],has_scope=False)["state"],"needs_scope")

    def test_equivalent_product_goes_to_rights_not_rebuild(self):
        output=run(["equivalent_approved_form","real_administration_gap"])
        self.assertEqual(output["next_action"]["id"],"rights_before_rebuild")
        self.assertFalse(output["can_change_eligibility"])

    def test_pending_results_pause_spend(self):
        output=run(["equivalent_approved_form","controlled_readout_pending"])
        self.assertEqual(output["next_action"]["id"],"monitor_readout")
        self.assertIn("formulation_or_route",output["plausible_routes_in_diligence_order"])

    def test_generic_bypass_blocks_investable_method_hypothesis(self):
        output=run(["distinct_clinical_use","practical_equivalent_substitute"])
        self.assertNotIn("method_of_use",output["plausible_routes_in_diligence_order"])

    def test_counsel_referral_requires_differentiation_and_substitute_review(self):
        keys=["real_administration_gap","comparative_advantage_established","substitution_review_no_equivalent"]
        self.assertEqual(run(keys)["next_action"]["id"],"counsel_claim_chart")
        self.assertEqual(run(keys,late=keys[1])["next_action"]["id"],"review_comparative_evidence")

    def test_orphan_hypothesis_does_not_override_failed_gate(self):
        keys=["documented_orphan_rationale"]
        self.assertEqual(run(keys)["next_action"]["id"],"verify_orphan_use")
        self.assertEqual(run(keys,failed=["human_efficacy"])["state"],"stop_failed_gate")

    def test_order_is_repeatable_and_not_cost_estimate(self):
        keys=["distinct_clinical_use","documented_orphan_rationale","filing_relevant_data_available"]
        self.assertEqual(run(keys),run(list(reversed(keys))))
        self.assertEqual(run(keys)["plausible_routes_in_diligence_order"],
                         ["method_of_use","seven_year_orphan","data_option"])
