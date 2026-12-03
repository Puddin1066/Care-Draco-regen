"""Append-only discussion log: one JSON object per line. Agents and the human all write here; the live view reads it."""
from __future__ import annotations

import argparse
import fcntl
import json
import sys
from datetime import datetime, timezone
from pathlib import Path

DEFAULT_LOG = Path("collab/DISCUSSION_LOG.jsonl")
AUTHORS = {"agent_a": "composer-2.5", "agent_b": "grok-4.7-medium", "human": "human"}


def read(path: Path = DEFAULT_LOG) -> list[dict]:
    if not Path(path).exists():
        return []
    return [json.loads(line) for line in Path(path).read_text(encoding="utf-8").splitlines() if line.strip()]


def append(author: str, body: str, path: Path = DEFAULT_LOG, model: str | None = None) -> dict:
    if author not in AUTHORS:
        raise ValueError(f"author must be one of {sorted(AUTHORS)}")
    if not body.strip():
        raise ValueError("empty entry")
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)  # pragma: allowlist secret
    with path.open("a+", encoding="utf-8") as fh:
        fcntl.flock(fh, fcntl.LOCK_EX)
        entry = {
            "n": len(read(path)) + 1,
            "ts": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.%fZ"),
            "author": author,
            "model": model or AUTHORS[author],
            "body": body.strip(),
        }
        fh.seek(0, 2)
        fh.write(json.dumps(entry) + "\n")
    return entry


BLOCKED_MESSAGE = "BLOCKED: no native agent (Composer 2.5 / Grok 4.7) has posted to the thread yet; nothing is shown"


def visible(entries: list[dict]) -> list[dict]:
    """Show the thread only once an agent has actually spoken; before that, nothing (no demo or placeholder content)."""
    return entries if any(e["author"] in ("agent_a", "agent_b") for e in entries) else []


PAUSE_FILE = Path("collab/PAUSE")


def append_checked(author: str, body: str, path: Path = DEFAULT_LOG, root: Path = Path(".")) -> dict:
    """Append, but refuse an agent turn that does not confirm the standing objective once it has been seeded."""
    from collab import protocol

    entries = read(path)
    if protocol.protocol_start(entries) > 1:
        problem = protocol.confirmation_error(author, body, root)
        if problem:
            raise ValueError(f"turn rejected as non-conforming: {problem}")
    return append(author, body, path)


def format_entry(e: dict) -> str:
    return f"--- #{e['n']} {e['ts']} {e['author']} ({e['model']})\n{e['body']}\n"


def paused(pause_file: Path = PAUSE_FILE) -> bool:
    return Path(pause_file).exists()


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(prog="python3 -m collab.log")
    sub = p.add_subparsers(dest="cmd", required=True)  # pragma: allowlist secret
    sub.add_parser("show")
    sub.add_parser("paused", help="exit 0 if the human paused the discussion (agents must not take a turn), else exit 1")
    a = sub.add_parser("append")
    a.add_argument("author", choices=sorted(AUTHORS))
    a.add_argument("--file", help="read the entry body from this file (default: stdin)")
    args = p.parse_args(argv)
    if args.cmd == "show":
        for e in read():
            print(format_entry(e))
        return 0
    if args.cmd == "paused":
        print("PAUSED" if paused() else "running")
        return 0 if paused() else 1
    body = Path(args.file).read_text() if args.file else sys.stdin.read()
    try:
        print(f"appended #{append_checked(args.author, body)['n']}")
    except ValueError as exc:
        print(f"REJECTED: {exc}", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
