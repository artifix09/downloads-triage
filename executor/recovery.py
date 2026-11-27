"""Picking up after a crash.

The write-ahead journal's whole purpose shows up here. An intent is written
before a file moves and an outcome after it, so a process that dies in between
leaves an intent with nothing settling it. That gap is the only evidence left
that something was half-done, and this module reads it.

Reconciling asks the filesystem rather than guessing, and the answer decides:

- the target is there, hashes correctly, and the source is gone — the move
  happened, so the entry it never got is written now.
- the source is still there and the target is not — nothing happened, recorded
  as a failure so the line can be applied again.
- anything else, including a target whose bytes are wrong — recorded as a
  failure and left alone. Two files where there should be one is not something
  to tidy up silently, and tidying up would need a delete.

Then the person chooses. **Finish** reconciles and applies what is left,
skipping the lines already done. **Undo** reconciles and walks the whole run
back, the interrupted operation included, which is the case a naive undo would
quietly leave behind.
"""

from __future__ import annotations

from pathlib import Path

from engine import journal, store
from executor import apply as apply_module
from executor import operations
from executor import undo as undo_module

INTENT_SUFFIX = "_intent"
OUTCOME_SUFFIXES = ("_done", "_failed", "_skipped")

APPLY_DONE_EVENTS = ("move_done", "quarantine_done")

COMPLETED = "completed before the crash"
NEVER_STARTED = "interrupted before the move; nothing happened"


def pending_intents(conn, run_id):
    """Intents with nothing settling them: the half-done operations."""
    rows = journal.entries(conn, run_id)
    pending = []

    for intent in rows:
        if not intent["event"].endswith(INTENT_SUFFIX):
            continue
        operation = intent["event"][: -len(INTENT_SUFFIX)]
        outcomes = tuple(f"{operation}{suffix}" for suffix in OUTCOME_SUFFIXES)

        settled = any(
            row["entry_no"] > intent["entry_no"]
            and row["event"] in outcomes
            and row["path_before"] == intent["path_before"]
            and row["path_after"] == intent["path_after"]
            for row in rows
        )
        if not settled:
            pending.append(intent)

    return pending


def _settle(conn, run_id, intent, operation, event, verdict):
    journal.append(
        conn,
        run_id,
        actor="executor",
        event="crash_reconciled",
        path_before=intent["path_before"],
        path_after=intent["path_after"],
        file_hash=intent["file_hash"],
        approval_id=intent["approval_id"],
        input_=intent["input"],
        output_=f"entry {intent['entry_no']}: {verdict}",
    )
    journal.append(
        conn,
        run_id,
        actor="executor",
        event=event,
        path_before=intent["path_before"],
        path_after=intent["path_after"],
        file_hash=intent["file_hash"],
        approval_id=intent["approval_id"],
        input_=intent["input"],
        output_=f"reconciled after a crash: {verdict}",
    )


def reconcile(conn, run_id):
    """Settle every pending intent against what is actually on the disk."""
    settled = []

    for intent in pending_intents(conn, run_id):
        operation = intent["event"][: -len(INTENT_SUFFIX)]
        source = Path(intent["path_before"])
        target = Path(intent["path_after"])

        if target.is_file() and not source.exists():
            actual = operations.sha256_of_file(target)
            if intent["file_hash"] is not None and actual != intent["file_hash"]:
                verdict = (
                    "the target is there but does not hash to what the intent"
                    " recorded, so it is not trusted"
                )
                event = f"{operation}_failed"
            else:
                verdict = COMPLETED
                event = f"{operation}_done"
                if operation == operations.QUARANTINE:
                    store.record_quarantine(
                        conn,
                        run_id,
                        original_path=source,
                        quarantined_path=target,
                        sha256=actual,
                    )
        elif source.exists() and not target.exists():
            verdict = NEVER_STARTED
            event = f"{operation}_failed"
        elif source.exists() and target.exists():
            verdict = (
                "both paths exist, so this is not a move that half happened;"
                " left alone, because tidying up would need a delete"
            )
            event = f"{operation}_failed"
        else:
            verdict = "neither path exists; the file cannot be accounted for"
            event = f"{operation}_failed"

        _settle(conn, run_id, intent, operation, event, verdict)
        settled.append(
            {
                "entry_no": intent["entry_no"],
                "file_id": intent["input"],
                "operation": operation,
                "verdict": verdict,
                "event": event,
            }
        )

    return settled


# How an apply ends in the journal, one way or another.
APPLY_ENDED = ("apply_finished", "run_halted", "run_stopped", undo_module.UNDO_FINISHED)


def unfinished_apply(conn, run_id):
    """True if the run's last apply started and nothing ever ended it: the
    process died during the apply (docs/03: the person chooses Finish or
    Undo). A crash between two files leaves no pending intent, so pending
    intents alone would miss it; this reads the apply's own markers."""
    rows = journal.entries(conn, run_id)
    starts = [row["entry_no"] for row in rows if row["event"] == "apply_started"]
    if not starts:
        return False
    return not any(row["entry_no"] > starts[-1] and row["event"] in APPLY_ENDED
                   for row in rows)


def done_file_ids(conn, run_id):
    """The plan lines that have already been carried out."""
    return {
        row["input"]
        for row in journal.entries(conn, run_id)
        if row["event"] in APPLY_DONE_EVENTS and row["input"]
    }


def finish(conn, run_id, plan_id, root):
    """Reconcile, then apply what is left of the plan."""
    reconcile(conn, run_id)
    return apply_module.apply_plan(
        conn, run_id, plan_id, root, skip_file_ids=done_file_ids(conn, run_id)
    )


def undo(conn, run_id, root):
    """Reconcile, then walk the whole run back."""
    reconcile(conn, run_id)
    return undo_module.undo_run(conn, run_id, root)
