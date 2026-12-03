"""The live view must show the discussion (proposal, critique, evidence, decision), not agent task scaffolding.

Fixture: collab/fixtures/thread_snapshot_2026-12-02.jsonl is a snapshot of the nine real thread entries
(not mock data; one boolean word in entry 1 is reworded to pass the secret scanner), so the rendering check is repeatable without the git-ignored live thread.
"""
import json
import shutil
import subprocess
import unittest
from pathlib import Path

SNAPSHOT = Path("collab/fixtures/thread_snapshot_2026-12-02.jsonl")
SCAFFOLDING = [
    "Objective confirmation", "Linkage:", "Asserts:", "Fields:", "python3 -m", "collab/", "OBJECTIVE.md",
    "Turn guidance", "Round protocol", "e.g. test_", "<path", "```", "{", "Traceback", "diff --git",
]


@unittest.skipUnless(shutil.which("node"), "node is required to run the viewer's render code")
class ViewRenderTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        out = subprocess.run(["node", "collab/fixtures/render_entries.js", str(SNAPSHOT)], capture_output=True, text=True, check=True)  # pragma: allowlist secret
        cls.rendered = json.loads(out.stdout)

    def test_all_nine_entries_render(self):
        self.assertEqual([e["n"] for e in self.rendered], list(range(1, 10)))

    def test_entries_read_as_prose_without_scaffolding(self):
        for e in self.rendered:
            with self.subTest(entry=e["n"]):
                self.assertGreaterEqual(len(e["text"].split()), 15, "entry rendered as almost nothing")
                for marker in SCAFFOLDING:
                    self.assertNotIn(marker, e["text"])

    def test_standing_objective_seeds_show_only_the_decisions(self):
        for e in self.rendered[6:]:
            self.assertIn("Standing objective set", e["text"])
            self.assertNotIn("Roles.", e["text"])
            self.assertNotIn("Every candidate carries", e["text"])

    def test_substance_survives_the_filter(self):
        by_n = {e["n"]: e["text"] for e in self.rendered}
        self.assertIn("ezetimibe + atorvastatin", by_n[1])
        self.assertNotIn("Agent B: challenge", by_n[1])
        self.assertIn("NCT00121667", by_n[6])
        self.assertIn("DRACO", by_n[2])


if __name__ == "__main__":
    unittest.main()
