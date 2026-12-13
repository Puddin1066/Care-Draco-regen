import unittest
from regulatory.open_trial_comparisons import extract


def fixture():
    outcome = {"type":"PRIMARY", "title":"Score",
               "groups":[{"id":"G1","title":"Group A+B"},{"id":"G2","title":"Group C+D"}],
               "classes":[{"categories":[{"measurements":[{"groupId":"G1","value":"1.1"},
                                                           {"groupId":"G2","value":"2.2"}]}]}],
               "analyses":[{"groupIds":["G1","G2"],"pValue":"0.4"}]}
    return {"protocolSection":{"identificationModule":{"nctId":"NCT12345678"},
            "designModule":{"designInfo":{"allocation":"RANDOMIZED"}},
            "armsInterventionsModule":{"armGroups":[{"label":a} for a in "ABCD"]}},
            "resultsSection":{"outcomeMeasuresModule":{"outcomeMeasures":[outcome]}}}


def review():
    return {("NCT12345678",0):{"endpoint":"Score","basis":"Synthetic pooled comparison.",
             "groups":{"G1":{"title":"Group A+B","arms":["A","B"]},
                       "G2":{"title":"Group C+D","arms":["C","D"]}}}}


class TestComparisons(unittest.TestCase):
    def test_pooling_preserved(self):
        rows = extract(fixture(), review())
        self.assertEqual(len(rows), 1)
        self.assertEqual([a["label"] for a in rows[0]["groups"]["G1"]["protocol_arms"]], ["A","B"])
        self.assertEqual(rows[0]["reported_analyses"][0]["pValue"], "0.4")
        self.assertEqual(rows[0]["efficacy_adjudication"], "not_assessed")

    def test_unmatched_groups_are_not_guessed(self):
        self.assertEqual(extract(fixture(), {}), [])

    def test_wrong_endpoint_rejected(self):
        r=review()
        r[("NCT12345678",0)]["endpoint"]="Other endpoint"
        with self.assertRaises(ValueError):
            extract(fixture(),r)

    def test_overlapping_protocol_arms_rejected(self):
        r=review()
        r[("NCT12345678",0)]["groups"]["G2"]["arms"]=["B","D"]
        with self.assertRaises(ValueError):
            extract(fixture(),r)

    def test_exact_label_mode(self):
        s=fixture()
        o=s["resultsSection"]["outcomeMeasuresModule"]["outcomeMeasures"][0]
        o["groups"][0]["title"]=" A "
        o["groups"][1]["title"]="b"
        self.assertEqual(extract(s,{})[0]["linkage"],"exact_unique_label")

    def test_duplicate_group_measurement_not_silently_overwritten(self):
        s=fixture()
        o=s["resultsSection"]["outcomeMeasuresModule"]["outcomeMeasures"][0]
        o["classes"][0]["categories"][0]["measurements"].append({"groupId":"G1","value":"3"})
        self.assertEqual(extract(s,review()),[])
