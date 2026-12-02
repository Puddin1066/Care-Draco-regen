"""Record a human entry. Shared by the CLI and the live view so there is one write path."""
from __future__ import annotations

from collab.log import DiscussionLog, Entry
from collab.protocol import HUMAN, HUMAN_ENTRY
from collab.thread import derive_state

MAX_TEXT = 4000


def record_human(log: DiscussionLog, text: str, closes_thread: bool = False, guidance: str | None = None) -> Entry:  # pragma: allowlist secret
    text = text.strip()
    if not text:
        raise ValueError("empty human entry")
    if len(text) > MAX_TEXT:
        raise ValueError(f"human entry longer than {MAX_TEXT} characters")
    state = derive_state(log.verify())
    if not state.thread:
        raise ValueError("no thread open; run `python -m collab.loop start` first")
    body = (
        f"## decision\ncloses_thread: {'yes' if closes_thread else 'no'}\ntext: {text.splitlines()[0]}\n\n"
        f"## guidance\n{guidance if guidance is not None else text}\n"
    )
    return log.append(HUMAN, HUMAN_ENTRY, body, state.thread, state.cycle)
