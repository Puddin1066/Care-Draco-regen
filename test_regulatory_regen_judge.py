from datetime import date
import unittest
from regulatory.regen_judge import evaluate, eligible_sort, GATES
NOW=date(2026,12,10)
def f(**other):
    return dict(scope="proposal",available_on="2026-12-01",sources=["https://example.org"],verified=True,**other)
class ReGenTests(unittest.TestCase):
    def test_high_clinical_grade_cannot_override_protection(self):
        a=evaluate(dict(scope="proposal",gates={"unexpired_protection_absent":f(state="fail")},
                        axes={"clinical_rwe":f(grade=3)}),NOW)
        self.assertEqual(a["state"],"do_not_submit")
        with self.assertRaises(ValueError): eligible_sort(a)
    def test_missing_does_not_mean_failed(self):
        a=evaluate({},NOW)
        self.assertEqual(a["missing"],list(GATES))
        self.assertIsNone(a["axes"]["clinical_rwe"])
    def test_exact_scope_required(self):
        g=f(state="pass");g["scope"]="different use"
        a=evaluate(dict(scope="proposal",gates={"human_efficacy_signal":g}),NOW)
        self.assertIn("human_efficacy_signal",a["missing"])
    def test_true_gate_passes_can_be_reviewed(self):
        a=evaluate(dict(scope="proposal",gates={k:f(state="pass") for k in GATES},
                        axes={"clinical_rwe":f(grade=2)}),NOW)
        self.assertEqual(eligible_sort(a)[0],-2)
