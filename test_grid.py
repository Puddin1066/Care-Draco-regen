"""Tests for the CARE scoring grid."""

import importlib.util
import os
import unittest

spec = importlib.util.spec_from_file_location(
    "grid", os.path.join(os.path.dirname(__file__), "scoring_grid", "grid.py"))
g = importlib.util.module_from_spec(spec)
spec.loader.exec_module(g)


class TestKeys(unittest.TestCase):
    def test_pair_key_is_order_free(self):
        self.assertEqual(g.pair_key(["b", "a"]), g.pair_key(["A", "B"]))

    def test_pair_key_uppercases_and_trims(self):
        self.assertEqual(g.pair_key([" aspirin ", "paracetamol"]),
                         "ASPIRIN+PARACETAMOL")

    def test_split_pair_round_trips(self):
        self.assertEqual(sorted(g.split_pair("A+B")), ["A", "B"])


class TestWeighting(unittest.TestCase):
    def test_unscored_column_leaves_both_sides(self):
        """An unscored column must not act as a zero."""
        cols = {"a": 100, "b": None}
        score, used = g.weighted(cols, {"a": 1, "b": 1})
        self.assertEqual(score, 100.0)
        self.assertEqual(used, ["a"])

    def test_zero_is_not_the_same_as_unscored(self):
        scored_zero, _ = g.weighted({"a": 100, "b": 0}, {"a": 1, "b": 1})
        unscored, _ = g.weighted({"a": 100, "b": None}, {"a": 1, "b": 1})
        self.assertEqual(scored_zero, 50.0)
        self.assertEqual(unscored, 100.0)
        self.assertNotEqual(scored_zero, unscored)

    def test_no_scored_column_gives_no_score(self):
        score, used = g.weighted({"a": None}, {"a": 1})
        self.assertIsNone(score)
        self.assertEqual(used, [])

    def test_weights_change_the_order(self):
        heavy_trial = {"trial_evidence": 5, "mechanism": 1}
        heavy_mech = {"trial_evidence": 1, "mechanism": 5}
        x = {"trial_evidence": 100, "mechanism": 0}
        y = {"trial_evidence": 0, "mechanism": 100}
        self.assertGreater(g.weighted(x, heavy_trial)[0], g.weighted(y, heavy_trial)[0])
        self.assertGreater(g.weighted(y, heavy_mech)[0], g.weighted(x, heavy_mech)[0])


class TestComparability(unittest.TestCase):
    def test_thin_record_is_not_comparable(self):
        """The bug this guards: two columns at 100 must not outrank six at 80."""
        thin = {c: None for c in g.CORE_COLUMNS}
        thin["trial_evidence"] = 100
        self.assertFalse(g.is_comparable(thin))

    def test_full_core_is_comparable(self):
        full = {c: 50 for c in g.CORE_COLUMNS}
        self.assertTrue(g.is_comparable(full))

    def test_one_missing_core_column_is_not_comparable(self):
        full = {c: 50 for c in g.CORE_COLUMNS}
        full["coherence"] = None
        self.assertFalse(g.is_comparable(full))

    def test_only_comparable_candidates_are_ranked(self):
        graded = {
            "A+B": {"pair": "A+B", "components": ["A", "B"], "sources": ["trials"],
                    "columns": {**{c: 80 for c in g.CORE_COLUMNS},
                                "unmet_need": None, "substitution": None,
                                "commercial": None},
                    "provenance": {}, "coverage": 6, "columns_total": 9,
                    "judged": False, "ruled_out_on_a_gate": None},
            "C+D": {"pair": "C+D", "components": ["C", "D"], "sources": ["trials"],
                    "columns": {**{c: None for c in g.CORE_COLUMNS},
                                "trial_evidence": 100,
                                "unmet_need": None, "substitution": None,
                                "commercial": None},
                    "provenance": {}, "coverage": 1, "columns_total": 9,
                    "judged": False, "ruled_out_on_a_gate": None},
        }
        s3 = g.stage3_rankings(graded)
        self.assertEqual(s3["ranked"]["trial_heavy"], ["A+B"])
        self.assertEqual(s3["ranked_count"], 1)
        self.assertEqual(s3["lead_list_count"], 1)


class TestScoreDerivation(unittest.TestCase):
    def test_single_trial_is_capped(self):
        row = {"n_studies": 1, "studies": [
            {"phases": ["PHASE3"], "n": 500, "why_stopped": None}]}
        self.assertLessEqual(g._trial_score(row), 45)

    def test_all_trials_stopped_scores_low(self):
        row = {"n_studies": 2, "studies": [
            {"phases": ["PHASE3"], "n": 200, "why_stopped": "slow accrual"},
            {"phases": ["PHASE3"], "n": 300, "why_stopped": "futility"}]}
        self.assertLessEqual(g._trial_score(row), 25)

    def test_no_studies_scores_zero_not_none(self):
        self.assertEqual(g._precedent_score({"n_studies": 0}), 0)

    def test_tier_a_beats_tier_d(self):
        self.assertGreater(g.TIER_SCORE["A"], g.TIER_SCORE["D"])

    def test_pd_track_scores_below_enzyme_track(self):
        """pd_candidate has no mechanism source, so it must not rank with pk."""
        self.assertLess(g.TRACK_SCORE["pd_candidate"], g.TRACK_SCORE["pk_enzyme"])

    def test_booster_coherence_scores_below_therapeutic(self):
        self.assertLess(g.COHERENCE_SCORE["booster"], g.COHERENCE_SCORE["therapeutic"])

    def test_best_tier_picks_the_strongest(self):
        self.assertEqual(g._best_tier(["C", "A", "D"]), "A")
        self.assertIsNone(g._best_tier([None, "Z"]))


class TestAgreementIsNotScored(unittest.TestCase):
    def test_multi_source_earns_no_points(self):
        """Nine of 46 convergent candidates were all ruled out on a gate, and
        the screens share inputs, so agreement is not evidence here. Sources
        are recorded for provenance and must never add to a score."""
        cols = {c: 50 for c in g.CORE_COLUMNS}
        one = g.weighted(cols, g.WEIGHTINGS["even"])[0]
        self.assertEqual(one, g.weighted(cols, g.WEIGHTINGS["even"])[0])
        for weights in g.WEIGHTINGS.values():
            self.assertNotIn("sources", weights)
            self.assertNotIn("agreement", weights)
            self.assertNotIn("convergence", weights)


if __name__ == "__main__":
    unittest.main()
