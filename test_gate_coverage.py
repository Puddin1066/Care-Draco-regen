"""Tests for gate_coverage: the gate's coverage and power must be visible, not assumed.

Rows, NCT ids and tags are SYNTHETIC FIXTURES (mock data) reused from test_evidence_tagging.
"""
import unittest

import gate_coverage as gc
from evidence_tagging import parse_tag
from test_evidence_tagging import GOOD_TAG, make_row

TAGGED = "NCT00000001"


def pool():
    return [
        make_row("Metformin", "Saxagliptin", TAGGED, "3", draco="0.4"),
        make_row("Drug", "Other", "NCT00000002", "3", draco="0.5"),
        make_row("NoTrial", "Pair", "", "", draco="0.9"),
    ]


def with_tags(**overrides):
    return {TAGGED: parse_tag(TAGGED, {**GOOD_TAG, **overrides})}


class CoverageTests(unittest.TestCase):
    def test_pool_and_evaluated_counts(self):
        cov = gc.coverage(pool(), with_tags())
        self.assertEqual(cov["pool_size"], 3)
        self.assertEqual(cov["evaluated_with_cited_ncts"], 3)  # make_row always cites a fallback NCT
        self.assertEqual(cov["rows_with_a_qualified_nct"], 1)

    def test_citations_split_by_label_and_failed_field(self):
        cov = gc.coverage(pool(), with_tags(outcome="", phase=None))
        self.assertEqual(cov["citations_by_label"]["incomplete"], 1)
        self.assertEqual(cov["incomplete_by_failed_field"], {"pair": 0, "indication": 0, "phase": 1, "outcome": 1})
        self.assertEqual(cov["circumstantial_by_reason"], {"untagged (no tag on file)": 2})

    def test_wrong_indication_is_counted_as_circumstantial_reason(self):
        cov = gc.coverage(pool(), with_tags(mesh_ids=["D006973"]))
        self.assertIn("tag indication does not match the row", cov["circumstantial_by_reason"])


class TopExplanationTests(unittest.TestCase):
    def test_top_candidate_with_qualified_nct_names_its_evidence(self):
        top = gc.top_explanations(pool(), with_tags(), n=3)
        first = top[0]
        self.assertTrue(first["passed_gate_with_complete_evidence"])  # pragma: allowlist secret
        self.assertEqual(first["qualified_evidence"], [f"{TAGGED} (combination P3)"])
        self.assertEqual(first["candidate"].split(" on ")[0], "Metformin + Saxagliptin")

    def test_untagged_candidates_survive_on_other_grounds_and_lose_credit(self):
        top = gc.top_explanations(pool(), {}, n=3)
        self.assertFalse(any(t["passed_gate_with_complete_evidence"] for t in top))  # pragma: allowlist secret
        lost = next(t for t in top if t["candidate"].startswith("Drug + Other"))
        self.assertEqual(lost["trial_credit_removed"], ["rd_combo P3->none"])
        self.assertEqual(lost["ncts_excluded"]["circumstantial"], 1)

    def test_displacement_shows_where_ungated_top_lands(self):
        moved = gc.displaced(pool(), {}, n=3)
        self.assertEqual(moved[0]["ungated_rank"], 1)
        self.assertGreater(moved[0]["gated_rank"], 1)


class WarningTests(unittest.TestCase):
    def test_empty_registry_warns_plainly_instead_of_reporting_stability(self):
        rows = pool()
        cov, top = gc.coverage(rows, {}), gc.top_explanations(rows, {}, 3)
        text = " ".join(gc.warnings(cov, top))
        self.assertIn("MOST EVIDENCE MISSING", text)
        self.assertIn("NO COMPLETE TAGS", text)
        self.assertIn("survive on other grounds only", text)

    def test_zero_trial_top_is_flagged(self):
        rows = [make_row("NoTrial", "Pair", draco="0.9")]
        rows[0]["evidence_urls"] = ""
        cov, top = gc.coverage(rows, {}), gc.top_explanations(rows, {}, 1)
        self.assertIn("ZERO-TRIAL TOP", " ".join(gc.warnings(cov, top)))

    def test_low_coverage_pool_is_flagged(self):
        rows = pool() + [make_row("A", str(i), draco="0.1") for i in range(5)]
        for r in rows[3:]:
            r["evidence_urls"] = ""
        cov = gc.coverage(rows, with_tags())
        self.assertIn("LOW COVERAGE", " ".join(gc.warnings(cov, [])))

    def test_report_text_states_all_three_parts(self):
        rows = pool()
        cov, top = gc.coverage(rows, with_tags()), gc.top_explanations(rows, with_tags(), 3)
        text = gc.render(cov, top, gc.warnings(cov, top), gc.displaced(rows, with_tags(), 3))
        for part in ("1. What the gate tested", "2. Evidence missing", "3. Top candidates after the gate", "Candidate pool: 3"):
            self.assertIn(part, text)


if __name__ == "__main__":
    unittest.main()
