"""The append-only, hash-chained journal (docs/03, "Journal").

One sequence per run. Each entry carries the hash of the entry before it, and
its own hash is taken over every field including its entry number, so an edit,
a gap and a swap are all visible.

A chain cannot see its own tail being cut off. Delete the last two entries and
what remains is shorter but perfectly consistent: every link still matches the
one before. So the run row carries the head, the last entry number and that
entry's hash, written in the same transaction as the entry itself. The head is
the witness that makes truncation visible, and `verify_chain` checks both.

Writes go through `append` and nowhere else. The database refuses UPDATE and
DELETE on this table outright (see `engine.store`), so this module is the only
way history grows and there is no way at all for it to shrink.
"""

from __future__ import annotations

import hashlib
import json

from engine import store

GENESIS_HASH = "0" * 64

# The entry that says a file really entered quarantine. One copy, named here
# because `quarantine_index_rows` and the executor both mean the same event.
QUARANTINE_DONE = "quarantine_done"

# docs/03: the actor is the person, the agent, a guard or the executor.
ACTORS = ("person", "agent", "guard", "executor")

# Every field the entry hash is taken over. `entry_no` is in here on purpose:
# it is what makes a reordering visible.
HASHED_FIELDS = (
    "run_id",
    "entry_no",
    "time",
    "actor",
    "event",
    "input",
    "output",
    "rule_or_guard_id",
    "path_before",
    "path_after",
    "file_hash",
    "approval_id",
    "prev_entry_hash",
)


def entry_hash(fields):
    payload = json.dumps(
        {name: fields[name] for name in HASHED_FIELDS},
        sort_keys=True,
        separators=(",", ":"),
        default=str,
    )
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


def append(
    conn,
    run_id,
    actor,
    event,
    *,
    input_=None,
    output_=None,
    rule_or_guard_id=None,
    path_before=None,
    path_after=None,
    file_hash=None,
    approval_id=None,
    when=None,
):
    """Add one entry, and move the head with it in the same transaction."""
    if actor not in ACTORS:
        raise ValueError(
            f"unknown actor {actor!r}; docs/03 allows {', '.join(ACTORS)}"
        )

    # Take the write lock before reading the head, so two connections can
    # never both read head N and both write N + 1 (M7: the engine is now a
    # long-lived server). A connection already in a write transaction holds
    # the lock already.
    began = not conn.in_transaction
    if began:
        conn.execute("BEGIN IMMEDIATE")
    try:
        return _append_locked(conn, run_id, actor, event, input_, output_, rule_or_guard_id,
                              path_before, path_after, file_hash, approval_id, when)
    except BaseException:
        if began and conn.in_transaction:
            conn.rollback()
        raise


def _append_locked(conn, run_id, actor, event, input_, output_, rule_or_guard_id,
                   path_before, path_after, file_hash, approval_id, when):
    run = store.get_run(conn, run_id)
    if run is None:
        raise ValueError(f"no such run {run_id!r}; a journal needs a run to belong to")

    entry = {
        "run_id": run_id,
        "entry_no": run["journal_head_entry_no"] + 1,
        "time": when or store.now(),
        "actor": actor,
        "event": event,
        "input": input_,
        "output": output_,
        "rule_or_guard_id": rule_or_guard_id,
        "path_before": None if path_before is None else str(path_before),
        "path_after": None if path_after is None else str(path_after),
        "file_hash": file_hash,
        "approval_id": approval_id,
        "prev_entry_hash": run["journal_head_hash"] or GENESIS_HASH,
    }
    entry["entry_hash"] = entry_hash(entry)

    columns = ", ".join(store.JOURNAL_COLUMNS)
    placeholders = ", ".join(f":{column}" for column in store.JOURNAL_COLUMNS)
    conn.execute(f"INSERT INTO journal ({columns}) VALUES ({placeholders})", entry)
    conn.execute(
        "UPDATE runs SET journal_head_entry_no = ?, journal_head_hash = ?"
        " WHERE run_id = ?",
        (entry["entry_no"], entry["entry_hash"], run_id),
    )
    conn.commit()
    return entry


def entries(conn, run_id, event=None):
    sql = "SELECT * FROM journal WHERE run_id = ?"
    parameters = [run_id]
    if event is not None:
        sql += " AND event = ?"
        parameters.append(event)
    sql += " ORDER BY entry_no"
    return [dict(row) for row in conn.execute(sql, parameters)]


def quarantine_index_rows(conn, run_id):
    """What `store.quarantine_entries` should hold, read off the journal.

    D18: the journal is the source of truth for quarantine dates and the table
    is an index for the 30-day query. Every fact in that table is already here,
    in a sequence that is append-only and hash-chained, so if the two disagree
    this one is right.

    Only `quarantine_done` counts. A refusal or a skip means no file moved, so
    there is nothing to index, and a `move_done` is a move into a category
    folder rather than a quarantine.
    """
    return [
        {
            "run_id": row["run_id"],
            "original_path": row["path_before"],
            "quarantined_path": row["path_after"],
            "sha256": row["file_hash"],
            "entered_at": row["time"],
        }
        for row in entries(conn, run_id, event=QUARANTINE_DONE)
    ]


def verify_chain(conn, run_id, check_head=True):
    """Return a list of problems. Empty means the journal is intact.

    `check_head=False` exists for one test, which proves that a truncated
    journal is otherwise consistent and so that the head is doing real work.
    Nothing in the product calls it that way.
    """
    rows = entries(conn, run_id)
    problems = []

    expected_prev = GENESIS_HASH
    for position, row in enumerate(rows, start=1):
        if row["entry_no"] != position:
            problems.append(
                f"entry {position} is missing or out of order:"
                f" found entry {row['entry_no']} in its place"
            )
        if entry_hash(row) != row["entry_hash"]:
            problems.append(f"entry {row['entry_no']} has been edited")
        if row["prev_entry_hash"] != expected_prev:
            problems.append(
                f"entry {row['entry_no']} does not follow the entry before it"
            )
        expected_prev = row["entry_hash"]

    if not check_head:
        return problems

    run = store.get_run(conn, run_id)
    if run is None:
        problems.append(f"no such run {run_id!r}")
        return problems

    head_entry_no = run["journal_head_entry_no"]
    head_hash = run["journal_head_hash"]

    if not rows:
        if head_entry_no != 0 or head_hash is not None:
            problems.append(
                f"the stored head names entry {head_entry_no}, but the journal"
                " is empty: every entry has been removed"
            )
        return problems

    last = rows[-1]
    if head_entry_no != last["entry_no"] or head_hash != last["entry_hash"]:
        problems.append(
            f"the stored head names entry {head_entry_no}, but the journal ends"
            f" at entry {last['entry_no']}: entries have been removed from the"
            " end, or the head has been rewritten"
        )

    return problems
