"""Tests for fitting the grid's weights to the benchmarks."""

import importlib.util
import os
import unittest

spec = importlib.util.spec_from_file_location(
    "fit_weights", os.path.join(os.path.dirname(__file__), "scoring_grid", "fit_weights.py"))
f = importlib.util.module_from_spec(spec)
spec.loader.exec_module(f)


def universe(pairs, benchmark="X+Y"):
    """pairs: {name: {column: value}}"""
    return {
        "benchmark": "Test",
        "pair": benchmark,
        "candidates": {k: {"columns": v, "comparable": True}
                       for k, v in pairs.items()},
    }


class TestWeighted(unittest.TestCase):
    def test_unscored_column_leaves_both_sides(self):
        self.assertEqual(f.weighted({"a": 100, "b": None}, {"a": 1, "b": 1}), 100.0)

    def test_zero_weight_is_ignored(self):
        self.assertEqual(f.weighted({"a": 100, "b": 0}, {"a": 1, "b": 0}), 100.0)

    def test_nothing_scored_gives_none(self):
        self.assertIsNone(f.weighted({"a": None}, {"a": 1}))


class TestRanking(unittest.TestCase):
    def test_rank_counts_from_one(self):
        u = universe({"X+Y": {"mechanism": 100}, "A+B": {"mechanism": 50}})
        self.assertEqual(f.rank_of(u, "X+Y", {"mechanism": 1}), (1, 2))

    def test_weights_move_the_benchmark(self):
        u = universe({"X+Y": {"mechanism": 100, "trial_evidence": 0},
                      "A+B": {"mechanism": 0, "trial_evidence": 100}})
        self.assertEqual(f.rank_of(u, "X+Y", {"mechanism": 1})[0], 1)
        self.assertEqual(f.rank_of(u, "X+Y", {"trial_evidence": 1})[0], 2)

    def test_incomparable_candidates_are_not_ranked(self):
        """A thinly-covered candidate must not pad the denominator."""
        u = universe({"X+Y": {"mechanism": 100}, "A+B": {"mechanism": 50}})
        u["candidates"]["A+B"]["comparable"] = False
        self.assertEqual(f.rank_of(u, "X+Y", {"mechanism": 1}), (1, 1))

    def test_a_pair_not_in_the_universe_has_no_rank(self):
        u = universe({"A+B": {"mechanism": 50}})
        self.assertEqual(f.rank_of(u, "X+Y", {"mechanism": 1})[0], None)


class TestEvaluate(unittest.TestCase):
    def test_score_is_the_worst_benchmark_not_the_average(self):
        """A weighting that finds two benchmarks and buries the third must not
        win on the average of the three."""
        good = universe({"X+Y": {"mechanism": 100}, "A+B": {"mechanism": 0}},
                        benchmark="X+Y")
        bad = dict(universe({"P+Q": {"mechanism": 0}, "A+B": {"mechanism": 100}},
                            benchmark="P+Q"))
        bad["benchmark"] = "Bad"
        worst, ranks = f.evaluate({"g": good, "b": bad}, {"mechanism": 1})
        self.assertEqual(worst, 100.0)
        self.assertEqual(len(ranks), 2)

    def test_unplaceable_benchmark_disqualifies_the_weighting(self):
        u = universe({"A+B": {"mechanism": 50}}, benchmark="X+Y")
        worst, ranks = f.evaluate({"u": u}, {"mechanism": 1})
        self.assertIsNone(worst)
        self.assertIsNone(ranks)


class TestSearchSpace(unittest.TestCase):
    def test_only_the_four_substantive_columns_are_searched(self):
        self.assertEqual(set(f.SEARCHED),
                         {"trial_evidence", "mechanism", "substitution",
                          "unmet_need"})

    def test_hygiene_columns_are_held_not_fitted(self):
        self.assertEqual(set(f.HELD_AT_ONE),
                         {"patent_fto", "regulatory", "safety", "coherence"})

    def test_commercial_is_not_searched(self):
        """It is unscored for every candidate, so a weight on it would look
        like a choice while doing nothing."""
        self.assertNotIn("commercial", f.SEARCHED)
        self.assertNotIn("commercial", f.HELD_AT_ONE)

    def test_searched_and_held_cover_the_columns_without_overlap(self):
        self.assertEqual(sorted(f.SEARCHED + f.HELD_AT_ONE), sorted(f.COLUMNS))


if __name__ == "__main__":
    unittest.main()
