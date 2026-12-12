import unittest

from gates_enrichment import OptimusKGIndex, _as_list, clinical_signal_strength
from harmonize import dedupe_draco_pairs, join_dual_model
from regen_diseases import get_mesh_allowlist


class TestPipeline(unittest.TestCase):
    def test_curated_allowlist_excludes_mdd(self):
        allowlist = get_mesh_allowlist()
        self.assertEqual(len(allowlist), 10)
        seed_names = {v["seed_name"] for v in allowlist.values()}
        self.assertEqual(len(seed_names), 9)
        self.assertFalse(any("depress" in s.lower() for s in seed_names))

    def test_as_list_handles_numpy_arrays(self):
        try:
            import numpy as np
        except ImportError:
            self.skipTest("numpy not installed")
        arr = np.array(["INDICATION", "OFF_LABEL_USE"])
        self.assertEqual(_as_list(arr), ["INDICATION", "OFF_LABEL_USE"])
        self.assertEqual(_as_list(None), [])

    def test_clinical_signal_excludes_phase_zero(self):
        self.assertEqual(
            clinical_signal_strength(
                {"rd_combo_max_phase": "0", "rd_mono_a_max_phase": "", "rd_mono_b_max_phase": ""}
            )[0],
            "no",
        )
        self.assertEqual(
            clinical_signal_strength(
                {"rd_combo_max_phase": "", "rd_mono_a_max_phase": "3", "rd_mono_b_max_phase": "2"}
            )[0],
            "yes",
        )
        self.assertEqual(
            clinical_signal_strength(
                {"rd_combo_max_phase": "", "rd_mono_a_max_phase": "", "rd_mono_b_max_phase": ""}
            )[0],
            "unknown",
        )

    def test_dedupe_and_curated_join(self):
        draco_rows = [
            {
                "condition_id": "D051436",
                "condition_name": "chronic kidney insufficiency",
                "drug1_id": "DB00678",
                "drug1_name": "Losartan",
                "drug2_id": "DB00806",
                "drug2_name": "Pentoxifylline",
                "draco_score": "0.85",
                "source_table": "top_3_triplets_per_condition_w_names.csv",
            },
            {
                "condition_id": "D051436",
                "condition_name": "chronic kidney insufficiency",
                "drug1_id": "DB00806",
                "drug1_name": "Pentoxifylline",
                "drug2_id": "DB00678",
                "drug2_name": "Losartan",
                "draco_score": "0.90",
                "source_table": "triplets_pass_threshold_w_names.csv",
            },
            {
                "condition_id": "D003866",
                "condition_name": "depressive disorder",
                "drug1_id": "DB00001",
                "drug1_name": "DrugX",
                "drug2_id": "DB00002",
                "drug2_name": "DrugY",
                "draco_score": "0.99",
                "source_table": "top_3_triplets_per_condition_w_names.csv",
            },
        ]
        rd_mono = [
            {
                "drug_name": "Losartan",
                "disease_name": "Renal Insufficiency",
                "phase": 3,
                "refs": "NCT02620306",
            },
            {
                "drug_name": "Losartan",
                "disease_name": "Kidney Failure, Acute",
                "phase": 4,
                "refs": "NCT99999999",
            },
        ]
        deduped = dedupe_draco_pairs(draco_rows)
        self.assertEqual(len(deduped), 2)
        joined = join_dual_model(
            draco_rows,
            rd_mono,
            [],
            priority_only=False,
            mesh_allowlist=get_mesh_allowlist(),
        )
        self.assertEqual(len(joined), 1)
        row = joined[0]
        self.assertEqual(row["condition_id"], "D051436")
        self.assertEqual(row["draco_score"], "0.900000")
        self.assertEqual(
            row["source"],
            "top_3_triplets_per_condition_w_names.csv|triplets_pass_threshold_w_names.csv",
        )
        self.assertEqual(row["rd_mono_a_max_phase"], "3")

    def test_optimuskg_prioritizes_approved_record(self):
        idx = OptimusKGIndex("nonexistent_dir")
        idx.available = True  # pragma: allowlist secret
        idx.drug_props = {
            "CHEMBL1": {"name": "Memantine", "is_approved": True, "has_been_withdrawn": False},  # pragma: allowlist secret
            "CHEMBL2": {"name": "memantine", "is_approved": None, "has_been_withdrawn": None},
        }
        idx.name_to_chembl = {"memantine": "CHEMBL1"}
        res = idx.assess_drug_disease("DB99999", "memantine", ["MONDO_0004975"])
        self.assertEqual(res["chembl_id"], "CHEMBL1")
        self.assertEqual(res["cross_class"], "yes")


if __name__ == "__main__":
    unittest.main()
