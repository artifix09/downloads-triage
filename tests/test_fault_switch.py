"""The fault switch, and the rule that it can never act silently.

M2 brief item 8, plus the owner's addition of 2026-10-29: when a switch is
armed, the run's first journal entry says so. A simulated failure that left no
trace would poison every journal, because a reader could not tell it from a
real one.
"""

from __future__ import annotations

import pytest

from conftest import sha256_of
from engine import journal, store
from executor import apply, fault


@pytest.fixture
def conn(data_dir):
    connection = store.connect(data_dir)
    store.create_run(connection, "run-1", "C:/tmp/root")
    try:
        yield connection
    finally:
        connection.close()


# Off by default.


def test_no_switch_is_armed_by_default():
    assert fault.armed() is None


def test_describe_says_nothing_when_nothing_is_armed():
    assert fault.describe() is None


def test_the_hooks_do_nothing_when_nothing_is_armed():
    fault.before_operation(1000)
    fault.after_rename()


def test_announce_writes_nothing_when_nothing_is_armed(conn):
    assert fault.announce(conn, "run-1") is None
    assert journal.entries(conn, "run-1") == []


def test_an_empty_variable_does_not_arm_it(monkeypatch):
    monkeypatch.setenv("TRIAGE_FAULT_EXIT_AFTER", "")
    assert fault.armed() is None


# Armed, and saying so.


def test_an_armed_switch_is_journaled(conn, monkeypatch):
    monkeypatch.setenv("TRIAGE_FAULT_EXIT_AFTER", "2")
    fault.announce(conn, "run-1")

    rows = journal.entries(conn, "run-1")
    assert len(rows) == 1
    assert rows[0]["event"] == "fault_injection_active"
    assert "TRIAGE_FAULT_EXIT_AFTER" in rows[0]["output"]
    assert "2" in rows[0]["output"]


def test_the_announcement_is_the_first_entry_of_the_run(data_dir, tiny_root, monkeypatch):
    monkeypatch.setenv("TRIAGE_FAULT_DISK_FULL_AFTER", "5")
    conn = store.connect(data_dir)
    try:
        store.create_run(conn, "run-1", tiny_root)
        store.create_plan(conn, "plan-1", "run-1")
        store.add_plan_line(
            conn,
            "plan-1",
            1,
            file_id="alpha.txt",
            action="move",
            category="Documents",
            reason="for the test",
            rule_id="test.plan",
            confidence=0.9,
            source_relpath="alpha.txt",
            target_relpath="Documents/alpha.txt",
            expected_sha256=sha256_of(tiny_root / "alpha.txt"),
            expected_size=(tiny_root / "alpha.txt").stat().st_size,
        )
        store.approve_plan(conn, "approval-1", "plan-1", approved_by="person")

        apply.apply_plan(conn, "run-1", "plan-1", tiny_root)

        assert journal.entries(conn, "run-1")[0]["event"] == "fault_injection_active"
    finally:
        conn.close()


def test_armed_reports_the_switch_and_the_count(monkeypatch):
    monkeypatch.setenv("TRIAGE_FAULT_DISK_FULL_AFTER", "3")
    assert fault.armed() == {"switch": fault.DISK_FULL_AFTER, "after": 3}


# Disk full (docs/03: halt and offer Undo).


def test_disk_full_halts_the_run_and_offers_undo(data_dir, tiny_root, monkeypatch):
    conn = store.connect(data_dir)
    try:
        store.create_run(conn, "run-1", tiny_root)
        store.create_plan(conn, "plan-1", "run-1")
        for line_no, name in enumerate(("alpha.txt", "beta.txt", "gamma.pdf"), start=1):
            store.add_plan_line(
                conn,
                "plan-1",
                line_no,
                file_id=name,
                action="move",
                category="Documents",
                reason="for the test",
                rule_id="test.plan",
                confidence=0.9,
                source_relpath=name,
                target_relpath=f"Documents/{name}",
                expected_sha256=sha256_of(tiny_root / name),
                expected_size=(tiny_root / name).stat().st_size,
            )
        store.approve_plan(conn, "approval-1", "plan-1", approved_by="person")

        monkeypatch.setenv("TRIAGE_FAULT_DISK_FULL_AFTER", "1")
        summary = apply.apply_plan(conn, "run-1", "plan-1", tiny_root)

        assert summary["halted"] is True
        assert "disk full" in summary["halt_reason"]
        assert "Undo" in summary["halt_reason"]
        assert len(summary["done"]) == 1
    finally:
        conn.close()


def test_a_disk_full_halt_leaves_no_half_done_operation(data_dir, tiny_root, monkeypatch):
    """The switch fires before any write, so the halt never lands between a
    move and the entry that records it."""
    from executor import recovery

    conn = store.connect(data_dir)
    try:
        store.create_run(conn, "run-1", tiny_root)
        store.create_plan(conn, "plan-1", "run-1")
        for line_no, name in enumerate(("alpha.txt", "beta.txt"), start=1):
            store.add_plan_line(
                conn,
                "plan-1",
                line_no,
                file_id=name,
                action="move",
                category="Documents",
                reason="for the test",
                rule_id="test.plan",
                confidence=0.9,
                source_relpath=name,
                target_relpath=f"Documents/{name}",
                expected_sha256=sha256_of(tiny_root / name),
                expected_size=(tiny_root / name).stat().st_size,
            )
        store.approve_plan(conn, "approval-1", "plan-1", approved_by="person")

        monkeypatch.setenv("TRIAGE_FAULT_DISK_FULL_AFTER", "1")
        apply.apply_plan(conn, "run-1", "plan-1", tiny_root)

        assert recovery.pending_intents(conn, "run-1") == []
        assert journal.verify_chain(conn, "run-1") == []
    finally:
        conn.close()


def test_the_halted_run_is_recorded_as_halted(data_dir, tiny_root, monkeypatch):
    conn = store.connect(data_dir)
    try:
        store.create_run(conn, "run-1", tiny_root)
        store.create_plan(conn, "plan-1", "run-1")
        store.add_plan_line(
            conn,
            "plan-1",
            1,
            file_id="alpha.txt",
            action="move",
            category="Documents",
            reason="for the test",
            rule_id="test.plan",
            confidence=0.9,
            source_relpath="alpha.txt",
            target_relpath="Documents/alpha.txt",
            expected_sha256=sha256_of(tiny_root / "alpha.txt"),
            expected_size=(tiny_root / "alpha.txt").stat().st_size,
        )
        store.approve_plan(conn, "approval-1", "plan-1", approved_by="person")

        monkeypatch.setenv("TRIAGE_FAULT_DISK_FULL_AFTER", "0")
        apply.apply_plan(conn, "run-1", "plan-1", tiny_root)

        assert store.get_run(conn, "run-1")["status"] == "halted"
        assert (tiny_root / "alpha.txt").is_file()
    finally:
        conn.close()
