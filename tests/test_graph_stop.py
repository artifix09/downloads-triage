"""M7 B.2: the person presses Stop (docs/03's stop condition).

A stop flag the graph checks between nodes, that classify checks before and
after the model call (and waits on while the call is out, so a slow model does
not hold the stop), and that the executor checks between files. Files already
moved stay moved, and Undo is offered. Journaled as `run_stopped` where the
stop took effect.
"""

from __future__ import annotations

import threading
import time

import pytest

from engine import gateway, graph, store
from executor import apply as apply_module
from graphkit import FakeBatchModel, deps, events, manifest, small_root

RUN = "run-stop"


@pytest.fixture
def root(temp_area):
    return small_root(temp_area)


class Flag:
    """A should_stop callable a test can raise at any moment."""

    def __init__(self, raised=False):
        self.event = threading.Event()
        if raised:
            self.event.set()

    def __call__(self):
        return self.event.is_set()


def stop_deps(model, flag):
    return deps(model, should_stop=flag)


def test_a_stop_before_classify_asks_no_model_and_moves_nothing(data_dir, root):
    before = manifest(root)
    model = FakeBatchModel([])
    status = graph.start(data_dir, root, RUN, stop_deps(model, Flag(raised=True)))
    assert status.finished
    assert status.state["status"] == graph.STOPPED
    assert status.state["stop_reason"] == graph.PERSON_STOPPED
    assert model.payloads == []
    assert manifest(root) == before
    stopped = events(data_dir, RUN, graph.RUN_STOPPED)
    assert len(stopped) == 1


def test_a_stop_during_the_model_call_does_not_wait_for_the_model(data_dir, root):
    release = threading.Event()
    asked = threading.Event()
    flag = Flag()

    class SlowModel(FakeBatchModel):
        def __call__(self, payload):
            asked.set()
            release.wait(30)
            return super().__call__(payload)

    model = SlowModel([])
    result = {}
    worker = threading.Thread(target=lambda: result.update(
        status=graph.start(data_dir, root, RUN, stop_deps(model, flag))))
    worker.start()
    try:
        assert asked.wait(30)
        t0 = time.monotonic()
        flag.event.set()
        worker.join(10)
        assert not worker.is_alive(), "the run waited for the model"
        assert time.monotonic() - t0 < 5
    finally:
        release.set()
        worker.join(30)
    status = result["status"]
    assert status.state["status"] == graph.STOPPED
    assert status.state["stop_reason"] == graph.PERSON_STOPPED
    # A stop is not a model failure: no retry, no "model down" entry.
    assert not events(data_dir, RUN, gateway.MODEL_DOWN)


def test_a_stop_at_the_approval_question_moves_nothing(data_dir, root):
    before = manifest(root)
    model = FakeBatchModel([])
    graph.start(data_dir, root, RUN, deps(model))
    status = graph.resume(data_dir, RUN, deps(model), graph.STOP)
    assert status.finished
    assert status.state["status"] == graph.STOPPED
    assert manifest(root) == before
    assert events(data_dir, RUN, graph.RUN_STOPPED)


def test_a_stop_during_apply_keeps_what_moved_and_offers_undo(data_dir, root, monkeypatch):
    before = manifest(root)
    flag = Flag()
    model = FakeBatchModel([])
    real_move = apply_module.operations.move
    moves = []

    def counting_move(*args, **kwargs):
        result = real_move(*args, **kwargs)
        moves.append(result)
        if len(moves) == 2:
            flag.event.set()
        return result

    monkeypatch.setattr(apply_module.operations, "move", counting_move)
    graph.start(data_dir, root, RUN, stop_deps(model, flag))
    status = graph.resume(data_dir, RUN, stop_deps(model, flag), graph.APPROVE)

    assert status.waiting_for == graph.WAITING_UNDO
    assert status.state["status"] == graph.STOPPED
    assert len(moves) == 2, "nothing moved after the stop"
    assert manifest(root) != before
    assert events(data_dir, RUN, graph.RUN_STOPPED)

    status = graph.resume(data_dir, RUN, stop_deps(model, flag), graph.UNDO)
    assert status.state["status"] == graph.UNDONE
    assert manifest(root) == before


def test_the_executor_checks_the_flag_before_every_file(data_dir, root):
    """With the flag up from the start, an approved plan moves nothing."""
    before = manifest(root)
    model = FakeBatchModel([])
    status = graph.start(data_dir, root, RUN, deps(model))
    plan_id = status.interrupt["plan_id"]

    conn = store.connect(data_dir)
    try:
        store.approve_plan(conn, "test-approval", plan_id, approved_by="the test")
        summary = apply_module.apply_plan(conn, RUN, plan_id, root, should_stop=lambda: True)
        again = apply_module.apply_plan(conn, RUN, plan_id, root)
    finally:
        conn.close()
    assert summary["stopped"] is True
    assert summary["done"] == []
    # The same approved plan, with no stop, does move files: so the first
    # call moved nothing because of the flag, not because there was nothing.
    assert again["done"]
    assert manifest(root) != before


def test_the_stop_flag_defaults_to_never(data_dir, root):
    model = FakeBatchModel([])
    status = graph.start(data_dir, root, RUN, deps(model))
    assert status.waiting_for == graph.WAITING_APPROVAL
    assert not events(data_dir, RUN, graph.RUN_STOPPED)
