import unittest
from rank import assess,GATES,WEIGHTS
class TestRank(unittest.TestCase):
 def setUp(self):self.r={**dict.fromkeys(GATES,'yes'),**dict.fromkeys(WEIGHTS,'5'),'source':'synthetic fixture','evidence_urls':'fixture','draco_score':'.9'}
 def test_pass(self):self.assertEqual(assess(self.r),('rankable',100.0,''))
 def test_unknown(self):self.r['clinical_signal']='unknown';self.assertEqual(assess(self.r)[0],'review')
 def test_fail(self):self.r['patent_free_a']='no';self.assertEqual(assess(self.r)[0],'excluded')
 def test_bad(self):self.r['human_efficacy']='nan';self.assertEqual(assess(self.r)[0],'review')
if __name__=='__main__':unittest.main()
