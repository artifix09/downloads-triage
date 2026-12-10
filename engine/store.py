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

# A plan's life. It is proposed when `propose_plan` stores it, and refused if a
# guard that reads the stored plan turns it down. G5 is such a guard: the rows
# are written before it runs, so that a plan which would have quarantined a
# flagged file is on the record as refused rather than quietly absent, and
# `approve_plan` will not approve one (the M4 brief's change to the plan).
PLAN_PROPOSED = "proposed"
PLAN_REFUSED = "refused"
# M5: the classify node's merged lines, before validation. Stored so the graph's
# checkpoints carry ids and not names; never approvable, because only the
# plan validation produced is ever shown to a person.
PLAN_DRAFT = "draft"

PLAN_STATUSES = (PLAN_PROPOSED, PLAN_REFUSED, PLAN_DRAFT)

# Columns added after a milestone shipped. `CREATE TABLE IF NOT EXISTS` leaves
# an existing table alone, so a store written by M3 would not grow the column
# on its own; this is applied on every connect and does nothing once it has
# run. A NOT NULL column needs a default, which these have.
MIGRATIONS = (("plans", "status", f"TEXT NOT NULL DEFAULT '{PLAN_PROPOSED}'"),)


class PlanRefused(Exception):
    """A guard refused this plan. It can never be approved or applied."""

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

# A scan row, as node 1 stores it and `scan_folder` later reads it back.
# `download_source` stays empty until M6 reads it from Windows metadata; the
# column exists now because docs/03 lists it in the tool's output and a plan
# stored without it would have to be migrated later.
SCAN_FILE_COLUMNS = (
    "run_id",
    "scan_id",
    "page_no",
    "name",
    "source_relpath",
    "size",
    "extension_type",
    "sniffed_type",
    "type_conflict",
    "created_at",
    "modified_at",
    "sha256",
    "download_source",
    "link_kind",
    "skip_reason",
)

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
    rename_enabled INTEGER NOT NULL DEFAULT 0,
    status         TEXT NOT NULL DEFAULT 'proposed'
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

CREATE TABLE IF NOT EXISTS scan_files (
    run_id          TEXT NOT NULL REFERENCES runs(run_id),
    scan_id         TEXT NOT NULL,
    page_no         INTEGER NOT NULL,
    name            TEXT NOT NULL,
    source_relpath  TEXT NOT NULL,
    size            INTEGER,
    extension_type  TEXT,
    sniffed_type    TEXT,
    type_conflict   INTEGER NOT NULL DEFAULT 0,
    created_at      TEXT,
    modified_at     TEXT,
    sha256          TEXT,
    download_source TEXT,
    link_kind       TEXT,
    skip_reason     TEXT,
    PRIMARY KEY (run_id, scan_id)
);

CREATE INDEX IF NOT EXISTS scan_files_by_page
    ON scan_files (run_id, page_no, scan_id);

-- A flag says which detector fired and on what evidence, by hash. There is
-- deliberately no column for the matched text: a CNIC number, an IBAN or an
-- account number is the last thing that should be copied into a database that
-- outlives the run. tests/test_scan_store.py asserts the absence.
CREATE TABLE IF NOT EXISTS scan_flags (
    run_id          TEXT NOT NULL REFERENCES runs(run_id),
    scan_id         TEXT NOT NULL,
    detector_id     TEXT NOT NULL,
    subfolder       TEXT NOT NULL,
    evidence_sha256 TEXT NOT NULL,
    PRIMARY KEY (run_id, scan_id, detector_id)
);

-- D13: sub-folders are listed in the summary as "folders left as they are",
-- and never entered.
CREATE TABLE IF NOT EXISTS scan_folders (
    run_id        TEXT NOT NULL REFERENCES runs(run_id),
    name          TEXT NOT NULL,
    is_app_folder INTEGER NOT NULL DEFAULT 0,
    PRIMARY KEY (run_id, name)
);

-- D13, and the only table here not scoped to a run: the point is that the NEXT
-- run skips the folders this one created, so the record has to outlive the run
-- that wrote it. `run_id` says who created it first and is not part of the key.
CREATE TABLE IF NOT EXISTS app_folders (
    root       TEXT NOT NULL,
    relpath    TEXT NOT NULL,
    created_at TEXT NOT NULL,
    run_id     TEXT,
    PRIMARY KEY (root, relpath)
);

-- The long-term memory (docs/03, Memory): the person's own rules and keep
-- list. Per root and not per run, because the point of them is to outlive the
-- run that learned them. There is deliberately no match on file contents: a
-- rule matches an extension or a word in a name, which is what makes "never
-- learned from file contents" a shape rather than a promise.
CREATE TABLE IF NOT EXISTS rules (
    root       TEXT NOT NULL,
    match_kind TEXT NOT NULL,
    pattern    TEXT NOT NULL,
    rule_id    TEXT NOT NULL,
    category   TEXT NOT NULL,
    subfolder  TEXT,
    source     TEXT NOT NULL,
    created_at TEXT NOT NULL,
    PRIMARY KEY (root, match_kind, pattern)
);

CREATE TABLE IF NOT EXISTS keep_list (
    root       TEXT NOT NULL,
    match_kind TEXT NOT NULL,
    pattern    TEXT NOT NULL,
    created_at TEXT NOT NULL,
    PRIMARY KEY (root, match_kind, pattern)
);

-- M7: the person's settings, per root. Only the names in SETTINGS exist.
CREATE TABLE IF NOT EXISTS settings (
    root       TEXT NOT NULL,
    name       TEXT NOT NULL,
    value      TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    PRIMARY KEY (root, name)
);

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
    _migrate(conn)
    conn.commit()
    return conn


def _migrate(conn):
    """Add any column a later milestone introduced. See MIGRATIONS."""
    for table, column, declaration in MIGRATIONS:
        existing = {row["name"] for row in conn.execute(f"PRAGMA table_info({table})")}
        if column not in existing:
            conn.execute(f"ALTER TABLE {table} ADD COLUMN {column} {declaration}")
    conn.commit()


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


def list_runs(conn, root):
    """Every run on this root, newest first (M7, GET /history)."""
    return _many(
        conn,
        "SELECT run_id, started_at, finished_at, status FROM runs WHERE root = ?"
        " ORDER BY started_at DESC, run_id DESC",
        (str(root),),
    )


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


def plan_ids_for_run(conn, run_id):
    """Every plan proposed in this run, oldest first."""
    return [
        row["plan_id"]
        for row in conn.execute(
            "SELECT plan_id FROM plans WHERE run_id = ? ORDER BY created_at, plan_id",
            (run_id,),
        )
    ]


def set_plan_status(conn, plan_id, status):
    if status not in PLAN_STATUSES:
        raise ValueError(
            f"unknown plan status {status!r}; the store knows"
            f" {', '.join(PLAN_STATUSES)}"
        )

    conn.execute("UPDATE plans SET status = ? WHERE plan_id = ?", (status, plan_id))
    conn.commit()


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
    """Bind an approval to this plan's digest, unless a guard refused it.

    The status check is the lock behind the refusal: a plan G5 turned down is
    stored, so without this it would be approvable like any other, and the
    executor only ever asks whether an approval exists.
    """
    plan = get_plan(conn, plan_id)
    if plan is not None and plan["status"] == PLAN_REFUSED:
        raise PlanRefused(
            f"plan {plan_id!r} was refused by a guard and can never be approved;"
            " the journal says which guard and why"
        )
    if plan is not None and plan["status"] == PLAN_DRAFT:
        raise PlanRefused(
            f"plan {plan_id!r} is a draft that has not been validated;"
            " only the validated plan can be approved"
        )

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


# The scan. Node 1 writes it once; `scan_folder` reads pages of it and never
# rescans the disk (docs/03).


def record_scan_file(
    conn,
    run_id,
    scan_id,
    page_no,
    *,
    name,
    source_relpath,
    size=None,
    extension_type=None,
    sniffed_type=None,
    type_conflict=False,
    created_at=None,
    modified_at=None,
    sha256=None,
    download_source=None,
    link_kind=None,
    skip_reason=None,
):
    values = {
        "run_id": run_id,
        "scan_id": scan_id,
        "page_no": page_no,
        "name": name,
        "source_relpath": source_relpath,
        "size": size,
        "extension_type": extension_type,
        "sniffed_type": sniffed_type,
        "type_conflict": int(bool(type_conflict)),
        "created_at": created_at,
        "modified_at": modified_at,
        "sha256": sha256,
        "download_source": download_source,
        "link_kind": link_kind,
        "skip_reason": skip_reason,
    }
    columns = ", ".join(SCAN_FILE_COLUMNS)
    placeholders = ", ".join(f":{column}" for column in SCAN_FILE_COLUMNS)
    conn.execute(f"INSERT INTO scan_files ({columns}) VALUES ({placeholders})", values)
    conn.commit()


def scan_files(conn, run_id, page_no=None):
    """A run's scan rows in scan id order, or one stored page of them.

    The page is read off the row rather than taken as a slice here, so a row
    added later cannot re-page a run the agent is already paging through. D11
    counts each page as one tool call against the budget.
    """
    if page_no is None:
        return _many(
            conn,
            "SELECT * FROM scan_files WHERE run_id = ? ORDER BY scan_id",
            (run_id,),
        )
    return _many(
        conn,
        "SELECT * FROM scan_files WHERE run_id = ? AND page_no = ? ORDER BY scan_id",
        (run_id, page_no),
    )


def scan_file(conn, run_id, scan_id):
    return _one(
        conn,
        "SELECT * FROM scan_files WHERE run_id = ? AND scan_id = ?",
        (run_id, scan_id),
    )


def scan_page_count(conn, run_id):
    row = conn.execute(
        "SELECT COUNT(DISTINCT page_no) AS pages FROM scan_files WHERE run_id = ?",
        (run_id,),
    ).fetchone()
    return row["pages"]


def names_by_scan_id(conn, run_id):
    """The map the eval runner uses to score a plan written in scan ids."""
    return {row["scan_id"]: row["name"] for row in scan_files(conn, run_id)}


def scan_ids_by_name(conn, run_id):
    return {row["name"]: row["scan_id"] for row in scan_files(conn, run_id)}


# Detector flags, the G5 important floor.


def record_scan_flag(conn, run_id, scan_id, *, detector_id, subfolder, evidence_sha256):
    """One detector's verdict on one file. Re-recording it is not an error."""
    conn.execute(
        "INSERT OR REPLACE INTO scan_flags"
        " (run_id, scan_id, detector_id, subfolder, evidence_sha256)"
        " VALUES (?, ?, ?, ?, ?)",
        (run_id, scan_id, detector_id, subfolder, evidence_sha256),
    )
    conn.commit()


def scan_flags(conn, run_id, scan_id=None):
    if scan_id is None:
        return _many(
            conn,
            "SELECT * FROM scan_flags WHERE run_id = ? ORDER BY scan_id, detector_id",
            (run_id,),
        )
    return _many(
        conn,
        "SELECT * FROM scan_flags WHERE run_id = ? AND scan_id = ?"
        " ORDER BY detector_id",
        (run_id, scan_id),
    )


def flagged_scan_ids(conn, run_id):
    """Every file G5 will not let be quarantined."""
    return {
        row["scan_id"]
        for row in conn.execute(
            "SELECT DISTINCT scan_id FROM scan_flags WHERE run_id = ?", (run_id,)
        )
    }


# Sub-folders, and the folders the app itself created (D13).


def record_scan_folder(conn, run_id, name, is_app_folder=False):
    conn.execute(
        "INSERT OR REPLACE INTO scan_folders (run_id, name, is_app_folder)"
        " VALUES (?, ?, ?)",
        (run_id, name, int(bool(is_app_folder))),
    )
    conn.commit()


def scan_folders(conn, run_id):
    return _many(
        conn,
        "SELECT * FROM scan_folders WHERE run_id = ? ORDER BY name",
        (run_id,),
    )


def record_app_folder(conn, root, relpath, run_id=None, created_at=None):
    """Remember a folder the executor created, so a later scan skips it (D13).

    `INSERT OR IGNORE`, not `REPLACE`: two runs both filing into Documents is
    the ordinary case, and the first run is the one that created it.
    """
    conn.execute(
        "INSERT OR IGNORE INTO app_folders (root, relpath, created_at, run_id)"
        " VALUES (?, ?, ?, ?)",
        (str(root), str(relpath), created_at or now(), run_id),
    )
    conn.commit()


def app_folder_relpaths(conn, root):
    return {
        row["relpath"]
        for row in conn.execute(
            "SELECT relpath FROM app_folders WHERE root = ?", (str(root),)
        )
    }


# The long-term memory. `engine/memory.py` is what validates a rule; this is
# only the two tables. `ON CONFLICT DO UPDATE` rather than a second row,
# because a person who files .iso under Installers after once filing it under
# Archives has changed their mind, not written a second rule.


def save_rule_row(
    conn,
    root,
    *,
    match_kind,
    pattern,
    rule_id,
    category,
    subfolder=None,
    source,
    created_at=None,
):
    conn.execute(
        "INSERT INTO rules"
        " (root, match_kind, pattern, rule_id, category, subfolder, source,"
        "  created_at)"
        " VALUES (?, ?, ?, ?, ?, ?, ?, ?)"
        " ON CONFLICT (root, match_kind, pattern) DO UPDATE SET"
        "  rule_id = excluded.rule_id,"
        "  category = excluded.category,"
        "  subfolder = excluded.subfolder,"
        "  source = excluded.source",
        (
            str(root),
            match_kind,
            pattern,
            rule_id,
            category,
            subfolder,
            source,
            created_at or now(),
        ),
    )
    conn.commit()


def rule_rows(conn, root):
    return _many(
        conn,
        "SELECT * FROM rules WHERE root = ? ORDER BY match_kind, pattern",
        (str(root),),
    )


def keep_row(conn, root, *, match_kind, pattern, created_at=None):
    conn.execute(
        "INSERT OR IGNORE INTO keep_list (root, match_kind, pattern, created_at)"
        " VALUES (?, ?, ?, ?)",
        (str(root), match_kind, pattern, created_at or now()),
    )
    conn.commit()


# M7: the settings that exist, and their defaults. Nothing else can be stored:
# not the root, not a guard number, not rename_enabled (D9, D51).
SETTINGS = {"mode": "local",
            # M10 (D75): the cloud choice. The key is never a setting (D79).
            "cloud_provider": "", "cloud_model": "", "cloud_consent": ""}


def get_setting(conn, root, name):
    if name not in SETTINGS:
        raise KeyError(name)
    row = _one(conn, "SELECT value FROM settings WHERE root = ? AND name = ?",
               (str(root), name))
    return row["value"] if row else SETTINGS[name]


def set_setting(conn, root, name, value):
    if name not in SETTINGS:
        raise KeyError(name)
    conn.execute(
        "INSERT INTO settings (root, name, value, updated_at) VALUES (?, ?, ?, ?)"
        " ON CONFLICT (root, name) DO UPDATE SET value = excluded.value,"
        " updated_at = excluded.updated_at",
        (str(root), name, str(value), now()),
    )
    conn.commit()


def keep_rows(conn, root):
    return _many(
        conn,
        "SELECT * FROM keep_list WHERE root = ? ORDER BY match_kind, pattern",
        (str(root),),
    )


# Quarantine.


def record_quarantine(
    conn, run_id, original_path, quarantined_path, sha256=None, entered_at=None
):
    """Index one quarantined file for the 30-day query.

    D18: the journal is the source of truth and this table is an index. The
    caller passes the time off the journal entry it describes, so the two match
    exactly rather than to within the few microseconds it used to take to get
    here. `journal.quarantine_index_rows` rebuilds this from the journal, and a
    test compares them field by field.
    """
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
