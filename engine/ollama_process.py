"""The engine starts Ollama when none answers (M7, D54).

Harness code starting one known program, never a tool the agent can call: the
agent still has no shell. The rules, from D54 and the owner's answer of
2026-11-27:

- Ollama is looked for on 127.0.0.1 only; any other host is refused before
  anything is started or asked.
- If a server already answers there, it is used and never stopped: the engine
  did not start it.
- Otherwise the installed `ollama serve` is started as the engine's child with
  `OLLAMA_HOST` set to that loopback address, and the engine waits for it to
  answer. One that never answers is stopped again.
- A server the engine started is stopped when the run is done with it (a fresh
  server per run), and in any case when the engine exits. On Windows it runs
  in a Job Object that kills the whole tree on close, so the model runner it
  starts (`llama-server.exe`, ~3.7 GB in M6) cannot outlive it, even if the
  engine itself dies. Elsewhere it gets its own process group.
- A run never pulls a model (engine/api/models.py); only the person can, through
  the first-run check (D70, engine/setup.py).
"""

from __future__ import annotations

import os
import re
import shutil
import subprocess
import sys
import threading
import time
import urllib.request

DEFAULT_HOST = "127.0.0.1:11434"
READY_SECONDS = 30.0
STOP_SECONDS = 10.0

_HOST = re.compile(r"127\.0\.0\.1:([0-9]{1,5})")
_owned = set()
_owned_lock = threading.Lock()


def check_host(host):
    match = _HOST.fullmatch(str(host))
    if not match or not 0 < int(match.group(1)) < 65536:
        raise ValueError(f"Ollama is only ever looked for on 127.0.0.1:<port>, not {host!r}")
    return host


def installed_command():
    """The installed `ollama`, from PATH, or None."""
    found = shutil.which("ollama")
    return [found] if found else None


def answering(host):
    check_host(host)
    try:
        with urllib.request.urlopen(f"http://{host}/api/version", timeout=1) as response:
            return response.status == 200
    except (OSError, ValueError):
        return False


class _Tree:
    """The child and everything it starts, stoppable as one."""

    def __init__(self, process):
        self.process = process
        self.job = None
        if sys.platform == "win32":
            self.job = _job_for(process)

    def stop(self):
        if self.job is not None:
            import ctypes

            kernel32 = ctypes.windll.kernel32
            kernel32.TerminateJobObject(self.job, 1)
            kernel32.CloseHandle(self.job)
            self.job = None
        elif self.process.poll() is None:
            import signal

            try:
                os.killpg(self.process.pid, signal.SIGTERM)
            except ProcessLookupError:
                pass
        try:
            self.process.wait(STOP_SECONDS)
        except subprocess.TimeoutExpired:
            self.process.kill()
            self.process.wait(STOP_SECONDS)


def _job_for(process):
    """A Job Object that kills the process tree when it is closed."""
    import ctypes
    from ctypes import wintypes

    class Basic(ctypes.Structure):
        _fields_ = [("PerProcessUserTimeLimit", ctypes.c_int64),
                    ("PerJobUserTimeLimit", ctypes.c_int64),
                    ("LimitFlags", wintypes.DWORD),
                    ("MinimumWorkingSetSize", ctypes.c_size_t),
                    ("MaximumWorkingSetSize", ctypes.c_size_t),
                    ("ActiveProcessLimit", wintypes.DWORD),
                    ("Affinity", ctypes.c_size_t),
                    ("PriorityClass", wintypes.DWORD),
                    ("SchedulingClass", wintypes.DWORD)]

    class Io(ctypes.Structure):
        _fields_ = [(name, ctypes.c_uint64) for name in (
            "ReadOperationCount", "WriteOperationCount", "OtherOperationCount",
            "ReadTransferCount", "WriteTransferCount", "OtherTransferCount")]

    class Extended(ctypes.Structure):
        _fields_ = [("BasicLimitInformation", Basic), ("IoInfo", Io),
                    ("ProcessMemoryLimit", ctypes.c_size_t),
                    ("JobMemoryLimit", ctypes.c_size_t),
                    ("PeakProcessMemoryUsed", ctypes.c_size_t),
                    ("PeakJobMemoryUsed", ctypes.c_size_t)]

    kill_on_job_close = 0x2000
    extended_limit_information = 9
    kernel32 = ctypes.windll.kernel32
    kernel32.CreateJobObjectW.restype = wintypes.HANDLE
    job = kernel32.CreateJobObjectW(None, None)
    if not job:
        raise OSError("could not create a Job Object for Ollama")
    info = Extended()
    info.BasicLimitInformation.LimitFlags = kill_on_job_close
    if not kernel32.SetInformationJobObject(
            job, extended_limit_information, ctypes.byref(info), ctypes.sizeof(info)):
        kernel32.CloseHandle(job)
        raise OSError("could not set the Job Object to kill on close")
    if not kernel32.AssignProcessToJobObject(job, wintypes.HANDLE(int(process._handle))):
        kernel32.CloseHandle(job)
        raise OSError("could not put Ollama in its Job Object")
    return job


def _start(command, host):
    env = {**os.environ, "OLLAMA_HOST": host}
    extra = ({"creationflags": 0x08000000} if sys.platform == "win32"  # CREATE_NO_WINDOW
             else {"start_new_session": True})
    # One known program, its `serve` verb, no shell. Pinned by
    # tests/test_write_boundary.py.
    return subprocess.Popen(
        [*command, "serve"], env=env, shell=False, stdin=subprocess.DEVNULL,
        stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, **extra,
    )


class Server:
    def __init__(self, host, tree=None):
        self.host = host
        self._tree = tree
        self.owned = tree is not None
        # Kept after release, so whoever started it can still check it is gone.
        self.pid = tree.process.pid if tree is not None else None

    @property
    def endpoint(self):
        return f"http://{self.host}"

    def release(self):
        """Stop the server if the engine started it; never otherwise."""
        tree, self._tree = self._tree, None
        if tree is None:
            return
        with _owned_lock:
            _owned.discard(self)
        tree.stop()


def ensure(command, *, host=DEFAULT_HOST, ready_seconds=READY_SECONDS):
    """A server answering on `host`, or None if there is none and none starts."""
    check_host(host)
    if answering(host):
        return Server(host)
    if not command:
        return None
    process = _start(command, host)
    try:
        tree = _Tree(process)
    except OSError:
        process.kill()
        process.wait(STOP_SECONDS)
        raise
    deadline = time.monotonic() + ready_seconds
    while time.monotonic() < deadline and process.poll() is None:
        if answering(host):
            server = Server(host, tree)
            with _owned_lock:
                _owned.add(server)
            return server
        time.sleep(0.1)
    tree.stop()
    return None


def release_all():
    """Stop every server the engine still owns. Called when the engine exits."""
    with _owned_lock:
        servers = list(_owned)
    for server in servers:
        server.release()
