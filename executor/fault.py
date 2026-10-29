"""Fault injection, for the crash and disk-full tests (M2 brief, items 8 and 9).

This is the only test-only code in `executor/`, and it does nothing at all
unless one of its environment variables is set. Two things keep it honest:

- `armed()` returns None with no variable set, and a test proves it.
- when a switch *is* set, the run's first journal entry says so. An injected
  fault that acted silently would make every journal suspect, because a reader
  could never tell a simulated failure from a real one.

The crash switch really does kill the process, with `os._exit`, which skips
every cleanup handler and buffered write. That is the point: the test has to
prove the journal survived a death the program had no chance to tidy up after,
not that an exception handler ran.
"""

from __future__ import annotations

import errno
import os

EXIT_AFTER = "TRIAGE_FAULT_EXIT_AFTER"
DISK_FULL_AFTER = "TRIAGE_FAULT_DISK_FULL_AFTER"
SWITCHES = (EXIT_AFTER, DISK_FULL_AFTER)

# Distinctive, so the crash test can tell a killed executor from a crashed one.
EXIT_CODE = 70


class DiskFull(OSError):
    """The simulated disk-full halt. docs/03: halt and offer Undo."""


def armed():
    """The switch in force, or None. Nothing is injected without one."""
    for switch in SWITCHES:
        raw = os.environ.get(switch)
        if raw not in (None, ""):
            return {"switch": switch, "after": int(raw)}
    return None


def describe():
    state = armed()
    if state is None:
        return None
    return f"fault injection active: {state['switch']} after {state['after']}"


def before_operation(completed):
    """Raise instead of writing, once enough operations have gone through."""
    state = armed()
    if state is None or state["switch"] != DISK_FULL_AFTER:
        return
    if completed >= state["after"]:
        raise DiskFull(errno.ENOSPC, "simulated disk full (fault injection)")


def after_operation(completed):
    """Die, once enough operations have gone through."""
    state = armed()
    if state is None or state["switch"] != EXIT_AFTER:
        return
    if completed >= state["after"]:
        os._exit(EXIT_CODE)
