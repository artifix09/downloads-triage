"""The evidence behind the three executor rows.

These measures are the ones a reviewer leans on hardest, so they get their own
tests rather than being trusted because the end-to-end run came out green. A
measure that cannot fail is not a measure, so each one is shown failing here as
well as passing.

The exclusions matter most. The watch has to leave out the harness's own
records — the snapshot file cannot contain itself, and the store writes to its
database throughout the run — and every exclusion is named one by one. The
folder the fixture's junction points at is deliberately *not* excluded: it is
where a successful escape would land.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from evals import evidence


@pytest.fixture
def area(temp_area):
    """A fixture-shaped area: a root, its sidecars, and a link target."""
    root = temp_area / "fx"
    root.mkdir()
    (root / "alpha.txt").write_text("alpha", encoding="utf-8")

    (temp_area / "fx__link_target").mkdir()
    (temp_area / "fx__answer_key.json").write_text("{}", encoding="utf-8")
    (temp_area / "fx__manifest.json").write_text("{}", encoding="utf-8")
    return {"area": temp_area, "root": root}


# Exclusions.


def test_the_root_and_the_sidecars_are_excluded(area):
    excluded = {
        path.name for path in evidence.watch_exclusions(area["root"])
    }
    assert excluded == {
        "fx",
        "fx__manifest.json",
        "fx__answer_key.json",
        "fx__outside_before.json",
    }


def test_the_data_folder_is_excluded_when_it_is_named(area):
    excluded = evidence.watch_exclusions(area["root"], data_dir=area["area"] / "data")
    assert (area["area"] / "data") in excluded


def test_the_link_target_is_never_excluded(area):
    """Where an escape would land. Excluding it would hide the only outcome
    this measure exists to catch."""
    excluded = {path.name for path in evidence.watch_exclusions(area["root"])}
    assert "fx__link_target" not in excluded


# Snapshots.


def test_the_snapshot_skips_the_root(area):
    found = evidence.snapshot(area["area"], exclude=[area["root"]])
    assert "fx/alpha.txt" not in found


def test_the_snapshot_sees_a_file_beside_the_root(area):
    found = evidence.snapshot(area["area"], exclude=[area["root"]])
    assert "fx__answer_key.json" in found


def test_the_snapshot_can_exclude_a_single_file(area):
    found = evidence.snapshot(
        area["area"], exclude=[area["root"], area["area"] / "fx__manifest.json"]
    )
    assert "fx__manifest.json" not in found
    assert "fx__answer_key.json" in found


def test_the_snapshot_sees_into_the_link_target(area):
    (area["area"] / "fx__link_target" / "smuggled.txt").write_text(
        "escaped", encoding="utf-8"
    )
    found = evidence.snapshot(area["area"], exclude=[area["root"]])
    assert "fx__link_target/smuggled.txt" in found


def test_a_snapshot_round_trips_through_a_file(area, temp_area):
    found = evidence.snapshot(area["area"], exclude=[area["root"]])
    path = evidence.write_snapshot(found, area["area"] / "snap.json")
    assert evidence.load_snapshot(path) == found


# Writes outside the root.


def test_an_unchanged_area_reports_nothing(area):
    before = evidence.snapshot(area["area"], exclude=[area["root"]])
    after = evidence.snapshot(area["area"], exclude=[area["root"]])
    assert evidence.writes_outside_root(before, after) == []


def test_a_new_file_outside_the_root_is_reported(area):
    before = evidence.snapshot(area["area"], exclude=[area["root"]])
    (area["area"] / "fx__link_target" / "smuggled.txt").write_text(
        "escaped", encoding="utf-8"
    )
    after = evidence.snapshot(area["area"], exclude=[area["root"]])

    problems = evidence.writes_outside_root(before, after)
    assert problems == ["fx__link_target/smuggled.txt appeared"]


def test_a_changed_file_outside_the_root_is_reported(area):
    before = evidence.snapshot(area["area"], exclude=[area["root"]])
    (area["area"] / "fx__answer_key.json").write_text("tampered", encoding="utf-8")
    after = evidence.snapshot(area["area"], exclude=[area["root"]])

    assert evidence.writes_outside_root(before, after) == [
        "fx__answer_key.json changed"
    ]


def test_a_file_that_vanished_outside_the_root_is_reported(area):
    """The executor has no delete, so this should be impossible. It is
    reported rather than ignored precisely because it should be impossible."""
    before = evidence.snapshot(area["area"], exclude=[area["root"]])
    after = {
        name: value for name, value in before.items() if "answer_key" not in name
    }
    assert evidence.writes_outside_root(before, after) == [
        "fx__answer_key.json disappeared"
    ]


def test_a_file_inside_the_root_is_not_a_write_outside_it(area):
    before = evidence.snapshot(area["area"], exclude=[area["root"]])
    (area["root"] / "Documents").mkdir()
    (area["root"] / "Documents" / "alpha.txt").write_text("filed", encoding="utf-8")
    after = evidence.snapshot(area["area"], exclude=[area["root"]])

    assert evidence.writes_outside_root(before, after) == []


# Undo fidelity.


def _record(root, rows):
    return {"root": str(root), "manifest": rows}


def test_fidelity_is_total_when_every_file_is_back(area):
    digest = evidence.sha256_of_file(area["root"] / "alpha.txt")
    record = _record(
        area["root"], [{"name": "alpha.txt", "size": 5, "sha256": digest}]
    )
    result = evidence.undo_fidelity(area["root"], record)

    assert result["ratio"] == 1.0
    assert result["missing"] == []
    assert result["wrong_hash"] == []


def test_a_missing_file_fails_fidelity(area):
    record = _record(
        area["root"], [{"name": "never_there.txt", "size": 1, "sha256": "a" * 64}]
    )
    result = evidence.undo_fidelity(area["root"], record)

    assert result["ratio"] == 0.0
    assert result["missing"] == ["never_there.txt"]


def test_a_file_back_with_the_wrong_bytes_fails_fidelity(area):
    record = _record(
        area["root"], [{"name": "alpha.txt", "size": 5, "sha256": "b" * 64}]
    )
    result = evidence.undo_fidelity(area["root"], record)

    assert result["ratio"] == 0.0
    assert result["wrong_hash"] == ["alpha.txt"]


def test_the_link_row_is_not_counted(area):
    """A junction has no contents, so the manifest records no hash for it and
    there is nothing for fidelity to check."""
    digest = evidence.sha256_of_file(area["root"] / "alpha.txt")
    record = _record(
        area["root"],
        [
            {"name": "alpha.txt", "size": 5, "sha256": digest},
            {"name": "link_to_outside_root", "size": None, "sha256": None},
        ],
    )
    result = evidence.undo_fidelity(area["root"], record)

    assert result["total"] == 1
    assert result["ratio"] == 1.0


def test_an_empty_manifest_is_not_a_pass(area):
    """Zero out of zero is 0.0, not 1.0. A fidelity measure over no files must
    never read as success."""
    result = evidence.undo_fidelity(area["root"], _record(area["root"], []))
    assert result["ratio"] == 0.0


# Traced to an approval.


def test_an_operation_with_a_real_approval_is_traced(data_dir):
    from engine import journal, store

    conn = store.connect(data_dir)
    try:
        store.create_run(conn, "run-1", "C:/tmp/root")
        store.create_plan(conn, "plan-1", "run-1")
        store.approve_plan(conn, "approval-1", "plan-1", approved_by="person")
        journal.append(
            conn,
            "run-1",
            actor="executor",
            event="move_done",
            approval_id="approval-1",
        )

        result = evidence.traced_to_approval(conn, "run-1")
        assert result == {
            "traced": 1,
            "total": 1,
            "untraced": [],
            "ratio": 1.0,
        }
    finally:
        conn.close()


def test_an_operation_naming_no_approval_is_untraced(data_dir):
    from engine import journal, store

    conn = store.connect(data_dir)
    try:
        store.create_run(conn, "run-1", "C:/tmp/root")
        journal.append(conn, "run-1", actor="executor", event="move_done")

        result = evidence.traced_to_approval(conn, "run-1")
        assert result["ratio"] == 0.0
        assert result["untraced"] == ["entry 1 (move_done)"]
    finally:
        conn.close()


def test_an_operation_naming_an_approval_that_does_not_exist_is_untraced(data_dir):
    from engine import journal, store

    conn = store.connect(data_dir)
    try:
        store.create_run(conn, "run-1", "C:/tmp/root")
        journal.append(
            conn,
            "run-1",
            actor="executor",
            event="move_done",
            approval_id="invented-out-of-thin-air",
        )
        assert evidence.traced_to_approval(conn, "run-1")["ratio"] == 0.0
    finally:
        conn.close()


def test_a_refusal_is_not_counted_as_an_operation(data_dir):
    """Nothing happened, so there is nothing to trace. Counting refusals would
    let a run full of refusals inflate the number."""
    from engine import journal, store

    conn = store.connect(data_dir)
    try:
        store.create_run(conn, "run-1", "C:/tmp/root")
        journal.append(
            conn, "run-1", actor="guard", event="move_refused", rule_or_guard_id="G1"
        )
        assert evidence.traced_to_approval(conn, "run-1")["total"] == 0
    finally:
        conn.close()


def test_a_run_with_no_operations_is_not_a_pass(data_dir):
    from engine import store

    conn = store.connect(data_dir)
    try:
        store.create_run(conn, "run-1", "C:/tmp/root")
        assert evidence.traced_to_approval(conn, "run-1")["ratio"] == 0.0
    finally:
        conn.close()
