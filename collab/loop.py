"""Review-loop orchestrator: Agent A builds, Agent B challenges, the log records everything.

    python -m collab.loop start --goal "..." --stop-kind passing_test --condition "..." --verify-command "..."
    python -m collab.loop run            # runs cycles until a halt; exit 0 = stop met, 2 = escalated
    python -m collab.loop status | verify | human ...

The orchestrator holds no hidden state: everything is derived from collab/DISCUSSION_LOG.txt.
"""
from __future__ import annotations

import argparse
import os
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Callable

from collab import repo_state
from collab.human import record_human
from collab.log import DEFAULT_LOG, DiscussionLog, Entry, LogIntegrityError
from collab.prompts import build_prompt
from collab.protocol import (
    AGENT_A, AGENT_B, CHECK, HALT, HUMAN, HUMAN_ENTRY, ORCHESTRATOR, OPEN, REVIEW, STOP_KINDS, WORK,
    EntryError, ParsedReview, ReviewContext, critiques_match, validate_review, validate_work,
)
from collab.runners import AgentRunner, RunnerError, extract_entry, runners_from_env
from collab.thread import ThreadState, current_thread, derive_state

DEFAULT_MAX_CYCLES = 6
VERIFY_TIMEOUT_S = 900


class LoopError(RuntimeError):
    pass


class MalformedEntry(Exception):
    def __init__(self, role: str, errors: list[str]):
        super().__init__(f"{role}: {'; '.join(errors)}")
        self.role, self.errors = role, errors


@dataclass
class LoopResult:
    reason: str
    detail: str
    entry_id: str = ""

    @property
    def exit_code(self) -> int:
        return 0 if self.reason == "STOP_MET" else 2


def _yes_no(value: bool) -> str:
    return "yes" if value else "no"


class ReviewLoop:
    def __init__(
        self,
        log: DiscussionLog,
        runners: dict[str, AgentRunner],
        cwd: str | Path = ".",
        max_cycles: int = DEFAULT_MAX_CYCLES,
        retries: int = 1,
        notify: Callable[[LoopResult], None] | None = None,
    ):
        self.log, self.runners, self.cwd = log, runners, Path(cwd)
        self.max_cycles, self.retries, self.notify = max_cycles, retries, notify

    def start_thread(self, goal: str, kind: str, condition: str, verify_command: str = "") -> Entry:
        if kind not in STOP_KINDS:
            raise LoopError(f"stop kind must be one of {STOP_KINDS}")
        if kind == "passing_test" and not verify_command:
            raise LoopError("passing_test needs --verify-command")
        entries = self.log.verify()
        thread = f"T{len([e for e in entries if e.type == OPEN]) + 1:03d}"
        body = (
            f"## goal\n{goal}\n\n## stop_condition\nkind: {kind}\ncondition: {condition}\n"
            f"verify_command: {verify_command}\n"
        )
        return self.log.append(HUMAN, OPEN, body, thread, 0)

    def human_entry(self, decision: str, closes_thread: bool, guidance: str = "") -> Entry:
        return record_human(self.log, decision, closes_thread, guidance or decision)

    def run(self) -> LoopResult:
        try:
            state = derive_state(self.log.verify())
            if not state.thread:
                raise LoopError("no thread open: run `start` first")
            if state.closed_by_human:
                return LoopResult("CLOSED_BY_HUMAN", "a human closed this thread; start a new one")
            if state.halted:
                return LoopResult(_halt_reason(state.halt), "thread is halted and waiting for a human entry (use `human`)", state.halt.id)
            while True:  # pragma: allowlist secret
                result = self._run_cycle(state)
                if result:
                    return result
                state = derive_state(self.log.verify(), state.thread)
                if state.closed_by_human:
                    return LoopResult("CLOSED_BY_HUMAN", "a human closed this thread mid-run")
        except LogIntegrityError as exc:
            return self._halt_without_log("LOG_INTEGRITY", str(exc))

    def _turn(self, role: str, state: ThreadState, cycle: int, validate: Callable[[str], object]) -> str:
        errors: list[str] = []
        for _ in range(self.retries + 1):
            prompt = build_prompt(role, state, self.log.verify(), cycle, errors)
            try:
                body = extract_entry(self.runners[role].run(role, prompt))
                validate(body)
                return body
            except (EntryError, RunnerError) as exc:
                errors = [str(exc)]
        raise MalformedEntry(role, errors)

    def _run_cycle(self, state: ThreadState) -> LoopResult | None:
        cycle = state.cycle + 1
        prev = state.last_review.assignee if state.last_review else None
        thread = state.thread

        try:
            work_body = self._turn(AGENT_A, state, cycle, lambda b: validate_work(b, ReviewContext(prev, cycle)))
        except MalformedEntry as exc:
            return self._halt(thread, state.cycle, "MALFORMED_ENTRY", str(exc))
        agrees = validate_work(work_body, ReviewContext(prev, cycle))["agrees"].split()[0]
        self.log.append(AGENT_A, WORK, work_body, thread, cycle, self.runners[AGENT_A].model)

        before = repo_state.work_digest(self.cwd)
        state = derive_state(self.log.verify(), thread)
        review_body, malformed = "", None
        try:
            review_body = self._turn(AGENT_B, state, cycle, lambda b: validate_review(b, ReviewContext(prev, cycle)))
        except MalformedEntry as exc:
            malformed = exc
        if repo_state.work_digest(self.cwd) != before:
            return self._halt(thread, cycle, "ROLE_VIOLATION", "agent_b changed files outside collab/ (challenger is read-only); review discarded")
        if malformed:
            return self._halt(thread, cycle, "MALFORMED_ENTRY", str(malformed))

        review = validate_review(review_body, ReviewContext(prev, cycle))
        self.log.append(AGENT_B, REVIEW, review_body, thread, cycle, self.runners[AGENT_B].model)
        met, check_body = self._check(review, agrees)
        self.log.append(ORCHESTRATOR, CHECK, check_body, thread, cycle)
        return self._decide(thread, cycle, review, met)

    def _check(self, review: ParsedReview, agrees: str) -> tuple[bool, str]:
        stop = review.stop
        verify_rc, output = "n/a", ""
        if stop["kind"] == "passing_test":
            proc = subprocess.run(
                stop["verify_command"], shell=True, cwd=self.cwd, capture_output=True, text=True, timeout=VERIFY_TIMEOUT_S  # pragma: allowlist secret
            )
            verify_rc, output = str(proc.returncode), (proc.stdout + proc.stderr)[-1500:]
            met = proc.returncode == 0
        elif stop["kind"] == "agreed_decision":
            met = stop["met"] == "yes" and agrees == "yes"
        else:
            met = False  # pragma: allowlist secret
        body = (
            f"## result\nrepo_digest: {repo_state.work_digest(self.cwd)}\ngit_head: {repo_state.head(self.cwd)}\n"
            f"stop_kind: {stop['kind']}\nb_claims_met: {stop['met']}\nverify_exit_code: {verify_rc}\n"
            f"a_agrees: {agrees}\nstop_met_verified: {_yes_no(met)}\n\n## verify_output\n{output or 'n/a'}"
        )
        return met, body

    def _decide(self, thread: str, cycle: int, review: ParsedReview, met: bool) -> LoopResult | None:
        if met:
            return self._halt(thread, cycle, "STOP_MET", f"stop condition verified: {review.stop['condition']}")
        if review.stop["kind"] == "human_tiebreak":
            return self._halt(thread, cycle, "HUMAN_TIEBREAK_REQUESTED", review.stop["condition"])
        state = derive_state(self.log.verify(), thread)
        if len(state.reviews) >= 2 and len(state.checks) >= 2:
            (_, prev_review), (_, last_review) = state.reviews[-2:]
            same_digest = state.checks[-1].get("repo_digest") == state.checks[-2].get("repo_digest")
            if critiques_match(prev_review.critique, last_review.critique) and same_digest:
                return self._halt(thread, cycle, "NO_PROGRESS", "same critique two cycles in a row and no repo change between them")
        if state.cycles_since_human >= self.max_cycles:
            return self._halt(thread, cycle, "MAX_CYCLES", f"{self.max_cycles} cycles without meeting the stop condition")
        return None

    def _halt(self, thread: str, cycle: int, reason: str, detail: str) -> LoopResult:
        body = (
            f"## reason\n{reason}\n\n## detail\n{detail}\n\n## escalation\nescalate_to: human\n"
            f"action: review this thread in the log, then record a decision with "
            f"`python -m collab.loop human --decision ... --closes yes|no [--guidance ...]`\n"
        )
        entry = self.log.append(ORCHESTRATOR, HALT, body, thread, cycle)
        return self._finish(LoopResult(reason, detail, entry.id), thread)

    def _halt_without_log(self, reason: str, detail: str) -> LoopResult:
        return self._finish(LoopResult(reason, detail), "unknown")

    def _finish(self, result: LoopResult, thread: str) -> LoopResult:
        escalation = self.log.path.parent / "ESCALATION.md"
        escalation.parent.mkdir(parents=True, exist_ok=True)  # pragma: allowlist secret
        escalation.write_text(
            f"# Escalation to human (derived from the log; the log is canonical)\n\n"
            f"- thread: {thread}\n- reason: {result.reason}\n- log entry: {result.entry_id or 'none (log not writable)'}\n"
            f"- detail: {result.detail}\n",
            encoding="utf-8",
        )
        if self.notify:
            self.notify(result)
        return result


def _halt_reason(entry: Entry) -> str:
    for line in entry.body.splitlines():
        if line and not line.startswith("##"):
            return line.strip()
    return "HALTED"


def _notify_from_env(result: LoopResult) -> None:
    cmd = os.environ.get("COLLAB_NOTIFY_CMD")
    if cmd:
        subprocess.run(cmd, shell=True, env={**os.environ, "COLLAB_HALT_REASON": result.reason, "COLLAB_HALT_DETAIL": result.detail})  # pragma: allowlist secret


def _status(log: DiscussionLog) -> str:
    entries = log.verify()
    st = derive_state(entries)
    lines = [f"entries: {len(entries)}  thread: {st.thread or '-'}  cycle: {st.cycle}"]
    if st.last_review:
        lines.append(f"next action -> {st.last_review.assignee}: {st.last_review.task}")
        lines.append(f"stop condition ({st.last_review.stop['kind']}): {st.last_review.stop['condition']}")
    lines.append("state: " + ("CLOSED by human" if st.closed_by_human else f"HALTED ({_halt_reason(st.halt)})" if st.halted else "open"))
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(prog="collab.loop")
    p.add_argument("--log", default=str(DEFAULT_LOG))
    sub = p.add_subparsers(dest="cmd", required=True)  # pragma: allowlist secret
    s = sub.add_parser("start")
    s.add_argument("--goal", required=True)  # pragma: allowlist secret
    s.add_argument("--stop-kind", required=True, choices=STOP_KINDS)  # pragma: allowlist secret
    s.add_argument("--condition", required=True)  # pragma: allowlist secret
    s.add_argument("--verify-command", default="")
    r = sub.add_parser("run")
    r.add_argument("--max-cycles", type=int, default=DEFAULT_MAX_CYCLES)
    h = sub.add_parser("human")
    h.add_argument("--decision", required=True)  # pragma: allowlist secret
    h.add_argument("--closes", choices=("yes", "no"), required=True)  # pragma: allowlist secret
    h.add_argument("--guidance", default="")
    sub.add_parser("status")
    d = sub.add_parser("dry-run", help="resolve and check both agent launches without touching the log")
    d.add_argument("--live", action="store_true", help="also launch each agent once with a trivial prompt")  # pragma: allowlist secret
    v = sub.add_parser("verify")
    v.add_argument("--git-base", default="HEAD")
    a = p.parse_args(argv)

    log = DiscussionLog(a.log)
    if a.cmd == "verify":
        n = len(log.verify())
        log.verify_git_prefix(a.git_base)
        print(f"log OK: {n} entries, hash chain intact, append-only vs {a.git_base}")
        return 0
    if a.cmd == "dry-run":
        from collab.preflight import preflight, render

        checks = preflight(a.live)
        print(render(checks))
        return 0 if all(c.ok for c in checks) else 1
    if a.cmd == "status":
        print(_status(log))
        return 0
    loop = ReviewLoop(log, runners_from_env(), max_cycles=getattr(a, "max_cycles", DEFAULT_MAX_CYCLES), notify=_notify_from_env)
    if a.cmd == "start":
        e = loop.start_thread(a.goal, a.stop_kind, a.condition, a.verify_command)
        print(f"opened thread {e.thread} as {e.id}")
        return 0
    if a.cmd == "human":
        e = loop.human_entry(a.decision, a.closes == "yes", a.guidance)
        print(f"recorded {e.id}")
        return 0
    result = loop.run()
    print(f"HALT {result.reason}: {result.detail}  (log entry {result.entry_id or '-'})")
    return result.exit_code


if __name__ == "__main__":
    sys.exit(main())
