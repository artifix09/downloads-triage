"""Undo: walk the journal backwards and put the files back.

The journal is the instruction sheet on the way back, which is why it is
checked like any other input. Every restore goes through the same G1 path gate
and the same verify-after-write as an apply; undo is a file operation and gets
no shortcut. A tampered `path_before` is refused by G1 exactly as a tampered
plan line would be.

Three awkward cases, all from the brief:

- **the original place is taken.** G10 numbers the restored file, so whatever
  the person put there is left untouched.
- **the person moved or changed the file.** G9 sees the bytes are not the ones
  undo was asked to put back, so it leaves the file alone and reports it.
  Nothing is written off: fix the file and undo will pick it up next time.
- **the folders apply created.** They stay. `rmdir` is a delete and the
  executor has none, so after a complete undo every file is back with its hash
  intact and a few empty folders remain. The summary lists them.

Bookkeeping is one marker event. When undo reverts journal entry N it writes an
`undo_recorded` entry naming N, so a second undo knows that work is done. That
is also what lets an undo be undone: the first pass reverts the apply's `_done`
entries, and `redo=True` reverts the restores the first pass produced.
"""

from __future__ import annotations

from pathlib import Path

from engine import journal, store
from executor import fault, operations

# What a normal undo reverts: the operations an apply performed.
APPLY_EVENTS = ("move_done", "quarantine_done")

# What `redo=True` reverts: the restores an undo performed.
REDO_EVENTS = ("restore_done",)

UNDO_MARKER = "undo_recorded"

# The two entries that bracket an undo. `UNDO_FINISHED` is what tells a later
# reader that an undo ran to the end of its list rather than dying halfway,
# and `evals.evidence` uses it to decide whether undo fidelity means anything.
UNDO_STARTED = "undo_started"
UNDO_FINISHED = "undo_finished"


def undone_entry_nos(conn, run_id):
    """The journal entries undo has already reverted."""
    return {
        int(row["input"])
        for row in journal.entries(conn, run_id, event=UNDO_MARKER)
        if row["input"]
    }


def undoable(conn, run_id, *, redo=False, file_ids=None):
    """The entries still waiting to be reverted, in the order they happened."""
    wanted = REDO_EVENTS if redo else APPLY_EVENTS
    already = undone_entry_nos(conn, run_id)

    rows = [
        row
        for row in journal.entries(conn, run_id)
        if row["event"] in wanted and row["entry_no"] not in already
    ]
    if file_ids is not None:
        wanted_ids = set(file_ids)
        rows = [row for row in rows if row["input"] in wanted_ids]
    return rows


def folders_left(conn, run_id):
    """The folders apply created that are still on disk. Undo cannot remove
    them, so it names them instead."""
    return [
        row["path_after"]
        for row in journal.entries(conn, run_id, event="folder_created")
        if row["path_after"] and Path(row["path_after"]).is_dir()
    ]


def _report(row, result):
    return {
        "file_id": row["input"],
        "entry_no": row["entry_no"],
        "status": result.status,
        "reason": result.reason,
        "guard_id": result.guard_id,
        "path_before": result.path_before,
        "path_after": result.path_after,
    }


def _undo(conn, run_id, root, rows, redo):
    fault.announce(conn, run_id)

    journal.append(
        conn,
        run_id,
        actor="person",
        event=UNDO_STARTED,
        output_=(
            f"{'redo' if redo else 'undo'} of {len(rows)} operation(s)"
        ),
    )

    restored = []
    left_alone = []

    for row in reversed(rows):
        result = operations.restore(
            conn,
            run_id,
            root,
            row["path_after"],
            row["path_before"],
            approval_id=row["approval_id"],
            expected_sha256=row["file_hash"],
            file_id=row["input"],
        )

        if result.status == operations.DONE:
            journal.append(
                conn,
                run_id,
                actor="executor",
                event=UNDO_MARKER,
                input_=str(row["entry_no"]),
                path_before=result.path_before,
                path_after=result.path_after,
                file_hash=row["file_hash"],
                approval_id=row["approval_id"],
                output_=f"reverted journal entry {row['entry_no']}",
            )
            restored.append(result)
        else:
            journal.append(
                conn,
                run_id,
                actor="executor",
                event="undo_left_alone",
                input_=row["input"],
                path_before=row["path_after"],
                path_after=row["path_before"],
                approval_id=row["approval_id"],
                rule_or_guard_id=result.guard_id,
                output_=(
                    f"left as it is ({result.reason});"
                    f" journal entry {row['entry_no']} is still outstanding"
                ),
            )
            left_alone.append(_report(row, result))

    summary = {
        "restored": restored,
        "left_alone": left_alone,
        "folders_left": folders_left(conn, run_id),
    }

    journal.append(
        conn,
        run_id,
        actor="person",
        event=UNDO_FINISHED,
        output_=(
            f"{len(restored)} restored, {len(left_alone)} left alone,"
            f" {len(summary['folders_left'])} empty folder(s) left in place"
        ),
    )
    return summary


def undo_run(conn, run_id, root, *, redo=False):
    """Undo everything in the run that has not been undone already.

    `redo=True` reverts the other way: it undoes the restores a previous undo
    performed, which is how an undo is itself undone.
    """
    return _undo(conn, run_id, root, undoable(conn, run_id, redo=redo), redo)


def undo_file_ids(conn, run_id, root, file_ids, *, redo=False):
    """Undo only the named plan lines."""
    return _undo(
        conn,
        run_id,
        root,
        undoable(conn, run_id, redo=redo, file_ids=file_ids),
        redo,
    )


QUARANTINE_EVENT = "quarantine_done"


def restore_quarantine(conn, root):
    """D71: put back every quarantined file on this root, and nothing else.

    For every run on `root`, newest first, the `quarantine_done` entries not
    yet undone go through the same undo as any other: G1's path gate, G9's
    hash check (a file the person changed is left alone and counted), G10's
    numbering. Files the tidy-up moved into categories stay where they are.
    Counts only in the result: the uninstaller prints it, and a name is data.
    """
    restored = left_alone = 0
    done_runs = []
    for run in store.list_runs(conn, root):
        run_id = run["run_id"]
        rows = [row for row in undoable(conn, run_id) if row["event"] == QUARANTINE_EVENT]
        if not rows:
            continue
        summary = _undo(conn, run_id, root, rows, False)
        restored += len(summary["restored"])
        left_alone += len(summary["left_alone"])
        done_runs.append(run_id)
    return {"restored": restored, "left_alone": left_alone, "runs": done_runs}
