"""The first-run check, and the model pull the person asks for (M9, D70).

What the app needs to know before its first model run:

- is Ollama installed, and does it answer on 127.0.0.1;
- is the pinned model present, with the pinned digest (D54, D59);
- how much memory the PC has, against docs/02's model table.

A pull happens only when the person presses the button (POST /setup/pull),
never on the engine's own initiative. Ollama does the download; the engine
talks only to loopback (G11), with proxies off, so no system proxy can route
even that call elsewhere. When the pull ends, the digest is checked against
the pinned one: a model that is not the version the evals passed is not used,
and runs stay rule-only (D59).

Ollama's own error text is never relayed to the page: the page shows the
app's own words, and Ollama's text goes to the engine's standard error.
"""

from __future__ import annotations

import json
import logging
import os
import sys
import threading
import urllib.request

from engine import ollama_process, ollama_transport
from engine.api import models
from engine.guards import g11

log = logging.getLogger(__name__)

DOWNLOAD_URL = "https://ollama.com/download"

NO_OLLAMA = "Ollama is not installed, or it did not start."
PULL_FAILED = ("Ollama could not download the model. Check the internet connection,"
               " then try again.")
WRONG_VERSION = ("The downloaded model is not the version this app was tested with,"
                 " so it is not used. Sorting stays rule-only.")

IDLE, PULLING, DONE, FAILED = "idle", "pulling", "done", "failed"
PULL_TIMEOUT_SECONDS = 120

# Loopback only, and never through a proxy (G11).
_opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))


def memory_bytes():
    """The PC's physical memory, or None if it cannot be read."""
    try:
        if sys.platform == "win32":
            import ctypes

            class MemoryStatus(ctypes.Structure):
                _fields_ = [("dwLength", ctypes.c_ulong), ("dwMemoryLoad", ctypes.c_ulong),
                            ("ullTotalPhys", ctypes.c_ulonglong),
                            ("ullAvailPhys", ctypes.c_ulonglong),
                            ("ullTotalPageFile", ctypes.c_ulonglong),
                            ("ullAvailPageFile", ctypes.c_ulonglong),
                            ("ullTotalVirtual", ctypes.c_ulonglong),
                            ("ullAvailVirtual", ctypes.c_ulonglong),
                            ("ullAvailExtendedVirtual", ctypes.c_ulonglong)]

            status = MemoryStatus()
            status.dwLength = ctypes.sizeof(MemoryStatus)
            if not ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(status)):
                return None
            return int(status.ullTotalPhys)
        return int(os.sysconf("SC_PAGE_SIZE") * os.sysconf("SC_PHYS_PAGES"))
    except (AttributeError, OSError, ValueError):
        return None


class Setup:
    def __init__(self, command, *, host=ollama_process.DEFAULT_HOST, model=models.MODELS["local"],
                 ready_seconds=ollama_process.READY_SECONDS):
        self.host = ollama_process.check_host(host)
        self.command = command
        self.name, self.pinned = model
        self.ready_seconds = ready_seconds
        self._lock = threading.Lock()
        # Held while Ollama is borrowed, so a check never stops a server a
        # pull is using.
        self._ollama = threading.Lock()
        self._pull = {"state": IDLE, "completed": 0, "total": 0, "error": None}

    # Ollama, borrowed as a run borrows it (D54): started only if none
    # answers, stopped only if this started it.

    def _ensure(self):
        try:
            return ollama_process.ensure(self.command, host=self.host,
                                         ready_seconds=self.ready_seconds)
        except OSError:
            return None

    def _model_state(self, server):
        try:
            digest = ollama_transport.model_digest(self.name, endpoint=server.endpoint,
                                                   fetch=_fetch_json)
        except (OSError, ValueError):
            return "unknown"
        if digest is None:
            return "missing"
        return "ready" if digest == self.pinned else "different"

    def pull_status(self):
        with self._lock:
            return dict(self._pull)

    def status(self, check_model=True):
        out = {"download_url": DOWNLOAD_URL, "memory_bytes": memory_bytes(),
               "pull": self.pull_status()}
        ollama, model = "unknown", "unknown"
        if check_model:
            with self._ollama:
                if not self.command and not ollama_process.answering(self.host):
                    ollama = "not installed"
                else:
                    server = self._ensure()
                    if server is None:
                        ollama = "not running"
                    else:
                        try:
                            ollama, model = "running", self._model_state(server)
                        finally:
                            server.release()
        out["ollama"] = ollama
        out["model"] = {"name": self.name, "state": model}
        return out

    # The pull.

    def _set(self, **changes):
        with self._lock:
            self._pull.update(changes)

    def start_pull(self):
        """Start the one pull; False if one is already running."""
        with self._lock:
            if self._pull["state"] == PULLING:
                return False
            self._pull = {"state": PULLING, "completed": 0, "total": 0, "error": None}
        threading.Thread(target=self._run_pull, name="model-pull", daemon=True).start()
        return True

    def _run_pull(self):
        with self._ollama:
            server = self._ensure()
            if server is None:
                self._set(state=FAILED, error=NO_OLLAMA)
                return
            try:
                self._set(**self._pull_through(server))
            finally:
                server.release()

    def _pull_through(self, server):
        endpoint = server.endpoint
        reason = g11.check_destination(endpoint)
        if reason is not None:
            raise g11.DataWouldLeave(reason)
        request = urllib.request.Request(
            endpoint + "/api/pull", method="POST",
            data=json.dumps({"model": self.name, "stream": True}).encode(),
            headers={"Content-Type": "application/json"})
        try:
            with _opener.open(request, timeout=PULL_TIMEOUT_SECONDS) as response:
                for raw in response:
                    line = json.loads(raw)
                    if "error" in line:
                        log.warning("Ollama refused the pull: %s", str(line["error"])[:300])
                        return {"state": FAILED, "error": PULL_FAILED}
                    if isinstance(line.get("total"), int):
                        self._set(total=line["total"], completed=int(line.get("completed") or 0))
        except (OSError, ValueError) as error:
            log.warning("the pull did not finish: %s", type(error).__name__)
            return {"state": FAILED, "error": PULL_FAILED}
        state = self._model_state(server)
        if state == "ready":
            return {"state": DONE, "error": None}
        return {"state": FAILED, "error": WRONG_VERSION if state == "different" else PULL_FAILED}


def _fetch_json(url):
    with _opener.open(url, timeout=10) as response:
        return json.load(response)
