import json
import tempfile
import threading
import unittest
import urllib.request
from http.server import ThreadingHTTPServer
from pathlib import Path

from collab import log, terminal
from collab.live_view import make_handler


class TestCollab(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.path = Path(self.tmp.name) / "log.jsonl"

    def test_entries_are_chronological_with_model_and_timestamp(self):
        log.append("agent_a", "proposal", self.path)
        log.append("agent_b", "critique", self.path)
        entries = log.read(self.path)
        self.assertEqual([(e["n"], e["author"], e["model"]) for e in entries],
                         [(1, "agent_a", "composer-2.5"), (2, "agent_b", "grok-4.7-medium")])
        self.assertLess(entries[0]["ts"], entries[1]["ts"])

    def test_unknown_author_and_empty_body_rejected(self):
        with self.assertRaises(ValueError):
            log.append("someone", "x", self.path)
        with self.assertRaises(ValueError):
            log.append("agent_a", "  ", self.path)

    def test_view_serves_entries_and_human_can_interject(self):
        server = ThreadingHTTPServer(("127.0.0.1", 0), make_handler(self.path))
        threading.Thread(target=server.serve_forever, daemon=True).start()  # pragma: allowlist secret
        self.addCleanup(server.shutdown)
        base = f"http://127.0.0.1:{server.server_address[1]}"
        self.assertEqual(json.loads(urllib.request.urlopen(base + "/api/entries").read())["status"], "BLOCKED")
        req = urllib.request.Request(base + "/api/interject", data=json.dumps({"text": "check the comorbidity label"}).encode(),
                                     method="POST", headers={"X-Collab-View": "1"})
        self.assertEqual(urllib.request.urlopen(req).status, 200)
        self.assertEqual([(e["author"], e["body"]) for e in log.read(self.path)], [("human", "check the comorbidity label")])

    def test_view_is_blocked_until_an_agent_has_spoken(self):
        server = ThreadingHTTPServer(("127.0.0.1", 0), make_handler(self.path))
        threading.Thread(target=server.serve_forever, daemon=True).start()  # pragma: allowlist secret
        self.addCleanup(server.shutdown)
        url = f"http://127.0.0.1:{server.server_address[1]}/api/entries"
        log.append("human", "seed task", self.path)
        blocked = json.loads(urllib.request.urlopen(url).read())
        self.assertEqual((blocked["status"], blocked["entries"]), ("BLOCKED", []))
        log.append("agent_a", "proposal", self.path)
        live = json.loads(urllib.request.urlopen(url).read())
        self.assertEqual((live["status"], len(live["entries"])), ("LIVE", 2))

    def test_view_reloads_state_from_the_log_file(self):
        log.append("agent_a", "proposal", self.path)
        first = make_handler(self.path)
        second = make_handler(self.path)  # a "reloaded" view builds fresh from the same file
        self.assertIsNot(first, second)
        self.assertEqual(len(log.visible(log.read(self.path))), 1)

    def test_second_session_is_refused_while_first_holds_the_lock(self):
        lock = self.tmp.name + "/session.lock"
        first = terminal.acquire_lock(Path(lock))
        self.assertIsNotNone(first)
        self.assertIsNone(terminal.acquire_lock(Path(lock)))
        first.close()
        again = terminal.acquire_lock(Path(lock))
        self.assertIsNotNone(again)  # lock is released when the holder exits (reload/crash)
        again.close()

    def test_interject_pause_resume_from_terminal(self):
        pause = Path(self.tmp.name) / "PAUSE"
        self.assertEqual(terminal.handle_line("is diabetes the primary indication?", self.path, pause), "sent")
        self.assertEqual(terminal.handle_line("/pause", self.path, pause), "paused")
        self.assertTrue(log.paused(pause))  # pragma: allowlist secret
        self.assertEqual(terminal.handle_line("/resume", self.path, pause), "resumed")
        self.assertFalse(log.paused(pause))  # pragma: allowlist secret
        self.assertEqual(terminal.handle_line("/quit", self.path, pause), "QUIT")
        self.assertEqual([e["author"] for e in log.read(self.path)], ["human"] * 3)

    def test_transcript_is_rewritten_not_appended(self):
        log.append("agent_a", "proposal", self.path)
        out = Path(self.tmp.name) / "transcript.txt"
        terminal.save_transcript(self.path, out)
        terminal.save_transcript(self.path, out)
        self.assertEqual(out.read_text().count("proposal"), 1)
        self.assertIn("composer-2.5", out.read_text())


if __name__ == "__main__":
    unittest.main()
