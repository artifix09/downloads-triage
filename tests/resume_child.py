"""Child process for tests/test_resume.py: start a run, reach approval, wait.

usage: resume_child.py DATA_DIR ROOT RUN_ID

Prints one line, "WAITING <plan_id> <digest>", once the run is parked at the
approval interrupt, then sleeps until it is killed. A fake batch model only.
"""

from __future__ import annotations

import sys
import time
from pathlib import Path

from engine import graph
from graphkit import FakeBatchModel, deps


def main(data_dir, root, run_id):
    status = graph.start(Path(data_dir), Path(root), run_id, deps(FakeBatchModel()))
    print(f"WAITING {status.waiting_for} {status.plan_id} {status.digest}", flush=True)
    while True:
        time.sleep(60)


if __name__ == "__main__":
    main(*sys.argv[1:4])
