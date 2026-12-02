"""Tests for collab/protocol.py: every round must leave a diff or a documented no-change decision.

Thread entries below are SYNTHETIC FIXTURES (mock data), not real agent output.
"""
import tempfile
import unittest
from pathlib import Path

from collab import log, protocol
from collab.protocol import RoundIncomplete

DIFF = "diff --git a/x.py b/x.py\n--- a/x.py\n+++ b/x.py\n@@ -1 +1 @@\n-old\n+new\n"
DECISION = (
    "## Decision: no code change\n"
    "Rationale: the ranking already excludes circumstantial NCTs, so the challenger's point needs no edit."
)


class ProtocolTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.path = self.root / "log.jsonl"

    def post(self, author, body):
        log.append(author, body, self.path)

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

    def test_only_rounds_after_the_objective_seed_are_enforced(self):
        self.post("agent_a", "legacy round without artifact")
        self.post("agent_b", "critique")
        self.post("human", f"{protocol.OBJECTIVE_MARKER} (seed)")
        self.post("agent_a", DECISION)
        self.post("agent_b", "critique")
        self.assertEqual(len(self.check()), 1)
        with self.assertRaises(RoundIncomplete):
            self.check(since=1)


if __name__ == "__main__":
    unittest.main()
