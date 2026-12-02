"""Round protocol for the two-agent thread: every round must leave a visible artifact.

A round is one builder turn (Agent A, Composer 2.5) plus the challenger turn (Agent B, Grok 4.7) that answers it.
A round passes only if Agent A's entry carries one of:
  * a diff of the repo changes it made: an inline fenced diff block, or a `Diff: <path>` line pointing at a saved
    diff file (create it with `python3 -m collab.protocol diff <label>`); or
  * a decision record explaining why no code change was needed: the heading `## Decision: no code change` followed
    by a `Rationale:` paragraph.
A round that is only critique (or only a proposal with neither) fails.

Every agent turn must also open with an `## Objective confirmation` section (see `confirmation_error`):
  * Agent A names the AACT ingest patch it will open: File, Fields, and Linkage to the existing ingest.py;
  * Agent B names the validation check it will run: Module (an existing file) and what it Asserts.
A turn without it is non-conforming: `python3 -m collab.log append` refuses it and `check` fails the round.
"""
from __future__ import annotations

import argparse
import re
import subprocess
import sys
from dataclasses import dataclass, field
from pathlib import Path

from collab import log

WORK_DIR = Path("collab/work")
MIN_RATIONALE_CHARS = 40
FENCED_DIFF = re.compile(r"```diff\n(.*?)```", re.S)
DIFF_LINE = re.compile(r"^Diff:\s*(\S+)\s*$", re.M)
DECISION = re.compile(r"^##\s*Decision:\s*no code change\s*$(.*)", re.M | re.S)
RATIONALE = re.compile(r"^Rationale:\s*(.+)", re.M | re.S)
OBJECTIVE_MARKER = "# Standing objective"
CONFIRMATION = re.compile(r"^##\s*Objective confirmation\s*$(.*?)(?=^##\s|\Z)", re.M | re.S)
PATCH_FIELD_WORDS = (("pair", "drug"), ("indication", "mesh"), ("phase",), ("outcome",))
MIN_DETAIL_CHARS = 15


class RoundIncomplete(AssertionError):
    """A round ended without a diff or a documented no-change decision."""


class NonConformingTurn(RoundIncomplete):
    """An agent turn did not confirm the standing objective."""


@dataclass  # pragma: allowlist secret
class Round:
    entries: list[dict] = field(default_factory=list)

    @property
    def label(self) -> str:
        ns = [e["n"] for e in self.entries]
        return f"entries #{ns[0]}-#{ns[-1]}" if len(ns) > 1 else f"entry #{ns[0]}"


def looks_like_diff(text: str) -> bool:
    lines = text.splitlines()
    has_header = any(line.startswith(("diff --git", "@@", "--- ", "+++ ")) for line in lines)
    changed = [line for line in lines if line[:1] in ("+", "-") and not line.startswith(("+++", "---"))]
    return has_header and bool(changed)


def diff_artifact(body: str, root: Path = Path(".")) -> str | None:
    """Return the diff text an Agent A entry includes or links, or None."""
    for block in FENCED_DIFF.findall(body):
        if looks_like_diff(block):
            return block
    for rel in DIFF_LINE.findall(body):
        path = Path(root) / rel
        if path.is_file():
            text = path.read_text(encoding="utf-8", errors="replace")
            if looks_like_diff(text):
                return text
    return None


LOGISTICS = re.compile(
    r"submission cap|submission limit|household|account structure|two[- ]account|registration|per[- ]person cap|"
    r"affiliated applicant|how many (?:submissions|proposals)",
    re.I,
)


def decision_record(body: str) -> str | None:
    m = DECISION.search(body)
    if not m:
        return None
    r = RATIONALE.search(m.group(1))
    rationale = " ".join(r.group(1).split()) if r else ""
    if LOGISTICS.search(rationale):
        return None
    return rationale if len(rationale) >= MIN_RATIONALE_CHARS else None


def _confirmation_field(section: str, name: str) -> str:
    m = re.search(rf"^{name}:[ \t]*(.+)$", section, re.M | re.I)
    return m.group(1).strip().strip("`") if m else ""


def confirmation_error(author: str, body: str, root: Path = Path(".")) -> str | None:
    """Why this turn does not confirm the standing objective, or None if it does (humans are exempt)."""
    if author not in ("agent_a", "agent_b"):
        return None
    m = CONFIRMATION.search(body)
    if not m:
        return "missing `## Objective confirmation` section"
    section = m.group(1)
    logistics = LOGISTICS.search(section)
    if logistics:
        return f"confirmation names submission logistics ({logistics.group(0)!r}); name concrete repo work (file, function or data source)"
    if author == "agent_a":
        file, fields, linkage = (_confirmation_field(section, k) for k in ("File", "Fields", "Linkage"))
        if not file.endswith(".py"):
            return "Agent A must name the AACT ingest patch `File:` (a .py path)"
        lowered = fields.casefold()
        absent = [alts[0] for alts in PATCH_FIELD_WORDS if not any(w in lowered for w in alts)]
        if absent:
            return f"Agent A `Fields:` must cover the four required trial fields; missing {', '.join(absent)}"
        if "ingest.py" not in linkage or len(linkage) < MIN_DETAIL_CHARS:
            return "Agent A `Linkage:` must say how the patch links to the existing ingest.py"
        return None
    module, asserts = _confirmation_field(section, "Module"), _confirmation_field(section, "Asserts")
    if not module or not (Path(root) / module).is_file():
        return f"Agent B `Module:` must name an existing validation module (got {module!r})"
    if len(asserts) < MIN_DETAIL_CHARS:
        return "Agent B `Asserts:` must state what the check asserts"
    return None


def artifact_for(entry: dict, root: Path = Path(".")) -> tuple[str, str] | None:
    if entry["author"] != "agent_a":
        return None
    diff = diff_artifact(entry["body"], root)
    if diff:
        return "diff", diff
    decision = decision_record(entry["body"])
    return ("decision", decision) if decision else None


def split_rounds(entries: list[dict]) -> list[Round]:
    """Group agent entries into rounds; human entries ride along with the round they precede or interrupt."""
    rounds: list[Round] = []
    current: Round | None = None
    for e in entries:
        if e["author"] == "human":
            current = current or Round()
            current.entries.append(e)
            continue
        has_b = current is not None and any(x["author"] == "agent_b" for x in current.entries)
        if current is None or has_b:
            if current is not None:
                rounds.append(current)
            current = Round()
        current.entries.append(e)
    if current is not None:
        rounds.append(current)
    return [r for r in rounds if any(e["author"] != "human" for e in r.entries)]


def check_round(rnd: Round, root: Path = Path(".")) -> tuple[str, str]:
    for e in rnd.entries:
        problem = confirmation_error(e["author"], e["body"], root)
        if problem:
            raise NonConformingTurn(f"{rnd.label}: non-conforming turn #{e['n']} ({e['author']}): {problem}")
    for e in rnd.entries:
        found = artifact_for(e, root)
        if found:
            return found
    raise RoundIncomplete(
        f"{rnd.label}: no diff and no `## Decision: no code change` record from Agent A; "
        "critique alone does not complete a round"
    )


def protocol_start(entries: list[dict]) -> int:
    """Rounds are enforced from the first entry after the latest standing-objective seed."""
    seeds = [e["n"] for e in entries if e["author"] == "human" and e["body"].startswith(OBJECTIVE_MARKER)]
    return (seeds[-1] if seeds else 0) + 1


def check_thread(entries: list[dict], since: int | None = None, root: Path = Path(".")) -> list[tuple[Round, str]]:
    """Check every round from entry `since`; raise RoundIncomplete naming each failing round."""
    since = protocol_start(entries) if since is None else since
    failures, passed = [], []
    for rnd in split_rounds([e for e in entries if e["n"] >= since]):
        try:
            passed.append((rnd, check_round(rnd, root)[0]))
        except RoundIncomplete as exc:
            failures.append(exc)
    if failures:
        kind = NonConformingTurn if any(isinstance(f, NonConformingTurn) for f in failures) else RoundIncomplete
        raise kind("; ".join(str(f) for f in failures))
    return passed


def _git(*args: str) -> str:
    return subprocess.run(["git", *args], stdout=subprocess.PIPE, universal_newlines=1).stdout


def capture_diff(label: str, work_dir: Path = WORK_DIR) -> Path:
    """Save uncommitted repo changes (tracked edits plus new untracked files) as a diff file and return its path."""
    parts = [_git("diff", "HEAD")]
    for f in _git("ls-files", "--others", "--exclude-standard").split():
        if not f.endswith(".diff"):
            parts.append(_git("diff", "--no-index", "--", "/dev/null", f))
    work_dir.mkdir(parents=1, exist_ok=1)  # pragma: allowlist secret
    path = work_dir / f"round_{label}.diff"
    path.write_text("".join(parts), encoding="utf-8")
    return path


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(prog="python3 -m collab.protocol")
    sub = p.add_subparsers(dest="cmd", required=1)  # pragma: allowlist secret
    c = sub.add_parser("check", help="exit 1 if any round since the standing objective lacks a diff or decision record")
    c.add_argument("--since", type=int, help="first entry number to check (default: after the latest objective seed)")
    d = sub.add_parser("diff", help="save uncommitted repo changes as collab/work/round_<label>.diff for a `Diff:` line")
    d.add_argument("label")
    args = p.parse_args(argv)
    if args.cmd == "diff":
        print(f"Diff: {capture_diff(args.label)}")
        return 0
    try:
        for rnd, kind in check_thread(log.read(), args.since):
            print(f"OK   {rnd.label}: {kind}")
    except RoundIncomplete as exc:
        print(f"FAIL {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
