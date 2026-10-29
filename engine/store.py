"""The SQLite store: runs, plans, plan lines, approvals, the journal.

Standard library only (M2 brief, dependencies). The data folder is always an
argument. Production will put it under the per-user application data folder,
but no code path here reaches for one: a store that can find its own location
is a store that can find a real user's files.

Two things about the schema are worth saying out loud.

**The journal is append-only in the database**, not by convention. Two triggers
refuse every UPDATE and DELETE, so a bug cannot quietly rewrite history and the
only way past them is to drop them, which a test does on purpose.

**The approval digest covers every column of a plan line**, not only the fields
the model produced. The executor acts on `source_relpath`, `target_relpath`,
`expected_sha256` and `expected_size`, which the harness resolves rather than
the model; an approval that left them out would let the destination be
rewritten after the person had approved the plan. The reason, rule id and
confidence are covered too, because those are what the person read before
approving.
"""

from __future__ import annotations

import hashlib
import json
import sqlite3
from datetime import datetime, timezone
from pathlib import Path

DB_NAME = "triage.sqlite"

# Every column of a plan line is covered by the approval digest. See the
# module docstring for why the harness-resolved ones matter most.
APPROVED_COLUMNS = (
    "line_no",
    "file_id",
    "action",
    "category",
    "new_name",
    "reason",
    "rule_id",
    "confidence",
    "source_relpath",
    "target_relpath",
    "expected_sha256",
    "expected_size",
)

PLAN_LINE_COLUMNS = ("plan_id",) + APPROVED_COLUMNS

JOURNAL_COLUMNS = (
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
    "entry_hash",
)

SCHEMA = """
CREATE TABLE IF NOT EXISTS runs (
    run_id                TEXT PRIMARY KEY,
    root                  TEXT NOT NULL,
    started_at            TEXT NOT NULL,
    finished_at           TEXT,
    status                TEXT NOT NULL DEFAULT 'started',
    journal_head_entry_no INTEGER NOT NULL DEFAULT 0,
    journal_head_hash     TEXT
);

CREATE TABLE IF NOT EXISTS plans (
    plan_id        TEXT PRIMARY KEY,
    run_id         TEXT NOT NULL REFERENCES runs(run_id),
    created_at     TEXT NOT NULL,
    rename_enabled INTEGER NOT NULL DEFAULT 0
);

CREATE TABLE IF NOT EXISTS plan_lines (
    plan_id         TEXT NOT NULL REFERENCES plans(plan_id),
    line_no         INTEGER NOT NULL,
    file_id         TEXT NOT NULL,
    action          TEXT NOT NULL,
    category        TEXT NOT NULL,
    new_name        TEXT,
    reason          TEXT NOT NULL,
    rule_id         TEXT NOT NULL,
    confidence      REAL NOT NULL,
    source_relpath  TEXT NOT NULL,
    target_relpath  TEXT,
    expected_sha256 TEXT,
    expected_size   INTEGER,
    PRIMARY KEY (plan_id, line_no)
);

CREATE TABLE IF NOT EXISTS approvals (
    approval_id       TEXT PRIMARY KEY,
    plan_id           TEXT NOT NULL REFERENCES plans(plan_id),
    approved_at       TEXT NOT NULL,
    approved_by       TEXT NOT NULL,
    plan_lines_sha256 TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS journal (
    run_id           TEXT NOT NULL REFERENCES runs(run_id),
    entry_no         INTEGER NOT NULL,
    time             TEXT NOT NULL,
    actor            TEXT NOT NULL,
    event            TEXT NOT NULL,
    input            TEXT,
    output           TEXT,
    rule_or_guard_id TEXT,
    path_before      TEXT,
    path_after       TEXT,
    file_hash        TEXT,
    approval_id      TEXT,
    prev_entry_hash  TEXT NOT NULL,
    entry_hash       TEXT NOT NULL,
    PRIMARY KEY (run_id, entry_no)
);

CREATE TRIGGER IF NOT EXISTS journal_is_append_only_update
BEFORE UPDATE ON journal
BEGIN
    SELECT RAISE(ABORT, 'the journal is append-only');
END;

CREATE TRIGGER IF NOT EXISTS journal_is_append_only_delete
BEFORE DELETE ON journal
BEGIN
    SELECT RAISE(ABORT, 'the journal is append-only');
END;

CREATE TABLE IF NOT EXISTS quarantine_entries (
    run_id           TEXT NOT NULL REFERENCES runs(run_id),
    original_path    TEXT NOT NULL,
    quarantined_path TEXT NOT NULL,
    sha256           TEXT,
    entered_at       TEXT NOT NULL,
    PRIMARY KEY (run_id, quarantined_path)
);
"""


def now():
    return datetime.now(timezone.utc).isoformat(timespec="microseconds")


def connect(data_dir):
    """Open the store in the folder it is given, creating it if need be.

    WAL and a full sync on commit, so a committed entry survives the abrupt
    death the crash test arranges. Anything less and the journal could promise
    what the disk never took.
    """
    folder = Path(data_dir)
    folder.mkdir(parents=True, exist_ok=True)

    conn = sqlite3.connect(str(folder / DB_NAME))
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode = WAL")
    conn.execute("PRAGMA synchronous = FULL")
    conn.execute("PRAGMA foreign_keys = ON")
    conn.executescript(SCHEMA)
    conn.commit()
    return conn


def _one(conn, sql, parameters):
    row = conn.execute(sql, parameters).fetchone()
    return dict(row) if row is not None else None


def _many(conn, sql, parameters):
    return [dict(row) for row in conn.execute(sql, parameters)]


# Runs.


def create_run(conn, run_id, root, started_at=None):
    conn.execute(
        "INSERT INTO runs (run_id, root, started_at) VALUES (?, ?, ?)",
        (run_id, str(root), started_at or now()),
    )
    conn.commit()


def get_run(conn, run_id):
    return _one(conn, "SELECT * FROM runs WHERE run_id = ?", (run_id,))


def set_run_status(conn, run_id, status, finished_at=None):
    conn.execute(
        "UPDATE runs SET status = ?, finished_at = ? WHERE run_id = ?",
        (status, finished_at, run_id),
    )
    conn.commit()


# Plans.


def create_plan(conn, plan_id, run_id, rename_enabled=False, created_at=None):
    conn.execute(
        "INSERT INTO plans (plan_id, run_id, created_at, rename_enabled)"
        " VALUES (?, ?, ?, ?)",
        (plan_id, run_id, created_at or now(), int(bool(rename_enabled))),
    )
    conn.commit()


def get_plan(conn, plan_id):
    return _one(conn, "SELECT * FROM plans WHERE plan_id = ?", (plan_id,))


def add_plan_line(
    conn,
    plan_id,
    line_no,
    *,
    file_id,
    action,
    category,
    reason,
    rule_id,
    confidence,
    source_relpath,
    target_relpath=None,
    new_name=None,
    expected_sha256=None,
    expected_size=None,
):
    values = {
        "plan_id": plan_id,
        "line_no": line_no,
        "file_id": file_id,
        "action": action,
        "category": category,
        "new_name": new_name,
        "reason": reason,
        "rule_id": rule_id,
        "confidence": confidence,
        "source_relpath": source_relpath,
        "target_relpath": target_relpath,
        "expected_sha256": expected_sha256,
        "expected_size": expected_size,
    }
    columns = ", ".join(PLAN_LINE_COLUMNS)
    placeholders = ", ".join(f":{column}" for column in PLAN_LINE_COLUMNS)
    conn.execute(f"INSERT INTO plan_lines ({columns}) VALUES ({placeholders})", values)
    conn.commit()


def plan_lines(conn, plan_id):
    return _many(
        conn,
        "SELECT * FROM plan_lines WHERE plan_id = ? ORDER BY line_no",
        (plan_id,),
    )


def plan_lines_digest(conn, plan_id):
    """The sha256 an approval is bound to. Covers every column (see docstring)."""
    rows = [
        {column: row[column] for column in APPROVED_COLUMNS}
        for row in plan_lines(conn, plan_id)
    ]
    payload = json.dumps(rows, sort_keys=True, separators=(",", ":"), default=str)
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


# Approvals.


def approve_plan(conn, approval_id, plan_id, approved_by, approved_at=None):
    digest = plan_lines_digest(conn, plan_id)
    conn.execute(
        "INSERT INTO approvals"
        " (approval_id, plan_id, approved_at, approved_by, plan_lines_sha256)"
        " VALUES (?, ?, ?, ?, ?)",
        (approval_id, plan_id, approved_at or now(), approved_by, digest),
    )
    conn.commit()
    return digest


def approval_for_plan(conn, plan_id):
    return _one(
        conn,
        "SELECT * FROM approvals WHERE plan_id = ? ORDER BY approved_at DESC LIMIT 1",
        (plan_id,),
    )


def get_approval(conn, approval_id):
    return _one(
        conn, "SELECT * FROM approvals WHERE approval_id = ?", (approval_id,)
    )


# Quarantine.


def record_quarantine(
    conn, run_id, original_path, quarantined_path, sha256=None, entered_at=None
):
    conn.execute(
        "INSERT INTO quarantine_entries"
        " (run_id, original_path, quarantined_path, sha256, entered_at)"
        " VALUES (?, ?, ?, ?, ?)",
        (
            run_id,
            str(original_path),
            str(quarantined_path),
            sha256,
            entered_at or now(),
        ),
    )
    conn.commit()


def quarantine_entries(conn, run_id):
    return _many(
        conn,
        "SELECT * FROM quarantine_entries WHERE run_id = ? ORDER BY entered_at",
        (run_id,),
    )
