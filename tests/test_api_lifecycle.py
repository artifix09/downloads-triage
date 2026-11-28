"""M8, D62: the engine dies with the app that started it.

The app starts the engine as its child with a pipe on the engine's standard
input and `--watch-stdin`. When the app exits, or crashes, the pipe closes,
and the engine shuts down through its normal exit path, which stops any
Ollama it started (D54). Without the flag, standard input means nothing.
"""

from __future__ import annotations

import io
import os
import re
import subprocess
import sys
import threading
import time
from pathlib import Path

import pytest

from engine.api import server as server_module

REPO = Path(__file__).resolve().parents[1]


def launch(root, data, *flags):
    proc = subprocess.Popen(
        [sys.executable, "-m", "engine.api.server", "--dev-root", str(root),
         "--data", str(data), *flags],
        cwd=REPO, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
        text=True,
    )
    line = proc.stdout.readline().strip()
    match = re.fullmatch(r"ready (\d+) (\S+)", line)
    assert match, (line, proc.stderr.read() if proc.poll() is not None else "")
    return proc, int(match.group(1)), match.group(2)


@pytest.fixture
def root(temp_area):
    path = temp_area / "root"
    path.mkdir()
    return path


def exits_within(proc, seconds):
    try:
        proc.wait(seconds)
        return True
    except subprocess.TimeoutExpired:
        return False


def end(proc):
    """Stop a launched engine and close its pipes, and return what it wrote to
    standard error. Not communicate(): it flushes standard input first, which
    raises on POSIX once a test has closed that pipe."""
    if proc.poll() is None:
        proc.kill()
    proc.wait(20)
    err = proc.stderr.read()
    for pipe in (proc.stdin, proc.stdout, proc.stderr):
        if not pipe.closed:
            pipe.close()
    return err


def test_closing_standard_input_stops_the_engine_cleanly(root, temp_area):
    proc, port, token = launch(root, temp_area / "data", "--watch-stdin")
    proc.stdin.close()
    stopped = exits_within(proc, 20)
    err = end(proc)
    assert stopped, f"the engine outlived the app's pipe: {err}"
    assert proc.returncode == 0, err


def test_it_stops_even_while_the_app_is_following_the_events(root, temp_area):
    import httpx

    proc, port, token = launch(root, temp_area / "data", "--watch-stdin")
    base, auth = f"http://127.0.0.1:{port}", {"Authorization": f"Bearer {token}"}
    try:
        assert httpx.put(f"{base}/settings", headers=auth, json={"mode": "rules"},
                         timeout=10).status_code == 200
        (root / "notes.txt").write_bytes(b"x")
        old = time.time() - 3600
        os.utime(root / "notes.txt", (old, old))
        assert httpx.post(f"{base}/start", headers=auth, json={}, timeout=10).status_code == 202
        with httpx.stream("GET", f"{base}/events", headers=auth, timeout=30) as stream:
            assert stream.status_code == 200
            proc.stdin.close()
            stopped = exits_within(proc, 30)
    except httpx.HTTPError:
        # The engine went away under the stream: that is the point.
        stopped = exits_within(proc, 30)
    finally:
        err = end(proc)
    assert stopped, f"an open event stream kept the engine alive: {err}"
    # The clean path, not the backstop: exit code 0, and the stream ended by
    # itself rather than being cancelled by uvicorn's graceful-shutdown timeout.
    assert proc.returncode == 0, err
    assert "CancelledError" not in err and "timeout graceful shutdown" not in err, err


def test_without_the_flag_standard_input_means_nothing(root, temp_area):
    import httpx

    proc, port, token = launch(root, temp_area / "data")
    try:
        proc.stdin.close()
        time.sleep(1.0)
        assert proc.poll() is None
        ok = httpx.get(f"http://127.0.0.1:{port}/history", timeout=10,
                       headers={"Authorization": f"Bearer {token}"})
        assert ok.status_code == 200
    finally:
        end(proc)


class FakeServer:
    should_exit = False


def watch(data, **overrides):
    """watch_stdin on a fake pipe, with the backstop's effects recorded."""
    server, stopping, calls, err = FakeServer(), threading.Event(), [], io.StringIO()
    options = dict(stopping=stopping, grace=60, err=err,
                   release=lambda: calls.append("release"),
                   hard_exit=lambda code: calls.append(("exit", code)))
    options.update(overrides)
    thread = server_module.watch_stdin(server, io.BytesIO(data), **options)
    return thread, server, stopping, calls, err


def test_the_pipe_closing_asks_the_server_and_the_event_streams_to_stop():
    thread, server, stopping, calls, _ = watch(b"whatever comes down the pipe" * 3)
    deadline = time.monotonic() + 5
    while not (server.should_exit and stopping.is_set()) and time.monotonic() < deadline:
        time.sleep(0.01)
    assert server.should_exit and stopping.is_set()
    assert calls == [], "the backstop fired before its grace period"
    assert thread.daemon, "a clean exit must not wait for the backstop"


def test_an_engine_still_alive_after_the_grace_period_is_ended_hard():
    """D62's backstop: if the clean shutdown hangs, the engine writes every
    thread's stack to standard error (the evidence), releases any Ollama it
    started (D54), and exits with a code that is not 0."""
    thread, server, stopping, calls, err = watch(b"", grace=0.2)
    thread.join(10)
    assert not thread.is_alive()
    assert calls == ["release", ("exit", server_module.BACKSTOP_EXIT_CODE)]
    assert server_module.BACKSTOP_EXIT_CODE != 0
    text = err.getvalue()
    assert "did not stop" in text
    assert "watch-stdin" in text and "MainThread" in text, text


def test_the_token_is_never_read_from_or_written_to_standard_input(root, temp_area):
    """The pipe carries nothing: the engine never reads a token, a path or a
    command from it, only its end."""
    source = (REPO / "engine" / "api" / "server.py").read_text(encoding="utf-8")
    watcher = source[source.index("def watch_stdin"):]
    watcher = watcher[:watcher.index("\ndef ", 1)]
    assert "token" not in watcher
    assert "json" not in watcher and "split" not in watcher and "decode" not in watcher
