"""Build the prompt for one agent turn from the role file, templates and the tail of the log."""
from __future__ import annotations

from pathlib import Path

from collab.log import Entry, _render
from collab.protocol import AGENT_A, AGENT_B
from collab.runners import ENTRY_BEGIN, ENTRY_END
from collab.thread import ThreadState

COLLAB_DIR = Path(__file__).parent
ROLE_FILES = {AGENT_A: "agent_a_builder.md", AGENT_B: "agent_b_challenger.md"}
TEMPLATE_FILES = {AGENT_A: "work.md", AGENT_B: "review.md"}
TAIL_ENTRIES = 4


def _read(rel: str) -> str:
    return (COLLAB_DIR / rel).read_text(encoding="utf-8")


def _tail(entries: list[Entry], thread: str) -> str:
    mine = [e for e in entries if e.thread == thread][-TAIL_ENTRIES:]
    return "\n".join(_render(e) for e in mine)


def build_prompt(role: str, state: ThreadState, entries: list[Entry], cycle: int, errors: list[str] | None = None) -> str:
    if role == AGENT_A and state.next_assignee != AGENT_A:
        task_line = "No new build task this cycle (the next action is assigned to agent_b). Respond to the latest critique."
    elif role == AGENT_B and state.next_assignee == AGENT_B:
        task_line = f"Task assigned to you (report it under '## task_result'): {state.current_task}"
    elif role == AGENT_A:
        task_line = f"Your assigned task this cycle: {state.current_task}"
    else:
        task_line = "Review agent_a's latest WORK entry and the repo state."
    assignment = (
        f"Cycle {cycle}. Thread {state.thread}.\nGoal: {state.goal}\n{task_line}\n"
        + (f"Human guidance: {state.human_guidance}\n" if state.human_guidance else "")
    )
    retry = ""
    if errors:
        retry = "\nYour previous entry was REJECTED by the protocol validator. Fix these and resend:\n- " + "\n- ".join(errors) + "\n"
    return (
        f"{_read('roles/' + ROLE_FILES[role])}\n\n"
        f"# Current assignment\n{assignment}{retry}\n"
        f"# Recent discussion log entries (canonical record; append-only)\n{_tail(entries, state.thread)}\n\n"
        f"# Output contract\n"
        f"Do the work using your tools, then end your reply with exactly one entry between the markers below, "
        f"using these sections (omit sections marked as conditional when they do not apply):\n"
        f"{ENTRY_BEGIN}\n{_read('templates/' + TEMPLATE_FILES[role])}\n{ENTRY_END}\n"
    )
