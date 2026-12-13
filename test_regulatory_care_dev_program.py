from datetime import date
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

from regulatory.care_dev_program import COMMON, ROUTES, assess

DAY = date(2026, 12, 13)
SCOPE = "synthetic-exact-scope"


def fact(gate, state="pass", scope=SCOPE, when="2026-12-12"):
    return dict(gate=gate, state=state, scope=scope, verified=True,
                available_on=when, sources=["https://example.org/synthetic"])


def row(*facts, route="repurposing"):
    return dict(program_id="demo", scope=SCOPE,
                commercial_route=route, facts=list(facts))


def audit(decision):
    return dict(program_id="demo", scope=SCOPE, decision=decision)


class CareDevProgramTest(unittest.TestCase):
    def test_regen_and_commercial_remain_independent(self):
        gates = COMMON + ROUTES["licensing"]
        program = row(*(fact(k) for k in gates), fact("exclusive_product_license"), route="licensing")
        result = assess(program, audit("stop_for_regen"), DAY)
        self.assertEqual(result["commercial_decision"], "ready_for_human_investment_review")
        self.assertFalse(result["action_authorized"])
        self.assertEqual(assess(program, audit("stop_for_safety"), DAY)["commercial_decision"],
                         "hold_for_documented_barrier")
        self.assertEqual(assess(program, audit("stop_for_futility"), DAY)["commercial_decision"],
                         "hold_for_documented_barrier")

    def test_no_moat_from_potential_future_wrong_scope_or_conflict(self):
        for entries in (
            [fact("five_year_nce", "potential")],
            [fact("five_year_nce", when="2026-12-14")],
            [fact("five_year_nce", scope="other")],
            [fact("five_year_nce"), fact("five_year_nce", "fail")],
        ):
            with self.subTest(entries=entries):
                result = assess(row(*(fact(k) for k in COMMON), *entries),
                                audit("advance_package_review"), DAY)
                self.assertEqual(result["commercial_decision"], "diligence_only")
                self.assertEqual(result["documented_protection_routes"], [])
                self.assertEqual(result["regen_decision"], "advance_package_review")

    def test_wrong_audit_scope_is_rejected(self):
        with self.assertRaisesRegex(ValueError, "scope mismatch"):
            assess(row(), dict(audit("stop_for_regen"), scope="different"), DAY)

    def test_missing_license_rights_blocks_commercial(self):
        program = row(*(fact(k) for k in COMMON), fact("defensible_patent"), route="licensing")
        result = assess(program, None, DAY)
        self.assertEqual(result["commercial_gates_unresolved"], list(ROUTES["licensing"]))
        self.assertEqual(result["regen_decision"], "not_assessed")

    def test_command_writes_private_report_and_refuses_checkout(self):
        with tempfile.TemporaryDirectory(dir="/tmp") as folder:
            path = Path(folder)
            (path / "programs.jsonl").write_text(json.dumps(row()) + "\n")
            (path / "audit.json").write_text(json.dumps([audit("resolve_regen_rules")]))
            cmd = [sys.executable, "-m", "regulatory.care_dev_program", "--programs",
                   str(path / "programs.jsonl"), "--regen-audit", str(path / "audit.json"),
                   "--as-of", DAY.isoformat(), "--out"]
            subprocess.run(cmd + [str(path / "private")], check=True, capture_output=True)
            data = json.loads((path / "private/care-dev-program.json").read_text())
            self.assertEqual(data["commercial_counts"], {"diligence_only": 1})
            self.assertFalse(data["official_determination"])
            blocked = subprocess.run(cmd + [str(Path.cwd() / "never-create-care-output")],
                                     capture_output=True)
            self.assertNotEqual(blocked.returncode, 0)
            self.assertIn(b"outside all Git checkouts", blocked.stderr)


if __name__ == "__main__":
    unittest.main()
