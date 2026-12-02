"""Minimal live view: chronological log panel plus an interjection box. No styling, no extras.

    python -m collab.live_view [--port 8765]     then open http://127.0.0.1:8765
"""
from __future__ import annotations

import argparse
import json
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from collab.human import record_human
from collab.log import AGENT_AUTHORS, DEFAULT_LOG, DiscussionLog, LogIntegrityError

INDEX = Path(__file__).parent / "view" / "index.html"


def is_real_agent_entry(e) -> bool:
    return e.author in AGENT_AUTHORS and not e.model.lower().startswith("mock")


def _blocked(log: DiscussionLog, reason: str) -> dict:
    return {"status": "BLOCKED", "reason": reason, "problems": [], "path": log.path.as_posix(), "entries": []}


def entries_payload(log: DiscussionLog) -> dict:
    """Fail-close: BLOCKED (no content) if no valid real agent turn exists or the log is tampered; INVALID if any entry
    is flagged. Flagged entries are rendered as placeholders without their body."""
    try:
        audit = log.audit()
    except LogIntegrityError as exc:
        return _blocked(log, f"log integrity check failed: {exc}")
    if not any(a.valid and is_real_agent_entry(a.entry) for a in audit.entries):
        payload = _blocked(log, "no real agent run is recorded in the log yet (no valid WORK/REVIEW entry from agent_a or agent_b with a real model)")
        payload["problems"] = audit.problems()
        if payload["problems"]:
            payload["status"], payload["reason"] = "INVALID", "log contains invalid entries and no valid real agent turn"
        return payload
    rows = []
    for a in sorted(audit.entries, key=lambda x: x.entry.seq):
        e = a.entry
        if not a.valid:
            rows.append({"id": e.id, "seq": e.seq, "ts": e.ts, "author": e.author, "type": e.type, "invalid": True, "problems": list(a.problems)})  # pragma: allowlist secret
        elif e.author not in AGENT_AUTHORS or is_real_agent_entry(e):
            rows.append({"id": e.id, "seq": e.seq, "ts": e.ts, "thread": e.thread, "cycle": e.cycle, "author": e.author,
                         "type": e.type, "model": e.model or "n/a", "body": e.body, "invalid": False})
    problems = audit.problems()
    return {
        "status": "INVALID" if problems else "LIVE",
        "reason": "one or more entries are invalid or truncated; their content is not shown" if problems else "",
        "problems": problems,
        "path": log.path.as_posix(),
        "integrity": "ok",
        "entries": rows,
    }


def make_handler(log: DiscussionLog):
    class Handler(BaseHTTPRequestHandler):
        def _send(self, code: int, body: bytes, ctype: str = "application/json") -> None:
            self.send_response(code)
            self.send_header("Content-Type", ctype)
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def do_GET(self):
            if self.path == "/api/entries":
                self._send(200, json.dumps(entries_payload(log)).encode())
            elif self.path in ("/", "/index.html"):
                self._send(200, INDEX.read_bytes(), "text/html; charset=utf-8")
            else:
                self._send(404, b"{}")

        def do_POST(self):
            if self.path != "/api/interject" or self.headers.get("X-Collab-View") != "1":
                return self._send(403, b'{"error":"forbidden"}')
            try:
                text = json.loads(self.rfile.read(int(self.headers.get("Content-Length", 0))))["text"]
                entry = record_human(log, text)
            except (ValueError, KeyError, LogIntegrityError) as exc:
                return self._send(400, json.dumps({"error": str(exc)}).encode())
            self._send(200, json.dumps({"id": entry.id}).encode())

        def log_message(self, *args):
            pass

    return Handler


def main() -> None:
    p = argparse.ArgumentParser()
    p.add_argument("--port", type=int, default=8765)
    p.add_argument("--log", default=str(DEFAULT_LOG))
    a = p.parse_args()
    server = ThreadingHTTPServer(("127.0.0.1", a.port), make_handler(DiscussionLog(a.log)))
    print(f"live view on http://127.0.0.1:{a.port}  (log: {a.log})")
    server.serve_forever()


if __name__ == "__main__":
    main()
