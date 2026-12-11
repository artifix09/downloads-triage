"""M8, D64: GET /history/<run>, a past run's lines and what became of each.

The History screen shows a run's lines, asks Why? of one, and undoes chosen
lines. M7 listed only runs. The endpoint is read-only: the lines of the plan
the person was shown (the approved one, else the last one shown), labelled as
GET /plan labels them (G8), each with its outcome read from the journal.
"""

from __future__ import annotations

from engine import graph, store
from test_api_runs import (AUTH, Factory, approve, client, factory, finished,  # noqa: F401
                           make_client, root, start_and_wait, the_plan, wait_for)

OUTCOMES = {"kept", "moved", "undone", "not moved"}


def run_to_done(client):
    run_id = start_and_wait(client)
    plan = the_plan(client)
    assert approve(client, plan).status_code == 202
    wait_for(client, finished)
    return run_id, plan


def lines_of(client, run_id):
    response = client.get(f"/history/{run_id}", headers=AUTH)
    assert response.status_code == 200, response.text
    return response.json()


def test_an_applied_run_lists_every_line_of_its_approved_plan(client):
    run_id, plan = run_to_done(client)
    body = lines_of(client, run_id)
    assert body["run_id"] == run_id
    assert body["plan_id"] == plan["plan_id"]
    assert body["status"] == graph.APPLIED
    assert [line["line_no"] for line in body["lines"]] == [
        line["line_no"] for line in plan["lines"]]
    shown = {line["file_id"]: line for line in plan["lines"]}
    for line in body["lines"]:
        assert line["untrusted_name"] == shown[line["file_id"]]["untrusted_name"]
        assert "name" not in line, "a file name is only ever labelled untrusted (G8)"
        assert line["outcome"] in OUTCOMES
        expected = "kept" if line["action"] == "keep" else "moved"
        assert line["outcome"] == expected, line


def test_the_lines_carry_what_the_plan_review_showed(client):
    run_id, plan = run_to_done(client)
    fields = {"line_no", "file_id", "untrusted_name", "action", "category", "target",
              "confidence", "rule_id", "reason", "detectors", "outcome"}
    for line in lines_of(client, run_id)["lines"]:
        assert set(line) == fields


def test_after_undoing_one_line_only_that_line_is_undone(client):
    run_id, plan = run_to_done(client)
    moved = next(line for line in plan["lines"] if line["action"] != "keep")
    response = client.post("/undo", headers=AUTH,
                           json={"run_id": run_id, "file_ids": [moved["file_id"]]})
    assert response.status_code == 202, response.text
    wait_for(client, finished)
    outcomes = {line["file_id"]: line["outcome"] for line in lines_of(client, run_id)["lines"]}
    assert outcomes[moved["file_id"]] == "undone"
    others = [o for fid, o in outcomes.items() if fid != moved["file_id"]]
    assert others and "undone" not in others


def test_after_a_whole_undo_every_moved_line_is_undone(client):
    run_id, plan = run_to_done(client)
    assert client.post("/undo", headers=AUTH, json={"run_id": run_id}).status_code == 202
    wait_for(client, finished)
    body = lines_of(client, run_id)
    assert body["status"] == graph.UNDONE
    for line in body["lines"]:
        assert line["outcome"] == ("kept" if line["action"] == "keep" else "undone")


def test_a_cancelled_run_moved_nothing(client):
    run_id = start_and_wait(client)
    plan = the_plan(client)
    assert client.post("/cancel", headers=AUTH, json={}).status_code == 202
    wait_for(client, finished)
    body = lines_of(client, run_id)
    assert body["plan_id"] == plan["plan_id"]
    assert {line["outcome"] for line in body["lines"]} == {"not moved"}


def test_a_run_waiting_for_approval_shows_its_plan_and_nothing_moved(client):
    run_id = start_and_wait(client)
    body = lines_of(client, run_id)
    assert body["plan_id"] == the_plan(client)["plan_id"]
    assert {line["outcome"] for line in body["lines"]} == {"not moved"}


def test_an_unknown_run_is_404(client):
    assert client.get("/history/run-nobody", headers=AUTH).status_code == 404


def test_a_run_on_another_folder_is_404(client, root, data_dir, temp_area):
    other = temp_area / "elsewhere"
    other.mkdir()
    conn = store.connect(data_dir)
    try:
        store.create_run(conn, "run-elsewhere", other)
    finally:
        conn.close()
    assert client.get("/history/run-elsewhere", headers=AUTH).status_code == 404


def test_it_needs_the_token(client):
    run_id, _ = run_to_done(client)
    assert client.get(f"/history/{run_id}").status_code == 401


def test_it_only_reads(client, root):
    from graphkit import manifest

    run_id, _ = run_to_done(client)
    before = manifest(root)
    conn_before = lines_of(client, run_id)
    assert lines_of(client, run_id) == conn_before
    assert manifest(root) == before


# D72: plan acceptance, the share of an approved plan's lines approved as
# first proposed. A line the person changed carries the rule id person.edit
# (D55); every other line is as the engine proposed it.


def test_an_unedited_approved_plan_is_accepted_in_full(client):
    run_id, plan = run_to_done(client)
    acceptance = lines_of(client, run_id)["acceptance"]
    assert acceptance == {"lines": len(plan["lines"]), "as_proposed": len(plan["lines"])}


def test_each_edited_line_lowers_acceptance_by_one(client):
    from test_api_runs import edit, line_for, waiting_for

    run_id = start_and_wait(client)
    plan = the_plan(client)
    changes = [{"line_no": line_for(plan, "song.mp3")["line_no"], "action": "keep"},
               {"line_no": line_for(plan, "notes.txt")["line_no"], "action": "move",
                "category": "Important", "subfolder": "Work"}]
    assert edit(client, plan, changes).status_code == 202
    wait_for(client, waiting_for(graph.WAITING_APPROVAL))
    edited = the_plan(client)
    assert approve(client, edited).status_code == 202
    wait_for(client, finished)
    acceptance = lines_of(client, run_id)["acceptance"]
    assert acceptance == {"lines": len(edited["lines"]), "as_proposed": len(edited["lines"]) - 2}


def test_a_run_with_no_approved_plan_has_no_acceptance(client):
    run_id = start_and_wait(client)
    assert lines_of(client, run_id)["acceptance"] is None
    assert client.post("/cancel", headers=AUTH, json={}).status_code == 202
    wait_for(client, finished)
    assert lines_of(client, run_id)["acceptance"] is None
