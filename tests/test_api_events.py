"""M7: GET /events, the journal as Server-Sent Events (D52).

One event per journal entry of the current run, carrying only structured
fields: the entry number, time, actor, event type and guard or rule id. Never
an entry's input or output text, which can hold file names: names reach the
app only through GET /plan, labelled untrusted (G8). `Last-Event-ID` resumes
after an entry. The stream ends once the run has finished and every entry has
been sent.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from starlette.testclient import TestClient

from engine import graph, journal, store
from engine.api import app as api_app
from graphkit import small_root

from test_api_runs import (
    AUTH, BASE, PORT, TOKEN, Factory, finished, start_and_wait, wait_for,
)

NAMES = ("notes.txt", "mystery.qzx", "invoice.pdf", "song.mp3", "blank.txt")
FIELDS = {"run_id", "entry_no", "time", "actor", "event", "rule_or_guard_id"}


@pytest.fixture
def root(temp_area):
    return small_root(temp_area)


@pytest.fixture
def client(root, data_dir):
    context = api_app.EngineContext(root=Path(root), data_dir=Path(data_dir),
                                    deps_factory=Factory())
    with TestClient(api_app.create_app(context, token=TOKEN, port=PORT),
                    base_url=BASE) as c:
        yield c


def read_stream(client, headers=None):
    """Every SSE event as (id, event, data), and the raw text."""
    with client.stream("GET", "/events", headers={**AUTH, **(headers or {})}) as response:
        assert response.status_code == 200
        assert response.headers["content-type"].startswith("text/event-stream")
        raw = "".join(response.iter_text())
    found = []
    for block in raw.split("\n\n"):
        fields = {}
        for line in block.splitlines():
            if line.startswith(":") or ":" not in line:
                continue
            name, value = line.split(":", 1)
            fields[name] = value.lstrip(" ")
        if "data" in fields:
            found.append((fields.get("id"), fields.get("event"), json.loads(fields["data"])))
    return found, raw


def finished_run(client):
    run_id = start_and_wait(client)
    client.post("/cancel", headers=AUTH, json={})
    wait_for(client, finished)
    return run_id


def journal_numbers(data_dir, run_id):
    conn = store.connect(data_dir)
    try:
        return [e["entry_no"] for e in journal.entries(conn, run_id)]
    finally:
        conn.close()


def test_events_with_no_run_is_refused(client):
    assert client.get("/events", headers=AUTH).status_code == 409


def test_every_journal_entry_is_sent_once_in_order(client, data_dir):
    run_id = finished_run(client)
    found, _ = read_stream(client)
    entries = [data for _, kind, data in found if kind == "journal"]
    assert [e["entry_no"] for e in entries] == journal_numbers(data_dir, run_id)
    assert all(e["run_id"] == run_id for e in entries)
    assert [i for i, kind, _ in found if kind == "journal"] == [
        f"{run_id}:{e['entry_no']}" for e in entries]


def test_an_event_carries_only_the_structured_fields(client):
    finished_run(client)
    found, _ = read_stream(client)
    for _, kind, data in found:
        if kind == "journal":
            assert set(data) == FIELDS


def test_no_file_name_and_no_token_is_ever_streamed(client):
    finished_run(client)
    _, raw = read_stream(client)
    for name in NAMES:
        assert name not in raw
    assert TOKEN not in raw


def test_the_stream_reports_the_runs_state(client):
    finished_run(client)
    found, _ = read_stream(client)
    states = [data for _, kind, data in found if kind == "status"]
    assert states and states[-1]["state"] == "finished"
    assert states[-1]["status"] == graph.CANCELLED


def test_last_event_id_resumes_after_that_entry(client, data_dir):
    run_id = finished_run(client)
    numbers = journal_numbers(data_dir, run_id)
    middle = numbers[len(numbers) // 2]
    found, _ = read_stream(client, {"Last-Event-ID": f"{run_id}:{middle}"})
    sent = [data["entry_no"] for _, kind, data in found if kind == "journal"]
    assert sent == [n for n in numbers if n > middle]


@pytest.mark.parametrize("bad", ["nonsense", "run-other:3", "x:y", ""])
def test_a_last_event_id_for_another_run_or_malformed_starts_from_the_top(
        client, data_dir, bad):
    run_id = finished_run(client)
    found, _ = read_stream(client, {"Last-Event-ID": bad})
    sent = [data["entry_no"] for _, kind, data in found if kind == "journal"]
    assert sent == journal_numbers(data_dir, run_id)


def test_events_needs_the_token(client):
    finished_run(client)
    assert client.get("/events").status_code == 401


def test_a_stream_opened_mid_run_follows_it_to_the_end(client, data_dir):
    import threading

    run_id = start_and_wait(client)
    box = {}
    reader = threading.Thread(target=lambda: box.update(result=read_stream(client)))
    reader.start()
    try:
        import time
        time.sleep(0.5)
        assert reader.is_alive(), "the stream ended while the run was still waiting"
        client.post("/cancel", headers=AUTH, json={})
        reader.join(30)
        assert not reader.is_alive(), "the stream did not end with the run"
    finally:
        reader.join(30)
    found, _ = box["result"]
    sent = [data["entry_no"] for _, kind, data in found if kind == "journal"]
    assert sent == journal_numbers(data_dir, run_id)
    states = [data["state"] for _, kind, data in found if kind == "status"]
    assert states[0] == "waiting" and states[-1] == "finished"


def test_the_stream_ends_by_itself_when_the_engine_is_stopping(root, data_dir):
    """D62: when the app's pipe closes, an open stream ends at its next poll,
    so the engine's shutdown never has to cancel it in the middle of a read.
    A run waiting for approval would otherwise keep it open for ever."""
    import threading
    import time

    context = api_app.EngineContext(root=Path(root), data_dir=Path(data_dir),
                                    deps_factory=Factory())
    with TestClient(api_app.create_app(context, token=TOKEN, port=PORT),
                    base_url=BASE) as client:
        start_and_wait(client)
        followed = {}
        reader = threading.Thread(
            target=lambda: followed.update(zip(("events", "raw"), read_stream(client))),
            daemon=True)
        reader.start()
        time.sleep(0.5)
        assert reader.is_alive(), "the stream should still be following a waiting run"
        context.stopping.set()
        reader.join(10)
        assert not reader.is_alive(), "the stream outlived the engine's stop"
        assert any(kind == "journal" for _, kind, _ in followed["events"])
        client.post("/cancel", headers=AUTH, json={})
        wait_for(client, finished)


def test_a_new_context_is_not_stopping(root, data_dir):
    context = api_app.EngineContext(root=Path(root), data_dir=Path(data_dir),
                                    deps_factory=Factory())
    assert not context.stopping.is_set()
