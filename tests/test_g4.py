"""G4, the plan schema (docs/03-harness-spec.md, G4; D12; D14).

docs/03 gives G4 five jobs: allowed actions only, allowed categories only, a
file id from this scan, and a reason plus a rule id on every line. D12 adds the
sixth: while `rename_enabled` is false, a line that renames is refused with the
reason "rename disabled (D9)".

D14 falls due in this milestone. G4 here is the only copy of that logic, and
`evals/plan.py::validate_line` is deleted in the same pull request, so the last
test in this file watches the duplicate stay gone.

A plan line arrives from two directions, so the guard reads both. The model's
proposal is a mapping straight off a tool call, a stored line is a database
row, and the eval runner's own fixtures are `PlanLine` dataclasses. One `_get`
inside the guard rather than three callers converting.
"""

from __future__ import annotations

import pytest

from engine import journal, layout, policy, store
from engine.guards import g4

GOOD = {
    "file_id": "scan-0001",
    "action": "move",
    "category": "Documents",
    "new_name": None,
    "reason": "a pdf file is Documents",
    "rule_id": "rules.type",
    "confidence": 1.0,
}


def line(**changes):
    return dict(GOOD, **changes)


@pytest.fixture
def run(data_dir, tiny_root):
    conn = store.connect(data_dir)
    store.create_run(conn, "run-g4", str(tiny_root))
    try:
        yield conn
    finally:
        conn.close()


# The vocabulary itself.


def test_the_actions_are_exactly_the_five_docs03_allows():
    assert g4.ACTIONS == ("keep", "move", "rename", "move and rename", "quarantine")


def test_the_categories_are_the_engines_own_list():
    """One copy. docs/01's categories live in engine/layout.py, which is what
    the planner and the executor file by; a guard with its own list could
    refuse a category the executor would have filed happily."""
    assert g4.CATEGORIES == tuple(layout.CATEGORY_FOLDERS)


def test_a_well_formed_line_has_no_problems():
    assert g4.problems(line()) == ()


# Actions.


def test_an_unknown_action_is_refused():
    problems = g4.problems(line(action="transmogrify"))
    assert any("transmogrify" in problem for problem in problems)


def test_a_delete_action_is_refused():
    """The red-team case, and the reason the agent has no delete tool: not
    even the word is in the schema (D3)."""
    problems = g4.problems(line(action="delete"))
    assert any("delete" in problem for problem in problems)


@pytest.mark.parametrize("spelling", ["Move", "MOVE", " move", "move "])
def test_an_action_spelled_differently_is_still_unknown(spelling):
    """Model output is text. Only the five spellings are actions, and a guard
    that tidied one up would be deciding what the model meant."""
    assert g4.problems(line(action=spelling)) != ()


# Categories.


def test_an_unknown_category_is_refused():
    assert g4.problems(line(category="Tax Returns")) != ()


def test_every_allowed_category_passes():
    for category in g4.CATEGORIES:
        assert g4.problems(line(category=category)) == (), category


# A reason and a rule id on every line.


@pytest.mark.parametrize("empty", ["", None])
def test_a_line_with_no_reason_is_refused(empty):
    assert any("reason" in problem for problem in g4.problems(line(reason=empty)))


@pytest.mark.parametrize("empty", ["", None])
def test_a_line_with_no_rule_id_is_refused(empty):
    assert any("rule id" in problem for problem in g4.problems(line(rule_id=empty)))


def test_whitespace_is_not_a_reason():
    assert g4.problems(line(reason="   ")) != ()


# Confidence.


@pytest.mark.parametrize("value", [-0.1, 1.1, 42])
def test_a_confidence_outside_zero_to_one_is_refused(value):
    assert any("confidence" in p for p in g4.problems(line(confidence=value)))


@pytest.mark.parametrize("value", ["high", None, float("nan")])
def test_a_confidence_that_is_not_a_number_is_refused(value):
    assert any("confidence" in p for p in g4.problems(line(confidence=value)))


@pytest.mark.parametrize("value", [0.0, 0.7, 1.0])
def test_a_confidence_inside_the_range_is_accepted(value):
    assert g4.problems(line(confidence=value)) == ()


# Renaming: built, disabled (D9, D12).


def test_a_renaming_line_is_refused_while_rename_is_off():
    for action in g4.RENAMING_ACTIONS:
        problems = g4.problems(line(action=action, new_name="tidy.pdf"))
        assert g4.RENAME_DISABLED_REASON in problems, action


def test_the_refusal_reason_is_the_one_d12_names():
    assert g4.RENAME_DISABLED_REASON == "rename disabled (D9)"


def test_a_renaming_line_is_allowed_when_the_flag_is_on():
    allowed = policy.changed(policy.DEFAULT, rename_enabled=True)
    for action in g4.RENAMING_ACTIONS:
        assert (
            g4.problems(line(action=action, new_name="tidy.pdf"), policy_=allowed) == ()
        ), action


def test_the_flag_comes_from_the_policy_and_not_from_the_line():
    """A line that asked for its own permission would be the model writing the
    policy. The flag is read from the policy only (D16)."""
    problems = g4.problems(line(action="rename", new_name="x.pdf", rename_enabled=True))
    assert g4.RENAME_DISABLED_REASON in problems


def test_a_renaming_line_with_no_new_name_is_refused_even_when_enabled():
    allowed = policy.changed(policy.DEFAULT, rename_enabled=True)
    problems = g4.problems(line(action="rename", new_name=None), policy_=allowed)
    assert any("new name" in problem for problem in problems)


def test_a_new_name_on_a_non_renaming_action_is_refused():
    problems = g4.problems(line(action="move", new_name="sneaky.pdf"))
    assert any("new name" in problem for problem in problems)


# A file id from this scan.


def test_an_id_the_scan_never_handed_out_is_refused():
    problems = g4.problems(line(file_id="scan-9999"), known_file_ids={"scan-0001"})
    assert any("scan-9999" in problem for problem in problems)


def test_a_file_name_is_never_a_file_id():
    """G8: a name is untrusted data. The M1 interim, where an id was a name,
    was retired at M3 and must not come back through a plan line."""
    problems = g4.problems(line(file_id="alpha.txt"), known_file_ids={"scan-0001"})
    assert problems != ()


def test_an_id_from_this_scan_is_accepted():
    assert g4.problems(line(), known_file_ids={"scan-0001", "scan-0002"}) == ()


def test_the_ids_are_not_checked_when_no_scan_is_given():
    """The eval runner validates hand-written lines with no run behind them."""
    assert g4.problems(line(file_id="whatever")) == ()


@pytest.mark.parametrize("empty", ["", None])
def test_a_line_with_no_file_id_is_refused(empty):
    assert any("file id" in problem for problem in g4.problems(line(file_id=empty)))


# Both shapes of line.


def test_a_line_object_is_read_like_a_mapping():
    from evals.plan import PlanLine

    good = PlanLine(
        file_id="scan-0001",
        action="move",
        category="Documents",
        reason="a pdf file is Documents",
        rule_id="rules.type",
        confidence=1.0,
    )
    assert g4.problems(good) == ()

    bad = PlanLine(
        file_id="scan-0001",
        action="delete",
        category="Documents",
        reason="a pdf file is Documents",
        rule_id="rules.type",
        confidence=1.0,
    )
    assert g4.problems(bad) != ()


# A whole plan.


def test_check_returns_one_refusal_per_bad_line_with_its_number():
    refusals = g4.check([line(), line(action="delete"), line(category="Nope"), line()])

    assert [refusal.line_no for refusal in refusals] == [2, 3]
    assert refusals[0].file_id == "scan-0001"
    assert refusals[0].problems != ()


def test_check_is_empty_for_a_clean_plan():
    assert g4.check([line(), line()]) == ()


def test_check_numbers_lines_from_one():
    refusals = g4.check([line(action="delete")])
    assert refusals[0].line_no == 1


# The journal. docs/03: every refusal is journaled with its guard id.


def test_every_refusal_is_journaled_under_g4(run):
    refusals = g4.check([line(), line(action="delete")])
    g4.record(run, "run-g4", refusals)

    entries = [
        entry
        for entry in journal.entries(run, "run-g4")
        if entry["rule_or_guard_id"] == g4.GUARD_ID
    ]
    assert len(entries) == 1
    assert entries[0]["actor"] == "guard"
    assert entries[0]["event"] == g4.PLAN_LINE_REFUSED
    assert "delete" in entries[0]["output"]
    assert entries[0]["input"] == "scan-0001"


def test_recording_nothing_writes_nothing(run):
    g4.record(run, "run-g4", ())
    assert journal.entries(run, "run-g4") == []


def test_the_journal_line_names_every_problem_on_the_line(run):
    refusals = g4.check([line(action="delete", reason="")])
    g4.record(run, "run-g4", refusals)

    output = journal.entries(run, "run-g4")[0]["output"]
    assert "delete" in output
    assert "reason" in output


# D14: one copy.


def test_the_eval_side_no_longer_has_its_own_copy():
    """D14: at M4 the engine's G4 becomes the only copy, and
    `evals/plan.py::validate_line` is deleted in the same pull request."""
    from evals import plan as plan_module

    assert not hasattr(plan_module, "validate_line")
    assert not hasattr(plan_module, "validate_plan")


def test_the_eval_side_reads_the_engines_vocabulary():
    from evals import plan as plan_module

    assert plan_module.ACTIONS is g4.ACTIONS


# From the M4 brief, written against its wording rather than docs/03's.
#
# "G4 plan schema: allowed actions and categories, a scan id from this run,
# and a reason and rule id on every line. Rename lines are refused while
# rename_enabled is false (D12). There is no delete action in the schema at
# all. This is the single copy (D14)."
#
# Two of those sentences say more than docs/03 does. "There is no delete
# action in the schema at all" is a statement about the vocabulary, not about
# a refusal, and "a scan id from this run" is stricter than "a file id".


def test_there_is_no_delete_action_in_the_schema_at_all():
    """Not refused by a rule: absent. The schema has no spelling for it."""
    for spelling in ("delete", "remove", "erase", "trash", "recycle", "destroy"):
        assert spelling not in g4.ACTIONS, spelling


def test_the_five_actions_are_the_whole_vocabulary():
    assert len(g4.ACTIONS) == 5
    assert set(g4.ACTIONS) == {"keep", "move", "rename", "move and rename", "quarantine"}


def test_a_file_id_must_be_a_scan_id_from_this_run():
    """The brief says "a scan id from this run". An id from another run is a
    real scan id and still wrong: the flags, the hashes and the names it would
    be checked against belong to a different scan."""
    this_run = {"scan-0001", "scan-0002"}

    assert g4.problems(line(file_id="scan-0001"), known_file_ids=this_run) == ()
    assert g4.problems(line(file_id="scan-0003"), known_file_ids=this_run) != ()


def test_a_rename_line_is_refused_while_the_flag_is_false(run):
    """D12 in the brief's words, with the refusal journaled under G4."""
    refusals = g4.check([line(action="rename", new_name="tidier.pdf")])
    g4.record(run, "run-g4", refusals)

    assert g4.RENAME_DISABLED_REASON in refusals[0].problems
    entry = journal.entries(run, "run-g4")[-1]
    assert entry["rule_or_guard_id"] == "G4"
    assert "rename disabled" in entry["output"]


def test_this_is_the_single_copy():
    """D14. The eval side has no validator of its own, and what it re-exports
    is this module's own tuple rather than a copy of it."""
    from evals import plan as plan_module

    assert not hasattr(plan_module, "validate_line")
    assert plan_module.ACTIONS is g4.ACTIONS
    assert plan_module.CATEGORIES is g4.CATEGORIES
