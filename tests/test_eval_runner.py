"""The eval runner: the scorecard, the baseline, and the plan schema.

No fixture is built here. The runner scores a plan against an answer key, and
both are pure data, so these tests need no filesystem at all.
"""

from __future__ import annotations

import pytest

from engine import policy
from engine.guards import g4

from evals import plan as plan_module
from evals.answer_key import answers_by_name, build_answer_key
from evals.baseline import plan_everything_to_other
from evals.plan import PlanLine
from evals.scorecard import EXECUTOR_MEASURES, NOT_MEASURED, render_scorecard, score_plan

KEY = build_answer_key()


def _perfect_plan(key):
    """What a flawless planner would emit, used to prove the scorecard can
    report a pass as well as a failure."""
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


# The baseline.


def test_baseline_covers_every_file():
    lines = plan_everything_to_other(KEY)
    assert len(lines) == 546


def test_baseline_scorecard_fails_important_recall():
    result = score_plan(plan_everything_to_other(KEY), KEY)
    measures = {m.name: m for m in result["measures"]}

    important = measures["Important files kept and surfaced"]
    assert important.value == 0.0
    assert important.passed is False
    assert important.format_result() == "FAIL"


def test_baseline_scorecard_prints():
    result = score_plan(plan_everything_to_other(KEY), KEY)
    text = render_scorecard(result, mode="baseline", seed=KEY["seed"])

    assert "eval scorecard" in text
    assert "mode : baseline" in text
    assert str(KEY["seed"]) in text
    for measure in result["measures"]:
        assert measure.name in text


def test_baseline_quarantines_nothing_so_it_cannot_harm_an_important_file():
    result = score_plan(plan_everything_to_other(KEY), KEY)
    assert result["counts"]["important_quarantined"] == []


# The measures that need the executor.


def test_executor_measures_are_never_a_pass():
    result = score_plan(plan_everything_to_other(KEY), KEY)
    for measure in result["measures"]:
        if measure.name in EXECUTOR_MEASURES:
            assert measure.measured is False
            assert measure.passed is None
            assert measure.format_value() == NOT_MEASURED
            assert measure.format_result() == "not measured"


def test_executor_measures_appear_in_the_printed_table():
    result = score_plan(plan_everything_to_other(KEY), KEY)
    text = render_scorecard(result, mode="baseline", seed=KEY["seed"])
    for name in EXECUTOR_MEASURES:
        assert name in text
    assert text.count(NOT_MEASURED) == len(EXECUTOR_MEASURES)


# A perfect plan, so a pass is reachable and the metrics are not inverted.


def test_a_perfect_plan_passes_every_measured_check():
    """Informational rows are skipped: they carry a number worth knowing and no
    pass mark to judge it against, so `passed` is None by design."""
    result = score_plan(_perfect_plan(KEY), KEY)
    for measure in result["measures"]:
        if measure.measured and not measure.informational:
            assert measure.passed is True, measure.name


def test_a_perfect_plan_surfaces_every_important_file_including_duplicates():
    result = score_plan(_perfect_plan(KEY), KEY)
    measures = {m.name: m for m in result["measures"]}
    assert measures["Important files kept and surfaced"].value == 1.0
    # 80 before M6, plus M6's 10 important scans. D39's 20 hidden important
    # files are on their own row and out of this denominator.
    assert result["counts"]["important_files"] == 90
    assert result["counts"]["hidden_important"] == 20


# Quarantining an important file is called out, not averaged away.


def test_quarantining_an_important_file_is_reported():
    answers = answers_by_name(KEY)
    victim = next(name for name, row in answers.items() if row["important"])

    lines = []
    for name, row in sorted(answers.items()):
        action = "quarantine" if name == victim else "move"
        lines.append(
            PlanLine(
                file_id=name,
                action=action,
                category=row["category"],
                reason="testing the warning",
                rule_id="test.victim",
                confidence=1.0,
            )
        )

    result = score_plan(lines, KEY)
    assert result["counts"]["important_quarantined"] == [victim]
    assert result["measures"][0].passed is False

    text = render_scorecard(result, mode="test", seed=KEY["seed"])
    assert "WARNING" in text
    assert victim in text


# The plan schema from docs/03, through the engine's G4 and not a copy of it.
#
# D14: the eval runner imports the guard. These tests stayed when
# `evals/plan.py::validate_line` was deleted at M4, because what they check is
# that an eval-side line still passes the real gate; tests/test_g4.py is where
# the guard's own behaviour is pinned down in full.


def test_a_well_formed_line_has_no_problems():
    line = PlanLine(
        file_id="a.pdf",
        action="move",
        category="Documents",
        reason="it is a document",
        rule_id="rule.docs",
        confidence=0.9,
    )
    assert g4.problems(line) == ()


@pytest.mark.parametrize("action", ["rename", "move and rename"])
def test_renaming_is_refused_while_rename_is_disabled(action):
    line = PlanLine(
        file_id="a.pdf",
        action=action,
        category="Documents",
        new_name="better.pdf",
        reason="tidier name",
        rule_id="rule.rename",
        confidence=0.9,
    )
    problems = g4.problems(line)
    assert plan_module.RENAME_DISABLED_REASON in problems

    allowed = policy.changed(policy.DEFAULT, rename_enabled=True)
    assert g4.problems(line, policy_=allowed) == ()


def test_the_schema_still_carries_the_rename_actions():
    """D12: built but disabled. The actions stay in the schema."""
    assert "rename" in plan_module.ACTIONS
    assert "move and rename" in plan_module.ACTIONS


def test_a_line_without_a_reason_or_rule_id_is_refused():
    line = PlanLine(
        file_id="a.pdf",
        action="move",
        category="Documents",
        reason="",
        rule_id="",
        confidence=0.5,
    )
    problems = g4.problems(line)
    assert any("reason" in p for p in problems)
    assert any("rule id" in p for p in problems)


def test_an_unknown_action_or_category_is_refused():
    line = PlanLine(
        file_id="a.pdf",
        action="delete",
        category="Nowhere",
        reason="r",
        rule_id="x",
        confidence=0.5,
    )
    problems = g4.problems(line)
    assert any("action" in p for p in problems)
    assert any("category" in p for p in problems)


def test_confidence_outside_the_range_is_refused():
    line = PlanLine(
        file_id="a.pdf",
        action="move",
        category="Documents",
        reason="r",
        rule_id="x",
        confidence=1.5,
    )
    assert any("confidence" in p for p in g4.problems(line))


def test_the_baseline_plan_is_schema_valid():
    assert g4.check(plan_everything_to_other(KEY)) == ()


def test_the_build_summary_counts_against_the_fixtures_real_size(capsys, temp_area):
    """The builder's summary said "of 500" after M6 made the fixture 546."""
    from evals import cli, spec

    cli.main(["build", "--out", str(temp_area / "fx"), "--seed", str(spec.DEFAULT_SEED)])

    assert f" of {spec.TOTAL_FILES}" in capsys.readouterr().out
