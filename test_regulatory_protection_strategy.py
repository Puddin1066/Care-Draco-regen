from datetime import date
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from zipfile import ZipFile
from regulatory.protection_strategy import evaluate, orange_book

NOW = date(2026,12,10)

def fact(name, scope="scope", date_="2026-01-01"):
    return dict(fact=name,scope=scope,available_on=date_,verified=True,sources=["https://example.org/public"])

def route(out, lane):
    return next(x for x in out["paths"] if x["route"]==lane)["status"]

class ProtectionTests(unittest.TestCase):
    def test_scope_and_cutoff(self):
        output=evaluate({},dict(protection_scope="scope",protection_facts=[
            fact("real_administration_gap","other"),fact("distinct_clinical_use",date_="2027-01-01")]),NOW)
        self.assertEqual(output["best_supported_hypotheses"],[])
        self.assertFalse(output["changes_eligibility"])

    def test_verified_equivalent_prevents_formulation_recommendation(self):
        output=evaluate({},dict(protection_scope="scope",protection_facts=[
            fact("real_administration_gap"),fact("equivalent_approved_form")]),NOW)
        self.assertEqual(route(output,"formulation_or_route"),"conflicting_evidence")

    def test_missed_fda_match_is_not_nce(self):
        self.assertEqual(route(evaluate({"drug_name":"other"},{},NOW,({}, "hash")),"five_year_nce"),"unassessed")

    def test_listing_context_joins_by_product_and_counts_discontinued(self):
        with TemporaryDirectory() as d:
            z=Path(d)/"snapshot.zip"
            with ZipFile(z,"w") as f:
                f.writestr("products.txt","Ingredient~DF;Route~Trade_Name~Applicant~Strength~Appl_Type~Appl_No~Product_No~TE_Code~Approval_Date~RLD~RS~Type~Applicant_Full_Name\n"
                    "EXAMPLE~TAB;ORAL~BRAND~CO~1MG~A~123456~001~AB~Jan 1, 2000~No~No~DISCN~CO\n")
                f.writestr("patent.txt","Appl_Type~Appl_No~Product_No~Patent_No~Patent_Expire_Date_Text~Drug_Substance_Flag~Drug_Product_Flag~Patent_Use_Code~Delist_Flag~Submission_Date\n"
                    "A~123456~001~123~Jan 1, 2040~~Y~~~Jan 1, 2025\n")
                f.writestr("exclusivity.txt","Appl_Type~Appl_No~Product_No~Exclusivity_Code~Exclusivity_Date\n"
                    "N~123456~001~ODE~Jan 1, 2040\n")
            output=evaluate({"drug_name":"example"},{},NOW,orange_book(z,NOW))
        self.assertEqual(output["listing_context"]["discontinued"],1)
        self.assertEqual(output["listing_context"]["patent_listings"],1)
        self.assertEqual(output["listing_context"]["exclusivity_listings"],0)
        self.assertEqual(route(output,"five_year_nce"),"prior_anda_match_verify_identity")
        self.assertEqual(output["fto"],"not_determined")
