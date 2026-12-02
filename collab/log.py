"""Append-only, hash-chained discussion log (plain text; the canonical record).

Single responsibility: persist, read and verify entries. It knows nothing about review semantics beyond
which author may write which entry type.
"""
from __future__ import annotations

import fcntl
import hashlib
import re
import subprocess
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from pathlib import Path

from collab.protocol import AGENT_A, AGENT_B, ALLOWED_TYPES, missing_sections

DEFAULT_LOG = Path("collab/DISCUSSION_LOG.txt")
GENESIS = "GENESIS"
NO_MODEL = "none"
AGENT_AUTHORS = (AGENT_A, AGENT_B)
MAX_FUTURE_SKEW = timedelta(minutes=5)

_HEADER_RE = re.compile(
    r"^<<<ENTRY id=(?P<id>E\d{4}) seq=(?P<seq>\d+) ts=(?P<ts>\S+) thread=(?P<thread>\S+) "
    r"cycle=(?P<cycle>\d+) author=(?P<author>\S+) type=(?P<type>\S+)(?: model=(?P<model>\S+))? prev=(?P<prev>\S+)$"
)
_FOOTER_RE = re.compile(r"^>>>END (?P<id>E\d{4}) hash=(?P<hash>[0-9a-f]{64})$")


class LogIntegrityError(RuntimeError):
    pass


def parse_ts(ts: str) -> datetime | None:
    for fmt in ("%Y-%m-%dT%H:%M:%S.%fZ", "%Y-%m-%dT%H:%M:%SZ"):
        try:
            return datetime.strptime(ts, fmt).replace(tzinfo=timezone.utc)
        except ValueError:
            continue
    return None


def format_ts(dt: datetime) -> str:
    return dt.strftime("%Y-%m-%dT%H:%M:%S.") + f"{dt.microsecond // 1000:03d}Z"


@dataclass(frozen=True)  # pragma: allowlist secret
class Entry:
    id: str
    seq: int
    ts: str
    thread: str
    cycle: int
    author: str
    type: str
    prev: str
    body: str
    hash: str
    model: str = ""

    @property
    def header(self) -> str:
        return (
            f"<<<ENTRY id={self.id} seq={self.seq} ts={self.ts} thread={self.thread} "
            f"cycle={self.cycle} author={self.author} type={self.type}"
            + (f" model={self.model}" if self.model else "")
            + f" prev={self.prev}"
        )


@dataclass(frozen=True)  # pragma: allowlist secret
class AuditedEntry:
    entry: Entry
    problems: tuple[str, ...] = ()

    @property
    def valid(self) -> bool:
        return not self.problems


@dataclass(frozen=True)  # pragma: allowlist secret
class Audit:
    entries: list[AuditedEntry]
    truncated_tail: str = ""  # id/header of a final entry that was cut off mid-write; never part of entries

    def problems(self) -> list[str]:
        found = [f"{a.entry.id}: {p}" for a in self.entries for p in a.problems]
        if self.truncated_tail:
            found.append(f"{self.truncated_tail}: truncated mid-write (no complete footer); entry rejected")
        return found


def _hash(header: str, body: str) -> str:
    return hashlib.sha256(f"{header}\n{body}\n".encode()).hexdigest()


def _render(entry: Entry) -> str:
    return f"{entry.header}\n{entry.body}\n>>>END {entry.id} hash={entry.hash}\n"


class DiscussionLog:
    def __init__(self, path: str | Path = DEFAULT_LOG):
        self.path = Path(path)

    def _parse(self) -> tuple[list[Entry], str]:
        if not self.path.exists():
            return [], ""
        lines = self.path.read_text(encoding="utf-8").split("\n")
        out: list[Entry] = []
        i = 0
        while i < len(lines):
            if not lines[i].strip():
                i += 1
                continue
            m = _HEADER_RE.match(lines[i])
            if not m:
                if lines[i].startswith("<<<ENTRY ") and not any(x.startswith("<<<ENTRY ") for x in lines[i + 1 :]):
                    return out, lines[i][:40]  # header itself cut off at the tail
                raise LogIntegrityError(f"line {i + 1}: expected entry header, got {lines[i][:60]!r}")
            j = i + 1
            while j < len(lines) and not _FOOTER_RE.match(lines[j]):
                if lines[j].startswith("<<<ENTRY "):
                    raise LogIntegrityError(f"line {j + 1}: entry {m['id']} is not terminated")
                j += 1
            if j >= len(lines):
                return out, m["id"]
            footer = _FOOTER_RE.match(lines[j])
            if footer["id"] != m["id"]:
                raise LogIntegrityError(f"footer id {footer['id']} != header id {m['id']}")
            out.append(
                Entry(
                    id=m["id"], seq=int(m["seq"]), ts=m["ts"], thread=m["thread"], cycle=int(m["cycle"]),
                    author=m["author"], type=m["type"], prev=m["prev"],
                    body="\n".join(lines[i + 1 : j]), hash=footer["hash"], model=m["model"] or "",
                )
            )
            i = j + 1
        return out, ""

    def entries(self) -> list[Entry]:
        entries, tail = self._parse()
        if tail:
            raise LogIntegrityError(f"{tail} is truncated mid-write")
        return entries

    def audit(self) -> Audit:
        """Structural tampering raises (nothing can be trusted). Per-entry defects are flagged, never silently accepted."""
        entries, tail = self._parse()
        prev = GENESIS
        last_dt: datetime | None = None
        now = datetime.now(timezone.utc)
        audited: list[AuditedEntry] = []
        for n, e in enumerate(entries, start=1):
            if e.seq != n or e.id != f"E{n:04d}":
                raise LogIntegrityError(f"{e.id}: sequence gap or reorder (expected seq {n})")
            if e.prev != prev:
                raise LogIntegrityError(f"{e.id}: prev-hash mismatch (log was edited or truncated)")
            if _hash(e.header, e.body) != e.hash:
                raise LogIntegrityError(f"{e.id}: content hash mismatch (entry was edited)")
            if e.type not in ALLOWED_TYPES.get(e.author, set()):
                raise LogIntegrityError(f"{e.id}: author {e.author} may not write {e.type} (role separation)")
            problems: list[str] = []
            if e.author in AGENT_AUTHORS and e.model in ("", NO_MODEL):
                problems.append("missing model name: agent entries must record the model that produced them")
            dt = parse_ts(e.ts)
            if dt is None:
                problems.append(f"unparseable timestamp {e.ts!r}")
            else:
                if last_dt is not None and dt <= last_dt:
                    problems.append(f"stale timestamp {e.ts}: does not advance past the previous entry")
                if dt > now + MAX_FUTURE_SKEW:
                    problems.append(f"timestamp {e.ts} is in the future")
                last_dt = dt if last_dt is None else max(last_dt, dt)
            absent = missing_sections(e.type, e.body)
            if absent:
                problems.append(f"half-written turn: missing required artifact(s) {', '.join(absent)}")
            audited.append(AuditedEntry(e, tuple(problems)))
            prev = e.hash
        return Audit(audited, tail)

    def verify(self) -> list[Entry]:
        """Fail-close: any structural error, flagged entry or truncated tail raises."""
        audit = self.audit()
        found = audit.problems()
        if found:
            raise LogIntegrityError("; ".join(found))
        return [a.entry for a in audit.entries]

    def verify_git_prefix(self, ref: str = "HEAD") -> None:
        """The committed log must be an exact prefix of the working log (append-only across commits)."""
        shown = subprocess.run(
            ["git", "show", f"{ref}:{self.path.as_posix()}"], capture_output=True, text=True  # pragma: allowlist secret
        )
        if shown.returncode != 0:
            return  # not committed yet at that ref
        current = self.path.read_text(encoding="utf-8") if self.path.exists() else ""
        if not current.startswith(shown.stdout):
            raise LogIntegrityError(f"working log is not an append-only extension of {ref}")

    def append(self, author: str, type_: str, body: str, thread: str, cycle: int, model: str = NO_MODEL) -> Entry:
        if type_ not in ALLOWED_TYPES.get(author, set()):
            raise LogIntegrityError(f"author {author} may not write {type_} entries")
        if re.search(r"^(<<<ENTRY |>>>END )", body, re.M):
            raise LogIntegrityError("entry body contains reserved log markers")
        if author in AGENT_AUTHORS and model in ("", NO_MODEL):
            raise LogIntegrityError(f"{author} entries must name the model that produced them")
        if not model or re.search(r"\s", model):
            raise LogIntegrityError("model must be a non-empty token without whitespace")
        body = body.strip("\n")
        absent = missing_sections(type_, body)
        if absent:
            raise LogIntegrityError(f"{type_} entry rejected at ingestion: missing required artifact(s) {', '.join(absent)}")
        self.path.parent.mkdir(parents=True, exist_ok=True)  # pragma: allowlist secret
        with self.path.open("a+", encoding="utf-8") as fh:
            fcntl.flock(fh, fcntl.LOCK_EX)
            try:
                existing = self.verify()
                prev = existing[-1].hash if existing else GENESIS
                seq = len(existing) + 1
                last_dt = parse_ts(existing[-1].ts) if existing else None
                now = datetime.now(timezone.utc)
                ts = format_ts(max(now, last_dt + timedelta(milliseconds=1)) if last_dt else now)
                draft = Entry(f"E{seq:04d}", seq, ts, thread, cycle, author, type_, prev, body, "", model)
                entry = Entry(**{**draft.__dict__, "hash": _hash(draft.header, body)})
                fh.seek(0, 2)
                fh.write(_render(entry))
                fh.flush()
            finally:
                fcntl.flock(fh, fcntl.LOCK_UN)
        return entry
