import copy
import unittest

from evidence_triage import CORE, evaluate, run
from rank import WEIGHTS


def row(indication="fixture", ids=("a", "b"), lanes=("human",)):
    return {"indication": indication, "lanes": lanes, "drugs": [
        {"id": i, "generic": "yes", "patent_free": "yes", "cross_class": "yes"} for i in ids],
        "gates": dict.fromkeys(CORE, "yes"),
        "clinical": {"design": "controlled", "exact_regimen_and_indication": True, "outcome": "positive",
                     "incremental_comparison": True, "comparator": "fixture background", "sources": ["fixture"]},
        "ratings": dict.fromkeys(WEIGHTS, 4)}


class TestEvidenceTriage(unittest.TestCase):
    def test_single_and_pair_rank_without_model(self):
        self.assertEqual(evaluate(row(ids=("a",)))["status"], "shortlist")
        self.assertEqual(evaluate(row())["status"], "shortlist")

    def test_foreign_approval_and_model_cannot_pass_evidence_gate(self):
        x = row(lanes=("foreign_registry", "pair_model"))
        x.update(clinical={}, model={"score": 0.999}, regulatory_precedent={"approved": True})
        self.assertEqual(evaluate(x)["status"], "research")

    def test_contrary_and_incremental(self):
        x = row()
        x["clinical"]["incremental_comparison"] = False
        self.assertIn("incremental", evaluate(x)["reasons"][0])
        x["clinical"]["outcome"] = "negative"
        self.assertIn("contrary", evaluate(x)["reasons"][0])

    def test_unknown_and_no_not_same(self):
        x = row()
        del x["drugs"][1]["patent_free"]
        self.assertEqual(evaluate(x)["status"], "eligibility_review")
        x["drugs"][1]["patent_free"] = "no"
        self.assertEqual(evaluate(x)["status"], "excluded")

    def test_lane_uplift_and_no_fake_timing(self):
        x = [row(lanes=("human", "pair_model")), row("other", lanes=("foreign_registry",))]
        out = run({"candidates": x, "review_minutes": {"foreign_registry": 30}})
        self.assertEqual(out["lane_comparison"]["pair_model"]["additional_vs_human"], 0)
        self.assertEqual(out["lane_comparison"]["foreign_registry"]["additional_vs_human"], 1)
        self.assertEqual(out["lane_comparison"]["foreign_registry"]["shortlisted_per_review_hour"], 2)
        self.assertIsNone(out["lane_comparison"]["human"]["shortlisted_per_review_hour"])
        dup = copy.deepcopy(x[0])
        dup["drugs"].reverse()
        with self.assertRaisesRegex(ValueError, "duplicate"):
            run({"candidates": [x[0], dup]})


    def test_missing_results_preserve_research_without_qualifying(self):
        x = row()
        x["clinical"] = {}
        x["mechanism"] = {"kind": "experimental_pair_response", "sources": ["paper"], "context": "animal model"}
        y = run({"candidates": [x]})
        self.assertEqual(y["shortlist"], [])
        self.assertEqual(y["mechanism_queue"][0]["human_outcome"], "missing_or_unverified")
        self.assertEqual(y["mechanism_queue"][0]["mechanism_assessment"]["level"], 2)

    def test_human_harm_stays_visible_and_synergy_needs_reference(self):
        x = row()
        x["clinical"]["outcome"] = "harm"
        x["mechanism"] = {"kind": "measured_interaction", "sources": ["paper"], "context": "experiment"}
        self.assertEqual(evaluate(x)["mechanism_assessment"]["kind"], "unassessed")
        x["mechanism"]["interaction_reference"] = "Bliss"
        r = evaluate(x)
        self.assertEqual(r["mechanism_assessment"]["clinical_flag"], "harm")
        self.assertEqual(r["status"], "research")

if __name__ == "__main__":
    unittest.main()

