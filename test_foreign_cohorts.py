import json
import tempfile
import unittest
from pathlib import Path
from regulatory.foreign_cohorts import load_fr, load_ema, screen


class ForeignCohortTests(unittest.TestCase):
    def test_fr_strength_equivalent_is_not_an_extra_ingredient(self):
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)
            (p/"CIS.txt").write_text("123\tProduct\ttablet\toral\tAutorisation active\tnational\tCommercialisée\n")
            (p/"CIS_COMPO.txt").write_text("123\ttablet\tn1\tSalt\t5 mg\tu\tSA\n123\ttablet\tn2\tBase\t4 mg\tu\tFT\n")
            (p/"CIS_CIP.txt").write_text("123\tcip\tpack\tactive\tyes\tdate\t0123456789012\n")
            got,=load_fr(p)
            self.assertEqual([x["name"] for x in got["ingredients"]],["Salt"])

    def test_copack_never_qualifies_as_fixed(self):
        p={"source":"ca","id":"1","ingredients":[{"name":"x"},{"name":"y"}]}
        r=screen(p,{},{"x","y"},{},{("ca","1"):{"configuration":"copack"}})
        self.assertEqual(r["screen_state"],"exclude_copack_from_fixed_combination_lane")
        self.assertEqual(r["fda_standalone_component_name_matches"],["x","y"])

    def test_set_match_and_missing_do_not_prove_product_equivalence(self):
        p={"source":"ca","id":"1","ingredients":[{"name":"x"},{"name":"y"}]}
        a=screen(p,{("x","y"):[{"application":"123"}]},set(),{},
                 {("ca","1"):{"configuration":"fixed_multi_active"}})
        b=screen(p,{},set(),{},{("ca","1"):{"configuration":"fixed_multi_active"}})
        self.assertEqual(a["screen_state"],"hold_us_ingredient_set_history_review")
        self.assertEqual(b["screen_state"],"hold_no_us_name_match_not_verified_gap")
        self.assertFalse(a["eligible"] or b["eligible"])

    def test_ema_does_not_combine_distinct_products_using_pipe(self):
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)/"ema.json"
            p.write_text(json.dumps({"meta":{"timestamp":"d"},"data":[
                {"category":"Human","medicine_status":"Authorised","ema_product_number":"1",
                 "name_of_medicine":"Example","active_substance":"one | two"}]}))
            got,=load_ema(p)
            self.assertFalse(got["ingredients"])

    def test_bridge_refuses_copack(self):
        from regulatory.foreign_trial_link import bridge
        p={"product":{"source":"ca","id":"1","provenance":{}},
           "ingredient_key":["x","y"],"label_adjudication":{"configuration":"copack"}}
        l={"source":"ca","product_id":"1","verified_on":"2026-12-10","indication_id":"example",
           "attributable_trial_ids":["NCT00000001"],"regimen_source":"https://example.invalid/study"}
        with self.assertRaises(ValueError): list(bridge([p],[l]))
        p["label_adjudication"]["configuration"]="fixed_multi_active"
        r,=bridge([p],[l])
        self.assertEqual(r["cohort"],"foreign_finished_combination")

    def test_article57_separates_authorisation_from_joint_formulation(self):
        try:
            from openpyxl import Workbook
        except ImportError:
            self.skipTest("optional openpyxl dependency absent")
        from regulatory.foreign_cohorts import load_article57
        with tempfile.TemporaryDirectory() as d:
            p = Path(d)/"article57.xlsx"
            w = Workbook()
            s = w.active
            s.title = "Art57 product data"
            s.append(["Data as present in the Article 57 database on 05/11/2026"])
            s.append(["EMA/518502/2018, Rev.91"])
            s.append(["Product name", "Active substance; | separates different pharmaceutical products", "Route of administration", "Product authorisation country", "Ignored"])
            s.append(["Combo?", "First | Second", "Oral Use", "France", "omit-me@example.invalid"])
            s.append(["Has comma", "Extract, Synthetic", "Oral Use", "Germany"])
            s.append(["Simple", "Aspirin", "Oral Use", "France"])
            s.append([None, "Aspirin", "Oral Use", "France"])
            w.save(p)
            records=list(load_article57(p))
            self.assertEqual([r["source_row"] for r in records], [4,5,6,7])
            self.assertEqual([r["active_expression_kind"] for r in records], ["multi_product_expression","ambiguous_comma_expression","single_expression","single_expression"])
            self.assertEqual([r["ingredients"] for r in records], [[],[],[{"name":"Aspirin"}],[]])
            self.assertEqual(screen(records[-1], {}, set(), {}, {})["screen_state"], "hold_incomplete_source_product_locator")
            self.assertNotIn("omit-me", json.dumps(records))
            self.assertEqual(records[0]["provenance"]["publisher_date"], "2026-11-05")
            self.assertTrue(all(r["market_status"]=="authorised_actual_marketing_unknown" for r in records))
