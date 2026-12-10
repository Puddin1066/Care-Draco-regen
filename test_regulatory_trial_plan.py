import unittest
from datetime import date
from regulatory.trial_plan import choose, scenario, budget, GATES
NOW=date(2026,12,10)
def case(values):
    return {"scope":"x","facts":{k:dict(value=v,scope="x",verified=True,
      available_on="2026-12-01",sources=["https://example.org"]) for k,v in values.items()}}
class TrialPlanTests(unittest.TestCase):
    def test_default_is_not_protocol_and_not_execution(self):
        x=choose(case({}),NOW);self.assertEqual(x["next_stage"],"resolve_exposure_safety")
        self.assertIsNone(x["sample_size_scenario"]);self.assertFalse(x["may_enroll_or_dose"])
    def test_viable_matched_readout_stops_duplication(self):
        x=choose(case({"matching_controlled_readout_pending":True}),NOW)
        self.assertEqual(x["next_stage"],"wait_for_controlled_readout")
    def test_formulation_and_safety_are_hard_gates(self):
        x=choose(case({"exact_product":True,"question":"incremental_benefit"}),NOW)
        self.assertEqual(x["next_stage"],"resolve_exposure_safety")
        self.assertEqual(x["draft_comparator"],"matched_placebo_on_same_standard_care")
    def test_sample_size_only_for_sourced_supported_scenario(self):
        s=dict(model="parallel_continuous_superiority",meaningful_delta=5,sd=10,alpha=.05,power=.8,dropout=.1)
        self.assertEqual(scenario(s)["total_randomized"],140)
        self.assertIsNone(scenario(dict(s,dropout=1)))
        self.assertIsNone(scenario(dict(s,model="crossover")))
        self.assertIsNone(budget({"fixed_usd":100},142))
    def test_advanced_stage_never_launches(self):
        f={k:True for group in GATES.values() for k in group}
        x=choose(case(f),NOW)
        self.assertEqual(x["next_stage"],"ready_for_sponsor_decision")
        self.assertFalse(x["may_enroll_or_dose"])
        self.assertTrue(all(w["complete"] for w in x["work_packages"]))
    def test_explicit_failure_precedes_readout(self):
        self.assertEqual(choose(case({"matching_controlled_readout_pending":True,
          "documented_failure":True}),NOW)["next_stage"],"stop_current_scope")
    def test_easy_biomarker_does_not_displace_decision_endpoint(self):
        x=case({})
        def option(name,kind,role):
            return dict(x["facts"].get("a",{}),scope="x",verified=True,available_on="2026-12-01",
              sources=["https://example.org"],option=dict(name=name,kind=kind,role=role,fit_for_decision=True))
        x["readouts"]=[option("Blood","routine_blood","exploratory_marker"),
                       option("Pain","remote_patient_report","patient_relevant_endpoint")]
        a=choose(x,NOW)
        self.assertEqual(a["best_supported_readout"],"Pain")
        self.assertFalse(a["readout_options"][1]["primary_candidate"])
