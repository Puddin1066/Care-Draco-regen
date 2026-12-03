"""Tests for collab/protocol.py: every round must leave a diff or a documented no-change decision.

Thread entries below are SYNTHETIC FIXTURES (mock data), not real agent output.
"""
import tempfile
import unittest
from pathlib import Path

from collab import log, protocol
from collab.protocol import NonConformingTurn, RoundIncomplete

DIFF = "diff --git a/x.py b/x.py\n--- a/x.py\n+++ b/x.py\n@@ -1 +1 @@\n-old\n+new\n"
DECISION = (
    "## Decision: no code change\n"
    "Rationale: the ranking already excludes circumstantial NCTs, so the challenger's point needs no edit."
)


A_CONFIRM = (
    "## Objective confirmation\n"
    "File: aact_ingest.py\n"
    "Fields: pair (drug_a, drug_b), indication (mesh_id), phase, outcome\n"
    "Linkage: aact_ingest.load_trials() feeds ingest.py _dual_queue via the rd_*_refs columns\n\n"
)
B_CONFIRM = (
    "## Objective confirmation\n"
    "Module: test_evidence_tagging.py\n"
    "Asserts: a trial missing phase or outcome is incomplete and cannot move rank\n\n"
)


class ProtocolTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        (self.root / "test_evidence_tagging.py").write_text("# MOCK validation module\n")
        self.path = self.root / "log.jsonl"

    def post(self, author, body, confirm=1):
        prefix = {"agent_a": A_CONFIRM, "agent_b": B_CONFIRM}.get(author, "") if confirm else ""
        log.append(author, prefix + body, self.path)

    def check(self, since=None):
        return protocol.check_thread(log.read(self.path), since, self.root)

    def test_round_missing_both_diff_and_decision_fails(self):
        self.post("agent_a", "I think we should re-rank the pair.")
        self.post("agent_b", "The re-rank is unsupported.")
        with self.assertRaises(RoundIncomplete) as ctx:
            self.check()
        self.assertIn("no diff", str(ctx.exception))

    def test_critique_only_round_fails(self):
        self.post("agent_b", "Only a critique, nothing built.")
        with self.assertRaises(RoundIncomplete):
            self.check()

    def test_critique_cannot_supply_the_artifact(self):
        self.post("agent_a", "proposal without artifact")
        self.post("agent_b", DECISION)
        with self.assertRaises(RoundIncomplete):
            self.check()

    def test_inline_diff_passes(self):
        self.post("agent_a", f"Changed ranking.\n```diff\n{DIFF}```")
        self.post("agent_b", "critique")
        self.assertEqual([kind for _, kind in self.check()], ["diff"])

    def test_linked_diff_file_passes_only_if_it_exists_and_has_changes(self):
        self.post("agent_a", "Diff: work/round_1.diff")
        with self.assertRaises(RoundIncomplete):
            self.check()
        (self.root / "work").mkdir()
        (self.root / "work/round_1.diff").write_text("")
        with self.assertRaises(RoundIncomplete):
            self.check()
        (self.root / "work/round_1.diff").write_text(DIFF)
        self.assertEqual([kind for _, kind in self.check()], ["diff"])

    def test_decision_record_with_rationale_passes(self):
        self.post("agent_a", DECISION)
        self.post("agent_b", "critique")
        self.assertEqual([kind for _, kind in self.check()], ["decision"])

    def test_decision_heading_without_rationale_fails(self):
        for body in ("## Decision: no code change", "## Decision: no code change\nRationale: fine"):
            self.setUp()
            self.post("agent_a", body)
            with self.assertRaises(RoundIncomplete, msg=body):
                self.check()

    def test_each_round_is_checked_separately(self):
        self.post("agent_a", DECISION)
        self.post("agent_b", "critique")
        self.post("agent_b", "second critique with no builder turn")
        with self.assertRaises(RoundIncomplete) as ctx:
            self.check()
        self.assertIn("entry #3", str(ctx.exception))

    def test_turn_without_objective_confirmation_is_non_conforming(self):
        self.post("agent_a", DECISION, confirm=0)
        with self.assertRaises(NonConformingTurn) as ctx:
            self.check()
        self.assertIn("Objective confirmation", str(ctx.exception))

    def test_challenger_without_confirmation_makes_round_non_conforming(self):
        self.post("agent_a", DECISION)
        self.post("agent_b", "critique with no confirmation", confirm=0)
        with self.assertRaises(NonConformingTurn) as ctx:
            self.check()
        self.assertIn("agent_b", str(ctx.exception))

    def test_agent_a_confirmation_must_name_patch_fields_and_ingest_linkage(self):
        weak = {
            "no file": A_CONFIRM.replace("aact_ingest.py", "somewhere"),
            "no phase": A_CONFIRM.replace(", phase", ""),
            "no outcome": A_CONFIRM.replace(", outcome", ""),
            "no ingest.py": A_CONFIRM.replace("ingest.py", "the loader"),
        }
        for name, confirm in weak.items():
            self.assertIsNotNone(protocol.confirmation_error("agent_a", confirm, self.root), name)
        self.assertIsNone(protocol.confirmation_error("agent_a", A_CONFIRM, self.root))

    def test_agent_b_confirmation_must_name_existing_module_and_assertion(self):
        self.assertIsNone(protocol.confirmation_error("agent_b", B_CONFIRM, self.root))
        self.assertIsNotNone(protocol.confirmation_error("agent_b", B_CONFIRM.replace("test_evidence_tagging.py", "nope.py"), self.root))
        self.assertIsNotNone(protocol.confirmation_error("agent_b", B_CONFIRM.replace("a trial missing phase or outcome is incomplete and cannot move rank", "ok"), self.root))

    def test_logistics_in_confirmation_or_decision_rationale_is_rejected(self):
        for topic in ("household limits", "two-account structure", "submission cap"):
            confirm = A_CONFIRM.replace("Linkage: aact_ingest", f"Linkage: {topic}; aact_ingest")
            self.assertIn("logistics", protocol.confirmation_error("agent_a", confirm, self.root))
        logistics_decision = DECISION.replace("the ranking already excludes", "the household limits mean the ranking already excludes")
        self.assertIsNone(protocol.decision_record(logistics_decision))
        self.assertIsNotNone(protocol.decision_record(DECISION))

    def test_log_refuses_non_conforming_turn_once_objective_is_seeded(self):
        log.append_checked("agent_a", "before seed, no confirmation needed", self.path, self.root)
        log.append("human", f"{protocol.OBJECTIVE_MARKER} (seed)", self.path)
        with self.assertRaises(ValueError):
            log.append_checked("agent_a", DECISION, self.path, self.root)
        log.append_checked("agent_a", A_CONFIRM + DECISION, self.path, self.root)
        log.append_checked("human", "interjection needs no confirmation", self.path, self.root)
        self.assertEqual(len(log.read(self.path)), 4)

    def test_only_rounds_after_the_objective_seed_are_enforced(self):
        self.post("agent_a", "legacy round without artifact", confirm=0)
        self.post("agent_b", "critique", confirm=0)
        self.post("human", f"{protocol.OBJECTIVE_MARKER} (seed)")
        self.post("agent_a", DECISION)
        self.post("agent_b", "critique")
        self.assertEqual(len(self.check()), 1)
        with self.assertRaises(RoundIncomplete):
            self.check(since=1)


if __name__ == "__main__":
    unittest.main()
