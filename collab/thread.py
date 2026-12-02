"""Derive the state of the current thread from the log alone (the orchestrator keeps no hidden state)."""
from __future__ import annotations

from dataclasses import dataclass, field

from collab.log import Entry
from collab.protocol import (
    AGENT_A, CHECK, HALT, HUMAN_ENTRY, OPEN, REVIEW, WORK,
    ParsedReview, ReviewContext, parse_fields, parse_sections, validate_review,
)


@dataclass
class ThreadState:
    thread: str = ""
    goal: str = ""
    opening_stop: dict = field(default_factory=dict)
    cycle: int = 0
    reviews: list = field(default_factory=list)  # [(Entry, ParsedReview)] since last human entry
    checks: list = field(default_factory=list)  # [dict] since last human entry
    last_review: ParsedReview | None = None
    last_work: Entry | None = None
    halt: Entry | None = None
    human_guidance: str = ""
    closed_by_human: bool = False  # pragma: allowlist secret
    cycles_since_human: int = 0

    @property
    def halted(self) -> bool:
        return self.halt is not None

    @property
    def next_assignee(self) -> str:
        return self.last_review.assignee if self.last_review else AGENT_A

    @property
    def current_task(self) -> str:
        return self.last_review.task if self.last_review else self.goal


def current_thread(entries: list[Entry]) -> str:
    opens = [e for e in entries if e.type == OPEN]
    return opens[-1].thread if opens else ""


def derive_state(entries: list[Entry], thread: str | None = None) -> ThreadState:
    thread = thread or current_thread(entries)
    st = ThreadState(thread=thread)
    for e in (x for x in entries if x.thread == thread):
        if e.type == OPEN:
            sec = parse_sections(e.body)
            st.goal = sec.get("goal", "")
            st.opening_stop = parse_fields(sec.get("stop_condition", ""))
        elif e.type == WORK:
            st.last_work = e
            st.cycle = max(st.cycle, e.cycle)
        elif e.type == REVIEW:
            parsed = validate_review(e.body, ReviewContext(previous_assignee=None))
            st.reviews.append((e, parsed))
            st.last_review = parsed
            st.cycle = max(st.cycle, e.cycle)
            st.cycles_since_human += 1
        elif e.type == CHECK:
            st.checks.append({"entry": e, **parse_fields(parse_sections(e.body).get("result", ""))})
        elif e.type == HALT:
            st.halt = e
        elif e.type == HUMAN_ENTRY:
            fields = parse_fields(parse_sections(e.body).get("decision", ""))
            st.human_guidance = parse_sections(e.body).get("guidance", "")
            st.closed_by_human = fields.get("closes_thread") == "yes"
            st.halt = None
            st.reviews, st.checks, st.cycles_since_human = [], [], 0
    return st
