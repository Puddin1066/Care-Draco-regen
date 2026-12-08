import unittest
from study_search import pubmed, registry


class SearchTests(unittest.TestCase):
    def test_pubmed_drug_blind_and_ordered(self):
        calls = []
        def get(url, params):
            calls.append((url, params))
            if url.endswith("esearch.fcgi"):
                return {"esearchresult": {"count": "2", "idlist": ["2", "1"]}}
            return {"result": {"1": {"title": "One"}, "2": {"title": "Two"}}}
        hits = pubmed("amyotrophic lateral sclerosis", 20, get)
        self.assertEqual([r["id"] for r in hits["records"]], ["2", "1"])
        self.assertIn("amyotrophic lateral sclerosis", calls[0][1]["term"])
        self.assertNotIn("lithium", calls[0][1]["term"])
        self.assertIn("verify", hits["records"][0]["review_status"])

    def test_registration_not_efficacy(self):
        data = {"totalCount": 1, "studies": [{"hasResults": False, "protocolSection": {
            "identificationModule": {"nctId": "NCT00000001", "briefTitle": "Fixture"},
            "armsInterventionsModule": {"armGroups": [{"label": "Experimental"}],
                                       "interventions": [{"name": "Drug A", "armGroupLabels": ["Experimental"]}]}}}]}
        result = registry("test", 2, lambda *_: data)
        r = result["records"][0]
        self.assertFalse(r["results_posted"])
        self.assertEqual(r["interventions"][0]["arms"], ["Experimental"])
        self.assertNotIn("efficacy", r)

    def test_malformed_indication(self):
        with self.assertRaises(ValueError):
            pubmed('abc"[tiab]', 1)
