import unittest
from regulatory.product_scope import scope, trial_matches

PAIR={"drug_id":"example","disease_id":"condition","drug_name":"example",
      "disease_name":"Condition","attributable_trial_ids":["NCT00000001"]}

def product(route,strength):
    return {"key":["A","123456","001"],"form_route":route,"strength":strength,"market_status_code":"RX"}

class ProductScopeTests(unittest.TestCase):
    def test_no_arbitrary_form_selection(self):
        out=scope(PAIR,{"example":[product("TABLET; ORAL","1MG"),
                                   product("SOLUTION; INTRAVENOUS","2MG/ML")]},{},{},{})
        self.assertEqual(out["product_state"],"multiple_us_generic_forms_no_selection")
        self.assertFalse(out["exact_regimen_verified"])
        self.assertFalse(out["eligible_for_claim_or_development"])

    def test_single_form_is_reference_not_equivalence(self):
        out=scope(PAIR,{"example":[product("TABLET; ORAL","1MG"),
                                   product("TABLET; ORAL","2MG")]},{},{},{})
        self.assertEqual(out["product_state"],"single_us_generic_form_route_reference")
        self.assertEqual(out["us_generic_options"][0]["strengths"],["1MG","2MG"])
        self.assertFalse(out["exact_regimen_verified"])

    def test_combo_intervention_not_substring_match(self):
        meta=dict(sha256="hash",retrieved_at="2026-12-10")
        proto=dict(armsInterventionsModule={"interventions":[{"name":"example plus other","type":"DRUG"}]})
        self.assertFalse(trial_matches(PAIR,{"NCT00000001":(proto,meta)}))

    def test_matching_condition_is_not_outcomes(self):
        meta=dict(sha256="hash",retrieved_at="2026-12-10")
        proto=dict(conditionsModule={"conditions":["Condition"]},armsInterventionsModule={"interventions":[
            {"name":"example","type":"DRUG","description":"investigational arm"}]})
        out=scope(PAIR,{}, {}, {"NCT00000001":(proto,meta)},{})
        self.assertEqual(out["use_state"],"registry_exact_use_and_drug_review_arms")
        self.assertEqual(out["product_state"],"missing_reference_product")
        self.assertFalse(out["eligible_for_claim_or_development"])
