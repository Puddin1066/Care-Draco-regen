import unittest
from registry_intake import screen,ingredients
class IntakeTests(unittest.TestCase):
 def test_screen(self):
  st={"hasResults":True,"protocolSection":{"identificationModule":{"nctId":"NCT00000001"},"designModule":{"studyType":"INTERVENTIONAL","phases":["PHASE3"]},"statusModule":{"overallStatus":"COMPLETED"},"contactsLocationsModule":{"locations":[{"country":"Japan"}]},"armsInterventionsModule":{"interventions":[{"type":"DRUG","name":"Example","otherNames":["Known"]},{"type":"DEVICE","name":"Excluded"}]}}}
  row=screen(st,{"known"},set())[0]
  self.assertEqual(row["fda_exact_matches"],["known"])
  self.assertEqual(row["efficacy"],"unreviewed")
  self.assertFalse(row["us_site"])
  self.assertEqual(screen(st,set(),set())[0]["approval_review"],"unresolved_no_exact_match")
 def test_ingredients(self):
  self.assertEqual(ingredients([{"Ingredient":"A; B"}],"Ingredient"),{"a","b"})
if __name__=="__main__":unittest.main()
