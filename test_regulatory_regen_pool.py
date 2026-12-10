from datetime import date
import unittest
from regulatory.regen_pool import audit_index, judge, snapshot_flags
CUT=date(2026,12,10)
SCOPE={"candidate_key":["a","b"],"ingredient_lookup":"example","proposed_use":"Osteoarthritis",
       "product_state":"single_us_generic_form_route_reference","linked_trial_ids":["NCT00000001"]}
class PoolTests(unittest.TestCase):
    def test_priority_name_never_grants_human_evidence_or_patent_clearance(self):
        r=judge(SCOPE,None,[set(),set(),set()],{},CUT)
        self.assertNotIn("priority_or_cost_documented",r["missing"])
        self.assertIn("human_efficacy_signal",r["missing"])
        self.assertIn("unexpired_protection_absent",r["missing"])
    def test_same_condition_name_but_posted_primary_never_grants_effect(self):
        r=judge(SCOPE,None,[{"n"},{"n"},{"n"}],{},CUT)
        self.assertIsNone(r["axes"]["clinical_rwe"])
        self.assertIn("human_efficacy_signal",r["missing"])
    def test_only_structured_clean_randomized_links_prioritized(self):
        index=audit_index([
          dict(candidate_key=["a","b"],nct_id="n0",state="review_combination_or_incomplete_assignment",allocation="RANDOMIZED"),
          dict(candidate_key=["a","b"],nct_id="n1",state="experimental_and_control_arms_identified",allocation="NON_RANDOMIZED"),
          dict(candidate_key=["a","b"],nct_id="n2",state="experimental_and_control_arms_identified",allocation="RANDOMIZED")],{"n0","n1","n2"})
        self.assertEqual(index["a","b"][2],{"n2"})
    def test_expired_or_delisted_is_not_active_listing_signal(self):
        p={"key":["A","1","1"],"market_status_code":"RX","patents":[
           {"number":"1","expiry":"Dec 1, 2026","delist":""},
           {"number":"2","expiry":"Jan 1, 2027","delist":"Y"},
           {"number":"3","expiry":"Jan 1, 2027","delist":""}],"exclusivities":[]}
        r=snapshot_flags({"example":[p]},"Example",CUT)
        self.assertEqual(r["ingredient_linked_unexpired_patent_numbers"],["3"])
        self.assertTrue(r["no_linked_signal_is_not_clearance"])
    def test_narrow_review_scope_is_retained(self):
        r=judge(SCOPE,{"scope":"Different exact use"},[set(),set(),set()],{},CUT)
        self.assertEqual(r["explicit_review_scope"],"Different exact use")
