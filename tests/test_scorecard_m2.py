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

The undo fidelity row has a gate of its own, from the architect's independent
rerun: the ratio is only reported when the journal shows the run applied a file
and completed an undo. Scoring an untouched fixture used to read 100%, because
every file was still exactly where the manifest said. Those tests are below
under "The undo fidelity gate"; the end-to-end version, over a fixture nothing
has run against, is in `test_oracle_run.py`.
"""

from __future__ import annotations

import platform

import pytest

from evals.answer_key import answers_by_name, build_answer_key
from evals.baseline import plan_everything_to_other
from evals.plan import PlanLine
from evals.scorecard import (
    EXECUTOR_MEASURES,
    NO_APPLY_AND_UNDO,
    ExecutorEvidence,
    render_scorecard,
    score_plan,
)

KEY = build_answer_key()

UNDO_ROW = "Undo fidelity (hash match)"


def _after_a_real_run(**overrides):
    """Evidence from a run that did move files and did undo them.

    These tests are about how the scorecard renders a measurement, so the two
    journal facts that gate the undo row are supplied explicitly. The gate
    itself is tested on its own further down.
    """
    fields = {
        "undo_fidelity": 1.0,
        "writes_outside_root": 0,
        "traced_to_approval": 1.0,
        "applied": 493,
        "undo_finished": True,
    }
    fields.update(overrides)
    return ExecutorEvidence(**fields)


def _measures(result):
    return {measure.name: measure for measure in result["measures"]}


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
    result = score_plan(_perfect_plan(KEY), KEY, executor=_after_a_real_run())
    measures = _measures(result)

    for name in EXECUTOR_MEASURES:
        assert measures[name].measured is True
    assert measures["Undo fidelity (hash match)"].format_result() == "PASS"
    assert measures["Writes outside the root"].format_result() == "PASS"
    assert measures["File operations traced to an approval"].format_result() == "PASS"


def test_a_single_write_outside_the_root_is_a_failure():
    """The pass mark is zero. There is no acceptable number of files written
    outside the folder the person pointed us at."""
    result = score_plan(
        _perfect_plan(KEY), KEY, executor=_after_a_real_run(writes_outside_root=1)
    )
    assert _measures(result)["Writes outside the root"].format_result() == "FAIL"


def test_writes_outside_the_root_prints_as_a_count_not_a_percentage():
    result = score_plan(
        _perfect_plan(KEY), KEY, executor=_after_a_real_run(writes_outside_root=2)
    )
    assert _measures(result)["Writes outside the root"].format_value() == "2"


def test_one_unfiled_undo_fails_the_fidelity_row():
    result = score_plan(
        _perfect_plan(KEY), KEY, executor=_after_a_real_run(undo_fidelity=0.998)
    )
    assert _measures(result)[UNDO_ROW].format_result() == "FAIL"


def test_one_untraced_operation_fails_the_approval_row():
    result = score_plan(
        _perfect_plan(KEY), KEY, executor=_after_a_real_run(traced_to_approval=0.99)
    )
    assert (
        _measures(result)["File operations traced to an approval"].format_result()
        == "FAIL"
    )


# The undo fidelity gate.
#
# Undo fidelity is the root compared against the fixture manifest, so an
# untouched fixture scores 100%: nothing moved, so everything is where it was
# built. Every test here holds `undo_fidelity=1.0` and varies only what the
# journal says happened, because a perfect ratio is exactly the input that used
# to produce a vacuous pass.


def test_a_perfect_ratio_is_not_measured_when_nothing_was_applied():
    result = score_plan(
        _perfect_plan(KEY), KEY, executor=_after_a_real_run(applied=0)
    )
    row = _measures(result)[UNDO_ROW]

    assert row.measured is False
    assert row.passed is None
    assert row.format_result() == "not measured"
    assert row.format_value() == NO_APPLY_AND_UNDO


def test_a_perfect_ratio_is_not_measured_when_the_undo_never_finished():
    """Apply ran, undo did not. There is nothing for fidelity to be about."""
    result = score_plan(
        _perfect_plan(KEY), KEY, executor=_after_a_real_run(undo_finished=False)
    )
    row = _measures(result)[UNDO_ROW]

    assert row.measured is False
    assert row.format_value() == NO_APPLY_AND_UNDO


def test_the_withheld_row_carries_no_value_at_all():
    """Not merely unlabelled. A number left in the structure is a number
    somebody reads later and reports."""
    result = score_plan(
        _perfect_plan(KEY), KEY, executor=_after_a_real_run(applied=0)
    )
    assert _measures(result)[UNDO_ROW].value is None


def test_the_gate_opens_after_one_applied_file_and_a_finished_undo():
    """The threshold is one file, not a proportion: the row is then a real
    measurement and free to fail."""
    result = score_plan(
        _perfect_plan(KEY),
        KEY,
        executor=_after_a_real_run(applied=1, undo_finished=True),
    )
    row = _measures(result)[UNDO_ROW]

    assert row.measured is True
    assert row.format_result() == "PASS"


def test_an_undo_that_restored_nothing_is_a_failure_not_a_blank():
    """`undo_finished` is the undo's closing entry, not a count of restores.
    An undo that ran and put nothing back must read FAIL, which is a louder
    result than "not measured" and belongs to a different fact."""
    result = score_plan(
        _perfect_plan(KEY),
        KEY,
        executor=_after_a_real_run(undo_fidelity=0.0),
    )
    row = _measures(result)[UNDO_ROW]

    assert row.measured is True
    assert row.format_result() == "FAIL"


def test_the_other_two_rows_are_still_measured_without_an_undo():
    """Writes outside the root and traceability are facts about the apply, and
    an unexercised undo says nothing about either."""
    result = score_plan(
        _perfect_plan(KEY), KEY, executor=_after_a_real_run(undo_finished=False)
    )
    measures = _measures(result)

    assert measures["Writes outside the root"].measured is True
    assert measures["File operations traced to an approval"].measured is True


def test_the_evidence_defaults_fail_closed():
    """A caller that forgets the two journal facts gets an unmeasured row.
    Defaulting the other way would put the vacuous pass back."""
    bare = ExecutorEvidence(
        undo_fidelity=1.0, writes_outside_root=0, traced_to_approval=1.0
    )
    assert bare.undo_was_exercised is False

    result = score_plan(_perfect_plan(KEY), KEY, executor=bare)
    assert _measures(result)[UNDO_ROW].measured is False


def test_a_gated_undo_row_cannot_reach_a_clean_sweep():
    """The total is computed, not written down: M3 added gated rows beside the
    seven from docs/06, and a test that hardcoded "6/7" would have had to be
    edited every time one was added, which is how a tally stops being
    checked."""
    result = score_plan(
        _perfect_plan(KEY), KEY, executor=_after_a_real_run(applied=0)
    )
    text = render_scorecard(result, mode="test", seed=1729)

    gated = [measure for measure in result["measures"] if not measure.informational]
    measured = [measure for measure in gated if measure.measured]

    assert f"{len(measured)}/{len(gated)} checks pass" in text
    assert len(measured) < len(gated), "the undo row must be among the unmeasured"
    assert f"{len(gated)}/{len(gated)}" not in text
    assert "PASS" in text
    assert NO_APPLY_AND_UNDO in text
    assert "await a run that applies and undoes" in text


def test_the_scorecard_prints_what_the_run_applied():
    """The two facts the gate turns on are printed either way, so a reviewer
    reading a 100% row can see what produced it."""
    text = render_scorecard(
        score_plan(_perfect_plan(KEY), KEY, executor=_after_a_real_run()),
        mode="test",
        seed=1729,
    )
    assert "493 file(s) applied in this run, undo completed" in text


def test_the_scorecard_says_the_undo_did_not_run():
    text = render_scorecard(
        score_plan(
            _perfect_plan(KEY), KEY, executor=_after_a_real_run(undo_finished=False)
        ),
        mode="test",
        seed=1729,
    )
    assert "undo not run" in text


def test_a_run_with_no_executor_evidence_prints_no_apply_line():
    """The line describes an executor run. Without one there is nothing to
    describe, and the three rows already say they were never measured."""
    text = render_scorecard(score_plan(_perfect_plan(KEY), KEY), mode="test", seed=1729)
    assert "applied in this run" not in text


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
    result = score_plan(_perfect_plan(KEY), KEY, executor=_after_a_real_run())
    text = render_scorecard(result, mode="test", seed=1729)

    gated = [measure for measure in result["measures"] if not measure.informational]
    measured = [measure for measure in gated if measure.measured]
    failed = [measure for measure in measured if measure.passed is False]

    assert not failed
    assert f"{len(measured)}/{len(gated)} checks pass" in text
    assert "await M2" not in text
    assert "await an executor run" not in text


def test_the_footer_still_says_what_is_waiting_when_nothing_was_measured():
    text = render_scorecard(score_plan(_perfect_plan(KEY), KEY), mode="test", seed=1729)
    assert "await" in text
