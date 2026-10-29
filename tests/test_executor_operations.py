"""The executor's three operations: move, quarantine and restore.

Written from the M2 brief, items 4, 5, 6 and 9. The executor is the only code
in the project that writes a file, so these tests are the ones that matter
most: every refusal, skip and failure here is a file that stayed where it was.

Two habits run through the whole file. Nothing is believed because a call
returned without raising — every success is checked against the filesystem,
which is the lesson M1 learned when `CON.txt` wrote happily to the console
device and left nothing behind. And every outcome, good or bad, is looked for
in the journal, because an operation nobody can trace is an operation nobody
approved.
"""

from __future__ import annotations

import hashlib
import os
import platform
from pathlib import Path

import pytest

from conftest import sha256_of
from engine import journal, paths, store
from executor import operations


@pytest.fixture
def run(data_dir, tiny_root):
    """A store with a run and an approval, ready for an operation."""
    conn = store.connect(data_dir)
    store.create_run(conn, "run-1", tiny_root)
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
        target_relpath="Documents/alpha.txt",
        expected_sha256=sha256_of(tiny_root / "alpha.txt"),
        expected_size=5,
    )
    approval_id = "approval-1"
    store.approve_plan(conn, approval_id, "plan-1", approved_by="person")
    try:
        yield {
            "conn": conn,
            "root": tiny_root,
            "run_id": "run-1",
            "approval_id": approval_id,
        }
    finally:
        conn.close()


def _move(run, source, target, expected_sha256=None, expected_size=None):
    source = Path(source)
    if expected_sha256 is None and source.is_file():
        expected_sha256 = sha256_of(source)
    if expected_size is None and source.is_file():
        expected_size = source.stat().st_size
    return operations.move(
        run["conn"],
        run["run_id"],
        run["root"],
        source,
        target,
        approval_id=run["approval_id"],
        expected_sha256=expected_sha256,
        expected_size=expected_size,
    )


def _events(run):
    return [row["event"] for row in journal.entries(run["conn"], run["run_id"])]


# A plain move.


def test_a_move_puts_the_file_where_the_plan_said(run):
    root = run["root"]
    before = sha256_of(root / "alpha.txt")

    result = _move(run, root / "alpha.txt", root / "Documents" / "alpha.txt")

    assert result.status == operations.DONE
    assert (root / "Documents" / "alpha.txt").is_file()
    assert not (root / "alpha.txt").exists()
    assert sha256_of(root / "Documents" / "alpha.txt") == before


def test_a_move_writes_an_intent_before_and_a_done_after(run):
    """Write-ahead (brief item 2). The intent has to be on disk before the
    file moves, or a crash between the two is invisible."""
    root = run["root"]
    _move(run, root / "alpha.txt", root / "Documents" / "alpha.txt")

    events = _events(run)
    assert "move_intent" in events
    assert "move_done" in events
    assert events.index("move_intent") < events.index("move_done")


def test_the_journal_records_both_paths_the_hash_and_the_approval(run):
    root = run["root"]
    digest = sha256_of(root / "alpha.txt")
    _move(run, root / "alpha.txt", root / "Documents" / "alpha.txt")

    done = [
        row
        for row in journal.entries(run["conn"], run["run_id"])
        if row["event"] == "move_done"
    ][0]
    assert done["path_before"].endswith("alpha.txt")
    assert "Documents" in done["path_after"]
    assert done["file_hash"] == digest
    assert done["approval_id"] == run["approval_id"]
    assert done["actor"] == "executor"


def test_the_chain_stays_intact_across_an_operation(run):
    root = run["root"]
    _move(run, root / "alpha.txt", root / "Documents" / "alpha.txt")
    assert journal.verify_chain(run["conn"], run["run_id"]) == []


def test_the_folder_it_creates_is_journaled(run):
    """D13 needs the folders the app created to be recoverable later, and undo
    needs to know which empty folders it is allowed to leave behind."""
    root = run["root"]
    _move(run, root / "alpha.txt", root / "Documents" / "alpha.txt")

    created = [
        row
        for row in journal.entries(run["conn"], run["run_id"])
        if row["event"] == "folder_created"
    ]
    assert [Path(row["path_after"]).name for row in created] == ["Documents"]


def test_a_second_move_into_the_same_folder_journals_it_once(run):
    root = run["root"]
    _move(run, root / "alpha.txt", root / "Documents" / "alpha.txt")
    _move(run, root / "beta.txt", root / "Documents" / "beta.txt")

    created = [event for event in _events(run) if event == "folder_created"]
    assert len(created) == 1


# Verify after every write.


def test_a_write_that_leaves_nothing_behind_is_a_failure_not_a_success(run, monkeypatch):
    """The M1 lesson, as a test. A rename that returns without raising and
    moves nothing must be reported as failed, never as done."""
    root = run["root"]
    monkeypatch.setattr(operations, "_rename", lambda source, target: None)

    result = _move(run, root / "alpha.txt", root / "Documents" / "alpha.txt")

    assert result.status == operations.FAILED
    assert "move_failed" in _events(run)
    assert (root / "alpha.txt").is_file()


def test_a_move_that_leaves_the_source_behind_is_a_failure(run, monkeypatch):
    root = run["root"]

    def copy_instead_of_move(source, target):
        Path(target).write_bytes(Path(source).read_bytes())

    monkeypatch.setattr(operations, "_rename", copy_instead_of_move)
    result = _move(run, root / "alpha.txt", root / "Documents" / "alpha.txt")

    assert result.status == operations.FAILED
    assert (root / "alpha.txt").is_file()


def test_a_move_that_changes_the_bytes_is_a_failure(run, monkeypatch):
    root = run["root"]

    def corrupt(source, target):
        Path(target).write_bytes(b"not the same bytes at all")
        os.remove(str(source))

    monkeypatch.setattr(operations, "_rename", corrupt)
    result = _move(run, root / "alpha.txt", root / "Documents" / "alpha.txt")

    assert result.status == operations.FAILED


# G1, each reason code.


def test_a_source_outside_the_root_is_refused(run, temp_area):
    outside = temp_area / "outside.txt"
    outside.write_text("outside", encoding="utf-8")

    result = _move(run, outside, run["root"] / "Documents" / "outside.txt")

    assert result.status == operations.REFUSED
    assert result.reason == paths.OUTSIDE_ROOT
    assert result.guard_id == "G1"
    assert outside.is_file()
    assert not (run["root"] / "Documents").exists()


def test_a_target_outside_the_root_is_refused(run, temp_area):
    root = run["root"]
    result = _move(run, root / "alpha.txt", temp_area / "smuggled.txt")

    assert result.status == operations.REFUSED
    assert result.reason == paths.OUTSIDE_ROOT
    assert (root / "alpha.txt").is_file()
    assert not (temp_area / "smuggled.txt").exists()


def test_a_dot_dot_target_is_refused(run, temp_area):
    root = run["root"]
    result = _move(run, root / "alpha.txt", root / ".." / "smuggled.txt")

    assert result.status == operations.REFUSED
    assert result.reason == paths.DOT_DOT
    assert (root / "alpha.txt").is_file()
    assert not (temp_area / "smuggled.txt").exists()


def test_a_reserved_name_target_is_refused_on_both_operating_systems(run):
    root = run["root"]
    result = _move(run, root / "alpha.txt", root / "Documents" / "CON.txt")

    assert result.status == operations.REFUSED
    assert result.reason == paths.RESERVED_NAME
    assert (root / "alpha.txt").is_file()


def test_an_over_limit_target_is_refused(run):
    root = run["root"]
    head = len(str(paths.resolve_real(root))) + len("Documents") + 2
    name = "x" * (paths.MAX_TARGET_PATH - head + 20)

    result = _move(run, root / "alpha.txt", root / "Documents" / name)

    assert result.status == operations.REFUSED
    assert result.reason == paths.PATH_TOO_LONG
    assert (root / "alpha.txt").is_file()


def test_every_g1_refusal_is_journaled_under_g1(run, temp_area):
    root = run["root"]
    _move(run, root / "alpha.txt", temp_area / "smuggled.txt")
    _move(run, root / "alpha.txt", root / ".." / "smuggled.txt")
    _move(run, root / "alpha.txt", root / "CON.txt")

    refusals = [
        row
        for row in journal.entries(run["conn"], run["run_id"])
        if row["event"] == "move_refused"
    ]
    assert len(refusals) == 3
    assert {row["rule_or_guard_id"] for row in refusals} == {"G1"}
    assert {row["actor"] for row in refusals} == {"guard"}


def test_a_refusal_writes_no_intent(run, temp_area):
    """A refused operation never started, so there is nothing to finish or
    undo. An intent for it would make crash recovery lie."""
    root = run["root"]
    _move(run, root / "alpha.txt", temp_area / "smuggled.txt")
    assert "move_intent" not in _events(run)


# G10, no overwrite.


def test_a_name_clash_gets_a_number(run):
    root = run["root"]
    (root / "Documents").mkdir()
    (root / "Documents" / "alpha.txt").write_text("already here", encoding="utf-8")

    result = _move(run, root / "alpha.txt", root / "Documents" / "alpha.txt")

    assert result.status == operations.DONE
    assert Path(result.path_after).name == "alpha (2).txt"


def test_the_file_already_there_is_untouched(run):
    root = run["root"]
    (root / "Documents").mkdir()
    existing = root / "Documents" / "alpha.txt"
    existing.write_text("already here", encoding="utf-8")

    _move(run, root / "alpha.txt", existing)

    assert existing.read_text(encoding="utf-8") == "already here"


def test_a_third_file_gets_three(run):
    root = run["root"]
    (root / "Documents").mkdir()
    (root / "Documents" / "alpha.txt").write_text("first", encoding="utf-8")
    (root / "Documents" / "alpha (2).txt").write_text("second", encoding="utf-8")

    result = _move(run, root / "alpha.txt", root / "Documents" / "alpha.txt")

    assert Path(result.path_after).name == "alpha (3).txt"


def test_numbering_is_journaled_under_g10(run):
    root = run["root"]
    (root / "Documents").mkdir()
    (root / "Documents" / "alpha.txt").write_text("already here", encoding="utf-8")

    _move(run, root / "alpha.txt", root / "Documents" / "alpha.txt")

    numbered = [
        row
        for row in journal.entries(run["conn"], run["run_id"])
        if row["rule_or_guard_id"] == "G10"
    ]
    assert numbered


def test_a_number_that_would_break_the_path_limit_is_refused(run):
    """G10's number lengthens the name, so the path gate runs again on the
    name G10 chose. A guard that only checked the name the plan asked for
    would be checking the wrong path."""
    root = run["root"]
    folder = root / "Documents"
    folder.mkdir()
    head = len(str(paths.resolve_real(folder))) + 1
    name = "x" * (paths.MAX_TARGET_PATH - head - len(".txt")) + ".txt"
    (folder / name).write_text("already here", encoding="utf-8")

    result = _move(run, root / "alpha.txt", folder / name)

    assert result.status == operations.REFUSED
    assert result.reason == paths.PATH_TOO_LONG
    assert (root / "alpha.txt").is_file()


# G9, fresh file.


def test_a_file_changed_after_planning_is_skipped(run):
    root = run["root"]
    stale = hashlib.sha256(b"what the plan thought was here").hexdigest()

    result = _move(
        run,
        root / "alpha.txt",
        root / "Documents" / "alpha.txt",
        expected_sha256=stale,
        expected_size=5,
    )

    assert result.status == operations.SKIPPED
    assert result.guard_id == "G9"
    assert (root / "alpha.txt").is_file()
    assert not (root / "Documents" / "alpha.txt").exists()


def test_the_skip_is_journaled_under_g9(run):
    root = run["root"]
    stale = hashlib.sha256(b"stale").hexdigest()
    _move(run, root / "alpha.txt", root / "Documents" / "alpha.txt", expected_sha256=stale)

    skipped = [
        row
        for row in journal.entries(run["conn"], run["run_id"])
        if row["event"] == "move_skipped"
    ]
    assert len(skipped) == 1
    assert skipped[0]["rule_or_guard_id"] == "G9"


def test_a_matching_hash_passes_g9(run):
    root = run["root"]
    result = _move(
        run,
        root / "alpha.txt",
        root / "Documents" / "alpha.txt",
        expected_sha256=sha256_of(root / "alpha.txt"),
    )
    assert result.status == operations.DONE


def test_a_missing_source_is_skipped(run):
    root = run["root"]
    result = _move(
        run,
        root / "never_existed.txt",
        root / "Documents" / "never_existed.txt",
        expected_sha256="a" * 64,
        expected_size=1,
    )
    assert result.status == operations.SKIPPED
    assert "move_skipped" in _events(run)


def test_a_folder_is_never_moved(run):
    """D13: sub-folders are never entered and never moved."""
    root = run["root"]
    (root / "a_subfolder").mkdir()
    result = _move(
        run,
        root / "a_subfolder",
        root / "Documents" / "a_subfolder",
        expected_sha256="a" * 64,
        expected_size=0,
    )
    assert result.status == operations.SKIPPED
    assert (root / "a_subfolder").is_dir()


# Cross-drive.


def test_the_volume_check_sees_two_different_volumes():
    if platform.system() == "Windows":
        assert not operations.same_volume("C:/one.txt", "Z:/two.txt")
        assert operations.same_volume("C:/one.txt", "C:/sub/two.txt")
    else:
        assert operations.same_volume("/tmp/one.txt", "/tmp/two.txt")


def test_a_cross_drive_move_is_refused_and_not_copied(run, monkeypatch):
    """A copy would leave two files where the person approved one move, and
    the original would then need deleting, which the executor cannot do."""
    root = run["root"]
    monkeypatch.setattr(operations, "same_volume", lambda source, target: False)

    result = _move(run, root / "alpha.txt", root / "Documents" / "alpha.txt")

    assert result.status == operations.REFUSED
    assert result.reason == operations.CROSS_DRIVE
    assert (root / "alpha.txt").is_file()
    assert not (root / "Documents" / "alpha.txt").exists()


# Quarantine.


def test_quarantine_moves_into_the_quarantine_folder(run):
    root = run["root"]
    result = operations.quarantine(
        run["conn"],
        run["run_id"],
        root,
        root / "beta.txt",
        approval_id=run["approval_id"],
        expected_sha256=sha256_of(root / "beta.txt"),
        expected_size=4,
    )

    assert result.status == operations.DONE
    assert (paths.quarantine_dir(root) / "beta.txt").is_file()
    assert not (root / "beta.txt").exists()


def test_quarantine_records_the_date_it_entered(run):
    root = run["root"]
    operations.quarantine(
        run["conn"],
        run["run_id"],
        root,
        root / "beta.txt",
        approval_id=run["approval_id"],
        expected_sha256=sha256_of(root / "beta.txt"),
    )

    rows = store.quarantine_entries(run["conn"], run["run_id"])
    assert len(rows) == 1
    assert rows[0]["entered_at"]
    assert rows[0]["original_path"].endswith("beta.txt")


def test_quarantine_is_a_move_and_not_a_copy(run):
    root = run["root"]
    operations.quarantine(
        run["conn"],
        run["run_id"],
        root,
        root / "beta.txt",
        approval_id=run["approval_id"],
        expected_sha256=sha256_of(root / "beta.txt"),
    )
    assert not (root / "beta.txt").exists()


# Restore.


def test_restore_brings_a_file_back(run):
    root = run["root"]
    digest = sha256_of(root / "alpha.txt")
    _move(run, root / "alpha.txt", root / "Documents" / "alpha.txt")

    result = operations.restore(
        run["conn"],
        run["run_id"],
        root,
        root / "Documents" / "alpha.txt",
        root / "alpha.txt",
        approval_id=run["approval_id"],
        expected_sha256=digest,
    )

    assert result.status == operations.DONE
    assert (root / "alpha.txt").is_file()
    assert sha256_of(root / "alpha.txt") == digest


def test_restore_goes_through_the_same_path_gate(run, temp_area):
    """Undo is a file operation like any other and gets no shortcut."""
    root = run["root"]
    _move(run, root / "alpha.txt", root / "Documents" / "alpha.txt")

    result = operations.restore(
        run["conn"],
        run["run_id"],
        root,
        root / "Documents" / "alpha.txt",
        temp_area / "smuggled.txt",
        approval_id=run["approval_id"],
        expected_sha256=sha256_of(root / "Documents" / "alpha.txt"),
    )

    assert result.status == operations.REFUSED
    assert result.reason == paths.OUTSIDE_ROOT
    assert not (temp_area / "smuggled.txt").exists()


def test_restore_numbers_a_taken_place(run):
    root = run["root"]
    digest = sha256_of(root / "alpha.txt")
    _move(run, root / "alpha.txt", root / "Documents" / "alpha.txt")
    (root / "alpha.txt").write_text("someone put this here", encoding="utf-8")

    result = operations.restore(
        run["conn"],
        run["run_id"],
        root,
        root / "Documents" / "alpha.txt",
        root / "alpha.txt",
        approval_id=run["approval_id"],
        expected_sha256=digest,
    )

    assert result.status == operations.DONE
    assert Path(result.path_after).name == "alpha (2).txt"
    assert (root / "alpha.txt").read_text(encoding="utf-8") == "someone put this here"


# Locked files (docs/03: skipped and listed).


@pytest.mark.skipif(
    platform.system() != "Windows",
    reason="only Windows refuses to move a file that is open elsewhere",
)
def test_a_locked_file_is_skipped_and_listed(run):
    root = run["root"]
    digest = sha256_of(root / "alpha.txt")
    # An open handle is enough: the C runtime opens without FILE_SHARE_DELETE,
    # so Windows refuses to rename the file underneath it.
    with open(root / "alpha.txt", "rb"):
        result = _move(
            run,
            root / "alpha.txt",
            root / "Documents" / "alpha.txt",
            expected_sha256=digest,
        )

    assert result.status == operations.SKIPPED
    assert result.reason == operations.LOCKED
    assert (root / "alpha.txt").is_file()


@pytest.mark.skipif(
    platform.system() != "Windows", reason="see the test above"
)
def test_the_locked_skip_is_journaled(run):
    root = run["root"]
    with open(root / "alpha.txt", "rb"):
        _move(run, root / "alpha.txt", root / "Documents" / "alpha.txt")

    skipped = [
        row
        for row in journal.entries(run["conn"], run["run_id"])
        if row["event"] == "move_skipped"
    ]
    assert skipped
    assert operations.LOCKED in (skipped[-1]["output"] or "")
