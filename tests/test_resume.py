"""Resume (M5 brief B.4): "A test kills the process while it waits at approval.
On restart the run resumes at approval with the same plan, and nothing has
moved." The M5 plan adds: scan and the model do not run again.
"""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

import pytest

from engine import graph, store
from graphkit import FakeBatchModel, deps, events, manifest, small_root

REPO = Path(__file__).resolve().parent.parent
TESTS = Path(__file__).resolve().parent
RUN = "run-resume"


@pytest.fixture
def parked(data_dir, temp_area):
    """A child process that reached approval and was then killed."""
    root = small_root(temp_area)
    before = manifest(root)
    env = dict(os.environ)
    env["PYTHONPATH"] = os.pathsep.join([str(REPO), str(TESTS)])
    child = subprocess.Popen(
        [sys.executable, str(TESTS / "resume_child.py"), str(data_dir), str(root), RUN],
        cwd=str(REPO), env=env, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True,
    )
    try:
        line = child.stdout.readline()
        assert line.startswith("WAITING"), (line, child.stderr.read() if child.poll() is not None else "")
    finally:
        child.kill()
        child.wait(timeout=30)
    _, waiting_for, plan_id, digest = line.split()
    assert child.returncode != 0  # killed, not finished
    return root, before, waiting_for, plan_id, digest


def test_the_child_was_waiting_at_approval(parked):
    _, _, waiting_for, _, _ = parked
    assert waiting_for == graph.WAITING_APPROVAL


def test_after_the_kill_the_run_is_still_at_approval_with_the_same_plan(data_dir, parked):
    root, before, _, plan_id, digest = parked
    status = graph.status(data_dir, RUN, deps(FakeBatchModel()))
    assert status.waiting_for == graph.WAITING_APPROVAL
    assert status.plan_id == plan_id
    assert status.digest == digest
    conn = store.connect(data_dir)
    try:
        assert store.plan_lines_digest(conn, plan_id) == digest
        assert store.approval_for_plan(conn, plan_id) is None
    finally:
        conn.close()


def test_nothing_moved_while_it_was_parked_or_killed(data_dir, parked):
    root, before, _, _, _ = parked
    assert manifest(root) == before
    assert not [e for e in events(data_dir, RUN) if e["actor"] == "executor"]


def test_resuming_approves_and_applies_without_scanning_or_asking_again(data_dir, parked):
    root, before, _, plan_id, digest = parked
    model = FakeBatchModel()
    status = graph.resume(data_dir, RUN, deps(model), "approve")
    assert status.state["status"] == graph.APPLIED
    assert model.payloads == []
    assert len(events(data_dir, RUN, "scan_started")) == 1
    assert len(events(data_dir, RUN, "model_asked")) == 1
    assert len(events(data_dir, RUN, graph.RUN_HEADER)) == 1
    entered = [e["output"] for e in events(data_dir, RUN, graph.NODE_ENTERED)]
    assert entered.count("classify") == 1
    assert entered.count("validate") == 1
    conn = store.connect(data_dir)
    try:
        approval = store.approval_for_plan(conn, plan_id)
        assert approval["plan_lines_sha256"] == digest
    finally:
        conn.close()
    assert manifest(root) != before


def test_resuming_with_cancel_after_the_kill_moves_nothing(data_dir, parked):
    root, before, _, _, _ = parked
    status = graph.resume(data_dir, RUN, deps(FakeBatchModel()), "cancel")
    assert status.state["status"] == graph.CANCELLED
    assert manifest(root) == before
