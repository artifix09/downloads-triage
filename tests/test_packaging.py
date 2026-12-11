"""M9, D68: the packaged engine runtime.

`packaging/build_runtime.py` builds `engine-runtime/`: the uv-managed CPython
3.12, the locked wheels (no dev or eval group), and the engine, executor and
tools packages. The host starts `python -I -m engine.api.server` from it: one
process, isolated from the user's site-packages and PYTHON* variables.

The build is slow (it copies an interpreter and installs ~70 wheels), so it
runs once per session, into a temporary folder, and is skipped when uv is not
on PATH. It never runs against a real Downloads folder: the launch test uses a
generated root in the temporary folder.
"""

from __future__ import annotations

import os
import re
import shutil
import subprocess
import sys
import time
from pathlib import Path

import httpx
import pytest

REPO = Path(__file__).resolve().parents[1]
BUILD = REPO / "packaging" / "build_runtime.py"

pytestmark = pytest.mark.skipif(shutil.which("uv") is None, reason="needs uv on PATH")


def runtime_python(runtime):
    return runtime / ("python.exe" if sys.platform == "win32" else "bin/python3")


def clean_env():
    """What a user's machine may have set, which the runtime must ignore."""
    env = {k: v for k, v in os.environ.items()
           if not k.startswith(("PYTHON", "VIRTUAL_ENV", "UV_"))}
    env["PYTHONPATH"] = str(REPO)  # would import the repository's code if obeyed
    return env


@pytest.fixture(scope="session")
def runtime(tmp_path_factory):
    out = tmp_path_factory.mktemp("package") / "engine-runtime"
    done = subprocess.run([sys.executable, str(BUILD), "--out", str(out)],
                          cwd=REPO, capture_output=True, text=True, timeout=1200)
    assert done.returncode == 0, done.stdout + done.stderr
    return out


def run_in(runtime, code, cwd):
    return subprocess.run([str(runtime_python(runtime)), "-I", "-c", code], cwd=cwd,
                          env=clean_env(), capture_output=True, text=True, timeout=120)


def test_the_build_refuses_a_folder_that_is_not_empty(tmp_path):
    (tmp_path / "something").write_text("x", encoding="utf-8")
    done = subprocess.run([sys.executable, str(BUILD), "--out", str(tmp_path)],
                          cwd=REPO, capture_output=True, text=True, timeout=120)
    assert done.returncode != 0
    assert (tmp_path / "something").read_text(encoding="utf-8") == "x"


def test_the_engine_is_imported_from_the_runtime_not_the_repository(runtime, tmp_path):
    done = run_in(runtime, "import engine, executor, tools; print(engine.__file__)", tmp_path)
    assert done.returncode == 0, done.stderr
    where = Path(done.stdout.strip()).resolve()
    assert runtime.resolve() in where.parents
    assert REPO.resolve() not in where.parents


def test_no_eval_or_dev_package_is_shipped(runtime, tmp_path):
    for name in ("evals", "pytest", "PIL", "fpdf", "docx", "graphkit", "pip"):
        done = run_in(runtime, f"import {name}", tmp_path)
        assert done.returncode != 0, f"{name} is in the runtime"


def test_the_engines_dependencies_import(runtime, tmp_path):
    modules = "langgraph, langchain_ollama, mcp, pypdf, starlette, uvicorn"
    if sys.platform == "win32":
        modules += ", winrt.windows.media.ocr"
    done = run_in(runtime, f"import {modules}", tmp_path)
    assert done.returncode == 0, done.stderr


def test_the_build_records_what_went_in(runtime):
    record = (runtime / "BUILD-TRIAGE.txt").read_text(encoding="utf-8")
    # Line endings are normalized, so a CRLF checkout (Windows runners set
    # core.autocrlf) records the same hash as an LF one (2026-11-29).
    lock = (REPO / "uv.lock").read_bytes().replace(b"\r\n", b"\n")
    import hashlib
    assert f"uv.lock sha256 {hashlib.sha256(lock).hexdigest()}" in record
    crlf = hashlib.sha256(lock.replace(b"\n", b"\r\n")).hexdigest()
    assert crlf not in record
    assert re.search(r"python 3\.12\.\d+", record)


def test_the_packaged_engine_starts_tidies_by_rules_and_stops_with_its_pipe(runtime, temp_area):
    root, data = temp_area / "root", temp_area / "data"
    root.mkdir()
    for name, body in (("notes.txt", b"plain notes"), ("song.mp3", b"ID3")):
        (root / name).write_bytes(body)
        old = time.time() - 3600
        os.utime(root / name, (old, old))
    proc = subprocess.Popen(
        [str(runtime_python(runtime)), "-I", "-m", "engine.api.server", "--dev-root", str(root),
         "--data", str(data), "--watch-stdin"],
        cwd=temp_area, env=clean_env(), stdin=subprocess.PIPE, stdout=subprocess.PIPE,
        stderr=subprocess.PIPE, text=True)
    try:
        line = proc.stdout.readline().strip()
        match = re.fullmatch(r"ready (\d+) (\S+)", line)
        assert match, (line, proc.stderr.read() if proc.poll() is not None else "")
        base = f"http://127.0.0.1:{match.group(1)}"
        auth = {"Authorization": f"Bearer {match.group(2)}"}
        assert httpx.put(f"{base}/settings", headers=auth, json={"mode": "rules"},
                         timeout=10).status_code == 200
        assert httpx.post(f"{base}/start", headers=auth, json={}, timeout=10).status_code == 202
        deadline = time.monotonic() + 120
        while True:
            now = httpx.get(f"{base}/history", headers=auth, timeout=10).json()["current"]
            if now and now["waiting_for"] == "approval":
                break
            assert time.monotonic() < deadline, now
            time.sleep(0.2)
        plan = httpx.get(f"{base}/plan", headers=auth, timeout=10).json()
        assert {line["untrusted_name"] for line in plan["lines"]} == {"notes.txt", "song.mp3"}
        assert httpx.post(f"{base}/cancel", headers=auth, json={}, timeout=10).status_code == 202
        proc.stdin.close()
        proc.wait(30)
        assert proc.returncode == 0
    finally:
        if proc.poll() is None:
            proc.kill()
            proc.wait(10)
        for pipe in (proc.stdout, proc.stderr):
            pipe.close()
    assert sorted(p.name for p in root.iterdir()) == ["notes.txt", "song.mp3"]


def _build_module():
    sys.path.insert(0, str(BUILD.parent))
    try:
        import build_runtime
    finally:
        sys.path.pop(0)
    return build_runtime


def test_the_build_refuses_a_python_uv_does_not_manage(tmp_path):
    """D68 ships the uv-managed CPython. A runner's or a person's own Python
    (CI's hostedtoolcache one, 2026-11-29) is refused, not copied."""
    build_runtime = _build_module()
    managed = tmp_path / "uv-python"
    inside = managed / "cpython-3.12.10-windows-x86_64-none"
    outside = tmp_path / "hostedtoolcache" / "Python" / "3.12.10" / "x64"
    inside.mkdir(parents=True)
    outside.mkdir(parents=True)
    assert build_runtime.check_managed(inside, managed) == inside.resolve()
    with pytest.raises(SystemExit, match="not a uv-managed Python"):
        build_runtime.check_managed(outside, managed)


def test_ci_asks_uv_for_managed_pythons_only():
    workflow = (REPO / ".github" / "workflows" / "ci.yml").read_text(encoding="utf-8")
    top = workflow.split("\njobs:", 1)[0]
    assert re.search(r"^env:\n  UV_PYTHON_PREFERENCE: only-managed$", top, re.M)
