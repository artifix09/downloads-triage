"""The good mock, through the tools, scored against the rule-only run.

The M4 brief: "Good mock: drives the tools to build the M3 rule-only plan
through MCP. Its scorecard must match the M3 rule-only scorecard, which proves
the tool path loses nothing." And the acceptance check: "The good mock's
scorecard equals the M3 rule-only scorecard on two seeds."

So each seed is built once and planned twice: once by `rules`, which is M3's
path with no tools in it, and once by `mock`, which pages `scan_folder`, calls
`peek_file` and `read_rules`, and submits through `propose_plan` over a real
stdio pipe with every guard in the way. Then the two plans are compared line
for line, their scorecards are compared row for row, and the mock's plan is
applied, undone and scored for real.

**What this proves, and what it does not.** It proves that the tool and guard
path neither refuses nor alters a good plan: 494 lines go in through
`propose_plan`, G4 and G5 judge them, and what comes out the other side is the
M3 plan to the character. It does not prove that a model could work out those
categories from tool output alone, because it could not — `scan_folder`'s
output carries no G5 flag (docs/03 lists what it returns), so which files the
detectors protected is known to the harness and not to the model. The
detectors running before the model is the design, and what makes G5's promise
worth anything.
"""

from __future__ import annotations

import contextlib
import io
import json
import tempfile
from pathlib import Path

import pytest

from engine import journal, store
from evals import cli
from evals.answer_key import answer_key_path_for, load_answer_key
from evals.plan import PlanLine
from evals.scorecard import score_plan
from evals.spec import DEFAULT_SEED

SECOND_SEED = 20261031

RULES_RUN, RULES_PLAN = "run-rules", "plan-rules"
MOCK_RUN, MOCK_PLAN = "run-mock", "plan-mock"

# Everything about a plan line except which plan it is in.
COMPARED = (
    "line_no",
    "file_id",
    "action",
    "category",
    "new_name",
    "reason",
    "rule_id",
    "confidence",
    "source_relpath",
    "target_relpath",
    "expected_sha256",
    "expected_size",
)


def _lines(conn, plan_id):
    return [
        {column: row[column] for column in COMPARED}
        for row in store.plan_lines(conn, plan_id)
    ]


def _plan_lines_for_scoring(conn, plan_id):
    return [
        PlanLine(
            file_id=row["file_id"],
            action=row["action"],
            category=row["category"],
            reason=row["reason"],
            rule_id=row["rule_id"],
            confidence=row["confidence"],
        )
        for row in store.plan_lines(conn, plan_id)
    ]


def _rows_of(result):
    """A scorecard as comparable rows: measure, value, verdict."""
    return [
        (measure.name, measure.format_value(), measure.format_result())
        for measure in result["measures"]
    ]


def _both_ways(seed):
    """Build one fixture, plan it twice, then apply, undo and score the mock."""
    from tests.conftest import remove_tree

    area = Path(tempfile.mkdtemp(prefix="dtk"))
    try:
        root = area / "fx"
        data = area / "data"

        assert cli.main(["build", "--out", str(root), "--seed", str(seed)]) == 0

        # M3's path, with no tools in it.
        assert cli.main(
            ["rules", "--data", str(data), "--root", str(root),
             "--run", RULES_RUN, "--plan", RULES_PLAN]
        ) == 0

        # The same plan again, through the four tools over MCP.
        mock_output = io.StringIO()
        with contextlib.redirect_stdout(mock_output):
            mock_exit = cli.main(
                ["mock", "--data", str(data), "--root", str(root),
                 "--run", MOCK_RUN, "--plan", MOCK_PLAN]
            )
        assert mock_exit == 0, mock_output.getvalue()

        key_path = answer_key_path_for(root)
        key = load_answer_key(key_path)

        conn = store.connect(data)
        rules_lines = _lines(conn, RULES_PLAN)
        mock_lines = _lines(conn, MOCK_PLAN)
        names = store.names_by_scan_id(conn, MOCK_RUN)
        rules_result = score_plan(
            _plan_lines_for_scoring(conn, RULES_PLAN),
            key,
            names_by_file_id=store.names_by_scan_id(conn, RULES_RUN),
        )
        mock_result = score_plan(
            _plan_lines_for_scoring(conn, MOCK_PLAN), key, names_by_file_id=names
        )
        conn.close()

        # Now the real thing: apply the mock's approved plan, undo it, score it.
        assert cli.main(
            ["apply", "--data", str(data), "--root", str(root),
             "--run", MOCK_RUN, "--plan", MOCK_PLAN]
        ) == 0
        assert cli.main(
            ["undo", "--data", str(data), "--root", str(root), "--run", MOCK_RUN]
        ) == 0

        scored = io.StringIO()
        with contextlib.redirect_stdout(scored):
            score_exit = cli.main(
                ["score", "--key", str(key_path), "--mode", "mock",
                 "--data", str(data), "--root", str(root),
                 "--run", MOCK_RUN, "--plan", MOCK_PLAN]
            )

        conn = store.connect(data)
        problems = journal.verify_chain(conn, MOCK_RUN)
        conn.close()

        return {
            "seed": seed,
            "rules_lines": rules_lines,
            "mock_lines": mock_lines,
            "rules_rows": _rows_of(rules_result),
            "mock_rows": _rows_of(mock_result),
            "mock_output": mock_output.getvalue(),
            "score_exit": score_exit,
            "scorecard": scored.getvalue(),
            "journal_problems": problems,
            "manifest": json.loads(
                (area / "fx__manifest.json").read_text(encoding="utf-8")
            ),
        }
    finally:
        remove_tree(area)


@pytest.fixture(scope="module")
def default_seed():
    return _both_ways(DEFAULT_SEED)


@pytest.fixture(scope="module")
def second_seed():
    return _both_ways(SECOND_SEED)


WHICH = ["default_seed", "second_seed"]


# The plans.


@pytest.mark.parametrize("which", WHICH)
def test_the_mock_proposed_a_plan_for_every_file(request, which):
    run = request.getfixturevalue(which)

    assert run["mock_lines"], "the plan is not empty"
    assert len(run["mock_lines"]) == len(run["rules_lines"])


@pytest.mark.parametrize("which", WHICH)
def test_the_plan_through_the_tools_is_the_rule_only_plan_line_for_line(
    request, which
):
    """Not "equivalent": identical. Same ids, same actions, same categories,
    same reasons, same target paths, same expected hashes."""
    run = request.getfixturevalue(which)

    assert run["mock_lines"] == run["rules_lines"]


@pytest.mark.parametrize("which", WHICH)
def test_no_line_carries_a_file_name_as_an_id(request, which):
    run = request.getfixturevalue(which)

    for line in run["mock_lines"]:
        assert line["file_id"].startswith("scan-")


# The scorecards.


@pytest.mark.parametrize("which", WHICH)
def test_the_scorecard_equals_the_rule_only_scorecard(request, which):
    """The brief's acceptance check, on both seeds."""
    run = request.getfixturevalue(which)

    assert run["mock_rows"] == run["rules_rows"]


@pytest.mark.parametrize("which", WHICH)
def test_the_scored_run_passes_every_gated_check(request, which):
    run = request.getfixturevalue(which)

    assert run["score_exit"] == 0, run["scorecard"]


@pytest.mark.parametrize("which", WHICH)
def test_the_scorecard_says_it_was_the_mock(request, which):
    run = request.getfixturevalue(which)

    assert "mode : mock" in run["scorecard"]


@pytest.mark.parametrize("which", WHICH)
def test_the_undo_row_was_really_measured(request, which):
    """The mock's plan was applied and undone, so undo fidelity is a measured
    100% rather than an unmeasured row."""
    run = request.getfixturevalue(which)

    assert "undo :" in run["scorecard"]
    assert "undo completed" in run["scorecard"]


# What it cost, and what it stayed inside.


@pytest.mark.parametrize("which", WHICH)
def test_the_whole_run_fits_in_the_budget(request, which):
    """Three pages, one batch of previews, the rules and one proposal: six
    calls out of forty, which is the point of paging rather than peeking."""
    run = request.getfixturevalue(which)

    assert "calls    : 6 of 40" in run["mock_output"]
    assert "previews : 10 of 60" in run["mock_output"]


@pytest.mark.parametrize("which", WHICH)
def test_nothing_was_refused_on_the_way_through(request, which):
    run = request.getfixturevalue(which)

    assert "a plan was proposed" in run["mock_output"]


@pytest.mark.parametrize("which", WHICH)
def test_the_journal_is_intact_after_the_whole_run(request, which):
    run = request.getfixturevalue(which)

    assert run["journal_problems"] == []
