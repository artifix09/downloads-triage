"""M7 B.3: crash recovery over the API (docs/03: "Finish or Undo").

The engine really dies mid-apply: a launched engine process with the
executor's crash switch armed (TRIAGE_FAULT_EXIT_AFTER, which `os._exit`s
between a move and the entry that records it). A fresh engine on the same
data folder must then report the run in GET /history as needing "finish or
undo", refuse a new run on that root until it is settled, and settle it with
the executor's existing recovery.
"""

from __future__ import annotations

import os
import subprocess
import sys
import time

import httpx
import pytest

from engine import graph, journal, store
from executor import fault, recovery
from graphkit import manifest, small_root
from test_api_runs import AUTH, Factory, current, make_client, wait_for

REPO = __import__("pathlib").Path(__file__).resolve().parent.parent


def crash_mid_apply(root, data_dir):
    """Launch an engine, run rule-only to approval, approve, let it die."""
    env = {**os.environ, fault.EXIT_AFTER: "1"}
    proc = subprocess.Popen(
        [sys.executable, "-m", "engine.api.server", "--dev-root", str(root),
         "--data", str(data_dir)],
        cwd=REPO, env=env, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True,
    )
    try:
        port, token = proc.stdout.readline().split()[1:]
        base, auth = f"http://127.0.0.1:{port}", {"Authorization": f"Bearer {token}"}
        httpx.put(f"{base}/settings", headers=auth, json={"mode": "rules"}, timeout=10)
        run_id = httpx.post(f"{base}/start", headers=auth, json={}, timeout=10).json()["run_id"]
        deadline = time.monotonic() + 60
        while time.monotonic() < deadline:
            now = httpx.get(f"{base}/history", headers=auth, timeout=10).json()["current"]
            if now["waiting_for"] == graph.WAITING_APPROVAL:
                break
            time.sleep(0.1)
        plan = httpx.get(f"{base}/plan", headers=auth, timeout=10).json()
        httpx.post(f"{base}/approve", headers=auth, timeout=10,
                   json={"plan_id": plan["plan_id"], "digest": plan["digest"]})
        assert proc.wait(60) == fault.EXIT_CODE, "the engine did not die mid-apply"
    finally:
        if proc.poll() is None:
            proc.kill()
        proc.communicate(timeout=20)
    return run_id


@pytest.fixture
def crashed(temp_area, data_dir):
    root = small_root(temp_area)
    before = manifest(root)
    run_id = crash_mid_apply(root, data_dir)
    return root, before, run_id


def history_entry(client, run_id):
    runs = client.get("/history", headers=AUTH).json()["runs"]
    return next(run for run in runs if run["run_id"] == run_id)


def test_history_reports_the_crashed_run_as_finish_or_undo(crashed, data_dir):
    root, before, run_id = crashed
    with make_client(root, data_dir, Factory()) as client:
        entry = history_entry(client, run_id)
        assert entry["recovery"] == "finish or undo"
        assert current(client) is None


def test_a_new_run_is_refused_until_the_crashed_one_is_settled(crashed, data_dir):
    root, before, run_id = crashed
    with make_client(root, data_dir, Factory()) as client:
        assert client.post("/start", headers=AUTH, json={}).status_code == 409


def test_undo_after_a_crash_puts_everything_back(crashed, data_dir):
    root, before, run_id = crashed
    assert manifest(root) != before
    with make_client(root, data_dir, Factory()) as client:
        response = client.post("/recover", headers=AUTH,
                               json={"run_id": run_id, "choice": "undo"})
        assert response.status_code == 202
        wait_for(client, lambda now: now["state"] == "finished" and now["task"] == "recover")
        assert history_entry(client, run_id)["recovery"] is None
        assert history_entry(client, run_id)["status"] == graph.UNDONE
        assert client.post("/start", headers=AUTH, json={}).status_code == 202
    assert manifest(root) == before
    conn = store.connect(data_dir)
    try:
        assert not recovery.pending_intents(conn, run_id)
        assert not journal.verify_chain(conn, run_id)
    finally:
        conn.close()


def test_finish_after_a_crash_completes_the_plan(crashed, data_dir):
    root, before, run_id = crashed
    with make_client(root, data_dir, Factory()) as client:
        response = client.post("/recover", headers=AUTH,
                               json={"run_id": run_id, "choice": "finish"})
        assert response.status_code == 202
        wait_for(client, lambda now: now["state"] == "finished" and now["task"] == "recover")
        entry = history_entry(client, run_id)
        assert entry["recovery"] is None and entry["status"] == graph.APPLIED
    conn = store.connect(data_dir)
    try:
        assert not recovery.pending_intents(conn, run_id)
        assert not journal.verify_chain(conn, run_id)
        moved = [e for e in journal.entries(conn, run_id) if e["event"] in
                 ("move_done", "quarantine_done")]
        assert len({e["input"] for e in moved}) == len(moved), "a file moved twice"
    finally:
        conn.close()
    assert not (root / "notes.txt").exists()


@pytest.mark.parametrize("body", [
    {"run_id": "run-nope", "choice": "undo"},
])
def test_recover_of_an_unknown_run_is_404(crashed, data_dir, body):
    root, _, _ = crashed
    with make_client(root, data_dir, Factory()) as client:
        assert client.post("/recover", headers=AUTH, json=body).status_code == 404


@pytest.mark.parametrize("choice", ["delete", "", 3])
def test_recover_takes_finish_or_undo_only(crashed, data_dir, choice):
    root, _, run_id = crashed
    with make_client(root, data_dir, Factory()) as client:
        response = client.post("/recover", headers=AUTH,
                               json={"run_id": run_id, "choice": choice})
        assert response.status_code == 400


def test_recover_of_a_run_that_needs_none_is_refused(temp_area, data_dir):
    root = small_root(temp_area)
    with make_client(root, data_dir, Factory()) as client:
        client.put("/settings", headers=AUTH, json={"mode": "rules"})
        run_id = client.post("/start", headers=AUTH, json={}).json()["run_id"]
        wait_for(client, lambda now: now["waiting_for"] == graph.WAITING_APPROVAL)
        client.post("/cancel", headers=AUTH, json={})
        wait_for(client, lambda now: now["state"] == "finished")
        assert history_entry(client, run_id)["recovery"] is None
        response = client.post("/recover", headers=AUTH,
                               json={"run_id": run_id, "choice": "undo"})
        assert response.status_code == 409
