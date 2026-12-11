"""The Stop button (M7 B.2).

A `StopFlag` is what the graph, the classify step and the executor ask
("should I stop?"). The API presses it; it never writes the journal itself,
because a run's journal has one writer at a time (the worker running the run)
and its hash chain depends on that. Whoever acts on the flag journals the
request and the stop, one after the other: `stop_requested` by the person,
with the time the button was pressed, then `run_stopped`.
"""

from __future__ import annotations

import threading

from engine import journal, store

STOP_REQUESTED = "stop_requested"


class StopFlag:
    def __init__(self):
        self._event = threading.Event()
        self.pressed_at = None

    def press(self):
        if not self._event.is_set():
            self.pressed_at = store.now()
            self._event.set()

    def __call__(self):
        return self._event.is_set()


def journal_request(conn, run_id, should_stop):
    """The person's press, journaled by the code that acts on it."""
    pressed_at = getattr(should_stop, "pressed_at", None)
    journal.append(
        conn, run_id, actor="person", event=STOP_REQUESTED,
        output_="the person pressed Stop" + (f" at {pressed_at}" if pressed_at else ""),
    )
