"""M7, D54: the engine starts Ollama when none answers, and stops only its own.

With a fake `ollama serve` (tests/fake_ollama.py) on a free loopback port, so
a real Ollama on 11434 is never touched. The owner's answer (2026-11-27): a
fresh server for each run; a server the engine did not start is never
stopped. The engine never pulls a model: a missing model or a wrong digest
means rule-only mode, with the reason.
"""

from __future__ import annotations

import json
import os
import socket
import subprocess
import sys
import time
import urllib.request
from pathlib import Path

import pytest

from engine import graph, ollama_process
from engine.api import models

HERE = Path(__file__).resolve().parent
FAKE = [sys.executable, str(HERE / "fake_ollama.py")]
GOOD = models.MODELS["local"][1]


def free_port():
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return sock.getsockname()[1]


@pytest.fixture
def host():
    return f"127.0.0.1:{free_port()}"


@pytest.fixture
def fake_env(monkeypatch):
    monkeypatch.setenv("FAKE_OLLAMA_DIGEST", GOOD)
    monkeypatch.setenv("FAKE_OLLAMA_MODEL", "qwen3.5:4b")
    return monkeypatch


def version(host):
    with urllib.request.urlopen(f"http://{host}/api/version", timeout=2) as response:
        return json.load(response)


def alive(pid):
    if sys.platform == "win32":
        import ctypes

        handle = ctypes.windll.kernel32.OpenProcess(0x1000, False, pid)
        if not handle:
            return False
        code = ctypes.c_ulong()
        try:
            ctypes.windll.kernel32.GetExitCodeProcess(handle, ctypes.byref(code))
        finally:
            ctypes.windll.kernel32.CloseHandle(handle)
        return code.value == 259  # STILL_ACTIVE
    try:
        os.kill(pid, 0)
    except OSError:
        return False
    return True


def gone(pid, seconds=10):
    assert isinstance(pid, int) and pid > 0, f"no process to check: {pid!r}"
    deadline = time.monotonic() + seconds
    while time.monotonic() < deadline:
        if not alive(pid):
            return True
        time.sleep(0.1)
    return False


def test_with_none_answering_it_starts_one_on_loopback(fake_env, host):
    server = ollama_process.ensure(FAKE, host=host)
    try:
        assert server is not None and server.owned
        assert version(host)["host"] == host
        assert ollama_process.answering(host)
    finally:
        server.release()


def test_release_stops_its_own_server_and_the_whole_tree(fake_env, host):
    fake_env.setenv("FAKE_OLLAMA_CHILD", "1")
    server = ollama_process.ensure(FAKE, host=host)
    child = version(host)["child"]
    pid = server.pid
    assert child and alive(child) and alive(pid)
    server.release()
    assert not ollama_process.answering(host)
    assert gone(pid)
    assert server.pid == pid
    assert gone(child), "the runner the server started outlived it"


def test_a_server_the_engine_did_not_start_is_used_and_never_stopped(fake_env, host):
    env = {**os.environ, "OLLAMA_HOST": host}
    theirs = subprocess.Popen([*FAKE, "serve"], env=env)
    try:
        deadline = time.monotonic() + 20
        while not ollama_process.answering(host) and time.monotonic() < deadline:
            time.sleep(0.1)
        server = ollama_process.ensure(FAKE, host=host)
        assert not server.owned
        server.release()
        assert ollama_process.answering(host)
        assert theirs.poll() is None
    finally:
        theirs.kill()
        theirs.wait(10)


def test_no_ollama_installed_gives_none(host):
    assert ollama_process.ensure(None, host=host) is None


def test_a_server_that_never_answers_is_stopped_and_gives_none(fake_env, host):
    fake_env.setenv("FAKE_OLLAMA_MUTE", "1")
    started = []
    real = ollama_process._start

    def spy(*args, **kwargs):
        process = real(*args, **kwargs)
        started.append(process)
        return process

    fake_env.setattr(ollama_process, "_start", spy)
    assert ollama_process.ensure(FAKE, host=host, ready_seconds=2) is None
    assert started and gone(started[0].pid)


@pytest.mark.parametrize("bad", ["0.0.0.0:11434", "localhost:11434", "192.168.1.5:11434",
                                 "127.0.0.1", "127.0.0.1:0"])
def test_only_a_loopback_host_and_port_is_accepted(bad):
    with pytest.raises(ValueError):
        ollama_process.ensure(FAKE, host=bad)


def test_release_all_stops_every_server_the_engine_still_owns(fake_env, host):
    server = ollama_process.ensure(FAKE, host=host)
    assert alive(server.pid)
    ollama_process.release_all()
    assert gone(server.pid)
    assert not ollama_process.answering(host)


# The deps factory: the mode, the server and the digest decide the classifier.


def test_local_mode_with_the_pinned_digest_uses_the_model(fake_env, host):
    prepared = models.factory(FAKE, host=host)("local")
    try:
        classifier = prepared.deps.classifier
        assert classifier.kind == "batch"
        assert classifier.digest == GOOD
        assert classifier.name == "qwen3.5:4b"
        assert classifier.endpoint == f"http://{host}"
    finally:
        prepared.release()
    assert not ollama_process.answering(host), "a fresh server per run is stopped after it"


def test_a_wrong_digest_gives_rule_only_mode_and_stops_the_server(fake_env, host):
    fake_env.setenv("FAKE_OLLAMA_DIGEST", "f" * 64)
    prepared = models.factory(FAKE, host=host)("local")
    assert prepared.deps.classifier.kind == "rules"
    assert "digest" in prepared.deps.classifier.reason
    assert not ollama_process.answering(host)
    prepared.release()


def test_a_missing_model_gives_rule_only_mode(fake_env, host):
    fake_env.setenv("FAKE_OLLAMA_MODEL", "something-else:1b")
    prepared = models.factory(FAKE, host=host)("local")
    assert prepared.deps.classifier.kind == "rules"
    assert "not" in prepared.deps.classifier.reason
    prepared.release()


def test_no_ollama_gives_rule_only_mode(host):
    prepared = models.factory(None, host=host)("local")
    assert prepared.deps.classifier.kind == "rules"
    assert "Ollama" in prepared.deps.classifier.reason


def test_small_mode_has_no_pinned_digest_yet_so_it_is_rule_only(fake_env, host):
    prepared = models.factory(FAKE, host=host)("small")
    assert prepared.deps.classifier.kind == "rules"
    assert "D59" in prepared.deps.classifier.reason
    assert not ollama_process.answering(host), "no server is started for a model with no pin"
    prepared.release()


def test_rules_mode_starts_nothing(host):
    prepared = models.factory(FAKE, host=host)("rules")
    assert prepared.deps.classifier.kind == "rules"
    assert not ollama_process.answering(host)
    prepared.release()


def test_the_pinned_digest_is_the_one_every_m6_run_checked():
    assert models.MODELS["local"] == (
        "qwen3.5:4b", "d8b0f5e9760cd1682034f292d7ef72ec46f432149be0df7574bf2d6e92e38c04")
