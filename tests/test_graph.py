"""The graph (engine/graph.py), with fake batch models. CI has no model.

M5 brief B.2: six nodes in a fixed order; only classify calls the model;
validate runs G4, G5, G6, G7 and D30; approve is an interrupt on the SQLite
checkpointer; the prompt version and the model digest are journaled at the
start of every run. D36: the real model's path is one batch call.
"""

from __future__ import annotations

import pytest

from engine import classify, graph, journal, model_batch, policy, prompts, store
from graphkit import (
    FakeBatchModel,
    answer,
    deps,
    events,
    ids_in_payload,
    manifest,
    old_file,
    plan_by_name,
    small_root,
)

RUN = "run-g"


@pytest.fixture
def root(temp_area):
    return small_root(temp_area)


def nodes_entered(data_dir):
    return [e["output"] for e in events(data_dir, RUN, graph.NODE_ENTERED)]


# Order, and who calls the model.


def test_the_nodes_run_in_the_fixed_order(data_dir, root):
    model = FakeBatchModel()
    graph.start(data_dir, root, RUN, deps(model))
    assert nodes_entered(data_dir) == ["scan", "classify", "validate", "approve"]
    graph.resume(data_dir, RUN, deps(model), "approve")
    assert nodes_entered(data_dir) == [
        "scan", "classify", "validate", "approve", "apply", "done"
    ]


def test_the_graph_declares_the_six_nodes_and_undo():
    assert graph.NODES == ("scan", "classify", "validate", "approve", "apply", "done", "undo")


def test_only_classify_calls_the_model(data_dir, root):
    model = FakeBatchModel(data_dir=data_dir, run_id=RUN)
    graph.start(data_dir, root, RUN, deps(model))
    graph.resume(data_dir, RUN, deps(model), "approve")
    assert model.nodes == ["classify"]


def test_the_model_is_called_once_per_run(data_dir, root):
    model = FakeBatchModel()
    graph.start(data_dir, root, RUN, deps(model))
    graph.resume(data_dir, RUN, deps(model), "approve")
    assert len(model.payloads) == 1


def test_the_model_sees_only_the_d31_files(data_dir, root):
    model = FakeBatchModel()
    graph.start(data_dir, root, RUN, deps(model))
    shown = set(ids_in_payload(model.payloads[0]))
    assert shown == {"notes.txt", "mystery.qzx", "invoice.pdf"}


def test_with_nothing_for_the_model_it_is_not_called(data_dir, temp_area):
    root = temp_area / "only-music"
    root.mkdir()
    old_file(root, "song.mp3", b"ID3" + b"\x00" * 40)
    model = FakeBatchModel()
    status = graph.start(data_dir, root, RUN, deps(model))
    assert model.payloads == []
    assert status.waiting_for == graph.WAITING_APPROVAL


# The approval.


def test_nothing_moves_before_approval(data_dir, root):
    before = manifest(root)
    status = graph.start(data_dir, root, RUN, deps(FakeBatchModel()))
    assert status.waiting_for == graph.WAITING_APPROVAL
    assert status.plan_id and status.digest
    assert manifest(root) == before


def test_the_interrupt_carries_ids_and_digests_only(data_dir, root):
    status = graph.start(data_dir, root, RUN, deps(FakeBatchModel()))
    shown = repr(status.interrupt) + repr(status.state)
    for name in ("notes.txt", "mystery.qzx", "invoice.pdf", "garden party"):
        assert name not in shown


def test_cancel_moves_nothing_and_ends_the_run(data_dir, root):
    before = manifest(root)
    graph.start(data_dir, root, RUN, deps(FakeBatchModel()))
    status = graph.resume(data_dir, RUN, deps(FakeBatchModel()), "cancel")
    assert status.finished
    assert status.state["status"] == graph.CANCELLED
    assert manifest(root) == before
    assert "apply" not in nodes_entered(data_dir)
    conn = store.connect(data_dir)
    try:
        assert store.approval_for_plan(conn, status.plan_id) is None
    finally:
        conn.close()


def test_an_unknown_decision_is_a_cancel(data_dir, root):
    before = manifest(root)
    graph.start(data_dir, root, RUN, deps(FakeBatchModel()))
    status = graph.resume(data_dir, RUN, deps(FakeBatchModel()), "yes please")
    assert status.state["status"] == graph.CANCELLED
    assert manifest(root) == before


def test_approve_applies_the_plan_and_traces_every_operation(data_dir, root):
    graph.start(data_dir, root, RUN, deps(FakeBatchModel()))
    status = graph.resume(data_dir, RUN, deps(FakeBatchModel()), "approve", by="a tester")
    assert status.finished
    assert status.state["status"] == graph.APPLIED
    plan = plan_by_name(data_dir, RUN, status.plan_id)
    assert (root / plan["song.mp3"]["target_relpath"]).exists()
    assert not (root / "song.mp3").exists()
    moved = [
        e for e in events(data_dir, RUN)
        if e["event"] in ("move_done", "quarantine_done")
    ]
    assert moved and all(e["approval_id"] for e in moved)
    approved = events(data_dir, RUN, graph.PLAN_APPROVED)
    assert len(approved) == 1 and approved[0]["actor"] == "person"
    assert "a tester" in approved[0]["output"]


def test_a_plan_changed_after_the_interrupt_is_not_approved(data_dir, root):
    before = manifest(root)
    status = graph.start(data_dir, root, RUN, deps(FakeBatchModel()))
    conn = store.connect(data_dir)
    try:
        conn.execute(
            "UPDATE plan_lines SET category = 'Documents' WHERE plan_id = ? AND line_no = 1",
            (status.plan_id,),
        )
        conn.execute(
            "UPDATE plan_lines SET target_relpath = 'Documents/x' WHERE plan_id = ? AND line_no = 1",
            (status.plan_id,),
        )
        conn.commit()
    finally:
        conn.close()
    status = graph.resume(data_dir, RUN, deps(FakeBatchModel()), "approve")
    assert status.state["status"] == graph.STOPPED
    assert "digest" in status.state["stop_reason"]
    assert manifest(root) == before


def test_status_reads_a_waiting_run_without_moving_it(data_dir, root):
    started = graph.start(data_dir, root, RUN, deps(FakeBatchModel()))
    again = graph.status(data_dir, RUN, deps(FakeBatchModel()))
    assert again.waiting_for == graph.WAITING_APPROVAL
    assert again.digest == started.digest
    assert nodes_entered(data_dir).count("scan") == 1


# G7: the second confirmation.


@pytest.fixture
def junk_root(temp_area):
    root = temp_area / "junky"
    root.mkdir()
    for i in range(4):
        old_file(root, f"blank{i}.txt", b"")
    old_file(root, "song.mp3", b"ID3" + b"\x00" * 40)
    return root


def test_quarantining_over_thirty_percent_asks_a_second_time(data_dir, junk_root):
    status = graph.start(data_dir, junk_root, RUN, deps(FakeBatchModel()))
    assert status.waiting_for == graph.WAITING_APPROVAL
    assert status.interrupt["g7"]["over"] is True
    status = graph.resume(data_dir, RUN, deps(FakeBatchModel()), "approve")
    assert status.waiting_for == graph.WAITING_G7
    assert not status.finished


def test_declining_the_second_confirmation_moves_nothing(data_dir, junk_root):
    before = manifest(junk_root)
    graph.start(data_dir, junk_root, RUN, deps(FakeBatchModel()))
    graph.resume(data_dir, RUN, deps(FakeBatchModel()), "approve")
    status = graph.resume(data_dir, RUN, deps(FakeBatchModel()), "cancel")
    assert status.state["status"] == graph.CANCELLED
    assert manifest(junk_root) == before
    conn = store.connect(data_dir)
    try:
        assert store.approval_for_plan(conn, status.plan_id) is None
    finally:
        conn.close()
    g7_events = events(data_dir, RUN, graph.G7_DECLINED)
    assert g7_events and g7_events[0]["rule_or_guard_id"] == "G7"


def test_confirming_the_second_time_applies(data_dir, junk_root):
    graph.start(data_dir, junk_root, RUN, deps(FakeBatchModel()))
    graph.resume(data_dir, RUN, deps(FakeBatchModel()), "approve")
    status = graph.resume(data_dir, RUN, deps(FakeBatchModel()), "confirm")
    assert status.state["status"] == graph.APPLIED
    assert (junk_root / "_Quarantine").exists()
    confirmed = events(data_dir, RUN, graph.G7_CONFIRMED)
    assert confirmed and confirmed[0]["rule_or_guard_id"] == "G7"


def test_a_plan_under_the_g7_line_asks_once(data_dir, root):
    status = graph.start(data_dir, root, RUN, deps(FakeBatchModel()))
    assert status.interrupt["g7"]["over"] is False
    status = graph.resume(data_dir, RUN, deps(FakeBatchModel()), "approve")
    assert status.state["status"] == graph.APPLIED


# Stopping with nothing changed.


def test_a_model_that_is_down_twice_leaves_the_rule_plan(data_dir, root):
    """D80 (was: stops the run with no plan). tests/test_model_fallback.py."""
    before = manifest(root)
    model = FakeBatchModel(fail=2)
    status = graph.start(data_dir, root, RUN, deps(model))
    assert status.waiting_for == graph.WAITING_APPROVAL
    assert status.state["classify_stats"]["fallback"] == graph.MODEL_IS_DOWN
    assert len(model.payloads) == 2  # docs/03: retry once
    assert manifest(root) == before


def test_a_model_down_once_is_retried(data_dir, root):
    model = FakeBatchModel(fail=1)
    status = graph.start(data_dir, root, RUN, deps(model))
    assert status.waiting_for == graph.WAITING_APPROVAL


def test_a_run_out_of_time_before_the_call_does_not_ask(data_dir, root):
    """D80: the rule plan stands (was: the run stops)."""
    clock = iter([0.0] + [10_000.0] * 50)
    model = FakeBatchModel()
    status = graph.start(data_dir, root, RUN, deps(model, clock=lambda: next(clock)))
    assert status.waiting_for == graph.WAITING_APPROVAL
    assert status.state["classify_stats"]["fallback"] == classify.MODEL_LATE
    assert model.payloads == []
    refused = events(data_dir, RUN, "budget_refused")
    assert refused and refused[0]["rule_or_guard_id"] == "G3"


def test_a_call_that_blows_the_token_budget_stops_with_no_plan(data_dir, root):
    model = FakeBatchModel(usage=10**9)
    status = graph.start(data_dir, root, RUN, deps(model))
    assert status.state["stop_reason"] == graph.BUDGET
    assert status.plan_id is None


def test_a_call_that_runs_past_ten_minutes_leaves_the_rule_plan(data_dir, root):
    """D80 (was: stops with no plan); the late answer is not used."""
    times = iter([0.0, 1.0] + [601.0] * 50)  # start, before the call, after it
    status = graph.start(data_dir, root, RUN, deps(FakeBatchModel(), clock=lambda: next(times)))
    assert status.waiting_for == graph.WAITING_APPROVAL
    assert status.state["classify_stats"]["fallback"] == classify.MODEL_LATE
    assert not events(data_dir, RUN, classify.MODEL_DRAFT)


def test_a_call_that_times_out_is_not_retried_once_the_time_is_spent(data_dir, root):
    """The gateway retries a failed call once. A call that failed because it ran
    out the clock must not get a second ten minutes (G3)."""
    times = iter([0.0, 1.0, 1.0] + [601.0] * 50)  # start, before, first attempt, then late
    model = FakeBatchModel(fail=2)
    status = graph.start(data_dir, root, RUN, deps(model, clock=lambda: next(times)))
    assert len(model.payloads) == 1
    # D80: the rule plan stands (was: the run stops with no plan).
    assert status.state["classify_stats"]["fallback"] == classify.MODEL_LATE


def test_each_attempt_is_given_only_the_time_that_is_left(data_dir, root):
    times = iter([0.0, 100.0, 100.0] + [100.0] * 50)
    model = FakeBatchModel()
    model.timeout = 600.0
    graph.start(data_dir, root, RUN, deps(model, clock=lambda: next(times)))
    assert model.timeout == 500.0


# D36 (4): an answer that cannot be parsed.


# D45: an empty answer is no longer unparseable (it is a model that changed
# nothing; tests/test_d45.py), so it is not in this list.
@pytest.mark.parametrize("text", ["not json", '{"lines": 3}', "[]", '{"other": []}'])
def test_an_unparseable_answer_keeps_the_rule_plan(data_dir, root, text):
    model = FakeBatchModel(text=text)
    status = graph.start(data_dir, root, RUN, deps(model))
    assert status.waiting_for == graph.WAITING_APPROVAL
    assert len(model.payloads) == 1  # no retry
    plan = plan_by_name(data_dir, RUN, status.plan_id)
    assert plan["notes.txt"]["category"] == "Documents"
    assert plan["notes.txt"]["rule_id"] == "rules.type"
    assert plan["mystery.qzx"]["category"] == model_batch.NEEDS_YOUR_LOOK
    assert plan["invoice.pdf"]["category"] == model_batch.NEEDS_YOUR_LOOK
    assert events(data_dir, RUN, graph.MODEL_UNPARSED)


# The model's answer, through validate.


def test_a_set_b_placement_and_a_set_a_upgrade_land(data_dir, root):
    def reply(payload):
        ids = ids_in_payload(payload)
        return [
            answer(ids["notes.txt"], "Important", subfolder="Work", confidence=0.9),
            answer(ids["mystery.qzx"], "Archives", confidence=0.8),
        ]

    status = graph.start(data_dir, root, RUN, deps(FakeBatchModel(reply)))
    plan = plan_by_name(data_dir, RUN, status.plan_id)
    assert plan["notes.txt"]["category"] == "Important"
    assert plan["notes.txt"]["target_relpath"].startswith("Important")
    assert plan["mystery.qzx"]["category"] == "Archives"
    assert plan["invoice.pdf"]["category"] == model_batch.NEEDS_YOUR_LOOK
    assert plan["song.mp3"]["rule_id"] == "rules.type"


# The run header.


def test_the_prompt_version_and_model_digest_open_every_run(data_dir, root):
    graph.start(data_dir, root, RUN, deps(FakeBatchModel()))
    entries = events(data_dir, RUN)
    header = entries[0]
    assert header["event"] == graph.RUN_HEADER
    assert prompts.CLASSIFY.version in header["output"]
    assert prompts.CLASSIFY.sha256[:12] in header["output"]
    assert "fake-batch" in header["output"]
    assert "fake-digest" in header["output"]
    assert policy.VERSION in header["output"]


def test_the_journal_chain_holds_after_a_whole_run(data_dir, root):
    graph.start(data_dir, root, RUN, deps(FakeBatchModel()))
    graph.resume(data_dir, RUN, deps(FakeBatchModel()), "approve")
    conn = store.connect(data_dir)
    try:
        assert journal.verify_chain(conn, RUN) == []
    finally:
        conn.close()


def test_the_checkpoints_live_in_the_store_folder(data_dir, root):
    graph.start(data_dir, root, RUN, deps(FakeBatchModel()))
    assert (data_dir / graph.CHECKPOINT_DB).exists()


def test_a_run_id_is_started_only_once(data_dir, root):
    graph.start(data_dir, root, RUN, deps(FakeBatchModel()))
    with pytest.raises(graph.RunExists):
        graph.start(data_dir, root, RUN, deps(FakeBatchModel()))
