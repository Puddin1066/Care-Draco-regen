import unittest

from regulatory.interaction_pairing import grade, pair_key, pairs, tier_counts

# Three marketed combinations of two already-approved generics, used as controls.
# Auvelity and Nuedexta both work by CYP2D6 inhibition raising dextromethorphan
# exposure. Contrave is receptor-level and carries no CYP or transporter role, so a
# screen built on exposure must not appear to find it.
ROLES = {
    "bupropion": {"inhibits": {"2D6": "strong"}, "substrate_of": {"2B6": "sensitive"}},
    "dextromethorphan": {"substrate_of": {"2D6": "sensitive"}},
    "quinidine": {"inhibits": {"2D6": "strong"}, "transporter_inhibits": ["P-gp"]},
    "naltrexone": {},
    "rifampin": {"induces": {"3A": "strong"}, "inhibits": {"3A": "weak"}},
    "midazolam": {"substrate_of": {"3A": "sensitive"}},
    "digoxin": {"transporter_substrate_of": ["P-gp"]},
}
AVAILABLE = set(ROLES)


class GradeTests(unittest.TestCase):
    def test_fda_definitions(self):
        self.assertEqual(grade("sensitive", "strong"), "A")
        self.assertEqual(grade("sensitive", "moderate"), "B")
        self.assertEqual(grade("moderately_sensitive", "strong"), "B")
        self.assertEqual(grade("moderately_sensitive", "moderate"), "C")
        self.assertEqual(grade("sensitive", "weak"), "D")

    def test_unknown_inputs_raise_rather_than_default(self):
        with self.assertRaises(ValueError):
            grade("sensitive", "profound")


class ControlTests(unittest.TestCase):
    def setUp(self):
        self.graded = {r["pair"]: r for r in pairs(ROLES, AVAILABLE)}

    def test_auvelity_rediscovered_at_top_tier(self):
        rec = self.graded[pair_key("bupropion", "dextromethorphan")]
        self.assertEqual(rec["best_tier"], "A")
        self.assertEqual(rec["expected_auc_change"], ">=5x")
        mech, = [m for m in rec["mechanisms"] if m["type"] == "cyp_inhibition"]
        self.assertEqual((mech["enzyme"], mech["inhibitor"], mech["substrate"]),
                         ("2D6", "bupropion", "dextromethorphan"))

    def test_nuedexta_rediscovered_at_top_tier(self):
        rec = self.graded[pair_key("dextromethorphan", "quinidine")]
        self.assertEqual(rec["best_tier"], "A")

    def test_contrave_is_not_reachable_from_exposure_data(self):
        self.assertNotIn(pair_key("bupropion", "naltrexone"), self.graded)


class PairingTests(unittest.TestCase):
    def test_transporter_pair_is_kept_separate_and_ungraded(self):
        rec = {r["pair"]: r for r in pairs(ROLES, AVAILABLE)}[pair_key("digoxin", "quinidine")]
        self.assertEqual(rec["best_tier"], "T")
        self.assertEqual(rec["expected_auc_change"], "not graded by FDA")

    def test_mixed_inhibitor_inducer_is_flagged_not_dropped(self):
        rec = {r["pair"]: r for r in pairs(ROLES, AVAILABLE)}[pair_key("midazolam", "rifampin")]
        mech, = [m for m in rec["mechanisms"] if m["type"] == "cyp_inhibition"]
        self.assertEqual(mech["inhibitor_also_induces"], "strong")

    def test_components_outside_the_available_list_are_ignored(self):
        graded = pairs(ROLES, AVAILABLE - {"dextromethorphan"})
        self.assertNotIn(pair_key("bupropion", "dextromethorphan"),
                         {r["pair"] for r in graded})

    def test_approved_combinations_are_excluded_from_novel_counts(self):
        exclude = [pair_key("bupropion", "dextromethorphan"),
                   "dextromethorphan+guaifenesin+quinidine"]
        graded = {r["pair"]: r for r in pairs(ROLES, AVAILABLE, exclude=exclude)}
        auvelity = graded[pair_key("bupropion", "dextromethorphan")]
        self.assertTrue(auvelity["approved_combination"])
        self.assertFalse(auvelity["novel"])
        nuedexta = graded[pair_key("dextromethorphan", "quinidine")]
        self.assertFalse(nuedexta["approved_combination"])
        self.assertEqual(nuedexta["inside_approved_combination"],
                         ["dextromethorphan+guaifenesin+quinidine"])
        self.assertFalse(nuedexta["novel"])
        self.assertEqual(tier_counts(pairs(ROLES, AVAILABLE, exclude=exclude))["A"], 0)


if __name__ == "__main__":
    unittest.main()
