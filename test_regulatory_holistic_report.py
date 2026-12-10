import unittest

from regulatory.holistic_report import encode, join


class HolisticReportTests(unittest.TestCase):
    def test_exact_scope_not_inherited_and_missing_is_null(self):
        wide = {"candidate_key": ["D", "I"]}
        narrow = {**wide, "scope_id": "T:scope"}
        found = list(join([narrow, wide], {"clinic": [{**wide, "score": 0}], "model": []}))
        self.assertEqual(found[0]["assessments"]["clinic"]["score"], 0)
        self.assertIsNone(found[0]["assessments"]["model"])
        self.assertIsNone(found[1]["assessments"]["clinic"])

    def test_order_is_deterministic(self):
        a, b = [{"candidate_key": [k, "I"]} for k in ["a", "b"]]
        self.assertEqual(encode(list(join([a, b], {"a": [a], "b": [b]}))),
                         encode(list(join([b, a], {"b": [b], "a": [a]}))))

    def test_duplicate_scope_fails(self):
        a = {"candidate_key": ["D", "I"]}
        with self.assertRaisesRegex(ValueError, "Duplicate"):
            list(join([a, a], {}))
