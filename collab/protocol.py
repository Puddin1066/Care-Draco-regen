"""Entry schema for the discussion log: who may write what, and what every entry must contain.

Single responsibility: parse and validate entry bodies. No file or process I/O here.
"""
from __future__ import annotations

import difflib
import re
from dataclasses import dataclass, field

AGENT_A = "agent_a"  # builder
AGENT_B = "agent_b"  # challenger
HUMAN = "human"
ORCHESTRATOR = "orchestrator"

OPEN, WORK, REVIEW, CHECK, HALT, HUMAN_ENTRY = "OPEN", "WORK", "REVIEW", "CHECK", "HALT", "HUMAN"

# One role per author. This table is the single source of truth for role separation.
ALLOWED_TYPES = {
    AGENT_A: {WORK},
    AGENT_B: {REVIEW},
    HUMAN: {OPEN, HUMAN_ENTRY},
    ORCHESTRATOR: {CHECK, HALT},
}

# Artifacts every substantive turn must carry. Single source of truth for validators, log ingestion and the live view.
REQUIRED_SECTIONS = {
    WORK: ("summary", "evidence", "responds_to", "agrees"),
    REVIEW: ("critique", "next_action", "stop_condition"),
}

STOP_KINDS = ("passing_test", "agreed_decision", "human_tiebreak")
HALT_REASONS = (
    "STOP_MET",
    "NO_PROGRESS",
    "MAX_CYCLES",
    "MALFORMED_ENTRY",
    "ROLE_VIOLATION",
    "HUMAN_TIEBREAK_REQUESTED",
    "LOG_INTEGRITY",
)
SIMILARITY_THRESHOLD = 0.85

_SECTION_RE = re.compile(r"^## (?P<name>[a-z_]+)\s*$")
_FIELD_RE = re.compile(r"^(?P<key>[a-z_]+):[ \t]*(?P<value>.*)$")
_CRITIQUE_ITEM_RE = re.compile(r"^- (?P<id>C\d+) \[(?P<kind>wrong|unproven)\]: (?P<text>.+)$")
_REFERENCE_RE = re.compile(r"`[^`]+`|\bE\d{4}\b")


class EntryError(ValueError):
    """Raised when an entry body breaks the protocol."""


def missing_sections(type_: str, body: str) -> list[str]:
    """Required artifacts absent (or empty) in a body of this entry type; [] for types with no requirement."""
    required = REQUIRED_SECTIONS.get(type_, ())
    if not required:
        return []
    try:
        sections = parse_sections(body)
    except EntryError as exc:
        return [str(exc)]
    return [name for name in required if not sections.get(name)]


def parse_sections(body: str) -> dict[str, str]:
    sections: dict[str, list[str]] = {}
    current = None
    for line in body.splitlines():
        m = _SECTION_RE.match(line)
        if m:
            current = m.group("name")
            if current in sections:
                raise EntryError(f"duplicate section '## {current}'")
            sections[current] = []
        elif current is not None:
            sections[current].append(line)
    return {k: "\n".join(v).strip() for k, v in sections.items()}


def parse_fields(section_text: str) -> dict[str, str]:
    """Parse `key: value` lines; indented lines continue the previous value."""
    fields: dict[str, str] = {}
    key = None
    for line in section_text.splitlines():
        m = _FIELD_RE.match(line)
        if m:
            key = m.group("key")
            fields[key] = m.group("value").strip()
        elif key is not None and line.strip() and line[:1] in " \t":
            fields[key] = (fields[key] + " " + line.strip()).strip()
    return fields


def critique_items(critique_text: str) -> list[dict]:
    return [
        {"id": m.group("id"), "kind": m.group("kind"), "text": m.group("text").strip()}
        for m in map(_CRITIQUE_ITEM_RE.match, critique_text.splitlines())
        if m
    ]


def normalized_critique(critique_text: str) -> str:
    items = critique_items(critique_text)
    text = " ".join(i["text"] for i in items) if items else critique_text
    return re.sub(r"\s+", " ", re.sub(r"[^a-z0-9 ]+", " ", text.lower())).strip()


def critiques_match(a: str, b: str) -> bool:
    na, nb = normalized_critique(a), normalized_critique(b)
    if not na or not nb:
        return False
    return difflib.SequenceMatcher(None, na, nb).ratio() >= SIMILARITY_THRESHOLD


@dataclass
class ReviewContext:
    """What the reviewer was asked to do this cycle (drives conditional requirements)."""

    previous_assignee: str | None = None
    cycle: int = 1


@dataclass
class ParsedReview:
    critique: str
    items: list[dict]
    assignee: str
    task: str
    test: str
    stop: dict = field(default_factory=dict)


def _require(cond: bool, message: str, errors: list[str]) -> None:
    if not cond:
        errors.append(message)


def _validate_critique(text: str, errors: list[str]) -> list[dict]:
    items = critique_items(text)
    if items:
        for i in items:
            _require(len(i["text"]) >= 40, f"{i['id']}: too vague (<40 chars); name exactly what is {i['kind']}", errors)
            _require(
                bool(_REFERENCE_RE.search(i["text"])),
                f"{i['id']}: must reference a file/claim in backticks or an entry id like E0004",
                errors,
            )
    else:
        no_issues = [ln for ln in text.splitlines() if ln.startswith("NO_ISSUES:")]
        _require(
            bool(no_issues) and len(no_issues[0]) >= 60,
            "critique needs '- C<n> [wrong|unproven]: ...' items, or a 'NO_ISSUES: <what was checked>' line (>=60 chars)",
            errors,
        )
    return items


def validate_review(body: str, ctx: ReviewContext) -> ParsedReview:
    """Agent B's entry must carry the three required artifacts: critique, next_action, stop_condition."""
    errors: list[str] = []
    sections = parse_sections(body)
    for name in REQUIRED_SECTIONS[REVIEW]:
        _require(bool(sections.get(name)), f"missing required section '## {name}'", errors)
    if errors:
        raise EntryError("; ".join(errors))

    items = _validate_critique(sections["critique"], errors)

    action = parse_fields(sections["next_action"])
    stop = parse_fields(sections["stop_condition"])
    assignee = action.get("assignee", "")
    _require(assignee in (AGENT_A, AGENT_B, "none"), "next_action.assignee must be exactly one of agent_a | agent_b (or none only when stop is met)", errors)
    _require(len(action.get("task", "")) >= 20, "next_action.task must be a specific task (>=20 chars)", errors)
    _require(len(action.get("test", "")) >= 10, "next_action.test must say how the task is verified (>=10 chars)", errors)

    _require(stop.get("kind") in STOP_KINDS, f"stop_condition.kind must be one of {STOP_KINDS}", errors)
    _require(len(stop.get("condition", "")) >= 15, "stop_condition.condition must define when the thread is done (>=15 chars)", errors)
    _require(stop.get("met") in ("yes", "no"), "stop_condition.met must be yes|no", errors)
    if stop.get("kind") == "passing_test":
        _require(bool(stop.get("verify_command")), "passing_test needs stop_condition.verify_command (shell command, exit 0 = pass)", errors)
    if stop.get("met") == "yes":
        _require(bool(stop.get("evidence")), "stop_condition.met=yes needs stop_condition.evidence", errors)
    else:
        _require(assignee != "none", "assignee 'none' is only allowed when stop_condition.met is yes", errors)

    if ctx.previous_assignee == AGENT_B:
        _require(bool(sections.get("task_result")), "previous next_action was assigned to agent_b: '## task_result' is required", errors)

    if errors:
        raise EntryError("; ".join(errors))
    return ParsedReview(sections["critique"], items, assignee, action["task"], action["test"], stop)


def validate_work(body: str, ctx: ReviewContext) -> dict[str, str]:
    errors: list[str] = []
    sections = parse_sections(body)
    for name in REQUIRED_SECTIONS[WORK]:
        _require(bool(sections.get(name)), f"missing required section '## {name}'", errors)
    if errors:
        raise EntryError("; ".join(errors))
    _require(sections["agrees"].split()[0] in ("yes", "no", "partial", "n/a"), "agrees must start with yes|no|partial|n/a", errors)
    if ctx.cycle > 1:
        _require(sections["agrees"].split()[0] != "n/a", "agrees may be n/a only in cycle 1", errors)
    if ctx.cycle > 1 and ctx.previous_assignee == AGENT_A:
        _require(bool(sections.get("task_result")), "'## task_result' is required: the previous next_action was assigned to agent_a", errors)
    if sections["agrees"].split()[0] in ("no", "partial"):
        _require(bool(sections.get("disagreement")), "agrees=no|partial needs '## disagreement' naming critique ids and reasons", errors)
    if errors:
        raise EntryError("; ".join(errors))
    return sections
