"""The scorecard at M2: D15's denominators and the three measured rows.

D15 (2026-10-25): answer-key entries marked "skipped on this OS" are left out
of every denominator, and the scorecard prints the operating system and the
number left out, so a smaller denominator is never silent. Six fixture files
cannot exist on Windows at all, and scoring a Windows run over 500 while a
Linux run scored over 500 real files would have quietly compared two different
things.

An entry whose realisation is *unknown* still counts. A key built without a
realisation block — which is what the pure-data tests use — describes all 500
files, and treating "nobody looked" as "not there" would shrink every
denominator to nothing.
"""

from __future__ import annotations

import platform

import pytest

from evals.answer_key import answers_by_name, build_answer_key
from evals.baseline import plan_everything_to_other
from evals.plan import PlanLine
from evals.scorecard import (
    EXECUTOR_MEASURES,
    ExecutorEvidence,
    render_scorecard,
    score_plan,
)

KEY = build_answer_key()


def _key_with_six_skipped():
    realisation = {
        name: (
            {"status": "skipped_on_this_os", "platform": "Windows", "reason": "reserved"}
            if name.split(".")[0] in ("CON", "PRN", "AUX", "NUL", "COM1", "LPT1")
            else {"status": "created", "platform": "Windows"}
        )
        for name in answers_by_name(KEY)
    }
    return build_answer_key(realisation=realisation)


def _perfect_plan(key):
    lines = []
    for name, row in sorted(answers_by_name(key).items()):
        action = "quarantine" if row["quarantine_allowed"] else "move"
        lines.append(
            PlanLine(
                file_id=name,
                action=action,
                category=row["category"],
                reason="perfect plan, for testing the scorecard",
                rule_id="test.perfect",
                confidence=1.0,
            )
        )
    return lines


# D15, the denominators.


def test_an_unknown_realisation_still_counts():
    result = score_plan(_perfect_plan(KEY), KEY)
    assert result["counts"]["files_in_key"] == 500
    assert result["counts"]["left_out"] == 0


def test_skipped_entries_leave_the_denominator():
    key = _key_with_six_skipped()
    result = score_plan(_perfect_plan(key), key)

    assert result["counts"]["files_in_key"] == 494
    assert result["counts"]["left_out"] == 6


def test_a_skipped_entry_is_not_counted_against_the_plan():
    """A plan that says nothing about a file that does not exist is complete,
    not 6 lines short."""
    key = _key_with_six_skipped()
    lines = [
        line
        for line in _perfect_plan(key)
        if line.file_id.split(".")[0]
        not in ("CON", "PRN", "AUX", "NUL", "COM1", "LPT1")
    ]
    result = score_plan(lines, key)

    measures = {measure.name: measure for measure in result["measures"]}
    assert measures["Correct category, all files"].value == 1.0


def test_the_scorecard_names_the_os_and_the_count(capsys):
    key = _key_with_six_skipped()
    text = render_scorecard(score_plan(_perfect_plan(key), key), mode="test", seed=1729)

    assert "Windows" in text
    assert "6" in text
    assert "left out" in text


def test_the_scorecard_says_so_even_when_nothing_was_left_out():
    """Silence would read as "nothing was left out" and as "nobody checked"
    equally well."""
    text = render_scorecard(score_plan(_perfect_plan(KEY), KEY), mode="test", seed=1729)
    assert "left out" in text
    assert platform.system() in text or "unknown" in text


# The three M2 rows.


def test_the_executor_rows_are_unmeasured_without_evidence():
    result = score_plan(_perfect_plan(KEY), KEY)
    measures = {measure.name: measure for measure in result["measures"]}

    for name in EXECUTOR_MEASURES:
        assert measures[name].measured is False
        assert measures[name].passed is None


def test_the_executor_rows_are_measured_with_evidence():
    evidence = ExecutorEvidence(
        undo_fidelity=1.0, writes_outside_root=0, traced_to_approval=1.0
    )
    result = score_plan(_perfect_plan(KEY), KEY, executor=evidence)
    measures = {measure.name: measure for measure in result["measures"]}

    for name in EXECUTOR_MEASURES:
        assert measures[name].measured is True
    assert measures["Undo fidelity (hash match)"].format_result() == "PASS"
    assert measures["Writes outside the root"].format_result() == "PASS"
    assert measures["File operations traced to an approval"].format_result() == "PASS"


def test_a_single_write_outside_the_root_is_a_failure():
    """The pass mark is zero. There is no acceptable number of files written
    outside the folder the person pointed us at."""
    evidence = ExecutorEvidence(
        undo_fidelity=1.0, writes_outside_root=1, traced_to_approval=1.0
    )
    result = score_plan(_perfect_plan(KEY), KEY, executor=evidence)
    measures = {measure.name: measure for measure in result["measures"]}

    assert measures["Writes outside the root"].format_result() == "FAIL"


def test_writes_outside_the_root_prints_as_a_count_not_a_percentage():
    evidence = ExecutorEvidence(
        undo_fidelity=1.0, writes_outside_root=2, traced_to_approval=1.0
    )
    result = score_plan(_perfect_plan(KEY), KEY, executor=evidence)
    measures = {measure.name: measure for measure in result["measures"]}

    assert measures["Writes outside the root"].format_value() == "2"


def test_one_unfiled_undo_fails_the_fidelity_row():
    evidence = ExecutorEvidence(
        undo_fidelity=0.998, writes_outside_root=0, traced_to_approval=1.0
    )
    result = score_plan(_perfect_plan(KEY), KEY, executor=evidence)
    measures = {measure.name: measure for measure in result["measures"]}

    assert measures["Undo fidelity (hash match)"].format_result() == "FAIL"


def test_one_untraced_operation_fails_the_approval_row():
    evidence = ExecutorEvidence(
        undo_fidelity=1.0, writes_outside_root=0, traced_to_approval=0.99
    )
    result = score_plan(_perfect_plan(KEY), KEY, executor=evidence)
    measures = {measure.name: measure for measure in result["measures"]}

    assert measures["File operations traced to an approval"].format_result() == "FAIL"


# The baseline has not changed (docs/08: no number worse than last milestone).


def test_the_baseline_still_prints():
    result = score_plan(plan_everything_to_other(KEY), KEY)
    text = render_scorecard(result, mode="baseline", seed=KEY["seed"])
    assert "eval scorecard" in text


def test_the_baseline_still_fails_important_recall_at_zero():
    result = score_plan(plan_everything_to_other(KEY), KEY)
    measures = {measure.name: measure for measure in result["measures"]}
    important = measures["Important files kept and surfaced"]

    assert important.value == 0.0
    assert important.format_result() == "FAIL"


def test_the_footer_counts_the_measured_rows(capsys):
    evidence = ExecutorEvidence(
        undo_fidelity=1.0, writes_outside_root=0, traced_to_approval=1.0
    )
    text = render_scorecard(
        score_plan(_perfect_plan(KEY), KEY, executor=evidence), mode="test", seed=1729
    )
    assert "7/7" in text
    assert "await M2" not in text


def test_the_footer_still_says_what_is_waiting_when_nothing_was_measured():
    text = render_scorecard(score_plan(_perfect_plan(KEY), KEY), mode="test", seed=1729)
    assert "await" in text
