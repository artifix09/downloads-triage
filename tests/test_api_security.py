"""M7 step 1: the engine API's front door (D50, D51).

docs/05 M7: "a request without the token is refused". D50: the server binds
127.0.0.1 only, the token is made per launch and lives in memory only, every
request needs it as a bearer header, a token in the query string is refused,
the Host header must be the loopback address and port, a foreign Origin is
refused, and a body over 256 KB is refused. D51: no endpoint takes a path.

The endpoint list is read from the app itself, so an endpoint added later is
covered by these tests without anyone remembering to add it here.
"""

from __future__ import annotations

import os
import re
import subprocess
import sys
from pathlib import Path

import pytest
from starlette.testclient import TestClient

from engine.api import app as api_app
from engine.api import security

REPO = Path(__file__).resolve().parent.parent
PORT = 8123
BASE = f"http://127.0.0.1:{PORT}"
TOKEN = "t" * 43


@pytest.fixture
def app(tmp_path):
    context = api_app.EngineContext(root=tmp_path / "root", data_dir=tmp_path / "data",
                                    deps_factory=None)
    return api_app.create_app(context, token=TOKEN, port=PORT)


@pytest.fixture
def client(app):
    with TestClient(app, base_url=BASE, raise_server_exceptions=True) as c:
        yield c


def _endpoints(app):
    """Every (method, path) the app serves, with a sample value for any path
    parameter, read from the routes themselves."""
    found = []
    for route in app.routes:
        path = re.sub(r"\{[^}]+\}", "x", route.path)
        for method in sorted(route.methods or ()):
            if method != "HEAD":
                found.append((method, path))
    return found


def test_the_app_serves_every_endpoint_docs05_names(app):
    paths = {path for _, path in _endpoints(app)}
    for name in ("start", "plan", "approve", "edit", "cancel", "stop", "undo",
                 "history", "settings", "events"):
        assert f"/{name}" in paths, name


def test_every_endpoint_refuses_a_request_without_the_token(app, client):
    for method, path in _endpoints(app):
        response = client.request(method, path, json={})
        assert response.status_code == 401, (method, path)


def test_every_endpoint_refuses_a_wrong_token(app, client):
    wrong = {"Authorization": "Bearer " + "u" * 43}
    for method, path in _endpoints(app):
        response = client.request(method, path, json={}, headers=wrong)
        assert response.status_code == 401, (method, path)


def test_a_token_of_another_scheme_is_refused(client):
    for header in (f"Basic {TOKEN}", TOKEN, f"bearer{TOKEN}", f"Bearer {TOKEN} extra"):
        assert client.get("/history", headers={"Authorization": header}).status_code == 401


def test_the_right_token_gets_past_the_door(client):
    response = client.get("/history", headers={"Authorization": f"Bearer {TOKEN}"})
    assert response.status_code != 401


def test_a_token_in_the_query_string_is_refused_even_with_the_header(client):
    for query in (f"token={TOKEN}", f"access_token={TOKEN}", "TOKEN=x"):
        response = client.get(f"/history?{query}",
                              headers={"Authorization": f"Bearer {TOKEN}"})
        assert response.status_code == 400, query


def test_a_wrong_host_header_is_refused(client):
    auth = {"Authorization": f"Bearer {TOKEN}"}
    for host in ("localhost:8123", "127.0.0.1:9999", "evil.example", "127.0.0.1"):
        response = client.get("/history", headers={**auth, "Host": host})
        assert response.status_code == 403, host


def test_a_foreign_origin_is_refused(client):
    auth = {"Authorization": f"Bearer {TOKEN}"}
    for origin in ("http://evil.example", "null", "http://127.0.0.1:9999"):
        response = client.get("/history", headers={**auth, "Origin": origin})
        assert response.status_code == 403, origin


def test_no_cors_headers_are_ever_sent(client):
    response = client.options(
        "/history",
        headers={"Origin": "http://evil.example", "Access-Control-Request-Method": "GET"},
    )
    assert not any(name.lower().startswith("access-control-") for name in response.headers)


def test_a_body_over_the_cap_is_refused(client):
    big = b"{" + b" " * security.BODY_LIMIT + b"}"
    response = client.post("/edit", content=big, headers={
        "Authorization": f"Bearer {TOKEN}", "Content-Type": "application/json",
    })
    assert response.status_code == 413


def test_a_refusal_never_echoes_the_presented_token(client, caplog):
    presented = "secret-" + "z" * 36
    with caplog.at_level("INFO"):
        response = client.get(f"/history?token={presented}",
                              headers={"Authorization": f"Bearer {presented}"})
        client.get("/history", headers={"Authorization": f"Bearer {presented}"})
    # Everything logged on the engine's side; the test's own HTTP client logs
    # the URL it requested, which is the client's record, not the engine's.
    engine_side = "\n".join(record.getMessage() for record in caplog.records
                            if not record.name.startswith("httpx"))
    assert presented not in response.text
    assert presented not in engine_side
    assert "refused" in engine_side


def test_the_token_is_long_random_and_new_each_time():
    tokens = {security.make_token() for _ in range(50)}
    assert len(tokens) == 50
    assert all(len(token) >= 43 for token in tokens)


@pytest.mark.parametrize("host", ["0.0.0.0", "", "::", "localhost", "192.168.1.5", "::1"])
def test_binding_anywhere_but_loopback_is_refused_before_a_socket_opens(host):
    with pytest.raises(security.NotLoopback):
        security.bind_loopback(host)


def test_the_loopback_bind_gets_a_port_from_the_os():
    sock = security.bind_loopback("127.0.0.1")
    try:
        address, port = sock.getsockname()[:2]
        assert address == "127.0.0.1"
        assert port > 0
    finally:
        sock.close()


def test_no_endpoint_takes_a_path_or_a_folder(app):
    """D51: the root and the data folder are fixed at launch."""
    for route in app.routes:
        for name in re.findall(r"\{([^}:]+)", route.path):
            assert name not in {"path", "root", "folder", "file", "data", "dir"}, route.path
    source = "\n".join(p.read_text(encoding="utf-8")
                       for p in (REPO / "engine" / "api").glob("*.py"))
    for field in ('"root"', '"path"', '"folder"', '"data_dir"', "'root'", "'path'"):
        assert f"body[{field}]" not in source and f"body.get({field}" not in source


def test_the_launcher_prints_one_handshake_and_serves_only_with_the_token(tmp_path):
    """The real server, on a real socket: `ready <port> <token>` on stdout,
    401 without the token, and the token printed once and nowhere else."""
    import httpx

    root = Path(os.environ.get("TEMP", "/tmp")) / f"api{os.getpid()}"
    root.mkdir()
    data = tmp_path / "data"
    proc = subprocess.Popen(
        [sys.executable, "-m", "engine.api.server", "--dev-root", str(root),
         "--data", str(data)],
        cwd=REPO, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True,
    )
    try:
        line = proc.stdout.readline().strip()
        match = re.fullmatch(r"ready (\d+) (\S+)", line)
        assert match, line
        port, token = int(match.group(1)), match.group(2)
        base = f"http://127.0.0.1:{port}"
        assert httpx.get(f"{base}/history", timeout=10).status_code == 401
        ok = httpx.get(f"{base}/history", timeout=10,
                       headers={"Authorization": f"Bearer {token}"})
        assert ok.status_code == 200
        assert token not in ok.text
    finally:
        proc.terminate()
        out, err = proc.communicate(timeout=20)
        root.rmdir()
    assert token not in out
    assert token not in err


def test_the_launcher_refuses_a_dev_root_that_is_not_a_temporary_folder(tmp_path):
    done = subprocess.run(
        [sys.executable, "-m", "engine.api.server", "--dev-root", str(REPO),
         "--data", str(tmp_path / "data")],
        cwd=REPO, capture_output=True, text=True, timeout=60,
    )
    assert done.returncode != 0
    assert "ready" not in done.stdout


def test_the_launched_engine_runs_rule_only_end_to_end(temp_area):
    """The real launcher and the real deps factory (engine/api/models.py), on
    a temporary root, in rule-only mode, so no Ollama is started or asked."""
    import time

    import httpx
    from graphkit import manifest, small_root

    root = small_root(temp_area)
    before = manifest(root)
    proc = subprocess.Popen(
        [sys.executable, "-m", "engine.api.server", "--dev-root", str(root),
         "--data", str(temp_area / "data")],
        cwd=REPO, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True,
    )
    try:
        port, token = proc.stdout.readline().split()[1:]
        base, auth = f"http://127.0.0.1:{port}", {"Authorization": f"Bearer {token}"}
        assert httpx.put(f"{base}/settings", headers=auth, json={"mode": "rules"},
                         timeout=10).status_code == 200
        assert httpx.post(f"{base}/start", headers=auth, json={}, timeout=10).status_code == 202
        deadline = time.monotonic() + 60
        while time.monotonic() < deadline:
            now = httpx.get(f"{base}/history", headers=auth, timeout=10).json()["current"]
            if now["waiting_for"] == "approval":
                break
            time.sleep(0.1)
        assert now["waiting_for"] == "approval", now
        assert now["classifier"] == "rules"
        assert "settings" in now["rule_only_reason"]
        plan = httpx.get(f"{base}/plan", headers=auth, timeout=10).json()
        assert len(plan["lines"]) == 5
        assert httpx.post(f"{base}/cancel", headers=auth, json={},
                          timeout=10).status_code == 202
    finally:
        proc.terminate()
        out, err = proc.communicate(timeout=20)
    assert manifest(root) == before
    # The token is in no journal entry, no stored row and no log line.
    assert token not in out and token not in err
    for path in (temp_area / "data").iterdir():
        if path.is_file():
            assert token.encode("ascii") not in path.read_bytes(), path.name


def test_a_refused_request_changes_nothing_in_the_store(app, client, tmp_path):
    """Every endpoint, refused at the door, leaves the store as it was."""
    from engine import store

    def snapshot():
        data = tmp_path / "data"
        if not data.exists():
            return None
        conn = store.connect(data)
        try:
            return [tuple(row) for table in ("runs", "journal", "settings", "plans")
                    for row in conn.execute(f"SELECT * FROM {table}")]
        finally:
            conn.close()

    before = snapshot()
    for method, path in _endpoints(app):
        client.request(method, path, json={"mode": "rules"})
        client.request(method, path, json={"mode": "rules"},
                       headers={"Authorization": "Bearer " + "u" * 43})
    assert snapshot() == before
