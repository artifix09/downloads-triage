"""M7 step 2: runs over the engine API (D51, D53, D54's rule-only mode).

Every test drives the real graph through HTTP on a small temporary root, with
a fake batch model (CI has no model). The person's answers are the requests:
start, read the plan, approve or cancel, undo. Nothing may move before an
approval of the plan exactly as it was shown.
"""

from __future__ import annotations

import time
from pathlib import Path

import pytest
from starlette.testclient import TestClient

from engine import graph, journal, store
from engine.api import app as api_app
from graphkit import FakeBatchModel, deps as fake_deps, manifest, old_file, small_root

PORT = 8124
BASE = f"http://127.0.0.1:{PORT}"
TOKEN = "k" * 43
AUTH = {"Authorization": f"Bearer {TOKEN}"}


class Factory:
    """The launcher's deps factory, with the fake model for the model modes."""

    def __init__(self):
        self.models = []
        self.modes = []

    def __call__(self, mode):
        self.modes.append(mode)
        if mode == "rules":
            return graph.Deps(classifier=graph.RulesClassifier(), sleep=lambda s: None)
        model = FakeBatchModel([])
        self.models.append(model)
        return fake_deps(model)


@pytest.fixture
def root(temp_area):
    return small_root(temp_area)


@pytest.fixture
def factory():
    return Factory()


def make_client(root, data_dir, factory):
    context = api_app.EngineContext(root=Path(root), data_dir=Path(data_dir),
                                    deps_factory=factory)
    return TestClient(api_app.create_app(context, token=TOKEN, port=PORT), base_url=BASE)


@pytest.fixture
def client(root, data_dir, factory):
    with make_client(root, data_dir, factory) as c:
        yield c


def current(client):
    response = client.get("/history", headers=AUTH)
    assert response.status_code == 200
    return response.json()["current"]


def wait_for(client, condition, timeout=60):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        now = current(client)
        if now is not None and condition(now):
            return now
        time.sleep(0.05)
    raise AssertionError(f"timed out; current is {current(client)}")


def waiting_for(what):
    return lambda now: now["waiting_for"] == what


def finished(now):
    return now["state"] == "finished"


def start(client, expect=202):
    response = client.post("/start", headers=AUTH, json={})
    assert response.status_code == expect, response.text
    return response.json()


def start_and_wait(client):
    run_id = start(client)["run_id"]
    wait_for(client, waiting_for(graph.WAITING_APPROVAL))
    return run_id


def the_plan(client):
    response = client.get("/plan", headers=AUTH)
    assert response.status_code == 200, response.text
    return response.json()


def approve(client, plan, **extra):
    return client.post("/approve", headers=AUTH,
                       json={"plan_id": plan["plan_id"], "digest": plan["digest"], **extra})


# Start, and one run at a time (D53).


def test_start_runs_to_the_approval_question_and_moves_nothing(client, root):
    before = manifest(root)
    run_id = start(client)["run_id"]
    now = wait_for(client, waiting_for(graph.WAITING_APPROVAL))
    assert now["run_id"] == run_id
    assert manifest(root) == before


def test_a_second_start_while_a_run_is_open_is_refused(client):
    start_and_wait(client)
    response = client.post("/start", headers=AUTH, json={})
    assert response.status_code == 409


def test_start_takes_no_fields(client):
    response = client.post("/start", headers=AUTH, json={"root": "C:\\Users"})
    assert response.status_code == 400


# The plan.


def test_the_plan_shows_every_file_with_its_name_labelled_untrusted(client):
    start_and_wait(client)
    plan = the_plan(client)
    names = sorted(line["untrusted_name"] for line in plan["lines"])
    assert names == ["blank.txt", "invoice.pdf", "mystery.qzx", "notes.txt", "song.mp3"]
    assert "name" not in plan["lines"][0]
    assert plan["digest"] and plan["plan_id"]
    assert set(plan["g7"]) >= {"over", "share"}


def test_there_is_no_plan_when_nothing_is_waiting(client):
    assert client.get("/plan", headers=AUTH).status_code == 409


# Approve, bound to the plan as it was shown.


def test_approve_applies_the_plan_shown(client, root, data_dir):
    before = manifest(root)
    run_id = start_and_wait(client)
    plan = the_plan(client)
    assert approve(client, plan).status_code == 202
    now = wait_for(client, finished)
    assert now["status"] == graph.APPLIED
    assert manifest(root) != before
    conn = store.connect(data_dir)
    try:
        approved = journal.entries(conn, run_id, event=graph.PLAN_APPROVED)
        assert len(approved) == 1 and "the person" in approved[0]["output"]
        assert not journal.verify_chain(conn, run_id)
    finally:
        conn.close()


def test_approving_another_digest_is_refused_and_moves_nothing(client, root):
    before = manifest(root)
    start_and_wait(client)
    plan = the_plan(client)
    response = approve(client, {**plan, "digest": "0" * 64})
    assert response.status_code == 409
    assert current(client)["waiting_for"] == graph.WAITING_APPROVAL
    assert manifest(root) == before


def test_approve_with_an_unknown_field_is_refused(client):
    start_and_wait(client)
    plan = the_plan(client)
    assert approve(client, plan, root="elsewhere").status_code == 400


def test_a_body_that_is_not_json_is_refused(client):
    start_and_wait(client)
    response = client.post("/approve", headers={**AUTH, "Content-Type": "application/json"},
                           content=b"not json")
    assert response.status_code == 400


def test_approve_when_nothing_is_waiting_is_refused(client):
    response = client.post("/approve", headers=AUTH, json={"plan_id": "x", "digest": "y"})
    assert response.status_code == 409


# Cancel.


def test_cancel_moves_nothing_and_frees_the_engine_for_a_new_run(client, root):
    before = manifest(root)
    start_and_wait(client)
    assert client.post("/cancel", headers=AUTH, json={}).status_code == 202
    now = wait_for(client, finished)
    assert now["status"] == graph.CANCELLED
    assert manifest(root) == before
    start(client)


# G7's second confirmation is its own request.


@pytest.fixture
def junk_root(temp_area):
    """Four empty files and one document: the rules quarantine 80%, over G7."""
    root = Path(temp_area) / "root"
    root.mkdir()
    for n in range(4):
        old_file(root, f"empty_{n}.txt", b"")
    old_file(root, "notes.txt", b"meeting notes about the garden party")
    return root


@pytest.mark.parametrize("confirm, status", [(True, graph.APPLIED), (False, graph.CANCELLED)])
def test_g7_asks_a_second_time_and_the_answer_decides(junk_root, data_dir, factory,
                                                        confirm, status):
    before = manifest(junk_root)
    with make_client(junk_root, data_dir, factory) as client:
        start_and_wait(client)
        plan = the_plan(client)
        assert plan["g7"]["over"]
        assert approve(client, plan).status_code == 202
        wait_for(client, waiting_for(graph.WAITING_G7))
        assert approve(client, plan, second_confirmation=confirm).status_code == 202
        now = wait_for(client, finished)
    assert now["status"] == status
    assert (manifest(junk_root) != before) == confirm


# Undo, why, history.


def test_undo_restores_every_file(client, root):
    before = manifest(root)
    run_id = start_and_wait(client)
    approve(client, the_plan(client))
    wait_for(client, finished)
    response = client.post("/undo", headers=AUTH, json={"run_id": run_id})
    assert response.status_code == 202
    wait_for(client, lambda now: now["state"] == "finished" and now["task"] == "undo")
    assert manifest(root) == before


def test_undo_of_a_run_that_is_still_open_is_refused(client):
    run_id = start_and_wait(client)
    assert client.post("/undo", headers=AUTH, json={"run_id": run_id}).status_code == 409


def test_undo_of_an_unknown_run_is_refused(client):
    assert client.post("/undo", headers=AUTH, json={"run_id": "run-nope"}).status_code == 404


def test_why_answers_for_a_line(client):
    run_id = start_and_wait(client)
    response = client.get(f"/history/{run_id}/why/1", headers=AUTH)
    assert response.status_code == 200
    assert "decision" in response.json()["why"]


def test_why_for_a_line_that_does_not_exist_is_404(client):
    run_id = start_and_wait(client)
    assert client.get(f"/history/{run_id}/why/999", headers=AUTH).status_code == 404


def test_history_lists_the_runs_newest_first(client):
    first = start_and_wait(client)
    client.post("/cancel", headers=AUTH, json={})
    wait_for(client, finished)
    second = start_and_wait(client)
    runs = client.get("/history", headers=AUTH).json()["runs"]
    assert [run["run_id"] for run in runs][:2] == [second, first]


# Settings: the mode only; nothing that names a place or a guard (D51).


def test_the_default_mode_is_the_local_model(client):
    settings = client.get("/settings", headers=AUTH).json()
    assert settings["mode"] == "local"
    # M10 (D75): the cloud mode joined them; it is rule-only until the person
    # has chosen a provider, set a key and accepted the warning.
    assert set(settings["modes"]) == {"local", "small", "rules", "cloud"}


def test_the_mode_can_be_changed_and_is_kept(client, root, data_dir, factory):
    assert client.put("/settings", headers=AUTH, json={"mode": "rules"}).status_code == 200
    with make_client(root, data_dir, factory) as again:
        assert again.get("/settings", headers=AUTH).json()["mode"] == "rules"


@pytest.mark.parametrize("body", [
    {"mode": "gemini"}, {"mode": 3}, {"root": "C:\\"}, {"rename_enabled": True},
    {"mode": "rules", "g6": 0.1},
])
def test_settings_refuse_anything_else(client, body):
    assert client.put("/settings", headers=AUTH, json=body).status_code == 400


# Rule-only mode (D54: no model, or a wrong digest).


def test_rule_only_mode_never_asks_a_model(client, data_dir, factory):
    client.put("/settings", headers=AUTH, json={"mode": "rules"})
    run_id = start_and_wait(client)
    assert factory.modes == ["rules"]
    assert factory.models == []
    assert len(the_plan(client)["lines"]) == 5
    conn = store.connect(data_dir)
    try:
        assert journal.entries(conn, run_id, event="model_not_used")
        assert not journal.entries(conn, run_id, event="model_batch_sent")
    finally:
        conn.close()


# A run waiting for approval survives a restart of the engine (D53).


def test_a_waiting_run_is_found_again_after_a_restart(root, data_dir, factory):
    before = manifest(root)
    with make_client(root, data_dir, factory) as first:
        run_id = start_and_wait(first)
        plan = the_plan(first)
    with make_client(root, data_dir, factory) as second:
        now = current(second)
        assert now["run_id"] == run_id
        assert now["waiting_for"] == graph.WAITING_APPROVAL
        assert the_plan(second)["digest"] == plan["digest"]
        assert approve(second, plan).status_code == 202
        assert wait_for(second, finished)["status"] == graph.APPLIED
    assert manifest(root) != before


# A run that halts during apply offers Undo (docs/03). Both answers end it, so
# a halted run can never leave the engine busy for good.


@pytest.fixture
def halting(monkeypatch):
    from executor import fault

    monkeypatch.setenv(fault.DISK_FULL_AFTER, "1")


def halt(client):
    run_id = start_and_wait(client)
    approve(client, the_plan(client))
    wait_for(client, waiting_for(graph.WAITING_UNDO))
    return run_id


def test_undo_at_a_halt_restores_every_file(halting, client, root):
    before = manifest(root)
    run_id = halt(client)
    assert client.post("/undo", headers=AUTH, json={"run_id": run_id}).status_code == 202
    now = wait_for(client, finished)
    assert now["status"] == graph.UNDONE
    assert manifest(root) == before


def test_keeping_things_as_they_are_at_a_halt_frees_the_engine(halting, client, root):
    halt(client)
    partly = manifest(root)
    assert client.post("/cancel", headers=AUTH, json={}).status_code == 202
    now = wait_for(client, finished)
    assert now["status"] == graph.HALTED
    assert manifest(root) == partly
    start(client)


# Edit (D55, D56): an answer at the approval question, bound to the plan shown.


def edit(client, plan, edits):
    return client.post("/edit", headers=AUTH, json={
        "plan_id": plan["plan_id"], "digest": plan["digest"], "edits": edits})


def line_for(plan, name):
    return next(line for line in plan["lines"] if line["untrusted_name"] == name)


def test_an_edit_shows_a_new_plan_with_the_change(client):
    start_and_wait(client)
    plan = the_plan(client)
    n = line_for(plan, "notes.txt")["line_no"]
    assert edit(client, plan, [{"line_no": n, "action": "move", "category": "Important",
                                "subfolder": "Work"}]).status_code == 202
    now = wait_for(client, waiting_for(graph.WAITING_APPROVAL))
    assert now["last_edit"]["accepted"] is True and now["edit_rounds"] == 1
    again = the_plan(client)
    assert again["digest"] != plan["digest"]
    line = line_for(again, "notes.txt")
    assert (line["category"], line["target"]) == ("Important", "Important/Work/notes.txt")


def test_the_pre_edit_plan_can_no_longer_be_approved(client, root):
    before = manifest(root)
    start_and_wait(client)
    plan = the_plan(client)
    edit(client, plan, [{"line_no": line_for(plan, "song.mp3")["line_no"], "action": "keep"}])
    wait_for(client, waiting_for(graph.WAITING_APPROVAL))
    assert approve(client, plan).status_code == 409
    assert edit(client, plan, [{"line_no": 1, "action": "keep"}]).status_code == 409
    assert manifest(root) == before


def test_a_refused_edit_is_reported_and_the_plan_stays(client):
    start_and_wait(client)
    plan = the_plan(client)
    assert edit(client, plan, [{"line_no": 999, "action": "keep"}]).status_code == 202
    now = wait_for(client, waiting_for(graph.WAITING_APPROVAL))
    assert now["last_edit"]["accepted"] is False
    assert the_plan(client)["digest"] == plan["digest"]


@pytest.mark.parametrize("edits", [[], "keep", [1, 2], None])
def test_an_edit_body_of_the_wrong_shape_is_refused(client, edits):
    start_and_wait(client)
    plan = the_plan(client)
    assert edit(client, plan, edits).status_code == 400


def test_a_fourth_edit_round_is_refused_at_the_door(client):
    start_and_wait(client)
    n = line_for(the_plan(client), "notes.txt")["line_no"]
    for category in ("Documents", "Other", "Documents"):
        assert edit(client, the_plan(client),
                    [{"line_no": n, "action": "move", "category": category}]).status_code == 202
        wait_for(client, waiting_for(graph.WAITING_APPROVAL))
    assert edit(client, the_plan(client), [{"line_no": n, "action": "keep"}]).status_code == 409


def test_why_answers_from_the_edited_plan_after_approval(client):
    run_id = start_and_wait(client)
    plan = the_plan(client)
    n = line_for(plan, "notes.txt")["line_no"]
    edit(client, plan, [{"line_no": n, "action": "keep"}])
    wait_for(client, waiting_for(graph.WAITING_APPROVAL))
    approve(client, the_plan(client))
    wait_for(client, finished)
    why = client.get(f"/history/{run_id}/why/{n}", headers=AUTH).json()["why"]
    assert "keep where it is" in why
    assert graph.PERSON_RULE in why


# Stop (M7 B.2). The API never writes the journal: the worker that acts on
# the press journals stop_requested, then run_stopped.


def stop(client):
    return client.post("/stop", headers=AUTH, json={})


def stop_events(data_dir, run_id):
    conn = store.connect(data_dir)
    try:
        return [(e["actor"], e["event"]) for e in journal.entries(conn, run_id)
                if e["event"] in ("stop_requested", "run_stopped")]
    finally:
        conn.close()


def test_stop_with_nothing_running_is_refused(client):
    assert stop(client).status_code == 409


def test_stop_at_the_approval_question_ends_the_run(client, root, data_dir):
    before = manifest(root)
    run_id = start_and_wait(client)
    assert stop(client).status_code == 202
    now = wait_for(client, finished)
    assert now["status"] == graph.STOPPED
    assert manifest(root) == before
    assert stop_events(data_dir, run_id) == [("person", "stop_requested"),
                                             ("agent", "run_stopped")]
    start(client)


@pytest.fixture
def slow_moves(monkeypatch):
    """Each move takes a moment, so a Stop can land mid-apply."""
    from executor import apply as apply_module

    real_move = apply_module.operations.move
    started = []

    def slow_move(*args, **kwargs):
        started.append(1)
        time.sleep(0.4)
        return real_move(*args, **kwargs)

    monkeypatch.setattr(apply_module.operations, "move", slow_move)
    return started


def test_stop_during_apply_offers_undo_and_undo_restores(client, root, data_dir, slow_moves):
    before = manifest(root)
    run_id = start_and_wait(client)
    approve(client, the_plan(client))
    deadline = time.monotonic() + 30
    while not slow_moves and time.monotonic() < deadline:
        time.sleep(0.02)
    assert stop(client).status_code == 202
    now = wait_for(client, waiting_for(graph.WAITING_UNDO))
    assert now["status"] == graph.STOPPED
    # The undo offer stays: nothing answered it on the person's behalf.
    time.sleep(0.3)
    assert current(client)["waiting_for"] == graph.WAITING_UNDO
    assert stop_events(data_dir, run_id) == [("person", "stop_requested"),
                                             ("executor", "run_stopped")]
    assert client.post("/undo", headers=AUTH, json={"run_id": run_id}).status_code == 202
    wait_for(client, finished)
    assert manifest(root) == before


def test_stop_at_the_undo_offer_keeps_things_as_they_are(client, root, slow_moves):
    run_id = start_and_wait(client)
    approve(client, the_plan(client))
    while not slow_moves:
        time.sleep(0.02)
    stop(client)
    wait_for(client, waiting_for(graph.WAITING_UNDO))
    partly = manifest(root)
    assert stop(client).status_code == 202
    now = wait_for(client, finished)
    assert now["status"] == graph.STOPPED
    assert manifest(root) == partly
    start(client)


def test_an_undo_in_progress_cannot_be_stopped(client, slow_moves, monkeypatch):
    from executor import undo as undo_module

    run_id = start_and_wait(client)
    approve(client, the_plan(client))
    wait_for(client, finished)
    real = undo_module.undo_run

    def slow_undo(*args, **kwargs):
        time.sleep(1.0)
        return real(*args, **kwargs)

    monkeypatch.setattr(undo_module, "undo_run", slow_undo)
    client.post("/undo", headers=AUTH, json={"run_id": run_id})
    assert stop(client).status_code == 409
    wait_for(client, finished)


# The keep list and saved rules: shown, read-only (the owner, 2026-11-28).
# Today only the tool-loop path reads them, so nothing may suggest that
# editing them changes a real run.


def test_settings_show_the_keep_list_and_saved_rules_read_only(client, root, data_dir):
    from engine import memory, paths

    root = paths.resolve_real(root)  # the store's key, as the engine resolves it
    conn = store.connect(data_dir)
    try:
        memory.keep(conn, root, match_kind=memory.MATCH_EXTENSION, pattern=".iso")
        memory.save_rule(conn, root, match_kind=memory.MATCH_NAME, pattern="invoice",
                         category="Important", subfolder="Finance")
    finally:
        conn.close()
    settings = client.get("/settings", headers=AUTH).json()
    assert settings["keep"] == [{"match_kind": "extension", "pattern": ".iso"}]
    assert settings["rules"][0]["pattern"] == "invoice"
    assert settings["rules"][0]["category"] == "Important"
    assert settings["editable"] == ["mode"]
    for body in ({"keep": []}, {"rules": []}, {"mode": "rules", "keep": []}):
        assert client.put("/settings", headers=AUTH, json=body).status_code == 400


def test_the_root_is_one_folder_however_it_is_spelled(temp_area, data_dir, factory):
    """The store keys runs and settings on the root, so the engine resolves it
    to its real location once, at launch (CLAUDE.md): the same folder written
    two ways is one history, not two."""
    root = small_root(temp_area)
    other = Path(str(root).swapcase()) if __import__("sys").platform == "win32" else root
    with make_client(root, data_dir, factory) as first:
        run_id = start_and_wait(first)
        first.post("/cancel", headers=AUTH, json={})
        wait_for(first, finished)
        first.put("/settings", headers=AUTH, json={"mode": "rules"})
    with make_client(other, data_dir, factory) as second:
        runs = second.get("/history", headers=AUTH).json()["runs"]
        assert [run["run_id"] for run in runs] == [run_id]
        assert second.get("/settings", headers=AUTH).json()["mode"] == "rules"
