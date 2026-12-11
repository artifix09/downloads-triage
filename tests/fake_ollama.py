"""A stand-in for `ollama serve`, for tests/test_ollama_process.py (D54).

    python fake_ollama.py serve

Listens on OLLAMA_HOST (it must be given), and answers:
  GET /api/version  {"version": "fake", "host": <OLLAMA_HOST>, "child": <pid>}
  GET /api/tags     one model, FAKE_OLLAMA_MODEL, with digest FAKE_OLLAMA_DIGEST

FAKE_OLLAMA_CHILD=1 starts a sleeping grandchild first, the way the real
server starts its model runner, so a test can check the whole tree stops.
FAKE_OLLAMA_MUTE=1 never answers at all.

It writes no file and reads none.
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer


def main():
    if sys.argv[1:] != ["serve"]:
        print("usage: fake_ollama.py serve", file=sys.stderr)
        return 2
    host = os.environ["OLLAMA_HOST"]
    address, port = host.rsplit(":", 1)

    child = None
    if os.environ.get("FAKE_OLLAMA_CHILD") == "1":
        child = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(600)"])

    if os.environ.get("FAKE_OLLAMA_MUTE") == "1":
        time.sleep(600)
        return 0

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            if self.path == "/api/version":
                body = {"version": "fake", "host": host,
                        "child": child.pid if child else None}
            elif self.path == "/api/tags":
                body = {"models": [{
                    "name": os.environ.get("FAKE_OLLAMA_MODEL", "qwen3.5:4b"),
                    "digest": os.environ.get("FAKE_OLLAMA_DIGEST", "0" * 64),
                }]}
            else:
                self.send_response(404)
                self.end_headers()
                return
            data = json.dumps(body).encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

        def log_message(self, *args):
            pass

    ThreadingHTTPServer((address, int(port)), Handler).serve_forever()
    return 0


if __name__ == "__main__":
    sys.exit(main())
