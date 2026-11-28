"""M9, D70: the first-run check over the API.

GET /setup        the full check (Ollama, the pinned model, memory)
GET /setup/pull   the pull's progress only, cheap enough to poll
POST /setup/pull  start the one pull; 409 while one runs

All three need the token, like every other route (D50). The body of a POST
carries nothing: the model is the pinned one, never a name from the page.
"""

from __future__ import annotations

import time
from pathlib import Path

import pytest
from starlette.testclient import TestClient

from engine import setup
from engine.api import app as api_app
from test_api_runs import AUTH, BASE, PORT, TOKEN, Factory
from test_setup import NAME, FakeOllama


@pytest.fixture
def ollama():
    fake = FakeOllama()
    yield fake
    fake.gate.set()
    fake.close()


def client_for(temp_area, data_dir, checker):
    root = temp_area / "root"
    root.mkdir(exist_ok=True)
    context = api_app.EngineContext(root=Path(root), data_dir=Path(data_dir),
                                    deps_factory=Factory(), setup=checker)
    return TestClient(api_app.create_app(context, token=TOKEN, port=PORT), base_url=BASE)


@pytest.fixture
def client(temp_area, data_dir, ollama):
    with client_for(temp_area, data_dir, setup.Setup(None, host=ollama.host)) as c:
        yield c


def wait_state(client, state, timeout=20):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        now = client.get("/setup/pull", headers=AUTH).json()
        if now["state"] == state:
            return now
        time.sleep(0.05)
    raise AssertionError(f"never {state}")


def test_every_setup_route_needs_the_token(client):
    assert client.get("/setup").status_code == 401
    assert client.get("/setup/pull").status_code == 401
    assert client.post("/setup/pull", json={}).status_code == 401


def test_the_check_reports_ollama_and_the_model(client, ollama):
    now = client.get("/setup", headers=AUTH).json()
    assert now["ollama"] == "running"
    assert now["model"] == {"name": NAME, "state": "missing"}
    assert now["download_url"] == setup.DOWNLOAD_URL
    assert set(now) == {"ollama", "model", "memory_bytes", "pull", "download_url"}


def test_a_pull_runs_to_ready(client, ollama):
    assert client.post("/setup/pull", headers=AUTH, json={}).status_code == 202
    assert wait_state(client, "done")["completed"] == 1000
    assert client.get("/setup", headers=AUTH).json()["model"]["state"] == "ready"
    assert ollama.pulls == [{"model": NAME, "stream": True}]


def test_a_second_pull_while_one_runs_is_refused(client, ollama):
    ollama.gate.clear()
    assert client.post("/setup/pull", headers=AUTH, json={}).status_code == 202
    assert client.post("/setup/pull", headers=AUTH, json={}).status_code == 409
    ollama.gate.set()
    wait_state(client, "done")
    assert len(ollama.pulls) == 1


def test_the_page_cannot_name_the_model(client, ollama):
    response = client.post("/setup/pull", headers=AUTH, json={"model": "evil:latest"})
    assert response.status_code == 400
    assert ollama.pulls == []


def test_an_engine_with_no_check_says_so(temp_area, data_dir):
    with client_for(temp_area, data_dir, None) as c:
        assert c.get("/setup", headers=AUTH).status_code == 503
        assert c.post("/setup/pull", headers=AUTH, json={}).status_code == 503
