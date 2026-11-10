"""The "why" command (M5 brief B.3): each line links the rule that fired or the
model's stated reason (stored as a claim), the detector results, and any guard
that changed it. The M5 plan names four cases: a rule line, a model line, a
guard-changed line and an unknown id.
"""

from __future__ import annotations

import pytest

from engine import dev, graph, store, why
from graphkit import FakeBatchModel, answer, deps, ids_in_payload, old_file, small_root

RUN = "run-why"


@pytest.fixture
def run(data_dir, temp_area):
    root = small_root(temp_area)
    old_file(root, "cnic_scan.txt", b"CNIC No: 91234-5678901-2")

    def reply(payload):
        ids = ids_in_payload(payload)
        return [
            answer(ids["notes.txt"], "Important", subfolder="Work", confidence=0.95,
                   reason="garden party budget for work"),
            answer(ids["mystery.qzx"], "Archives", confidence=0.4, reason="maybe an archive"),
            answer(ids["invoice.pdf"], "Quarantine", confidence=1.0, reason="junk"),
        ]

    status = graph.start(data_dir, root, RUN, deps(FakeBatchModel(reply)))
    return root, status


def explain(data_dir, plan_id, file):
    conn = store.connect(data_dir)
    try:
        return why.explain(conn, RUN, plan_id, file)
    finally:
        conn.close()


def test_a_rule_line_names_its_rule(data_dir, run):
    _, status = run
    text = explain(data_dir, status.plan_id, "song.mp3")
    assert "rules.type" in text
    assert "Video and Audio" in text
    assert "no guard changed it" in text


def test_a_flagged_rule_line_shows_the_detector_results(data_dir, run):
    _, status = run
    text = explain(data_dir, status.plan_id, "cnic_scan.txt")
    assert "rules.important.flagged" in text
    assert "detector" in text.lower()
    assert "91234" not in text  # the match itself is never printed


def test_a_model_line_is_labelled_a_claim(data_dir, run):
    _, status = run
    text = explain(data_dir, status.plan_id, "notes.txt")
    assert "model.classify" in text
    assert "claim" in text
    assert "garden party budget for work" in text
    assert "0.95" in text


def test_a_guard_changed_line_names_the_guard(data_dir, run):
    _, status = run
    low = explain(data_dir, status.plan_id, "mystery.qzx")
    assert "G6" in low and "Needs your look" in low
    quarantine = explain(data_dir, status.plan_id, "invoice.pdf")
    assert "D30" in quarantine


def test_a_file_can_be_named_by_scan_id(data_dir, run):
    _, status = run
    conn = store.connect(data_dir)
    try:
        sid = store.scan_ids_by_name(conn, RUN)["song.mp3"]
    finally:
        conn.close()
    assert "rules.type" in explain(data_dir, status.plan_id, sid)


def test_an_unknown_id_says_so(data_dir, run):
    _, status = run
    with pytest.raises(why.NotInPlan):
        explain(data_dir, status.plan_id, "nope.txt")


def test_the_cli_prints_the_answer(data_dir, run, capsys):
    root, status = run
    code = dev.main(["why", "--data", str(data_dir), "--run", RUN,
                     "--plan", status.plan_id, "--file", "notes.txt"])
    assert code == 0
    out = capsys.readouterr().out
    assert "claim" in out and "model.classify" in out


def test_the_cli_reports_an_unknown_id_without_a_traceback(data_dir, run, capsys):
    _, status = run
    code = dev.main(["why", "--data", str(data_dir), "--run", RUN,
                     "--plan", status.plan_id, "--file", "nope.txt"])
    assert code == 1
    assert "nope.txt" in capsys.readouterr().err


def test_every_line_of_the_plan_has_an_answer(data_dir, run):
    _, status = run
    conn = store.connect(data_dir)
    try:
        for line in store.plan_lines(conn, status.plan_id):
            text = why.explain(conn, RUN, status.plan_id, line["file_id"])
            assert line["rule_id"] in text
            assert line["category"] in text
    finally:
        conn.close()
