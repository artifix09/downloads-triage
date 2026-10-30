"""The SQLite store: schema, the approval digest, and the data folder.

Written from the M2 brief, items 1 and 3, and its acceptance checks. Nothing
here defaults to a real location: `connect` takes the data folder as a required
argument, and a source scan proves no module names %LOCALAPPDATA% at all.
"""

from __future__ import annotations

import ast
import sqlite3
from pathlib import Path

import pytest

from engine import store

REPO = Path(__file__).resolve().parent.parent


@pytest.fixture
def conn(data_dir):
    connection = store.connect(data_dir)
    try:
        yield connection
    finally:
        connection.close()


# The data folder.


def test_connect_requires_a_data_folder():
    """Production will use %LOCALAPPDATA%\\Triage. No code path in M2 may."""
    with pytest.raises(TypeError):
        store.connect()


def test_the_database_lands_inside_the_folder_it_was_given(data_dir, conn):
    assert (data_dir / store.DB_NAME).is_file()


def test_no_engine_or_executor_module_names_a_real_data_location():
    forbidden = ("LOCALAPPDATA", "APPDATA", "USERPROFILE", "expanduser")
    offenders = []
    for path in sorted((REPO / "engine").rglob("*.py")) + sorted(
        (REPO / "executor").rglob("*.py")
    ):
        text = path.read_text(encoding="utf-8")
        for name in forbidden:
            if name in text:
                offenders.append(f"{path.relative_to(REPO)} names {name}")
    assert offenders == []


# Schema.


def test_every_table_the_brief_asks_for_exists(conn):
    names = {
        row["name"]
        for row in conn.execute("SELECT name FROM sqlite_master WHERE type = 'table'")
    }
    assert {
        "runs",
        "plans",
        "plan_lines",
        "approvals",
        "journal",
        "quarantine_entries",
    } <= names


def test_the_runs_table_carries_the_journal_head(conn):
    columns = {row["name"] for row in conn.execute("PRAGMA table_info(runs)")}
    assert {"journal_head_entry_no", "journal_head_hash"} <= columns


def test_a_run_round_trips(conn):
    store.create_run(conn, "run-1", "C:/tmp/root")
    row = store.get_run(conn, "run-1")
    assert row["root"] == "C:/tmp/root"
    assert row["journal_head_entry_no"] == 0
    assert row["journal_head_hash"] is None


def test_an_unknown_run_is_none(conn):
    assert store.get_run(conn, "nope") is None


# Plans and plan lines.


def _plan_with_one_line(conn, target_relpath="Documents/alpha.txt"):
    store.create_run(conn, "run-1", "C:/tmp/root")
    store.create_plan(conn, "plan-1", "run-1")
    store.add_plan_line(
        conn,
        "plan-1",
        1,
        file_id="alpha.txt",
        action="move",
        category="Documents",
        reason="a plain document",
        rule_id="test.one",
        confidence=0.9,
        source_relpath="alpha.txt",
        target_relpath=target_relpath,
        expected_sha256="a" * 64,
        expected_size=5,
    )


def test_a_plan_line_round_trips(conn):
    _plan_with_one_line(conn)
    lines = store.plan_lines(conn, "plan-1")
    assert len(lines) == 1
    assert lines[0]["file_id"] == "alpha.txt"
    assert lines[0]["target_relpath"] == "Documents/alpha.txt"
    assert lines[0]["expected_sha256"] == "a" * 64


def test_plan_lines_come_back_in_order(conn):
    store.create_run(conn, "run-1", "C:/tmp/root")
    store.create_plan(conn, "plan-1", "run-1")
    for line_no, name in ((3, "c.txt"), (1, "a.txt"), (2, "b.txt")):
        store.add_plan_line(
            conn,
            "plan-1",
            line_no,
            file_id=name,
            action="move",
            category="Other",
            reason="r",
            rule_id="test.order",
            confidence=0.5,
            source_relpath=name,
            target_relpath=f"Other/{name}",
        )
    assert [row["file_id"] for row in store.plan_lines(conn, "plan-1")] == [
        "a.txt",
        "b.txt",
        "c.txt",
    ]


# The approval digest.


def test_the_digest_is_stable(conn):
    _plan_with_one_line(conn)
    assert store.plan_lines_digest(conn, "plan-1") == store.plan_lines_digest(
        conn, "plan-1"
    )


def test_the_digest_covers_the_harness_resolved_columns(data_dir):
    """The whole point of the approval. A digest over the model-facing fields
    only would let the destination be rewritten after the person approved."""
    digests = []
    for target in ("Documents/alpha.txt", "Important/Finance/alpha.txt"):
        connection = store.connect(data_dir / target.replace("/", "_"))
        _plan_with_one_line(connection, target_relpath=target)
        digests.append(store.plan_lines_digest(connection, "plan-1"))
        connection.close()
    assert digests[0] != digests[1]


def test_the_digest_covers_every_column_the_executor_acts_on():
    assert {
        "source_relpath",
        "target_relpath",
        "expected_sha256",
        "expected_size",
        "action",
    } <= set(store.APPROVED_COLUMNS)


def test_approving_stores_the_digest(conn):
    _plan_with_one_line(conn)
    digest = store.approve_plan(conn, "approval-1", "plan-1", approved_by="person")
    approval = store.approval_for_plan(conn, "plan-1")
    assert approval["plan_lines_sha256"] == digest
    assert approval["approval_id"] == "approval-1"


def test_an_unapproved_plan_has_no_approval(conn):
    _plan_with_one_line(conn)
    assert store.approval_for_plan(conn, "plan-1") is None


# Quarantine dates.


def test_quarantine_records_the_date_it_entered(conn):
    store.create_run(conn, "run-1", "C:/tmp/root")
    store.record_quarantine(
        conn,
        "run-1",
        original_path="C:/tmp/root/junk.tmp",
        quarantined_path="C:/tmp/root/_Quarantine/junk.tmp",
        sha256="b" * 64,
    )
    rows = store.quarantine_entries(conn, "run-1")
    assert len(rows) == 1
    assert rows[0]["original_path"].endswith("junk.tmp")
    assert rows[0]["entered_at"]


# Durability, for the crash test.


def test_the_connection_is_set_up_to_survive_a_kill(conn):
    mode = conn.execute("PRAGMA journal_mode").fetchone()[0]
    synchronous = conn.execute("PRAGMA synchronous").fetchone()[0]
    assert mode.lower() == "wal"
    assert synchronous == 2  # FULL


def test_the_store_opens_no_file_by_a_literal_path():
    """Every path in the store comes from its argument, not from a constant."""
    tree = ast.parse((REPO / "engine" / "store.py").read_text(encoding="utf-8"))
    literals = [
        node.value
        for node in ast.walk(tree)
        if isinstance(node, ast.Constant) and isinstance(node.value, str)
    ]
    assert not [text for text in literals if ":\\" in text or text.startswith("/")]


def test_sqlite3_is_the_only_database_dependency():
    text = (REPO / "engine" / "store.py").read_text(encoding="utf-8")
    assert "import sqlite3" in text
    for banned in ("sqlalchemy", "aiosqlite", "psycopg"):
        assert banned not in text


def test_a_second_connect_reuses_the_same_database(data_dir):
    first = store.connect(data_dir)
    store.create_run(first, "run-1", "C:/tmp/root")
    first.close()

    second = store.connect(data_dir)
    try:
        assert store.get_run(second, "run-1") is not None
    finally:
        second.close()


def test_a_duplicate_run_id_is_refused(conn):
    store.create_run(conn, "run-1", "C:/tmp/root")
    with pytest.raises(sqlite3.IntegrityError):
        store.create_run(conn, "run-1", "C:/tmp/other")
