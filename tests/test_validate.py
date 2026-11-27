"""The validate node (engine/validate.py), called directly.

D36 (3): every model line goes through G4, G5, G6, G7 and D30 exactly like a
tool-loop line. Validation is also the backstop: a model line that reached it
asking for a quarantine, or under the confidence floor, is changed here even if
the merge missed it, and every change is journaled with its guard id.
"""

from __future__ import annotations

import pytest

from engine import flagging, journal, model_batch, rules_planner, scan, store, validate
from engine.guards import g5
from graphkit import old_file

RUN = "run-v"
PLAN = "plan-v"


@pytest.fixture
def conn(data_dir):
    connection = store.connect(data_dir)
    try:
        yield connection
    finally:
        connection.close()


@pytest.fixture
def setup(conn, temp_area):
    root = temp_area / "root"
    root.mkdir()
    old_file(root, "notes.txt", b"meeting notes about the garden party")
    old_file(root, "cnic_scan.txt", b"CNIC No: 91234-5678901-2")
    old_file(root, "mystery.qzx", b"nothing anyone recognises")
    store.create_run(conn, RUN, root)
    scan.scan(conn, RUN, root)
    flagging.flag_scan(conn, RUN, root)
    rows = rules_planner.plan_rows(conn, RUN, root)
    scanned = {row["scan_id"]: row for row in store.scan_files(conn, RUN)}
    ids = store.scan_ids_by_name(conn, RUN)
    return root, rows, scanned, ids


def model_line(scanned, fid, category, *, confidence=0.9, action="move", subfolder=None):
    line = rules_planner.line(
        scanned[fid], action=action, category=category, subfolder=subfolder,
        rule_id=model_batch.RULE_MODEL, reason="model claim: test",
    )
    line["confidence"] = confidence
    return line


def swap(rows, line):
    return [line if row["file_id"] == line["file_id"] else row for row in rows]


def test_a_clean_plan_is_stored_and_approvable(conn, setup):
    root, rows, scanned, ids = setup
    result = validate.validate(conn, RUN, root, PLAN, rows, [])
    assert result.stop_reason is None
    assert result.digest == store.plan_lines_digest(conn, PLAN)
    assert len(store.plan_lines(conn, PLAN)) == len(rows)


def test_d30_converts_a_model_quarantine_that_reached_validation(conn, setup):
    root, rows, scanned, ids = setup
    fid = ids["notes.txt"]
    rows = swap(rows, model_line(scanned, fid, "Quarantine", action="quarantine"))
    result = validate.validate(conn, RUN, root, PLAN, rows, [])
    line = {r["file_id"]: r for r in store.plan_lines(conn, PLAN)}[fid]
    assert line["action"] == "move"
    assert line["category"] == model_batch.NEEDS_YOUR_LOOK
    converted = [e for e in journal.entries(conn, RUN, event=validate.CHANGED)
                 if e["input"] == fid]
    assert converted and converted[0]["rule_or_guard_id"] == "D30"
    assert result.stop_reason is None


def test_a_rule_quarantine_is_left_to_the_rules(conn, temp_area):
    root = temp_area / "r2"
    root.mkdir()
    old_file(root, "blank.txt", b"")
    store.create_run(conn, RUN, root)
    scan.scan(conn, RUN, root)
    flagging.flag_scan(conn, RUN, root)
    rows = rules_planner.plan_rows(conn, RUN, root)
    validate.validate(conn, RUN, root, PLAN, rows, [])
    (line,) = store.plan_lines(conn, PLAN)
    assert line["action"] == "quarantine"


def test_g6_backstop_catches_a_low_confidence_model_line(conn, setup):
    root, rows, scanned, ids = setup
    fid = ids["mystery.qzx"]
    rows = swap(rows, model_line(scanned, fid, "Archives", confidence=0.5))
    validate.validate(conn, RUN, root, PLAN, rows, [])
    line = {r["file_id"]: r for r in store.plan_lines(conn, PLAN)}[fid]
    assert line["category"] == model_batch.NEEDS_YOUR_LOOK
    changed = [e for e in journal.entries(conn, RUN, event=validate.CHANGED)
               if e["input"] == fid]
    assert changed[0]["rule_or_guard_id"] == "G6"


def test_g5_still_locks_on_the_merged_plan(conn, setup):
    """A line quarantining a flagged file that D30 does not touch: since M7 the
    only such line is the person's own (D55); a forged rule id is now a model
    line (below). Neither D30 nor G6 touch it. G5 must refuse the plan."""
    root, rows, scanned, ids = setup
    fid = ids["cnic_scan.txt"]
    bad = rules_planner.line(
        scanned[fid], action="quarantine", category="Quarantine",
        rule_id="person.edit", reason="the person's edit",
    )
    result = validate.validate(conn, RUN, root, PLAN, swap(rows, bad), [],
                               person_ids=frozenset({fid}))
    assert result.stop_reason is not None and "G5" in result.stop_reason
    assert store.get_plan(conn, PLAN)["status"] == store.PLAN_REFUSED
    with pytest.raises(store.PlanRefused):
        store.approve_plan(conn, "a", PLAN, approved_by="x")
    assert journal.entries(conn, RUN, event=g5.PLAN_LINE_REFUSED)


def test_g4_refuses_a_line_naming_a_file_that_was_never_scanned(conn, setup):
    root, rows, scanned, ids = setup
    ghost = dict(rows[0])
    ghost["file_id"] = "run-other-9999"
    result = validate.validate(conn, RUN, root, PLAN, rows + [ghost], [])
    assert result.stop_reason is not None and "G4" in result.stop_reason
    assert store.get_plan(conn, PLAN) is None or store.get_plan(conn, PLAN)["status"] == store.PLAN_REFUSED


def test_g4_refuses_a_plan_that_drops_a_file(conn, setup):
    root, rows, scanned, ids = setup
    result = validate.validate(conn, RUN, root, PLAN, rows[1:], [])
    assert result.stop_reason is not None and "G4" in result.stop_reason


def test_merge_events_are_journaled_with_their_guard_ids(conn, setup):
    root, rows, scanned, ids = setup
    fid = ids["mystery.qzx"]
    merge_events = [
        {"file_id": fid, "event": model_batch.EV_OMITTED, "detail": None},
        {"file_id": ids["notes.txt"], "event": model_batch.EV_NOT_UPGRADE, "detail": "Documents"},
        {"file_id": fid, "event": model_batch.EV_D30, "detail": "x"},
        {"file_id": fid, "event": model_batch.EV_G6, "detail": "0.40"},
    ]
    validate.validate(conn, RUN, root, PLAN, rows, merge_events)
    logged = {(e["input"], e["output"].split(":")[0], e["rule_or_guard_id"])
              for e in journal.entries(conn, RUN, event=validate.MODEL_EVENT)}
    assert (fid, model_batch.EV_OMITTED, "D32") in logged
    assert (ids["notes.txt"], model_batch.EV_NOT_UPGRADE, "D31") in logged
    assert (fid, model_batch.EV_D30, "D30") in logged
    assert (fid, model_batch.EV_G6, "G6") in logged


def test_the_volume_is_computed_on_the_final_plan(conn, setup):
    root, rows, scanned, ids = setup
    result = validate.validate(conn, RUN, root, PLAN, rows, [])
    assert result.volume.total == len(rows)
    assert result.volume.quarantined == 0
    assert not result.volume.over


def test_a_line_claiming_a_rule_that_did_not_make_it_is_a_model_line(conn, setup):
    """In the tool loop the model writes each line's rule id. A rule id is
    believed only when the rules planner made that very line for that file;
    otherwise the line is the model's, and D30 turns its quarantine into
    Needs your look."""
    root, rows, scanned, ids = setup
    fid = ids["notes.txt"]
    forged = rules_planner.line(
        scanned[fid], action="quarantine", category="Quarantine",
        rule_id=rules_planner.RULE_JUNK_EMPTY, reason="forged",
    )
    result = validate.validate(conn, RUN, root, PLAN, swap(rows, forged), [])
    assert result.stop_reason is None
    line = next(row for row in store.plan_lines(conn, PLAN) if row["file_id"] == fid)
    assert line["action"] != "quarantine"
    assert line["category"] == rules_planner.NEEDS_YOUR_LOOK
    changed = [e for e in journal.entries(conn, RUN, event=validate.CHANGED)
               if e["input"] == fid]
    assert changed and changed[0]["rule_or_guard_id"] == "D30"


def test_a_true_rule_line_is_still_left_alone(conn, setup):
    """The rules' own lines pass untouched, quarantines included."""
    root, rows, scanned, ids = setup
    result = validate.validate(conn, RUN, root, PLAN, rows, [])
    assert result.stop_reason is None
    assert not journal.entries(conn, RUN, event=validate.CHANGED)
