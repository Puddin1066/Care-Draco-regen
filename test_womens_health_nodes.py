import csv
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "scripts", "txgnn"))
import womens_health_nodes as nodes

YES = 1 == 1
NO = 1 == 0


class FilterTests(unittest.TestCase):
    def test_keeps_core_names(self):
        for name in (
            "endometriosis of uterus",
            "eclampsia",
            "submucous uterine fibroid",
            "uterine corpus leiomyoma",
            "lymphangioleiomyomatosis",
            "leiomyoma of vulva and esophagus",
            "premature menopause",
            "breast carcinoma",
            "cervical cancer",
        ):
            self.assertEqual(nodes.is_womens_health_disease(name), YES, name)

    def test_drops_false_matches(self):
        for name in (
            "Wilson-Turner syndrome",
            "cervical esophagus cancer",
            "intestinal invagination",
            "testicular choriocarcinoma",
            "male breast carcinoma",
            "polyps, multiple and recurrent inflammatory fibroid, gastrointestinal",
            "eustachian salpingitis",
            "cervical vertebral dysplasia (disease)",
            "gastric leiomyoma",
            "non-gestational choriocarcinoma",
        ):
            self.assertEqual(nodes.is_womens_health_disease(name), NO, name)

    def test_condition_count(self):
        self.assertEqual(len(nodes.CONDITIONS), 25)

    def test_unmatched_when_no_name_fits(self):
        rows = [{
            "node_index": "1",
            "node_id": "1",
            "node_type": "disease",
            "node_source": "MONDO",
            "node_name": "endometriosis (disease)",
        }]
        mapped = {row["draco_condition"]: row["match"] for row in nodes.map_conditions(rows)}
        self.assertEqual(mapped["endometriosis"], "name")
        self.assertEqual(mapped["adnexitis"], "unmatched")

    def test_node_file_when_present(self):
        path = "/tmp/primekg-nodes.tab"
        if not os.path.isfile(path):
            self.skipTest("PrimeKG node table is not on this machine")
        selected = nodes.select_nodes(nodes.read_nodes(path))
        sources = {}
        for row in selected:
            sources[row["node_source"]] = sources.get(row["node_source"], 0) + 1
        self.assertEqual(len(selected), 742)
        self.assertEqual(sources["MONDO"], 714)
        self.assertEqual(sources["MONDO_grouped"], 28)
        by_index = {row["node_index"]: row for row in selected}
        self.assertEqual(by_index["95682"]["node_name"], "eclampsia")
        self.assertEqual(by_index["31596"]["node_id"], "7886")
        self.assertEqual(by_index["95635"]["node_name"], "submucous uterine fibroid")
        self.assertNotIn("8285", {row["node_id"] for row in selected})


class TableTests(unittest.TestCase):
    def test_local_draco_table_has_739_ids(self):
        path = os.path.join(
            os.path.dirname(__file__),
            "upstream",
            "final_result_tables_mapping",
            "top_3_triplets_per_condition_w_names.csv",
        )
        if not os.path.isfile(path):
            self.skipTest("DRACO table is not on this machine")
        ids = set()
        with open(path, newline="") as handle:
            for row in csv.DictReader(handle):
                ids.add(row["drug1_id"])
                ids.add(row["drug2_id"])
        self.assertEqual(len(ids), 739)
        self.assertEqual(all(drug_id.startswith("DB") for drug_id in ids), YES)


if __name__ == "__main__":
    unittest.main()
