"""M8, D62: the engine dies with the app that started it.

The app starts the engine as its child with a pipe on the engine's standard
input and `--watch-stdin`. When the app exits, or crashes, the pipe closes,
and the engine shuts down through its normal exit path, which stops any
Ollama it started (D54). Without the flag, standard input means nothing.
"""

from __future__ import annotations

import os
import re
import subprocess
import sys
import time
from pathlib import Path

import pytest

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


def test_closing_standard_input_stops_the_engine_cleanly(root, temp_area):
    proc, port, token = launch(root, temp_area / "data", "--watch-stdin")
    try:
        proc.stdin.close()
        assert exits_within(proc, 20), "the engine outlived the app's pipe"
        assert proc.returncode == 0, proc.stderr.read()
    finally:
        if proc.poll() is None:
            proc.kill()
            proc.wait(10)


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
            assert exits_within(proc, 30), "an open event stream kept the engine alive"
    except httpx.HTTPError:
        # The engine went away under the stream: that is the point.
        assert exits_within(proc, 30)
    finally:
        if proc.poll() is None:
            proc.kill()
            proc.wait(10)
    assert proc.returncode == 0, proc.stderr.read()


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
        proc.terminate()
        proc.communicate(timeout=20)


def test_the_token_is_never_read_from_or_written_to_standard_input(root, temp_area):
    """The pipe carries nothing: the engine never reads a token, a path or a
    command from it, only its end."""
    source = (REPO / "engine" / "api" / "server.py").read_text(encoding="utf-8")
    watcher = source[source.index("def watch_stdin"):]
    watcher = watcher[:watcher.index("\ndef ", 1)]
    assert "token" not in watcher
    assert "json" not in watcher and "split" not in watcher and "decode" not in watcher
