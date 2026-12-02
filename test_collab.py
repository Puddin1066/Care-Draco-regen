"""Tests for the builder/challenger loop. All agent replies here come from MockRunner (scripted, no real agents)."""
import re
import subprocess
import tempfile
import unittest
from pathlib import Path

from collab.log import DiscussionLog, LogIntegrityError
from collab.loop import LoopError, ReviewLoop
from collab.protocol import (
    AGENT_A, AGENT_B, REVIEW, WORK, EntryError, ReviewContext, critiques_match, validate_review, validate_work,
)
from collab.runners import MockRunner

PASS_CMD = "test -f done.flag"
CRITIQUE = "- C1 [unproven]: `rank.py` claim of unchanged ordering has no digest comparison in {tag}"


def review(critique=CRITIQUE.format(tag="E0002"), assignee="agent_a", met="no", kind="passing_test",
           verify=PASS_CMD, task_result="", drop=()):
    parts = {
        "critique": critique,
        "next_action": f"assignee: {assignee}\ntask: add the ordering digest comparison to the smoke test\ntest: pytest -q passes",
        "stop_condition": f"kind: {kind}\ncondition: smoke tests pass and ordering digest unchanged\nverify_command: {verify}\nmet: {met}"
        + ("\nevidence: verify command exits 0" if met == "yes" else ""),
    }
    if task_result:
        parts["task_result"] = task_result
    return "\n\n".join(f"## {k}\n{v}" for k, v in parts.items() if k not in drop)


def work(cycle, agrees="yes"):
    base = "## summary\nbuilt smoke tests\n\n## evidence\n`pytest -q` 9 passed\n\n## responds_to\nnone\n\n## agrees\n" + agrees
    if cycle > 1:
        base += "\n\n## task_result\ndone, `pytest -q` passes"
    if agrees in ("no", "partial"):
        base += "\n\n## disagreement\nC1: rebut, see `pytest -q`"
    return base


class Env:
    """Temp git repo + log + MockRunner; `a_effect`/`b_effect` run inside the turn to simulate side effects."""

    def __init__(self, a_script, b_script, **loop_kw):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        for cmd in (["git", "init", "-q"], ["git", "config", "user.email", "t@t"], ["git", "config", "user.name", "t"]):
            subprocess.run(cmd, cwd=self.root, check=True)  # pragma: allowlist secret
        (self.root / "code.py").write_text("x = 1\n")
        subprocess.run("git add -A && git commit -q -m init", shell=True, cwd=self.root, check=True)  # pragma: allowlist secret
        self.log = DiscussionLog(self.root / "collab" / "DISCUSSION_LOG.txt")

        def script(role, prompt):
            cycle = int(re.search(r"Cycle (\d+)", prompt).group(1))
            return (a_script if role == AGENT_A else b_script)(cycle, self.root)

        self.runner = MockRunner(script)
        self.loop = ReviewLoop(self.log, {AGENT_A: self.runner, AGENT_B: self.runner}, cwd=self.root, **loop_kw)
        self.loop.start_thread("build smoke tests", "passing_test", "smoke tests pass", PASS_CMD)

    def close(self):
        self.tmp.cleanup()

    def types(self):
        return [(e.cycle, e.author, e.type) for e in self.log.verify()]


class TestProtocol(unittest.TestCase):
    ctx = ReviewContext(None, 1)

    def test_valid_review_has_three_artifacts(self):
        parsed = validate_review(review(), self.ctx)
        self.assertEqual(parsed.assignee, "agent_a")
        self.assertEqual(parsed.stop["kind"], "passing_test")
        self.assertEqual(parsed.items[0]["id"], "C1")

    def test_each_missing_artifact_is_rejected(self):
        for section in ("critique", "next_action", "stop_condition"):
            with self.assertRaises(EntryError, msg=section):
                validate_review(review(drop=(section,)), self.ctx)

    def test_vague_critique_rejected(self):
        with self.assertRaises(EntryError):
            validate_review(review(critique="- C1 [wrong]: needs more rigor"), self.ctx)

    def test_exactly_one_assignee(self):
        with self.assertRaises(EntryError):
            validate_review(review(assignee="agent_a and agent_b"), self.ctx)

    def test_met_yes_requires_evidence_and_none_assignee_only_when_met(self):
        with self.assertRaises(EntryError):
            validate_review(review(assignee="none", met="no"), self.ctx)
        validate_review(review(assignee="none", met="yes"), self.ctx)

    def test_passing_test_requires_verify_command(self):
        with self.assertRaises(EntryError):
            validate_review(review(verify=""), self.ctx)

    def test_task_assigned_to_b_requires_task_result(self):
        ctx = ReviewContext(AGENT_B, 2)
        with self.assertRaises(EntryError):
            validate_review(review(), ctx)
        validate_review(review(task_result="ran the check: 3 mismatches"), ctx)

    def test_work_requires_task_result_after_cycle_one_and_disagreement_when_disagreeing(self):
        with self.assertRaises(EntryError):
            validate_work(work(1).replace("agrees\nyes", "agrees\nno"), ReviewContext(None, 1))
        validate_work(work(1), ReviewContext(None, 1))
        with self.assertRaises(EntryError):
            validate_work(work(1), ReviewContext(AGENT_A, 2))
        validate_work(work(2), ReviewContext(AGENT_A, 2))

    def test_critique_similarity(self):
        a = CRITIQUE.format(tag="E0002")
        self.assertTrue(critiques_match(a, a.replace("E0002", "E0004")))  # pragma: allowlist secret
        self.assertFalse(critiques_match(a, "- C1 [wrong]: `lincs_reversal.py` percentile uses the wrong gene universe for heart failure"))


class TestAgentLaunchConfig(unittest.TestCase):
    @staticmethod
    def frontmatter_model(path):
        m = re.search(r"^model: (\S+)", Path(path).read_text(), re.M)
        return m.group(1)

    def test_models_pinned_identically_in_agent_files_and_runners(self):
        from collab.runners import AGENT_MODELS
        self.assertEqual(self.frontmatter_model(".cursor/agents/agent-a-builder.md"), AGENT_MODELS[AGENT_A])
        self.assertEqual(self.frontmatter_model(".cursor/agents/agent-b-challenger.md"), AGENT_MODELS[AGENT_B])

    def test_builder_and_challenger_use_different_models(self):
        from collab.runners import AGENT_MODELS
        self.assertNotEqual(AGENT_MODELS[AGENT_A], AGENT_MODELS[AGENT_B])

    def test_default_command_carries_pinned_model_and_env_overrides_win(self):
        from collab.runners import command_for
        self.assertIn("--model composer-2.5", command_for(AGENT_A, {}))
        self.assertIn("--model grok-4.7-medium", command_for(AGENT_B, {}))
        self.assertEqual(command_for(AGENT_A, {"COLLAB_AGENT_A_CMD": "my-agent --x"}), "my-agent --x")
        self.assertIn("--model other", command_for(AGENT_B, {"COLLAB_AGENT_B_MODEL": "other"}))

    def test_model_logged_is_read_from_the_command_that_runs(self):
        from collab.runners import model_for
        self.assertEqual(model_for(AGENT_A, {}), "composer-2.5")
        self.assertEqual(model_for(AGENT_B, {}), "grok-4.7-medium")
        self.assertEqual(model_for(AGENT_A, {"COLLAB_AGENT_A_CMD": "x -p --model foo-1"}), "foo-1")
        self.assertEqual(model_for(AGENT_A, {"COLLAB_AGENT_A_CMD": "x -p"}), "unspecified")

    def test_dry_run_reports_missing_binary_without_touching_a_log(self):
        from collab.preflight import check_agent
        c = check_agent(AGENT_A, env={"COLLAB_AGENT_A_CMD": "definitely-not-installed-xyz -p"})
        self.assertFalse(c.ok)
        self.assertFalse(c.binary_found)


class TestLog(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.log = DiscussionLog(Path(self.tmp.name) / "log.txt")

    def tearDown(self):
        self.tmp.cleanup()

    def test_role_separation_enforced_at_write(self):
        with self.assertRaises(LogIntegrityError):
            self.log.append(AGENT_A, REVIEW, "x", "T001", 1)
        with self.assertRaises(LogIntegrityError):
            self.log.append(AGENT_B, WORK, "x", "T001", 1)

    def test_chain_detects_edit_and_truncation(self):
        self.log.append("human", "OPEN", "## goal\ng", "T001", 0)
        self.log.append(AGENT_A, WORK, "first", "T001", 1, "m")
        self.log.append(AGENT_A, WORK, "second", "T001", 1, "m")
        self.assertEqual(len(self.log.verify()), 3)
        original = self.log.path.read_text()
        self.log.path.write_text(original.replace("first", "edited"))
        with self.assertRaises(LogIntegrityError):
            self.log.verify()
        self.log.path.write_text(original)
        blocks = original.split("<<<ENTRY ")
        self.log.path.write_text("<<<ENTRY ".join([blocks[0], blocks[2], blocks[3]]))
        with self.assertRaises(LogIntegrityError):
            self.log.verify()

    def test_agent_entries_must_name_a_model(self):
        with self.assertRaises(LogIntegrityError):
            self.log.append(AGENT_A, WORK, "x", "T001", 1)
        e = self.log.append(AGENT_A, WORK, "x", "T001", 1, "composer-2.5")
        self.assertIn("model=composer-2.5", self.log.path.read_text())
        self.assertEqual(self.log.verify()[0].model, e.model)

    def test_model_is_covered_by_the_hash(self):
        self.log.append(AGENT_A, WORK, "x", "T001", 1, "composer-2.5")
        self.log.path.write_text(self.log.path.read_text().replace("composer-2.5", "grok-4.7-medium"))
        with self.assertRaises(LogIntegrityError):
            self.log.verify()

    def test_reserved_markers_rejected(self):
        with self.assertRaises(LogIntegrityError):
            self.log.append(AGENT_A, WORK, "<<<ENTRY id=E0009", "T001", 1, "m")


class TestLoop(unittest.TestCase):
    def run_env(self, a_script, b_script, **kw):
        env = Env(a_script, b_script, **kw)
        self.addCleanup(env.close)
        return env, env.loop.run()

    @staticmethod
    def a_creates_flag_on(cycle_n):
        def a(cycle, root):
            if cycle == cycle_n:
                (root / "done.flag").write_text("ok")
            return work(cycle)
        return a

    def test_every_agent_entry_records_its_runner_model(self):
        env, _ = self.run_env(self.a_creates_flag_on(1), lambda c, r: review(met="yes", assignee="none"))
        models = {(e.author, e.model) for e in env.log.verify() if e.author in ("agent_a", "agent_b")}
        self.assertEqual(models, {("agent_a", "mock-runner"), ("agent_b", "mock-runner")})

    def test_stop_met_in_first_cycle_halts_and_escalates(self):
        env, res = self.run_env(self.a_creates_flag_on(1), lambda c, r: review(met="yes", assignee="none"))
        self.assertEqual(res.reason, "STOP_MET")
        self.assertEqual(res.exit_code, 0)
        self.assertEqual(env.types()[1:], [
            (1, "agent_a", "WORK"), (1, "agent_b", "REVIEW"), (1, "orchestrator", "CHECK"), (1, "orchestrator", "HALT")])
        self.assertTrue((env.root / "collab" / "ESCALATION.md").exists())  # pragma: allowlist secret

    def test_loop_continues_until_stop_verified(self):
        env, res = self.run_env(self.a_creates_flag_on(2), lambda c, r: review())
        self.assertEqual(res.reason, "STOP_MET")
        self.assertEqual([t for t in env.types() if t[2] == "REVIEW"], [(1, "agent_b", "REVIEW"), (2, "agent_b", "REVIEW")])

    def test_b_claim_of_done_is_overridden_when_verify_fails(self):
        env, res = self.run_env(lambda c, r: work(c), lambda c, r: review(met="yes", assignee="none"), max_cycles=2)
        self.assertNotEqual(res.reason, "STOP_MET")
        check = [e for e in env.log.verify() if e.type == "CHECK"][0]
        self.assertIn("stop_met_verified: no", check.body)

    def test_same_critique_without_progress_halts_after_two_cycles(self):
        env, res = self.run_env(lambda c, r: work(c), lambda c, r: review())
        self.assertEqual(res.reason, "NO_PROGRESS")
        self.assertEqual(len([t for t in env.types() if t[2] == "REVIEW"]), 2)

    def test_same_critique_with_repo_progress_hits_max_cycles(self):
        def a(cycle, root):
            (root / "code.py").write_text(f"x = {cycle + 1}\n")
            return work(cycle)
        env, res = self.run_env(a, lambda c, r: review(), max_cycles=3)
        self.assertEqual(res.reason, "MAX_CYCLES")

    def test_malformed_review_is_retried_once_then_halts_without_appending(self):
        env, res = self.run_env(lambda c, r: work(c), lambda c, r: review(drop=("stop_condition",)))
        self.assertEqual(res.reason, "MALFORMED_ENTRY")
        self.assertEqual(len([c for c in env.runner.calls if c[0] == AGENT_B]), 2)
        self.assertFalse([t for t in env.types() if t[2] == "REVIEW"])

    def test_challenger_editing_code_is_a_role_violation(self):
        def b(cycle, root):
            (root / "code.py").write_text("x = 99\n")
            return review()
        env, res = self.run_env(lambda c, r: work(c), b)
        self.assertEqual(res.reason, "ROLE_VIOLATION")
        self.assertFalse([t for t in env.types() if t[2] == "REVIEW"])

    def test_challenger_may_write_under_collab(self):
        def b(cycle, root):
            (root / "collab" / "notes.txt").write_text("scratch")
            return review(met="yes", assignee="none")
        env, res = self.run_env(self.a_creates_flag_on(1), b)
        self.assertEqual(res.reason, "STOP_MET")

    def test_builder_tampering_with_log_halts_with_integrity_error(self):
        def a(cycle, root):
            p = root / "collab" / "DISCUSSION_LOG.txt"
            p.write_text(p.read_text().replace("build smoke tests", "something else"))
            return work(cycle)
        env, res = self.run_env(a, lambda c, r: review())
        self.assertEqual(res.reason, "LOG_INTEGRITY")

    def test_human_tiebreak_halts_and_human_can_close_or_resume(self):
        env, res = self.run_env(lambda c, r: work(c), lambda c, r: review(kind="human_tiebreak", verify=""))
        self.assertEqual(res.reason, "HUMAN_TIEBREAK_REQUESTED")
        self.assertEqual(env.loop.run().reason, "HUMAN_TIEBREAK_REQUESTED")  # stays halted until a human writes
        env.loop.human_entry("go with option 2", closes_thread=True)  # pragma: allowlist secret
        self.assertEqual(env.loop.run().reason, "CLOSED_BY_HUMAN")

    def test_human_guidance_resumes_the_loop(self):
        env, res = self.run_env(self.a_creates_flag_on(2), lambda c, r: review(kind="human_tiebreak", verify="") if c == 1 else review())
        self.assertEqual(res.reason, "HUMAN_TIEBREAK_REQUESTED")
        env.loop.human_entry("keep going, use the digest test", closes_thread=False, guidance="use the digest test")  # pragma: allowlist secret
        self.assertEqual(env.loop.run().reason, "STOP_MET")

    def test_start_requires_verify_command_for_passing_test(self):
        env = Env(lambda c, r: work(c), lambda c, r: review())
        self.addCleanup(env.close)
        with self.assertRaises(LoopError):
            env.loop.start_thread("g", "passing_test", "c")


if __name__ == "__main__":
    unittest.main()
