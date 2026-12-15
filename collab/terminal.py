"""Terminal view of the Composer 2.5 / Grok 4.7 discussion: live tail, transcript auto-save, interject/pause, single session.

Started by the "Care Scientific Discussion" workspace task. Type a line to interject; /pause, /resume, /status, /quit.
The agents themselves are native Cursor subagents launched from an agent session (see .cursor/commands/care-discussion.md);
this terminal only views the shared log and writes human entries.
"""
from __future__ import annotations

import fcntl
import os
import sys
import threading
import time
from pathlib import Path

from collab import log

LOCK_FILE = Path("collab/.session.lock")
TRANSCRIPT = Path("collab/transcript.txt")
HEADER = "Care Scientific Discussion: Agent A (Composer 2.5) / Agent B (Grok 4.7). Type to interject; /pause /resume /status /quit"


def acquire_lock(path: Path = LOCK_FILE):
    """Return an open, flock-held file, or None when another live session holds it (the OS drops the lock if that process dies)."""
    path.parent.mkdir(parents=True, exist_ok=True)  # pragma: allowlist secret
    fh = path.open("a+")
    try:
        fcntl.flock(fh, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except BlockingIOError:
        fh.seek(0)
        holder = fh.read().strip() or "unknown"
        fh.close()
        print(f"Care Scientific Discussion is already running (pid {holder}); not starting a second session.")
        return None
    fh.seek(0)
    fh.truncate()
    fh.write(str(os.getpid()))
    fh.flush()
    return fh


def save_transcript(log_path: Path = log.DEFAULT_LOG, out: Path = TRANSCRIPT) -> None:
    """Idempotent: always rewritten from the full log, so a reload can never duplicate or lose lines."""
    out.parent.mkdir(parents=True, exist_ok=True)  # pragma: allowlist secret
    tmp = out.with_suffix(".tmp")
    tmp.write_text("\n".join(log.format_entry(e) for e in log.visible(log.read(log_path))), encoding="utf-8")
    tmp.replace(out)


def handle_line(line: str, log_path: Path = log.DEFAULT_LOG, pause_file: Path = log.PAUSE_FILE) -> str:
    """Returns a status message, or 'QUIT'."""
    line = line.strip()
    if not line:
        return ""
    if line == "/quit":
        return "QUIT"
    if line == "/status":
        return "PAUSED" if log.paused(pause_file) else "running"
    if line == "/pause":
        Path(pause_file).touch()
        log.append("human", "[human paused the discussion: agents must not take a turn until /resume]", log_path)
        return "paused"
    if line == "/resume":
        Path(pause_file).unlink(missing_ok=True)  # pragma: allowlist secret
        log.append("human", "[human resumed the discussion]", log_path)
        return "resumed"
    log.append("human", line, log_path)
    return "sent"


def _tail(log_path: Path, seen: int, stop: threading.Event) -> None:
    blocked_shown = False
    while not stop.is_set():
        entries = log.visible(log.read(log_path))
        if not entries and not blocked_shown:
            print(log.BLOCKED_MESSAGE, flush=True)  # pragma: allowlist secret
            blocked_shown = True  # pragma: allowlist secret
        for e in entries[seen:]:
            print("\n" + log.format_entry(e), flush=True)  # pragma: allowlist secret
        if len(entries) > seen:
            save_transcript(log_path)
        seen = len(entries)
        time.sleep(1)


def main() -> int:
    lock = acquire_lock()
    if lock is None:
        return 0
    print(HEADER + "\n")
    save_transcript()
    stop = threading.Event()
    threading.Thread(target=_tail, args=(log.DEFAULT_LOG, 0, stop), daemon=True).start()  # pragma: allowlist secret
    try:
        for line in sys.stdin:
            msg = handle_line(line)
            if msg == "QUIT":
                break
            if msg:
                print(f"[{msg}]", flush=True)  # pragma: allowlist secret
    except KeyboardInterrupt:
        pass
    stop.set()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
