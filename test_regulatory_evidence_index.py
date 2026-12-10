import unittest
from regulatory.evidence_index import standalone_anda, lead


class EvidenceIndexTests(unittest.TestCase):
    def setUp(self):
        self.stub = {"source":"orange","approval_type":"A","source_status":"RX",
                     "ingredients":[{"name":"x sodium"}],"form_route_raw":"TABLET;ORAL",
                     "strength_raw":"10MG","provenance":{},"product_locator":{"application":"1"}}
        self.pair = {"drug_name":"x sodium","drug_id":"d","disease_name":"A","disease_id":"a",
                     "nct_ids_attributable":"NCT00120000;NCT00120000", "n_results_reported":"3",
                     "is_approved":"False","n_stop_negative_or_safety":"1"}

    def test_excludes_discontinued_nda_combo_and_drugsatfda(self):
        r = self.stub
        got = standalone_anda([{**r,"source_status":"DISCN"},{**r,"approval_type":"N"},
                              {**r,"ingredients":r["ingredients"]+[{"name":"Y"}]},
                              {**r,"source":"drugsatfda"}])
        self.assertFalse(got)

    def test_does_not_erase_salts(self):
        self.assertIsNone(lead({**self.pair,"drug_name":"X"}, standalone_anda([self.stub])))

    def test_registered_results_do_not_make_positive_efficacy(self):
        r = lead(self.pair, standalone_anda([self.stub]))
        self.assertEqual(r["status"],"outcome_review_required")
        self.assertEqual(r["efficacy_status"],"unadjudicated")
        self.assertEqual(r["attributable_trial_ids"],["NCT00120000"])
        self.assertEqual(r["prior_flags"]["attributable_negative_or_safety_count"],1)
