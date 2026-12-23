import unittest

from regulatory.screen_convergence import (
    PAIR_SCREENS,
    pair_key,
    report,
    source_of,
    support,
)

# Controls, named by the standing each one tests rather than by its components, because
# a live candidate's identity must not enter this repository. Only the first is a real
# pair: bupropion with naltrexone is an approved US combination, so two screens reach it
# and both read the Orange Book, which is the case support must not double count.
#
#   known_product   an approved US combination, reached twice through one table.
#   two_sources     a registry trial and a foreign authorisation, which is what the word
#                   convergence should be reserved for.
#   mechanism_only  reached by the interaction table alone.
KNOWN_PRODUCT = ("bupropion", "naltrexone")
TWO_SOURCES = ("placeholder_substrate", "placeholder_partner")
MECHANISM_ONLY = ("placeholder_substrate", "placeholder_inhibitor")

HITS = {
    "us_combination": {pair_key(KNOWN_PRODUCT)},
    "trial_any": {pair_key(KNOWN_PRODUCT), pair_key(TWO_SOURCES)},
    "trial_qualified": {pair_key(TWO_SOURCES)},
    "foreign_approved": {pair_key(TWO_SOURCES)},
    "interaction": {pair_key(MECHANISM_ONLY)},
}
AVAILABLE = {
    "BUPROPION",
    "NALTREXONE",
    "PLACEHOLDER_SUBSTRATE",
    "PLACEHOLDER_PARTNER",
    "PLACEHOLDER_INHIBITOR",
}


class PairKeyTests(unittest.TestCase):
    def test_order_and_case_do_not_change_the_key(self):
        self.assertEqual(
            pair_key(("Placeholder_Partner", "placeholder_substrate")),
            pair_key(TWO_SOURCES),
        )

    def test_a_repeated_component_is_not_a_pair(self):
        with self.assertRaises(ValueError):
            pair_key(("bupropion", "BUPROPION "))

    def test_one_component_is_not_a_pair(self):
        with self.assertRaises(ValueError):
            pair_key(("bupropion",))


class SourceTests(unittest.TestCase):
    def test_screens_on_one_table_share_a_source(self):
        self.assertEqual(source_of("us_combination"), source_of("free_components"))
        self.assertEqual(source_of("trial_any"), source_of("trial_qualified"))

    def test_an_unregistered_screen_raises_rather_than_counting_as_independent(self):
        with self.assertRaises(ValueError):
            source_of("some_new_screen")

    def test_the_component_list_is_not_a_pair_screen(self):
        self.assertNotIn("free_components", PAIR_SCREENS)


class SupportTests(unittest.TestCase):
    def test_two_screens_on_one_table_count_once(self):
        row = support(KNOWN_PRODUCT, HITS, AVAILABLE)
        self.assertTrue(row["reached_by"]["us_combination"])
        self.assertTrue(row["reached_by"]["trial_any"])
        self.assertEqual(row["independent_sources"], ["orange_book", "trial_registry"])
        # Both Orange Book screens hit, and they contribute one source between them.
        self.assertEqual(row["support"], 2)

    def test_two_registry_screens_alone_are_one_source(self):
        hits = {"trial_any": {pair_key(TWO_SOURCES)},
                "trial_qualified": {pair_key(TWO_SOURCES)}}
        row = support(TWO_SOURCES, hits, AVAILABLE)
        self.assertEqual(row["independent_sources"], ["trial_registry"])
        self.assertEqual(row["support"], 1)
        self.assertFalse(row["convergent"])

    def test_a_trial_and_a_foreign_approval_are_two_sources(self):
        row = support(TWO_SOURCES, HITS, AVAILABLE)
        self.assertEqual(
            row["independent_sources"], ["foreign_register", "trial_registry"]
        )
        self.assertTrue(row["convergent"])

    def test_mechanism_only_is_one_source(self):
        row = support(MECHANISM_ONLY, HITS, AVAILABLE)
        self.assertEqual(row["independent_sources"], ["interaction_table"])
        self.assertFalse(row["convergent"])

    def test_a_screen_that_did_not_run_is_not_a_miss(self):
        row = support(TWO_SOURCES, {"trial_any": {pair_key(TWO_SOURCES)}}, AVAILABLE)
        self.assertNotIn("foreign_approved", row["reached_by"])
        self.assertIn("foreign_approved", row["screens_not_run"])
        self.assertEqual(row["support"], 1)

    def test_an_uncollected_component_list_is_reported_as_unknown_not_as_absent(self):
        row = support(TWO_SOURCES, HITS)
        self.assertIsNone(row["components_not_available"])
        self.assertIn("free_components", row["screens_not_run"])

    def test_missing_components_are_named_and_do_not_change_support(self):
        row = support(("placeholder_substrate", "uncollected_active"), HITS, AVAILABLE)
        self.assertEqual(row["components_not_available"], ["UNCOLLECTED_ACTIVE"])
        self.assertEqual(row["support"], 0)

    def test_availability_never_counts_as_support(self):
        row = support(KNOWN_PRODUCT, {}, AVAILABLE)
        self.assertEqual(row["components_not_available"], [])
        self.assertEqual(row["support"], 0)


class ReportTests(unittest.TestCase):
    def test_summary_counts_sources_collected_not_screens(self):
        out = report([KNOWN_PRODUCT, TWO_SOURCES, MECHANISM_ONLY], HITS, AVAILABLE)
        self.assertEqual(out["summary"]["candidates"], 3)
        self.assertEqual(out["summary"]["convergent"], 2)
        self.assertEqual(
            out["summary"]["sources_collected"],
            ["foreign_register", "interaction_table", "orange_book", "trial_registry"],
        )

    def test_convergent_share_is_reported_so_a_useless_signal_is_visible(self):
        # Every candidate reached by one source only: convergence separated nothing.
        hits = {"interaction": {pair_key(MECHANISM_ONLY), pair_key(TWO_SOURCES)}}
        out = report([MECHANISM_ONLY, TWO_SOURCES], hits, AVAILABLE)
        self.assertEqual(out["summary"]["convergent_share"], 0.0)
        self.assertEqual(out["summary"]["by_support"], {1: 2})

    def test_empty_candidate_list_reports_no_share_rather_than_zero(self):
        out = report([], HITS, AVAILABLE)
        self.assertIsNone(out["summary"]["convergent_share"])


if __name__ == "__main__":
    unittest.main()
