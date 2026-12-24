"""Tests for the computed substitution-resistance column."""

import importlib.util
import os
import unittest

spec = importlib.util.spec_from_file_location(
    "substitution", os.path.join(os.path.dirname(__file__), "scoring_grid", "substitution.py"))
s = importlib.util.module_from_spec(spec)
spec.loader.exec_module(s)


def forms(release=("TABLET",), routes=("ORAL",), strengths=("10MG",)):
    return {"forms": set(release), "routes": set(routes), "strengths": set(strengths)}


class TestSaltNormalisation(unittest.TestCase):
    def test_salt_is_stripped_so_the_join_works(self):
        """products.txt says SERTRALINE HYDROCHLORIDE and a candidate says
        SERTRALINE. The first run of this column skipped 2,555 of 4,058 pairs
        because the two never met."""
        self.assertEqual(s.norm("Sertraline Hydrochloride"), "SERTRALINE")

    def test_polistirex_is_stripped(self):
        """The Orange Book lists dextromethorphan only as DEXTROMETHORPHAN
        POLISTIREX, so without this neither dextromethorphan benchmark could
        be scored at all."""
        self.assertEqual(s.norm("DEXTROMETHORPHAN POLISTIREX"), "DEXTROMETHORPHAN")


class TestFactors(unittest.TestCase):
    def test_no_modified_release_gives_headroom(self):
        self.assertFalse(s._has_modified_release({"TABLET", "CAPSULE"}))

    def test_extended_release_removes_headroom(self):
        self.assertTrue(s._has_modified_release({"TABLET, EXTENDED RELEASE"}))

    def test_injectable_only_is_not_retail(self):
        self.assertTrue(s._only_non_retail({"INJECTION"}))

    def test_an_oral_form_makes_it_retail(self):
        self.assertFalse(s._only_non_retail({"ORAL", "INJECTION"}))

    def test_topical_alone_is_not_counted_as_non_retail(self):
        """Only the routes a benefit manager genuinely does not adjudicate
        count. A cream is still dispensed at retail."""
        self.assertFalse(s._only_non_retail({"TOPICAL"}))


class TestScoring(unittest.TestCase):
    def setUp(self):
        self.plain = {"A": forms(), "B": forms()}

    def test_a_component_not_marketed_alone_is_unscored_not_zero(self):
        score, detail = s.score_pair("A", "MISSING", self.plain, {})
        self.assertIsNone(score)
        self.assertIn("not marketed alone", detail["reason"])

    def test_loose_use_already_practice_lowers_the_score(self):
        """The olanzapine + sertraline finding generalised: where two loose
        prescriptions already are the standard of care, the product defends
        nothing."""
        fresh, _ = s.score_pair("A", "B", self.plain, {})
        familiar, _ = s.score_pair("A", "B", self.plain, {"A+B": 50})
        self.assertGreater(fresh, familiar)

    def test_modified_release_on_both_lowers_the_score(self):
        mr = {"A": forms(release=("TABLET, EXTENDED RELEASE",)),
              "B": forms(release=("CAPSULE, EXTENDED RELEASE",))}
        plain, _ = s.score_pair("A", "B", self.plain, {})
        both_mr, _ = s.score_pair("A", "B", mr, {})
        self.assertGreater(plain, both_mr)

    def test_many_strengths_lower_the_score(self):
        wide = {"A": forms(strengths=tuple(f"{n}MG" for n in range(1, 12))),
                "B": forms(strengths=tuple(f"{n}MG" for n in range(1, 12)))}
        narrow, _ = s.score_pair("A", "B", self.plain, {})
        broad, _ = s.score_pair("A", "B", wide, {})
        self.assertGreater(narrow, broad)

    def test_score_stays_within_range(self):
        for practice in ({}, {"A+B": 1}, {"A+B": 500}):
            score, _ = s.score_pair("A", "B", self.plain, practice)
            self.assertGreaterEqual(score, 0)
            self.assertLessEqual(score, 100)

    def test_it_is_a_score_and_never_a_gate(self):
        """The dose-separability version of this was tested as a hard gate and
        removed: it explained 5 of 25 real survivors and excluded Auvelity.
        No factor may drive a scored pair to None."""
        worst = {"A": forms(release=("TABLET, EXTENDED RELEASE",),
                            strengths=tuple(f"{n}MG" for n in range(1, 20))),
                 "B": forms(release=("TABLET, EXTENDED RELEASE",),
                            strengths=tuple(f"{n}MG" for n in range(1, 20)))}
        score, _ = s.score_pair("A", "B", worst, {"A+B": 9999})
        self.assertIsNotNone(score)
        self.assertEqual(score, 0)

    def test_every_factor_is_reported_with_its_points(self):
        _, detail = s.score_pair("A", "B", self.plain, {})
        for name in ("release_headroom", "channel", "loose_use",
                     "strength_granularity"):
            self.assertIn(name, detail["factors"])
            self.assertIn("points", detail["factors"][name])
            self.assertIn("why", detail["factors"][name])


if __name__ == "__main__":
    unittest.main()
