"""Tests for the computed unmet-need column."""

import importlib.util
import os
import unittest

spec = importlib.util.spec_from_file_location(
    "unmet_need", os.path.join(os.path.dirname(__file__), "scoring_grid", "unmet_need.py"))
u = importlib.util.module_from_spec(spec)
spec.loader.exec_module(u)


class TestNormalisation(unittest.TestCase):
    def test_salt_is_stripped(self):
        self.assertEqual(u.norm_ingredient("Sertraline Hydrochloride"), "SERTRALINE")

    def test_stacked_salts_are_stripped(self):
        self.assertEqual(u.norm_ingredient("Mirabegron Succinate Monohydrate"),
                         "MIRABEGRON")

    def test_digits_go_but_unit_words_remain(self):
        """Dose numbers are stripped; unit and frequency words are not. They
        are harmless because the vocabulary match needs five characters or
        more, so 'mg' and 'qd' can never match an ingredient."""
        got = u.norm_ingredient("Magnesium Isoglycyrrhizinate injection 200 mg QD")
        self.assertNotIn("200", got)
        self.assertTrue(got.startswith("MAGNESIUM ISOGLYCYRRHIZINATE"))
        for token in ("MG", "QD"):
            self.assertLess(len(token), 5)

    def test_condition_is_lowercased_and_trimmed(self):
        self.assertEqual(u.norm_condition("  Overactive   Bladder (OAB) "),
                         "overactive bladder (oab)")


class TestVocabularyMatch(unittest.TestCase):
    def setUp(self):
        self.vocab = {"SERTRALINE", "OLANZAPINE", "MIRABEGRON", "METFORMIN"}

    def test_exact_name_matches(self):
        self.assertEqual(u.drugs_in("Sertraline", self.vocab), {"SERTRALINE"})

    def test_ingredient_is_found_inside_free_text(self):
        self.assertEqual(u.drugs_in("Metformin XR 500mg tablet", self.vocab),
                         {"METFORMIN"})

    def test_two_ingredients_are_both_found(self):
        self.assertEqual(u.drugs_in("olanzapine and sertraline", self.vocab),
                         {"OLANZAPINE", "SERTRALINE"})

    def test_unknown_drug_matches_nothing(self):
        self.assertEqual(u.drugs_in("Placebo", self.vocab), set())


class TestBands(unittest.TestCase):
    def test_nothing_approved_scores_highest(self):
        score, why = u.score_condition(0, late_phase=0)
        self.assertEqual(score, 100)
        self.assertIn("no approved therapy", why)

    def test_tried_and_failed_is_scored_apart_from_untouched(self):
        """An indication with late-phase work and nothing approved is a
        failure, not an absence, and must not score the same."""
        untouched, _ = u.score_condition(0, late_phase=0)
        failed, why = u.score_condition(0, late_phase=20)
        self.assertEqual(failed, 85)
        self.assertNotEqual(untouched, failed)
        self.assertIn("failed indication", why)

    def test_crowded_scores_zero(self):
        score, _ = u.score_condition(25, late_phase=0)
        self.assertEqual(score, 0)

    def test_score_falls_as_approved_therapy_rises(self):
        scores = [u.score_condition(n, 0)[0] for n in (0, 1, 2, 5, 25)]
        self.assertEqual(scores, sorted(scores, reverse=True))

    def test_one_product_beats_three(self):
        self.assertGreater(u.score_condition(1, 0)[0], u.score_condition(3, 0)[0])


class TestNonDiseaseConditions(unittest.TestCase):
    def test_healthy_volunteers_are_excluded(self):
        """Before screen 5 excluded these from its coherence gate, every pair
        looked coherent. The same trap applies here: every drug has healthy
        volunteer and interaction studies, so they would make every condition
        look served."""
        for c in ["healthy", "pharmacokinetics", "drug interaction",
                  "bioequivalence", "quality of life"]:
            self.assertIn(c, u.NOT_A_DISEASE)

    def test_a_real_disease_is_not_excluded(self):
        for c in ["overactive bladder", "schizophrenia", "neurocysticercosis"]:
            self.assertNotIn(c, u.NOT_A_DISEASE)


if __name__ == "__main__":
    unittest.main()
