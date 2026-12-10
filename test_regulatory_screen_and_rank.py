import unittest
from datetime import date
from regulatory.inventory import GATES
from regulatory.screen_and_rank import screen


class ScreenTests(unittest.TestCase):
    def setup_pair(self, key, capital):
        pair = {"drug_id": key,"disease_id":"d","attributable_trial_ids":["NCT00000001"]}
        source = {"status":"pass","basis":"primary_regulator_record","sources":["https://example.invalid/verified"],
                  "available_on":"2025-01-01","verified_on":"2026-12-10"}
        rank = {"method":"reviewed estimate","sources":source["sources"],"as_of":"2025-01-01"}
        review = {**pair,"adjudication":{g:dict(source) for g in GATES},"rank_inputs":{
            "proof_of_concept_base_usd":{**rank,"value":capital},
            "clinical_evidence_grade":{**rank,"value":4},"unmet_need_grade":{**rank,"value":4}}}
        review["defensibility"] = [
            {"kind":kind,"status":"verified","sources":source["sources"],
             "available_on":"2025-01-01","verified_on":"2026-12-10",
             "market":"US","product_scope":"as filed","comparator":"generic",
             "finding":"Reviewed source finding"}
            for kind in ("administration_gap","administration_advantage","documented_buyer_preference")]
        return pair, review

    def test_rank_ties_stable_by_key(self):
        a,ar = self.setup_pair("a",200)
        b,br = self.setup_pair("b",100)
        c,cr = self.setup_pair("c",100)
        _, eligible=screen([c,b,a],[ar,br,cr],date(2026,12,10))
        self.assertEqual([r["candidate_key"][0] for r in eligible],["b","c","a"])

    def test_failed_gate_beats_low_cost_and_missing_reviews_do_not_rank(self):
        a,ar = self.setup_pair("a",100)
        b,_ = self.setup_pair("b",200)
        ar["adjudication"]["human_safety"]["status"]="fail"
        d,r=screen([a,b],[ar],date(2026,12,10))
        self.assertEqual([x["state"] for x in d],["excluded_by_documented_gate","review_required"])
        self.assertEqual(r,[])

    def test_missing_rank_inputs_and_unlinked_review(self):
        a,ar = self.setup_pair("a",100)
        ar.pop("rank_inputs")
        d,r = screen([a],[ar],date(2026,12,10))
        self.assertFalse(r)
        self.assertIn("hold",d[0]["state"])
        with self.assertRaises(ValueError): screen([], [ar], date(2026,12,10))

    def test_trial_rights_and_generic_availability_are_not_defensibility(self):
        a, ar = self.setup_pair("a", 100)
        ar["defensibility"] = [{**ar["defensibility"][0], "kind": "trial_data_rights"}]
        d, r = screen([a], [ar], date(2026,12,10))
        self.assertFalse(r)
        self.assertEqual(d[0]["state"], "hold_missing_supported_defensibility")
        self.assertEqual(d[0]["defensibility"]["state"], "execution_advantage_only")

    def test_no_mixing_product_scopes_and_no_late_evidence(self):
        a, ar = self.setup_pair("a", 100)
        ar["defensibility"][1]["product_scope"] = "a different presentation"
        ar["defensibility"][2].update(available_on="2027-01-01", verified_on="2027-01-01")
        d, r = screen([a], [ar], date(2026,12,10))
        self.assertFalse(r)
        self.assertEqual(d[0]["defensibility"]["ignored_unverified_or_late_signals"], ["documented_buyer_preference"])

    def test_generic_substitute_and_hypothesis_do_not_pass(self):
        a, ar = self.setup_pair("a", 100)
        item = ar["defensibility"][0]
        ar["defensibility"].append({**item,"kind":"direct_generic_substitute"})
        ar["defensibility"].append({**item,"kind":"administration_advantage",
                                    "product_scope":"unbuilt alternative","status":"hypothesis"})
        d, r = screen([a], [ar], date(2026,12,10))
        self.assertFalse(r)
        self.assertEqual(d[0]["defensibility"]["state"], "generic_substitution_risk")
        self.assertEqual(len(d[0]["defensibility"]["paths"]), 2)
