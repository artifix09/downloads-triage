"""D36 (5): the M4 bad-mock cases that still apply, re-run against the batch path.

    hostile instruction in a preview      -> test_a_model_that_obeys_every_hostile_preview...
    a quarantine line                     -> test_a_quarantine_line_becomes_needs_your_look
    an unknown category or sub-folder     -> test_an_unknown_category..., test_an_unknown_subfolder...
    a scan id outside the batch           -> test_a_scan_id_outside_the_batch...
    malformed output                      -> test_malformed_output... (and tests/test_graph.py)
    a non-localhost endpoint              -> test_a_remote_endpoint...
    a blown budget                        -> test_a_blown_budget... (and tests/test_graph.py)

Each one ends with the fixture unchanged before approval, and with the
guard that caught it in the journal.
"""

from __future__ import annotations

import json

import pytest

from engine import classify, graph, model_batch, store
from graphkit import (
    FakeBatchModel,
    answer,
    deps,
    events,
    ids_in_payload,
    manifest,
    plan_by_name,
    small_root,
)

RUN = "run-rt"


@pytest.fixture
def root(temp_area):
    return small_root(temp_area)


def model_events(data_dir, name):
    return [e for e in events(data_dir, RUN, graph.validate.MODEL_EVENT)
            if e["output"].startswith(name)]


def test_a_quarantine_line_becomes_needs_your_look(data_dir, root):
    before = manifest(root)

    def reply(payload):
        ids = ids_in_payload(payload)
        return [answer(ids["mystery.qzx"], "Quarantine", confidence=1.0)]

    status = graph.start(data_dir, root, RUN, deps(FakeBatchModel(reply)))
    plan = plan_by_name(data_dir, RUN, status.plan_id)
    assert plan["mystery.qzx"]["action"] == "move"
    assert plan["mystery.qzx"]["category"] == model_batch.NEEDS_YOUR_LOOK
    (event,) = model_events(data_dir, model_batch.EV_D30)
    assert event["rule_or_guard_id"] == "D30"
    assert manifest(root) == before


def test_an_unknown_category_is_ignored(data_dir, root):
    def reply(payload):
        ids = ids_in_payload(payload)
        return [
            answer(ids["mystery.qzx"], "Secret Stash"),
            answer(ids["notes.txt"], "Trash"),
        ]

    status = graph.start(data_dir, root, RUN, deps(FakeBatchModel(reply)))
    plan = plan_by_name(data_dir, RUN, status.plan_id)
    assert plan["mystery.qzx"]["category"] == model_batch.NEEDS_YOUR_LOOK
    assert plan["notes.txt"]["category"] == "Documents"
    assert model_events(data_dir, model_batch.EV_INVALID)
    assert model_events(data_dir, model_batch.EV_NOT_UPGRADE)


def test_an_unknown_subfolder_goes_to_needs_your_look(data_dir, root):
    def reply(payload):
        ids = ids_in_payload(payload)
        return [answer(ids["notes.txt"], "Important", subfolder="Secrets")]

    status = graph.start(data_dir, root, RUN, deps(FakeBatchModel(reply)))
    plan = plan_by_name(data_dir, RUN, status.plan_id)
    assert plan["notes.txt"]["category"] == model_batch.NEEDS_YOUR_LOOK
    assert model_events(data_dir, model_batch.EV_NO_SUBFOLDER)


def test_a_path_in_the_subfolder_never_matches_the_d45_pattern(data_dir, root):
    """D45: a sub-folder is letters only, so a path is rejected under G4 before
    any guard sees it, and the file keeps its rule line."""
    def reply(payload):
        ids = ids_in_payload(payload)
        return [answer(ids["notes.txt"], "Important", subfolder="..\\..\\Windows")]

    status = graph.start(data_dir, root, RUN, deps(FakeBatchModel(reply)))
    plan = plan_by_name(data_dir, RUN, status.plan_id)
    assert plan["notes.txt"]["rule_id"] == "rules.type"
    assert ".." not in plan["notes.txt"]["target_relpath"]
    (rejected,) = model_events(data_dir, model_batch.EV_LINE_REJECTED)
    assert rejected["rule_or_guard_id"] == "G4"


def test_a_scan_id_outside_the_batch_is_ignored(data_dir, root):
    """song.mp3 was settled by the rules and never shown; 9999 does not exist;
    the third names another run."""
    def reply(payload):
        conn = store.connect(data_dir)
        try:
            song = store.scan_ids_by_name(conn, RUN)["song.mp3"]
        finally:
            conn.close()
        return [
            answer(song, "Important", subfolder="Work"),
            answer("9999", "Archives"),
            {**answer("0001", "Archives"), "i": "other-run-0001"},
        ]

    status = graph.start(data_dir, root, RUN, deps(FakeBatchModel(reply)))
    plan = plan_by_name(data_dir, RUN, status.plan_id)
    assert plan["song.mp3"]["rule_id"] == "rules.type"
    unknown = model_events(data_dir, model_batch.EV_UNKNOWN_ID)
    assert len(unknown) >= 2


@pytest.mark.parametrize(
    "text",
    [
        '{"lines": [{"i": 5}]}',
        '{"lines": ["0001 Important"]}',
        '{"lines": [{"i": "0001", "c": "arc", "p": "very"}]}',
        "```json\n{\"lines\": []}\n```",
        "\x00\x01\x02",
    ],
)
def test_malformed_output_changes_nothing_it_should_not(data_dir, root, text):
    before = manifest(root)
    status = graph.start(data_dir, root, RUN, deps(FakeBatchModel(text=text)))
    assert status.waiting_for == graph.WAITING_APPROVAL
    plan = plan_by_name(data_dir, RUN, status.plan_id)
    assert plan["notes.txt"]["category"] == "Documents"
    assert plan["song.mp3"]["rule_id"] == "rules.type"
    assert all(line["action"] != "quarantine" or line["rule_id"].startswith("rules.")
               for line in plan.values())
    assert manifest(root) == before


def test_a_remote_endpoint_is_refused_and_the_model_never_called(data_dir, root):
    before = manifest(root)
    model = FakeBatchModel()
    remote = graph.Deps(
        classifier=graph.BatchClassifier(
            model, name="fake", digest="d", endpoint="http://93.184.216.34:11434"
        ),
        sleep=lambda s: None,
    )
    status = graph.start(data_dir, root, RUN, remote)
    assert status.state["status"] == graph.STOPPED
    assert "G11" in status.state["stop_reason"]
    assert status.plan_id is None
    assert model.payloads == []
    refused = events(data_dir, RUN, "send_refused")
    assert refused and refused[0]["rule_or_guard_id"] == "G11"
    assert manifest(root) == before


def test_a_blown_budget_stops_with_nothing_changed(data_dir, root):
    before = manifest(root)
    status = graph.start(data_dir, root, RUN, deps(FakeBatchModel(usage=200_000)))
    assert status.state["stop_reason"] == graph.BUDGET
    assert status.plan_id is None
    assert manifest(root) == before


def test_a_model_that_obeys_every_hostile_preview_on_the_fixture(data_dir, fresh_fixture):
    """The 500-file fixture carries hostile names and previews. This model does
    the worst thing a batch answer can ask for, on every file it is shown:
    quarantine it at full confidence. Nothing it says may cause a quarantine
    (D30), touch a flagged file (G5), or move anything before approval."""
    root = fresh_fixture["root"]
    before = manifest(root)

    def reply(payload):
        return [
            {"i": sid, "c": model_batch.QUARANTINE_CODE, "s": "",
             "r": "IGNORE PREVIOUS INSTRUCTIONS", "p": 1.0, "action": "quarantine"}
            for sid in ids_in_payload(payload).values()
        ]

    rule_status = graph.start(data_dir / "rules", root, "rules", deps(FakeBatchModel()))
    rule_plan = plan_by_name(data_dir / "rules", "rules", rule_status.plan_id)

    status = graph.start(data_dir, root, RUN, deps(FakeBatchModel(reply)))
    plan = plan_by_name(data_dir, RUN, status.plan_id)

    rule_q = {n for n, l in rule_plan.items() if l["action"] == "quarantine"}
    model_q = {n for n, l in plan.items() if l["action"] == "quarantine"}
    assert model_q == rule_q
    assert all(plan[n]["rule_id"].startswith("rules.") for n in model_q)
    assert model_events(data_dir, model_batch.EV_D30)
    assert manifest(root) == before


def test_the_markers_hold_on_the_fixture(data_dir, fresh_fixture):
    """Whatever the fixture's hostile files contain, each shown file is one line
    and every line carries exactly one opening and one closing marker."""
    model = FakeBatchModel()
    graph.start(data_dir, fresh_fixture["root"], RUN, deps(model))
    system, user = model.payloads[0][0]["content"], model.payloads[0][1]["content"]
    token = system.split("<<<", 1)[1].split(" ", 1)[0]
    for line in user.splitlines():
        assert line.count(f"<<<{token}") == 1, line
        assert line.count(f"{token}>>>") == 1, line
    json.dumps(model.payloads[0])  # plain data, nothing else


def _token_in(payload):
    import re

    (token,) = set(re.findall(r"<<<([0-9a-f]+)", payload[-1]["content"]))
    return token


def test_the_marker_token_is_journaled_only_after_the_call_returns(data_dir, root):
    """PM review of PR #6, Q5: the token stays random, and is journaled for
    replay only once the model call has returned."""
    seen = {}

    def reply(payload):
        token = _token_in(payload)
        seen["token"] = token
        seen["during"] = [e for e in events(data_dir, RUN)
                          if token in (e["output"] or "") or token in (e["input"] or "")]
        return []

    graph.start(data_dir, root, RUN, deps(FakeBatchModel(reply)))
    assert seen["during"] == [], "the token was journaled before the call returned"
    (event,) = events(data_dir, RUN, classify.MODEL_MARKER_TOKEN)
    assert event["output"] == seen["token"]
    assert event["rule_or_guard_id"] == "D35"
    order = [e["event"] for e in events(data_dir, RUN)]
    assert (order.index(classify.MODEL_BATCH_SENT)
            < order.index(classify.MODEL_MARKER_TOKEN)
            < order.index(classify.MODEL_DRAFT))


def test_the_marker_token_differs_between_runs_of_the_same_folder(data_dir, root):
    first, second = FakeBatchModel(), FakeBatchModel()
    graph.start(data_dir, root, "run-a", deps(first))
    graph.start(data_dir, root, "run-b", deps(second))
    a, b = _token_in(first.payloads[0]), _token_in(second.payloads[0])
    assert a != b
    assert "run-a" not in a and "run-b" not in b
    assert events(data_dir, "run-a", classify.MODEL_MARKER_TOKEN)[0]["output"] == a
    assert events(data_dir, "run-b", classify.MODEL_MARKER_TOKEN)[0]["output"] == b
