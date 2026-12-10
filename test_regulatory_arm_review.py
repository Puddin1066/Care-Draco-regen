import unittest
from regulatory.arm_review import audit

SCOPE={"ingredient_lookup":"example","proposed_use":"test condition","candidate_key":["a","b"]}
META={"sha256":"sha","retrieved_at":"2026-12-10"}
def trial(*, exp="example 5 mg", exp_label="test", control="placebo", condition="test condition"):
    return {"conditionsModule":{"conditions":[condition]},"armsInterventionsModule":{
        "interventions":[{"name":exp,"type":"DRUG","armGroupLabels":[exp_label]},
                         {"name":control,"type":"DRUG","armGroupLabels":["control"]}],
        "armGroups":[{"label":"test","type":"EXPERIMENTAL","interventionNames":["Drug: "+exp]},
                     {"label":"control","type":"PLACEBO_COMPARATOR","interventionNames":["Drug: "+control]}]}}
def run(p):
    return audit(SCOPE,p,META,"NCT00000000")
class ArmAuditTests(unittest.TestCase):
    def test_strength_suffix_matches_but_does_not_verify_formulation(self):
        a=run(trial());self.assertEqual(a["state"],"experimental_and_control_arms_identified")
        self.assertEqual(a["exact_formulation_equivalence"],"not_adjudicated")
        self.assertEqual(a["clinical_effect"],"not_adjudicated")
    def test_compound_intervention_not_mistaken_for_mono(self):
        self.assertEqual(run(trial(exp="example plus other"))["state"],"no_exact_intervention_name")
    def test_coassigned_drug_marked_combination(self):
        p=trial(); p["armsInterventionsModule"]["interventions"].append(
          {"name":"other","type":"DRUG","armGroupLabels":["test"]})
        p["armsInterventionsModule"]["armGroups"][0]["interventionNames"].append("Drug: other")
        self.assertEqual(run(p)["state"],"review_combination_or_incomplete_assignment")
    def test_both_crossreferences_required(self):
        self.assertEqual(run(trial(exp_label="nonmatching"))["state"],"assignment_unresolved")
    def test_related_indication_not_exact(self):
        self.assertEqual(run(trial(condition="other condition"))["state"],
          "experimental_assignment_condition_not_exact")
