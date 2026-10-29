"""Undo: whole run, single files, and the awkward cases.

M2 brief item 7, and the owner's changes of 2026-10-29:

- undo goes through the same G1 path gate and the same verify-after-write as
  apply. It is a file operation like any other and gets no shortcut.
- undo does not remove the folders apply created, because `rmdir` is a delete
  and the executor has none. The empty folders stay and the summary lists them.

The last one is worth being plain about: after a perfect undo the root is not
byte-identical to how it started. Every file is back where it was with the same
hash, and a few empty folders remain. That is the honest consequence of having
no delete, and the fidelity check allows exactly those folders and nothing else.
"""

from __future__ import annotations

from pathlib import Path

import pytest

from conftest import sha256_of
from engine import journal, paths, store
from executor import apply, undo

PLAN = (
    ("alpha.txt", "move", "Documents", "Documents/alpha.txt"),
    ("beta.txt", "quarantine", "Quarantine", None),
    ("gamma.pdf", "move", "Important", "Important/Finance/gamma.pdf"),
)


@pytest.fixture
def applied(data_dir, tiny_root):
    """A run whose three-line plan has been applied."""
    conn = store.connect(data_dir)
    store.create_run(conn, "run-1", tiny_root)
    store.create_plan(conn, "plan-1", "run-1")

    before = {}
    for line_no, (name, action, category, target) in enumerate(PLAN, start=1):
        before[name] = sha256_of(tiny_root / name)
        store.add_plan_line(
            conn,
            "plan-1",
            line_no,
            file_id=name,
            action=action,
            category=category,
            reason="for the test",
            rule_id="test.plan",
            confidence=0.9,
            source_relpath=name,
            target_relpath=target,
            expected_sha256=before[name],
            expected_size=(tiny_root / name).stat().st_size,
        )

    store.approve_plan(conn, "approval-1", "plan-1", approved_by="person")
    summary = apply.apply_plan(conn, "run-1", "plan-1", tiny_root)
    assert len(summary["done"]) == 3

    try:
        yield {
            "conn": conn,
            "root": tiny_root,
            "run_id": "run-1",
            "before": before,
            "apply_summary": summary,
        }
    finally:
        conn.close()


def _events(applied):
    return [row["event"] for row in journal.entries(applied["conn"], applied["run_id"])]


# The whole run.


def test_undo_puts_every_file_back(applied):
    root = applied["root"]
    result = undo.undo_run(applied["conn"], applied["run_id"], root)

    assert len(result["restored"]) == 3
    for name in applied["before"]:
        assert (root / name).is_file(), f"{name} did not come back"


def test_every_restored_file_hashes_to_what_it_did_before(applied):
    root = applied["root"]
    undo.undo_run(applied["conn"], applied["run_id"], root)

    for name, digest in applied["before"].items():
        assert sha256_of(root / name) == digest


def test_nothing_is_left_in_the_category_folders(applied):
    root = applied["root"]
    undo.undo_run(applied["conn"], applied["run_id"], root)

    for folder in ("Documents", "Important", paths.QUARANTINE_FOLDER):
        path = root / folder
        if path.exists():
            assert list(path.rglob("*.txt")) == []
            assert list(path.rglob("*.pdf")) == []


def test_the_folders_apply_created_are_left_in_place_and_listed(applied):
    """rmdir is a delete, and the executor has none."""
    root = applied["root"]
    result = undo.undo_run(applied["conn"], applied["run_id"], root)

    assert result["folders_left"]
    for folder in result["folders_left"]:
        assert Path(folder).is_dir()
    names = {Path(folder).name for folder in result["folders_left"]}
    assert {"Documents", "Important", "Finance", paths.QUARANTINE_FOLDER} <= names


def test_every_folder_left_behind_is_empty(applied):
    root = applied["root"]
    result = undo.undo_run(applied["conn"], applied["run_id"], root)

    for folder in result["folders_left"]:
        leftovers = [child for child in Path(folder).iterdir() if child.is_file()]
        assert leftovers == []


def test_undo_is_journaled(applied):
    undo.undo_run(applied["conn"], applied["run_id"], applied["root"])
    events = _events(applied)

    assert "undo_started" in events
    assert "undo_finished" in events
    assert events.count("restore_done") == 3


def test_the_chain_is_intact_after_an_undo(applied):
    undo.undo_run(applied["conn"], applied["run_id"], applied["root"])
    assert journal.verify_chain(applied["conn"], applied["run_id"]) == []


def test_undoing_twice_over_does_nothing_the_second_time(applied):
    conn = applied["conn"]
    undo.undo_run(conn, applied["run_id"], applied["root"])
    again = undo.undo_run(conn, applied["run_id"], applied["root"])

    assert again["restored"] == []
    assert again["left_alone"] == []


# Single files.


def test_a_single_file_undo_restores_only_that_file(applied):
    root = applied["root"]
    result = undo.undo_file_ids(
        applied["conn"], applied["run_id"], root, ["alpha.txt"]
    )

    assert len(result["restored"]) == 1
    assert (root / "alpha.txt").is_file()
    assert not (root / "beta.txt").exists()
    assert (paths.quarantine_dir(root) / "beta.txt").is_file()


def test_a_single_file_undo_can_be_followed_by_the_rest(applied):
    conn = applied["conn"]
    root = applied["root"]
    undo.undo_file_ids(conn, applied["run_id"], root, ["alpha.txt"])
    rest = undo.undo_run(conn, applied["run_id"], root)

    assert len(rest["restored"]) == 2
    for name in applied["before"]:
        assert (root / name).is_file()


def test_an_unknown_file_id_restores_nothing(applied):
    result = undo.undo_file_ids(
        applied["conn"], applied["run_id"], applied["root"], ["never_planned.txt"]
    )
    assert result["restored"] == []


# The original place is taken.


def test_a_taken_place_gets_a_number(applied):
    root = applied["root"]
    (root / "alpha.txt").write_text("someone downloaded this again", encoding="utf-8")

    result = undo.undo_run(applied["conn"], applied["run_id"], root)
    restored = {Path(item.path_after).name for item in result["restored"]}

    assert "alpha (2).txt" in restored
    assert (root / "alpha.txt").read_text(encoding="utf-8") == (
        "someone downloaded this again"
    )


def test_the_numbered_restore_still_hashes_correctly(applied):
    root = applied["root"]
    (root / "alpha.txt").write_text("someone downloaded this again", encoding="utf-8")
    undo.undo_run(applied["conn"], applied["run_id"], root)

    assert sha256_of(root / "alpha (2).txt") == applied["before"]["alpha.txt"]


# The person has since moved or changed the file.


def test_a_file_the_person_moved_away_is_left_alone_and_reported(applied):
    root = applied["root"]
    moved = root / "Documents" / "alpha.txt"
    elsewhere = root / "Documents" / "alpha_moved_by_hand.txt"
    moved.rename(elsewhere)

    result = undo.undo_run(applied["conn"], applied["run_id"], root)

    assert len(result["restored"]) == 2
    assert len(result["left_alone"]) == 1
    assert "alpha.txt" in result["left_alone"][0]["file_id"]
    assert elsewhere.is_file()


def test_a_file_the_person_changed_is_left_alone(applied):
    """G9 again, this time on the way back: the bytes are not the ones undo
    was asked to put back, so putting them back would lose the person's work."""
    root = applied["root"]
    (root / "Documents" / "alpha.txt").write_text("edited since", encoding="utf-8")

    result = undo.undo_run(applied["conn"], applied["run_id"], root)

    assert len(result["left_alone"]) == 1
    assert result["left_alone"][0]["guard_id"] == "G9"
    assert (root / "Documents" / "alpha.txt").read_text(encoding="utf-8") == (
        "edited since"
    )
    assert not (root / "alpha.txt").exists()


def test_a_left_alone_file_is_journaled(applied):
    root = applied["root"]
    (root / "Documents" / "alpha.txt").write_text("edited since", encoding="utf-8")
    undo.undo_run(applied["conn"], applied["run_id"], root)

    assert "undo_left_alone" in _events(applied)


def test_a_left_alone_file_can_still_be_undone_later(applied):
    """It was reported, not written off. Put the bytes back and undo works."""
    conn = applied["conn"]
    root = applied["root"]
    moved = root / "Documents" / "alpha.txt"
    original = moved.read_bytes()
    moved.write_text("edited since", encoding="utf-8")

    first = undo.undo_run(conn, applied["run_id"], root)
    assert len(first["left_alone"]) == 1

    moved.write_bytes(original)
    second = undo.undo_run(conn, applied["run_id"], root)

    assert len(second["restored"]) == 1
    assert (root / "alpha.txt").is_file()


# Undo of undo.


def test_an_undo_can_itself_be_undone(applied):
    conn = applied["conn"]
    root = applied["root"]
    undo.undo_run(conn, applied["run_id"], root)
    assert (root / "alpha.txt").is_file()

    again = undo.undo_run(conn, applied["run_id"], root, redo=True)

    assert len(again["restored"]) == 3
    assert (root / "Documents" / "alpha.txt").is_file()
    assert not (root / "alpha.txt").exists()


def test_the_chain_survives_an_undo_of_an_undo(applied):
    conn = applied["conn"]
    undo.undo_run(conn, applied["run_id"], applied["root"])
    undo.undo_run(conn, applied["run_id"], applied["root"], redo=True)
    assert journal.verify_chain(conn, applied["run_id"]) == []


# Undo obeys G1.


def test_undo_refuses_a_journal_path_outside_the_root(applied, temp_area):
    """The journal is the executor's instruction sheet on the way back, so it
    is checked like any other input. Tampering with it needs the append-only
    triggers dropped, which is what makes this test possible and also what
    makes it unrealistic: the point is that G1 is the backstop even then."""
    conn = applied["conn"]
    conn.execute("DROP TRIGGER journal_is_append_only_update")
    conn.commit()
    conn.execute(
        "UPDATE journal SET path_before = ? WHERE event = 'move_done'"
        " AND input = 'alpha.txt'",
        (str(temp_area / "smuggled.txt"),),
    )
    conn.commit()

    result = undo.undo_run(conn, applied["run_id"], applied["root"])

    assert not (temp_area / "smuggled.txt").exists()
    refused = [item for item in result["left_alone"] if item["guard_id"] == "G1"]
    assert len(refused) == 1
    assert refused[0]["reason"] == paths.OUTSIDE_ROOT


# An armed fault is never silent, on the way back either.


def test_undo_announces_an_armed_fault(data_dir, tiny_root, monkeypatch):
    from executor import operations

    conn = store.connect(data_dir)
    try:
        store.create_run(conn, "run-1", tiny_root)
        store.create_plan(conn, "plan-1", "run-1")
        digest = sha256_of(tiny_root / "alpha.txt")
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
            expected_sha256=digest,
            expected_size=(tiny_root / "alpha.txt").stat().st_size,
        )
        store.approve_plan(conn, "approval-1", "plan-1", approved_by="person")
        apply.apply_plan(conn, "run-1", "plan-1", tiny_root)

        monkeypatch.setenv("TRIAGE_FAULT_DISK_FULL_AFTER", "0")
        result = undo.undo_run(conn, "run-1", tiny_root)

        assert len(result["restored"]) == 1
        assert (tiny_root / "alpha.txt").is_file()
        assert "fault_injection_active" in [
            row["event"] for row in journal.entries(conn, "run-1")
        ]
    finally:
        conn.close()
