"""Tests for the NCT evidence-tagging hard gate.

All rows, NCT ids and tags below are SYNTHETIC FIXTURES (mock data, not registry lookups).
"""
import unittest

from evidence_tagging import (
    CIRCUMSTANTIAL,
    INCOMPLETE,
    QUALIFIED,
    RankChangeBlocked,
    TagError,
    audit,
    check_rank_change,
    classify,
    draft_tag_from_ctgov,
    gate_row,
    gated_ranking,
    parse_tag,
    rank_rows,
)
from rank import GATES

MESH = "D003920"
OTHER_MESH = "D006973"
GOOD_TAG = {
    "drugs": ["Metformin", "Saxagliptin"],
    "mesh_ids": [MESH],
    "design": "combination",
    "phase": 3,
    "outcome": "MOCK primary endpoint met",
    "source": "MOCK fixture citation",
    "curated_by": "test",
}


def url(nct):
    return f'https://clinicaltrials.gov/search?id=%22{nct}%22'


def make_row(a, b, combo_nct="", combo_phase="", draco="0.5", cond=MESH):
    row = {g: "yes" for g in GATES}
    row.update(
        condition_id=cond, drug_a=a, drug_b=b, source="MOCK", draco_score=draco,
        rd_combo_refs=url(combo_nct) if combo_nct else "", rd_combo_max_phase=combo_phase,
        rd_mono_a_max_phase="", rd_mono_b_max_phase="", rd_mono_refs="",
        evidence_urls=url(combo_nct) if combo_nct else url("NCT99999999"),
        approved_fdc_in_ob="",
    )
    return row


def tags(**overrides):
    return {"NCT00000001": parse_tag("NCT00000001", {**GOOD_TAG, **overrides})}


class ParseTagTests(unittest.TestCase):
    def test_malformed_tags_are_rejected(self):
        for bad in (
            {"design": "association"},
            {"source": ""},
            {"curated_by": ""},
        ):
            with self.assertRaises(TagError, msg=bad):
                parse_tag("NCT00000001", {**GOOD_TAG, **bad})
        with self.assertRaises(TagError):
            parse_tag("not-an-nct", GOOD_TAG)

    def test_complete_tag_has_no_missing_fields(self):
        self.assertEqual(parse_tag("NCT00000001", GOOD_TAG).missing_fields, [])

    def test_each_required_field_is_reported_when_missing(self):
        cases = {
            "pair": {"drugs": ["Metformin"]},
            "indication": {"mesh_ids": []},
            "phase": {"phase": None},
            "outcome": {"outcome": ""},
        }
        for field, change in cases.items():
            self.assertEqual(parse_tag("NCT00000001", {**GOOD_TAG, **change}).missing_fields, [field])
        self.assertEqual(parse_tag("NCT00000001", {**GOOD_TAG, "mesh_ids": ["diabetes"]}).missing_fields, ["indication"])
        self.assertEqual(parse_tag("NCT00000001", {**GOOD_TAG, "outcome": "unknown"}).missing_fields, ["outcome"])


class IncompleteRecordTests(unittest.TestCase):
    """AACT-style trial records must carry pair, indication, phase and outcome before they can affect rank."""

    def test_record_missing_phase_or_outcome_is_incomplete_and_excluded(self):
        for field, change in (("phase", {"phase": None}), ("outcome", {"outcome": ""})):
            t = tags(**change)
            v = classify("NCT00000001", "Metformin", "Saxagliptin", MESH, t)
            self.assertEqual((v.label, v.reason), (INCOMPLETE, f"missing {field}"))
            gated = gate_row(make_row("Metformin", "Saxagliptin", "NCT00000001", "3"), t)
            self.assertEqual(gated["rd_combo_max_phase"], "", msg=field)
            self.assertEqual(gated["clinical_signal"], "unknown", msg=field)
            self.assertIn("NCT00000001", gated["nct_incomplete"])
            self.assertEqual(gated["nct_qualified"], "")

    def test_incomplete_record_cannot_move_rank(self):
        rows = [
            make_row("Metformin", "Saxagliptin", "NCT00000001", "3", draco="0.1"),
            make_row("Drug", "Other", "NCT00000002", "1", draco="0.9"),
        ]
        t = tags(outcome="")
        self.assertEqual([r["drug_a"] for r in gated_ranking(rows, t)], ["Drug", "Metformin"])
        before = [make_row("Metformin", "Saxagliptin", draco="0.1"), rows[1]]
        with self.assertRaises(RankChangeBlocked) as ctx:
            check_rank_change(before, rows, t)
        self.assertIn("incomplete", str(ctx.exception))


class ClassifyTests(unittest.TestCase):
    def test_untagged_nct_is_circumstantial(self):
        v = classify("NCT00000001", "Metformin", "Saxagliptin", MESH, {})
        self.assertEqual((v.label, v.reason), (CIRCUMSTANTIAL, "untagged"))

    def test_fully_tagged_nct_is_qualified(self):
        self.assertEqual(classify("NCT00000001", "metformin hydrochloride", "Saxagliptin", MESH, tags()).label, QUALIFIED)

    def test_tag_missing_one_drug_is_circumstantial(self):
        t = tags(drugs=["Metformin", "Sitagliptin"])
        v = classify("NCT00000001", "Metformin", "Saxagliptin", MESH, t)
        self.assertEqual(v.label, CIRCUMSTANTIAL)
        self.assertIn("Saxagliptin", v.reason)

    def test_tag_for_other_indication_is_circumstantial(self):
        v = classify("NCT00000001", "Metformin", "Saxagliptin", MESH, tags(mesh_ids=[OTHER_MESH]))
        self.assertEqual(v.label, CIRCUMSTANTIAL)


class GateRowTests(unittest.TestCase):
    def test_untagged_nct_gives_no_clinical_credit(self):
        gated = gate_row(make_row("Metformin", "Saxagliptin", "NCT00000001", "3"), {})
        self.assertEqual(gated["rd_combo_max_phase"], "")
        self.assertEqual(gated["rd_combo_max_phase_ungated"], "3")
        self.assertEqual(gated["clinical_signal"], "unknown")
        self.assertIn("NCT00000001 (untagged)", gated["nct_circumstantial"])

    def test_tagged_nct_keeps_credit_from_tagged_phase(self):
        gated = gate_row(make_row("Metformin", "Saxagliptin", "NCT00000001", "3"), tags(phase=2))
        self.assertEqual(gated["rd_combo_max_phase"], "2")
        self.assertEqual(gated["clinical_signal"], "yes")
        self.assertEqual(gated["nct_qualified"], "NCT00000001")

    def test_each_alone_design_cannot_credit_combination(self):
        gated = gate_row(make_row("Metformin", "Saxagliptin", "NCT00000001", "3"), tags(design="each_alone"))
        self.assertEqual(gated["rd_combo_max_phase"], "")


class RankInfluenceTests(unittest.TestCase):
    def pair_rows(self):
        return [
            make_row("Metformin", "Saxagliptin", "NCT00000001", "3", draco="0.1"),
            make_row("Drug", "Other", "NCT00000002", "1", draco="0.9"),
        ]

    def order(self, ranked):
        return [r["drug_a"] for r in ranked]

    def test_untagged_nct_does_not_influence_rank(self):
        rows = self.pair_rows()
        self.assertEqual(self.order(rank_rows(rows)), ["Metformin", "Drug"])
        self.assertEqual(self.order(gated_ranking(rows, {})), ["Drug", "Metformin"])

    def test_tagged_nct_still_influences_rank(self):
        self.assertEqual(self.order(gated_ranking(self.pair_rows(), tags())), ["Metformin", "Drug"])

    def test_rank_change_driven_by_untagged_nct_is_blocked(self):
        before = [
            make_row("Metformin", "Saxagliptin", draco="0.1"),
            make_row("Drug", "Other", "NCT00000002", "1", draco="0.9"),
        ]
        after = self.pair_rows()
        with self.assertRaises(RankChangeBlocked) as ctx:
            check_rank_change(before, after, {})
        self.assertIn("NCT00000001", str(ctx.exception))

    def test_rank_change_driven_by_tagged_nct_is_allowed(self):
        before = [
            make_row("Metformin", "Saxagliptin", draco="0.1"),
            make_row("Drug", "Other", "NCT00000002", "1", draco="0.9"),
        ]
        drivers = check_rank_change(before, self.pair_rows(), tags())
        self.assertEqual([k[1] for k in drivers], ["Metformin"])

    def test_strict_scope_blocks_any_untagged_citation(self):
        rows = self.pair_rows()
        with self.assertRaises(RankChangeBlocked):
            check_rank_change(rows, rows, tags(), scope="all")

    def test_audit_lists_every_cited_nct(self):
        report = audit(self.pair_rows(), tags())
        self.assertEqual({(x["nct"], x["label"]) for x in report},
                         {("NCT00000001", QUALIFIED), ("NCT00000002", CIRCUMSTANTIAL)})


class DraftTagTests(unittest.TestCase):
    MOCK_CTGOV_RECORD = {  # synthetic, shaped like a ClinicalTrials.gov v2 study
        "protocolSection": {
            "identificationModule": {"nctId": "NCT00000001"},
            "designModule": {"phases": ["PHASE3"]},
            "armsInterventionsModule": {
                "armGroups": [{"interventionNames": ["Drug: Metformin", "Drug: Saxagliptin"]}]
            },
        },
        "derivedSection": {"conditionBrowseModule": {"meshes": [{"id": "D003920", "term": "Diabetes Mellitus"}]}},
    }

    def test_draft_is_not_qualifying_until_curated(self):
        draft = draft_tag_from_ctgov(self.MOCK_CTGOV_RECORD, "Metformin", "Saxagliptin")
        self.assertEqual((draft["design"], draft["phase"], draft["mesh_ids"]), ("combination", 3, ["D003920"]))
        with self.assertRaises(TagError):
            parse_tag("NCT00000001", draft)
        draft.update(outcome="MOCK outcome", source="MOCK source", curated_by="test")
        self.assertEqual(parse_tag("NCT00000001", draft).missing_fields, [])


if __name__ == "__main__":
    unittest.main()
