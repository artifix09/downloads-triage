"""M9, D70: the first-run check, and the model pull the person asks for.

`engine/setup.py` reports whether Ollama is installed and answering on
loopback, whether the pinned model is present with the pinned digest, and the
PC's memory. A pull is started only by the person (POST /setup/pull): Ollama
downloads the model, the engine talks only to 127.0.0.1 (G11), and when the
pull ends the digest is checked against the pinned one. Until it matches, a run
is rule-only (D54, D59). Against a fake Ollama on a loopback port, never the
real one.
"""

from __future__ import annotations

import json
import socket
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest

from engine import setup
from engine.api import models

NAME, PINNED = models.MODELS["local"]


class FakeOllama:
    """/api/version, /api/tags and a streamed /api/pull, on 127.0.0.1."""

    def __init__(self, pulled_digest=PINNED, fail=False):
        self.models = []
        self.pulled_digest = pulled_digest
        self.fail = fail
        self.pulls = []
        self.gate = threading.Event()
        self.gate.set()
        fake = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *args):
                pass

            def _json(self, body):
                data = json.dumps(body).encode()
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(data)))
                self.end_headers()
                self.wfile.write(data)

            def do_GET(self):
                if self.path == "/api/version":
                    self._json({"version": "0.40.14"})
                elif self.path == "/api/tags":
                    self._json({"models": fake.models})
                else:
                    self.send_error(404)

            def do_POST(self):
                body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
                fake.pulls.append(body)
                self.send_response(200)
                self.send_header("Content-Type", "application/x-ndjson")
                self.end_headers()
                lines = [{"status": "pulling manifest"},
                         {"status": "pulling", "total": 1000, "completed": 250}]
                for line in lines:
                    self.wfile.write((json.dumps(line) + "\n").encode())
                    self.wfile.flush()
                fake.gate.wait(10)
                if fake.fail:
                    self.wfile.write(b'{"error": "pull model manifest: file does not exist"}\n')
                    return
                self.wfile.write(b'{"status": "pulling", "total": 1000, "completed": 1000}\n')
                fake.models.append({"name": body["model"], "digest": fake.pulled_digest})
                self.wfile.write(b'{"status": "success"}\n')

        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.host = f"127.0.0.1:{self.server.server_address[1]}"
        threading.Thread(target=self.server.serve_forever, daemon=True).start()

    def close(self):
        self.server.shutdown()
        self.server.server_close()


@pytest.fixture
def ollama():
    fake = FakeOllama()
    yield fake
    fake.gate.set()
    fake.close()


def free_host():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return f"127.0.0.1:{s.getsockname()[1]}"


def wait_pull(checker, state, timeout=20):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        now = checker.status(check_model=False)["pull"]
        if now["state"] == state:
            return now
        time.sleep(0.05)
    raise AssertionError(f"pull never reached {state}: {checker.status(check_model=False)}")


# The check.


def test_no_ollama_installed_and_none_answering():
    checker = setup.Setup(None, host=free_host())
    now = checker.status()
    assert now["ollama"] == "not installed"
    assert now["model"] == {"name": NAME, "state": "unknown"}
    assert now["download_url"] == setup.DOWNLOAD_URL
    assert now["pull"]["state"] == "idle"


def test_installed_but_it_does_not_start(tmp_path):
    import sys
    never = [sys.executable, "-c", "import sys; sys.exit(1)"]
    checker = setup.Setup(never, host=free_host(), ready_seconds=2)
    now = checker.status()
    assert now["ollama"] == "not running"
    assert now["model"]["state"] == "unknown"


def test_answering_with_no_model(ollama):
    now = setup.Setup(None, host=ollama.host).status()
    assert now["ollama"] == "running"
    assert now["model"]["state"] == "missing"


def test_answering_with_the_pinned_model(ollama):
    ollama.models.append({"name": NAME, "digest": PINNED})
    assert setup.Setup(None, host=ollama.host).status()["model"]["state"] == "ready"


def test_a_model_with_another_digest_is_not_ready(ollama):
    ollama.models.append({"name": NAME, "digest": "0" * 64})
    assert setup.Setup(None, host=ollama.host).status()["model"]["state"] == "different"


def test_memory_is_reported_in_bytes():
    memory = setup.memory_bytes()
    assert memory is None or memory > 256 * 1024 * 1024


def test_only_loopback_is_ever_asked():
    with pytest.raises(ValueError):
        setup.Setup(None, host="example.com:11434")
    with pytest.raises(ValueError):
        setup.Setup(None, host="0.0.0.0:11434")


# The pull.


def test_a_pull_asks_ollama_for_the_pinned_tag_and_ends_ready(ollama):
    checker = setup.Setup(None, host=ollama.host)
    assert checker.start_pull() is True
    done = wait_pull(checker, "done")
    assert ollama.pulls == [{"model": NAME, "stream": True}]
    assert done["completed"] == done["total"] == 1000
    assert checker.status()["model"]["state"] == "ready"


def test_progress_is_reported_while_it_pulls(ollama):
    ollama.gate.clear()
    checker = setup.Setup(None, host=ollama.host)
    checker.start_pull()
    deadline = time.monotonic() + 10
    while checker.status(check_model=False)["pull"]["completed"] != 250:
        assert time.monotonic() < deadline, checker.status(check_model=False)
        time.sleep(0.05)
    now = checker.status(check_model=False)["pull"]
    assert now["state"] == "pulling" and now["total"] == 1000
    ollama.gate.set()
    wait_pull(checker, "done")


def test_only_one_pull_at_a_time(ollama):
    ollama.gate.clear()
    checker = setup.Setup(None, host=ollama.host)
    assert checker.start_pull() is True
    assert checker.start_pull() is False
    ollama.gate.set()
    wait_pull(checker, "done")
    assert len(ollama.pulls) == 1


def test_a_pulled_model_with_another_digest_fails_and_says_why():
    fake = FakeOllama(pulled_digest="0" * 64)
    try:
        checker = setup.Setup(None, host=fake.host)
        checker.start_pull()
        failed = wait_pull(checker, "failed")
        assert failed["error"] == setup.WRONG_VERSION
        assert checker.status()["model"]["state"] == "different"
    finally:
        fake.close()


def test_an_ollama_error_is_reported_in_the_apps_own_words():
    fake = FakeOllama(fail=True)
    try:
        checker = setup.Setup(None, host=fake.host)
        checker.start_pull()
        failed = wait_pull(checker, "failed")
        # Ollama's own text is not relayed to the page.
        assert failed["error"] == setup.PULL_FAILED
        assert "manifest" not in json.dumps(checker.status())
    finally:
        fake.close()


def test_a_pull_with_no_ollama_fails_at_once():
    checker = setup.Setup(None, host=free_host())
    checker.start_pull()
    failed = wait_pull(checker, "failed")
    assert failed["error"] == setup.NO_OLLAMA


def test_the_status_names_no_path_and_no_host():
    checker = setup.Setup(None, host=free_host())
    text = json.dumps(checker.status())
    assert "127.0.0.1" not in text and "\\" not in text
