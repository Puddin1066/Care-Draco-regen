import unittest
from run import qualify
class Qualification(unittest.TestCase):
    def test_unknown(self):
        self.assertFalse(qualify({"fund_size":30_000_000}))
    def test_sourced(self):
        self.assertTrue(qualify({"manager_id":"test","manager_name":"Fixture","fund_size":30_000_000,"fund_size_source":"fixture","life_sciences_evidence":"fixture","evidence_url":"fixture"}))
    def test_offering_not_fund(self):
        self.assertFalse(qualify({"offering_amount_reported":30_000_000}))
if __name__=="__main__": unittest.main()
