"""Minimal live view: chronological discussion + a text box for the human to jump in.
Run: python3 -m collab.live_view  ->  http://<host>:8765
"""
from __future__ import annotations

import argparse
import json
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from collab import log

INDEX = Path(__file__).parent / "view" / "index.html"


def make_handler(path: Path):
    class Handler(BaseHTTPRequestHandler):
        def _send(self, code: int, body: bytes, ctype: str = "application/json"):
            self.send_response(code)
            self.send_header("Content-Type", ctype)
            self.end_headers()
            self.wfile.write(body)

        def do_GET(self):
            if self.path == "/api/entries":
                entries = log.visible(log.read(path))
                status = "LIVE" if entries else "BLOCKED"
                self._send(200, json.dumps({"status": status, "message": "" if entries else log.BLOCKED_MESSAGE, "entries": entries}).encode())
            elif self.path == "/":
                self._send(200, INDEX.read_bytes(), "text/html; charset=utf-8")
            else:
                self._send(404, b"{}")

        def do_POST(self):
            if self.path != "/api/interject" or self.headers.get("X-Collab-View") != "1":
                return self._send(403, b'{"error": "forbidden"}')
            text = json.loads(self.rfile.read(int(self.headers.get("Content-Length", 0))) or b"{}").get("text", "")
            if not text.strip():
                return self._send(400, b'{"error": "empty"}')
            self._send(200, json.dumps(log.append("human", text, path)).encode())

        def log_message(self, *args):
            pass

    return Handler


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--log", default=str(log.DEFAULT_LOG))
    p.add_argument("--host", default="127.0.0.1")
    p.add_argument("--port", type=int, default=8765)
    a = p.parse_args()
    try:
        server = ThreadingHTTPServer((a.host, a.port), make_handler(Path(a.log)))
    except OSError:
        print(f"live view already running on port {a.port}; not starting a second one")
        return
    server.serve_forever()


if __name__ == "__main__":
    main()
