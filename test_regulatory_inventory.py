import datetime
import io
import unittest
from zipfile import ZipFile

from regulatory.inventory import compare, us_inventory, GATES
from regulatory.eligibility import classify


class InventoryTests(unittest.TestCase):
    def test_set_match_distinct_from_components_and_equivalence(self):
        us = [{"ingredients":[{"name":n}], "source":"orange", "product_locator":{"application":n}}
              for n in ("x", "y")]
        ca = {"product_locator":{"din":"001"}, "name":"control", "coverage_segment":"marketed",
              "ingredients":[{"name":"Y "},{"name":"X"}],"expected_count":2}
        row, = compare([ca], us, {}, ["orange"])
        self.assertEqual(row["status"], "no_lexical_match_in_loaded_sources")
        self.assertEqual(row["component_us_sources"], {"x":["orange"],"y":["orange"]})
        self.assertFalse(row["phase_ii_ready"])
        us.append({**ca, "ingredients":list(reversed(ca["ingredients"])), "source":"drugsatfda"})
        row, = compare([ca], us, {}, ["orange","drugsatfda"])
        self.assertEqual(row["status"], "us_ingredient_set_record_found")
        self.assertFalse(row["phase_ii_ready"])

    def test_no_erasure_of_salt_or_malformed_active_count(self):
        ca = {"product_locator":{"din":"001"}, "name":"control", "coverage_segment":"marketed",
              "ingredients":[{"name":"X sodium"}],"expected_count":1}
        us = [{"ingredients":[{"name":"X"}],"source":"orange","product_locator":{"application":"001"}}]
        self.assertEqual(next(compare([ca],us,{},["orange"]))["status"],"no_lexical_match_in_loaded_sources")
        self.assertEqual(next(compare([ca],us,{"x sodium":"x"},["orange"]))["status"],"us_ingredient_set_record_found")
        ca["expected_count"] = None
        self.assertEqual(next(compare([ca],us,{},["orange"]))["status"],"ingredient_count_or_identity_review")

    def test_tentative_and_historical_records_distinct(self):
        buf = io.BytesIO()
        with ZipFile(buf,"w") as z:
            z.writestr("Products.txt","ApplNo\tProductNo\tDrugName\tActiveIngredient\tForm\tStrength\n001\t001\tY\tX\tTAB\t1\n")
            z.writestr("MarketingStatus.txt","MarketingStatusID\tApplNo\tProductNo\n4\t001\t001\n")
            z.writestr("MarketingStatus_Lookup.txt","MarketingStatusID\tMarketingStatusDescription\n4\tNone (Tentative Approval)\n")
            z.writestr("Applications.txt","ApplNo\tApplType\n001\tANDA\n")
            z.writestr("Submissions.txt","ApplNo\tSubmissionType\tSubmissionStatus\tSubmissionStatusDate\n001\tORIG\tTA\t2000-01-01\n")
        with ZipFile(buf) as z:
            data, = us_inventory(z,"drugsatfda")
        self.assertEqual(data["source_status"],["None (Tentative Approval)"])
        self.assertFalse(data["application_original_approval_dates"])


class EligibilityTests(unittest.TestCase):
    def setUp(self):
        self.source = {"status":"pass","basis":"verified_primary_document","sources":["https://example.invalid/control"],
                       "available_on":"2000-01-01","verified_on":"2026-12-10"}
        self.cutoff = datetime.date(2020,1,1)
        self.adj = {g:dict(self.source) for g in GATES}
        self.adj["human_efficacy"]["basis"] = "primary_human_results"

    def test_model_or_registration_never_rescues_missing_efficacy(self):
        for basis in ("model_only","registration_only"):
            self.adj["human_efficacy"]["basis"] = basis
            got = classify({"id":"control","adjudication":self.adj,"model_score":1},self.cutoff)
            self.assertEqual(got["open_gates"],["human_efficacy"])

    def test_temporal_freeze_and_noncompensatory_gate(self):
        self.adj["human_efficacy"]["available_on"] = "2021-01-01"
        self.adj["human_safety"]["status"] = "fail"
        got = classify({"id":"control","adjudication":self.adj},self.cutoff)
        self.assertEqual(got["state"],"excluded_by_documented_gate")
        self.assertEqual(got["failed_gates"],["human_safety"])
        self.assertEqual(got["open_gates"],["human_efficacy"])

    def test_all_pass_does_not_imply_fda_authorization(self):
        got = classify({"id":"control","adjudication":self.adj},self.cutoff)
        self.assertEqual(got["state"],"predicted_phase_ii_feasibility_not_fda_authorization")


if __name__ == "__main__":
    unittest.main()
