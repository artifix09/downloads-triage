"""Crash recovery: a real process kill, and both ways back.

M2 brief item 8. The executor runs as a subprocess and `os._exit` kills it
between a move and the journal entry that records the move — the one moment a
crash is genuinely dangerous, and the moment the write-ahead intent exists for.
An in-process exception would have exercised the recovery branch while proving
nothing about whether SQLite really committed what it said it had. This is the
same class of lie as M1's reserved names, so it is tested the same way: against
what is actually on the disk afterwards.

On restart the executor finds an intent with no outcome and offers Finish or
Undo. Both are tested, and both end with a clean `verify_chain()`.
"""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

import pytest

from conftest import sha256_of
from engine import journal, store
from executor import fault, recovery, undo

NAMES = ("alpha.txt", "beta.txt", "gamma.pdf")
REPO = Path(__file__).resolve().parent.parent


def _plan(data_dir, root):
    """A three-line plan, approved, with the store closed behind us."""
    conn = store.connect(data_dir)
    try:
        store.create_run(conn, "run-1", root)
        store.create_plan(conn, "plan-1", "run-1")
        digests = {}
        for line_no, name in enumerate(NAMES, start=1):
            digests[name] = sha256_of(root / name)
            store.add_plan_line(
                conn,
                "plan-1",
                line_no,
                file_id=name,
                action="move",
                category="Documents",
                reason="for the crash test",
                rule_id="test.crash",
                confidence=0.9,
                source_relpath=name,
                target_relpath=f"Documents/{name}",
                expected_sha256=digests[name],
                expected_size=(root / name).stat().st_size,
            )
        store.approve_plan(conn, "approval-1", "plan-1", approved_by="person")
    finally:
        conn.close()
    return digests


def _run_until_it_dies(data_dir, root, exit_after=1):
    environment = dict(os.environ)
    environment["TRIAGE_FAULT_EXIT_AFTER"] = str(exit_after)
    return subprocess.run(
        [
            sys.executable,
            "-m",
            "evals.cli",
            "apply",
            "--data",
            str(data_dir),
            "--root",
            str(root),
            "--run",
            "run-1",
            "--plan",
            "plan-1",
        ],
        cwd=str(REPO),
        env=environment,
        capture_output=True,
        text=True,
    )


@pytest.fixture
def crashed(data_dir, tiny_root):
    digests = _plan(data_dir, tiny_root)
    completed = _run_until_it_dies(data_dir, tiny_root)
    conn = store.connect(data_dir)
    try:
        yield {
            "conn": conn,
            "root": tiny_root,
            "data_dir": data_dir,
            "run_id": "run-1",
            "digests": digests,
            "process": completed,
        }
    finally:
        conn.close()


# The kill itself.


def test_the_executor_really_died(crashed):
    assert crashed["process"].returncode == fault.EXIT_CODE


def test_the_fault_was_announced_before_anything_moved(crashed):
    rows = journal.entries(crashed["conn"], crashed["run_id"])
    assert rows[0]["event"] == "fault_injection_active"


def test_the_journal_survived_the_kill(crashed):
    """What the whole subprocess exists to prove: entries committed before an
    abrupt death are still there, and the head moved with them."""
    assert journal.verify_chain(crashed["conn"], crashed["run_id"]) == []


def test_one_operation_finished_and_one_was_left_in_the_air(crashed):
    events = [row["event"] for row in journal.entries(crashed["conn"], crashed["run_id"])]
    assert events.count("move_intent") == 2
    assert events.count("move_done") == 1


def test_the_interrupted_file_moved_without_being_recorded(crashed):
    """The dangerous state, on disk: the file is at its target and the journal
    does not know."""
    root = crashed["root"]
    pending = recovery.pending_intents(crashed["conn"], crashed["run_id"])
    assert len(pending) == 1

    interrupted = Path(pending[0]["path_after"])
    assert interrupted.is_file()
    assert not Path(pending[0]["path_before"]).exists()


def test_the_last_file_was_never_touched(crashed):
    root = crashed["root"]
    assert (root / NAMES[2]).is_file()


# Finish.


def test_finish_completes_the_run(crashed):
    root = crashed["root"]
    summary = recovery.finish(
        crashed["conn"], crashed["run_id"], "plan-1", root
    )

    for name in NAMES:
        assert (root / "Documents" / name).is_file()
        assert not (root / name).exists()
    assert summary["halted"] is False


def test_finish_reconciles_the_interrupted_operation(crashed):
    recovery.finish(crashed["conn"], crashed["run_id"], "plan-1", crashed["root"])

    events = [row["event"] for row in journal.entries(crashed["conn"], crashed["run_id"])]
    assert events.count("move_done") == 3
    assert "crash_reconciled" in events


def test_finish_does_not_move_a_file_twice(crashed):
    """The reconciled file is already where it belongs. Re-applying its line
    would have found nothing at the source and skipped it, but worse, a second
    move could have produced a "(2)" copy of a file nobody duplicated."""
    recovery.finish(crashed["conn"], crashed["run_id"], "plan-1", crashed["root"])

    documents = sorted(
        child.name for child in (crashed["root"] / "Documents").iterdir()
    )
    assert documents == sorted(NAMES)


def test_the_hashes_are_right_after_finish(crashed):
    recovery.finish(crashed["conn"], crashed["run_id"], "plan-1", crashed["root"])

    for name, digest in crashed["digests"].items():
        assert sha256_of(crashed["root"] / "Documents" / name) == digest


def test_nothing_is_pending_after_finish(crashed):
    recovery.finish(crashed["conn"], crashed["run_id"], "plan-1", crashed["root"])
    assert recovery.pending_intents(crashed["conn"], crashed["run_id"]) == []


def test_the_chain_is_clean_after_finish(crashed):
    recovery.finish(crashed["conn"], crashed["run_id"], "plan-1", crashed["root"])
    assert journal.verify_chain(crashed["conn"], crashed["run_id"]) == []


# Undo.


def test_undo_puts_everything_back_after_a_crash(crashed):
    root = crashed["root"]
    recovery.undo(crashed["conn"], crashed["run_id"], root)

    for name in NAMES:
        assert (root / name).is_file()


def test_the_hashes_are_right_after_an_undo_from_a_crash(crashed):
    recovery.undo(crashed["conn"], crashed["run_id"], crashed["root"])

    for name, digest in crashed["digests"].items():
        assert sha256_of(crashed["root"] / name) == digest


def test_undo_recovers_the_interrupted_operation_too(crashed):
    """The file that moved without being recorded has to come back as well, or
    undo would quietly leave one file behind."""
    result = recovery.undo(crashed["conn"], crashed["run_id"], crashed["root"])
    assert len(result["restored"]) == 2


def test_nothing_is_pending_after_undo(crashed):
    recovery.undo(crashed["conn"], crashed["run_id"], crashed["root"])
    assert recovery.pending_intents(crashed["conn"], crashed["run_id"]) == []


def test_the_chain_is_clean_after_undo(crashed):
    recovery.undo(crashed["conn"], crashed["run_id"], crashed["root"])
    assert journal.verify_chain(crashed["conn"], crashed["run_id"]) == []


def test_undo_leaves_the_created_folder_in_place(crashed):
    result = recovery.undo(crashed["conn"], crashed["run_id"], crashed["root"])
    assert result["folders_left"]
    assert (crashed["root"] / "Documents").is_dir()


# A clean run, for contrast: no fault, nothing pending.


def test_a_run_with_no_crash_has_nothing_to_recover(data_dir, tiny_root):
    _plan(data_dir, tiny_root)
    completed = subprocess.run(
        [
            sys.executable,
            "-m",
            "evals.cli",
            "apply",
            "--data",
            str(data_dir),
            "--root",
            str(tiny_root),
            "--run",
            "run-1",
            "--plan",
            "plan-1",
        ],
        cwd=str(REPO),
        capture_output=True,
        text=True,
    )
    assert completed.returncode == 0, completed.stderr

    conn = store.connect(data_dir)
    try:
        assert recovery.pending_intents(conn, "run-1") == []
        assert journal.verify_chain(conn, "run-1") == []
        assert "fault_injection_active" not in [
            row["event"] for row in journal.entries(conn, "run-1")
        ]
    finally:
        conn.close()
