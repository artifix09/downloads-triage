"""G6, low confidence (docs/03): "a line under 0.7 goes to Needs your look, not
Quarantine." The M5 plan asks for 0.69, 0.70 and 0.71.
"""

from __future__ import annotations

import pytest

from engine import policy
from engine.guards import g6


def line(confidence, *, category="Documents", action="move", rule_id="model.classify"):
    return {
        "file_id": "run-1-0001",
        "action": action,
        "category": category,
        "confidence": confidence,
        "rule_id": rule_id,
        "reason": "model claim: looks like a document",
        "new_name": None,
        "source_relpath": "notes.txt",
        "target_relpath": f"{category}/notes.txt",
        "expected_sha256": "0" * 64,
        "expected_size": 3,
    }


@pytest.mark.parametrize(
    "confidence, demoted", [(0.69, True), (0.70, False), (0.71, False)]
)
def test_the_floor_is_seven_tenths(confidence, demoted):
    result = g6.apply(line(confidence))
    assert (result.line["category"] == g6.NEEDS_YOUR_LOOK) is demoted
    assert result.changed is demoted


def test_the_floor_comes_from_the_policy():
    assert policy.DEFAULT.confidence_floor == 0.7
    assert g6.apply(line(0.75), floor=0.8).changed


def test_a_low_confidence_quarantine_goes_to_needs_your_look_not_quarantine():
    result = g6.apply(line(0.2, category="Quarantine", action="quarantine"))
    assert result.changed
    assert result.line["category"] == g6.NEEDS_YOUR_LOOK
    assert result.line["action"] == "move"
    assert result.line["target_relpath"] == f"{g6.NEEDS_YOUR_LOOK}/notes.txt"


def test_a_demoted_line_keeps_its_reason_and_says_why():
    result = g6.apply(line(0.1))
    assert result.line["reason"].startswith("model claim: looks like a document")
    assert "G6" in result.line["reason"]


def test_a_line_already_in_needs_your_look_is_left_alone():
    assert not g6.apply(line(0.1, category=g6.NEEDS_YOUR_LOOK)).changed


def test_keep_is_left_alone():
    assert not g6.apply(line(0.1, action="keep")).changed


def test_a_missing_or_nonsense_confidence_counts_as_zero():
    for value in (None, "high", float("nan"), -1, 7):
        assert g6.apply(line(value)).changed, value


def test_the_input_line_is_not_changed_in_place():
    original = line(0.1)
    g6.apply(original)
    assert original["category"] == "Documents"
