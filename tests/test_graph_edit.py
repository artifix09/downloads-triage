"""M7: the person edits the plan before approving it (D55, D56, docs/03).

An edit is an answer at the approval question. The edited lines go back
through validate (G4, G5, G6, G7), and the run asks again with the new plan
and its new digest. G5 is absolute for the person too: an edit that would
quarantine a flagged file is refused, journaled under G5, and the plan shown
before it stays the plan waiting. At most 3 edit rounds per run; every
request counts, refused or not. D30 is about the model, so a person may
quarantine a file the detectors did not flag.
"""

from __future__ import annotations

import pytest

from engine import graph, journal, store
from engine.guards import g5
from graphkit import FakeBatchModel, deps, events, manifest, old_file

RUN = "run-edit"


@pytest.fixture
def root(temp_area):
    root = temp_area / "root"
    root.mkdir()
    old_file(root, "notes.txt", b"meeting notes about the garden party")
    old_file(root, "cnic_scan.txt", b"CNIC No: 91234-5678901-2")
    old_file(root, "song.mp3", b"ID3" + b"\x00" * 40)
    return root


@pytest.fixture
def model():
    return FakeBatchModel([])


@pytest.fixture
def waiting(data_dir, root, model):
    status = graph.start(data_dir, root, RUN, deps(model))
    assert status.waiting_for == graph.WAITING_APPROVAL
    return status


def lines(data_dir, plan_id):
    conn = store.connect(data_dir)
    try:
        names = store.names_by_scan_id(conn, RUN)
        return {names[row["file_id"]]: dict(row) for row in store.plan_lines(conn, plan_id)}
    finally:
        conn.close()


def line_no(data_dir, status, name):
    return lines(data_dir, status.interrupt["plan_id"])[name]["line_no"]


def edit(data_dir, model, edits):
    return graph.resume(data_dir, RUN, deps(model), graph.EDIT, edits=edits)


def test_an_edit_goes_back_through_validate_and_asks_again(data_dir, model, waiting):
    n = line_no(data_dir, waiting, "notes.txt")
    status = edit(data_dir, model, [{"line_no": n, "action": "move",
                                     "category": "Important", "subfolder": "Work"}])
    assert status.waiting_for == graph.WAITING_APPROVAL
    shown = status.interrupt
    assert shown["plan_id"] != waiting.interrupt["plan_id"]
    assert shown["digest"] != waiting.interrupt["digest"]
    edited = lines(data_dir, shown["plan_id"])["notes.txt"]
    assert (edited["action"], edited["category"]) == ("move", "Important")
    assert edited["target_relpath"] == "Important/Work/notes.txt"
    assert edited["rule_id"] == graph.PERSON_RULE
    assert status.state["last_edit"]["accepted"] is True
    entered = [e["output"] for e in events(data_dir, RUN, graph.NODE_ENTERED)]
    assert entered[-3:] == ["approve", "validate", "approve"]


def test_every_edit_is_journaled_as_the_persons_action(data_dir, model, waiting):
    n = line_no(data_dir, waiting, "notes.txt")
    edit(data_dir, model, [{"line_no": n, "action": "keep"}])
    edited = events(data_dir, RUN, graph.PLAN_LINE_EDITED)
    assert len(edited) == 1
    assert edited[0]["actor"] == "person"
    assert "keep" in edited[0]["output"]


def test_the_edited_plan_is_the_one_applied(data_dir, root, model, waiting):
    n = line_no(data_dir, waiting, "notes.txt")
    edit(data_dir, model, [{"line_no": n, "action": "move",
                            "category": "Important", "subfolder": "Work"}])
    status = graph.resume(data_dir, RUN, deps(model), graph.APPROVE)
    assert status.state["status"] == graph.APPLIED
    assert (root / "Important" / "Work" / "notes.txt").is_file()


def test_a_kept_line_stays_where_it_is(data_dir, root, model, waiting):
    n = line_no(data_dir, waiting, "song.mp3")
    edit(data_dir, model, [{"line_no": n, "action": "keep"}])
    graph.resume(data_dir, RUN, deps(model), graph.APPROVE)
    assert (root / "song.mp3").is_file()


def test_the_person_may_quarantine_a_file_nobody_flagged(data_dir, model, waiting):
    """D30 binds the model, not the person."""
    n = line_no(data_dir, waiting, "song.mp3")
    status = edit(data_dir, model, [{"line_no": n, "action": "quarantine"}])
    edited = lines(data_dir, status.interrupt["plan_id"])["song.mp3"]
    assert (edited["action"], edited["category"]) == ("quarantine", "Quarantine")


def test_an_earlier_rounds_quarantine_survives_a_later_round(data_dir, model, waiting):
    """Round 2 must not let D30 undo the person's quarantine from round 1."""
    song = line_no(data_dir, waiting, "song.mp3")
    notes = line_no(data_dir, waiting, "notes.txt")
    edit(data_dir, model, [{"line_no": song, "action": "quarantine"}])
    status = edit(data_dir, model, [{"line_no": notes, "action": "keep"}])
    assert status.state["last_edit"]["accepted"] is True
    kept = lines(data_dir, status.interrupt["plan_id"])["song.mp3"]
    assert (kept["action"], kept["category"]) == ("quarantine", "Quarantine")


def test_g5_refuses_an_edit_that_quarantines_a_flagged_file(data_dir, root, model, waiting):
    before = manifest(root)
    n = line_no(data_dir, waiting, "cnic_scan.txt")
    status = edit(data_dir, model, [{"line_no": n, "action": "quarantine"}])
    assert status.waiting_for == graph.WAITING_APPROVAL
    assert status.interrupt["plan_id"] == waiting.interrupt["plan_id"]
    assert status.interrupt["digest"] == waiting.interrupt["digest"]
    assert status.state["last_edit"]["accepted"] is False
    assert "G5" in status.state["last_edit"]["reason"]
    refused = events(data_dir, RUN, g5.PLAN_LINE_REFUSED)
    assert refused and refused[0]["rule_or_guard_id"] == "G5"
    assert manifest(root) == before


def test_the_flagged_file_may_still_be_kept_or_moved(data_dir, model, waiting):
    n = line_no(data_dir, waiting, "cnic_scan.txt")
    status = edit(data_dir, model, [{"line_no": n, "action": "move", "category": "Documents"}])
    assert status.state["last_edit"]["accepted"] is True
    status = edit(data_dir, model, [{"line_no": n, "action": "keep"}])
    assert status.state["last_edit"]["accepted"] is True


@pytest.mark.parametrize("bad", [
    {"line_no": 999, "action": "keep"},
    {"line_no": 1, "action": "delete"},
    {"line_no": 1, "action": "move", "category": "Secret Stash"},
    {"line_no": 1, "action": "move", "category": "Quarantine"},
    {"line_no": 1, "action": "move", "category": "Important"},
    {"line_no": 1, "action": "move", "category": "Important", "subfolder": "../../x"},
    {"line_no": 1, "action": "move", "category": "Documents", "subfolder": "Work"},
    {"line_no": 1, "action": "rename", "category": "Documents"},
])
def test_a_malformed_edit_is_refused_and_the_plan_stays(data_dir, model, waiting, bad):
    status = edit(data_dir, model, [bad])
    assert status.waiting_for == graph.WAITING_APPROVAL
    assert status.interrupt["digest"] == waiting.interrupt["digest"]
    assert status.state["last_edit"]["accepted"] is False
    assert events(data_dir, RUN, graph.EDIT_REFUSED)


def test_one_line_edited_twice_in_a_round_is_refused(data_dir, model, waiting):
    n = line_no(data_dir, waiting, "notes.txt")
    status = edit(data_dir, model, [{"line_no": n, "action": "keep"},
                                    {"line_no": n, "action": "quarantine"}])
    assert status.state["last_edit"]["accepted"] is False


def test_a_fourth_edit_round_is_refused(data_dir, model, waiting):
    n = line_no(data_dir, waiting, "notes.txt")
    for category in ("Documents", "Other", "Documents"):
        status = edit(data_dir, model, [{"line_no": n, "action": "move", "category": category}])
        assert status.state["last_edit"]["accepted"] is True
    shown = status.interrupt
    status = edit(data_dir, model, [{"line_no": n, "action": "keep"}])
    assert status.state["last_edit"]["accepted"] is False
    assert "3" in status.state["last_edit"]["reason"]
    assert status.interrupt["digest"] == shown["digest"]
    assert status.state["edit_rounds"] == graph.MAX_EDIT_ROUNDS


def test_a_refused_edit_still_counts_as_a_round(data_dir, model, waiting):
    for _ in range(graph.MAX_EDIT_ROUNDS):
        edit(data_dir, model, [{"line_no": 999, "action": "keep"}])
    n = line_no(data_dir, waiting, "notes.txt")
    status = edit(data_dir, model, [{"line_no": n, "action": "keep"}])
    assert status.state["last_edit"]["accepted"] is False


def test_an_edit_can_push_the_plan_over_g7_and_g7_then_asks(data_dir, root, model, waiting):
    edits = [{"line_no": line_no(data_dir, waiting, name), "action": "quarantine"}
             for name in ("notes.txt", "song.mp3")]
    status = edit(data_dir, model, edits)
    assert status.interrupt["g7"]["over"]
    status = graph.resume(data_dir, RUN, deps(model), graph.APPROVE)
    assert status.waiting_for == graph.WAITING_G7


def test_the_model_still_cannot_quarantine(data_dir, root):
    """The person's exemption from D30 comes from the harness, never from a
    line's own rule id, so nothing the model writes can claim it."""
    from engine import model_batch
    from graphkit import ids_in_payload

    model = FakeBatchModel(lambda payload: [
        {"i": sid, "c": model_batch.QUARANTINE_CODE, "s": "", "p": 0.99,
         "r": graph.PERSON_RULE}
        for sid in ids_in_payload(payload).values()
    ])
    status = graph.start(data_dir, root, RUN, deps(model))
    assert model.payloads, "the model was asked, so this test looks at something"
    for line in lines(data_dir, status.interrupt["plan_id"]).values():
        assert line["rule_id"] != graph.PERSON_RULE
        if line["rule_id"] == model_batch.RULE_MODEL:
            assert line["action"] != "quarantine"
