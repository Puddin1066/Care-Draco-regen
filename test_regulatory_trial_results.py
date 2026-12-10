import unittest
from regulatory.trial_results import extract


class TrialResultsTests(unittest.TestCase):
    def test_registry_id_and_result_ref_do_not_establish_efficacy(self):
        d={"protocolSection":{"identificationModule":{"nctId":"NCT00000001"},
                              "referencesModule":{"references":[{"type":"RESULT","pmid":"5"}]}},
           "hasResults":False}
        got=extract(d,{})
        self.assertEqual(got["status"],"no_registry_results_check_publications")
        self.assertEqual(got["efficacy_adjudication"],"unknown")
        self.assertEqual(got["registry_result_references"][0]["pmid"],"5")

    def test_primary_analysis_separate_from_secondary_and_not_sign(self):
        doc={"protocolSection":{"identificationModule":{"nctId":"NCT00000001"},
              "armsInterventionsModule":{"armGroups":[{"interventionNames":["Drug: A"]}]}},
              "hasResults":True,"resultsSection":{"outcomeMeasuresModule":{"outcomeMeasures":[
              {"type":"PRIMARY","analyses":[{"pValue":"0.001"}]}, {"type":"SECONDARY"}]}}}
        got=extract(doc,{})
        self.assertEqual(got["primary_analysis_count"],1)
        self.assertEqual(got["status"],"primary_results_with_analysis_manual_adjudication")
        self.assertEqual(got["efficacy_adjudication"],"unknown")
