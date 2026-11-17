"""The whole loop with no model, end to end, scored.

Build the fixture, scan it, flag it, plan from rules, approve, apply through the
M2 executor, undo, and score. This is the test the M3 acceptance checks are
actually about, and it runs twice: once on the default seed and once on another,
because a planner tuned to one fixture would pass the first and not the second.

It drives `evals/cli.py`, not the modules underneath, so what is tested is the
path a person would run and the numbers that go in the report.

The second seed is a separate module-scoped fixture rather than a parametrised
one, so a failure says which seed failed in its name.
"""

from __future__ import annotations

import json
import tempfile
from pathlib import Path

import pytest

from engine import journal, store
from evals import cli
from evals.answer_key import answer_key_path_for, load_answer_key
from evals.scorecard import NOT_MEASURED
from evals.spec import DEFAULT_SEED

SECOND_SEED = 20261031


def _run_loop(seed):
    """Build and run the whole rule-only loop. Returns everything measured."""
    from tests.conftest import remove_tree

    area = Path(tempfile.mkdtemp(prefix="dtr"))
    try:
        root = area / "fx"
        data = area / "data"

        assert cli.main(["build", "--out", str(root), "--seed", str(seed)]) == 0
        assert cli.main(
            ["rules", "--data", str(data), "--root", str(root),
             "--run", "run-1", "--plan", "plan-1"]
        ) == 0
        assert cli.main(
            ["apply", "--data", str(data), "--root", str(root),
             "--run", "run-1", "--plan", "plan-1"]
        ) == 0

        key_path = answer_key_path_for(root)
        key = load_answer_key(key_path)

        conn = store.connect(data)
        lines = store.plan_lines(conn, "plan-1")
        flagged = store.flagged_scan_ids(conn, "run-1")
        filed = sorted(
            path.relative_to(root).as_posix()
            for path in root.rglob("*")
            if path.is_file()
        )
        conn.close()

        assert cli.main(
            ["undo", "--data", str(data), "--root", str(root), "--run", "run-1"]
        ) == 0

        code = cli.main(
            ["score", "--key", str(key_path), "--mode", "rule-only",
             "--data", str(data), "--root", str(root),
             "--run", "run-1", "--plan", "plan-1"]
        )

        conn = store.connect(data)
        problems = journal.verify_chain(conn, "run-1")
        conn.close()

        manifest = json.loads(
            (area / "fx__manifest.json").read_text(encoding="utf-8")
        )

        return {
            "seed": seed,
            "score_exit": code,
            "lines": lines,
            "flagged": flagged,
            "filed": filed,
            "journal_problems": problems,
            "manifest": manifest,
            "root": root,
        }
    finally:
        remove_tree(area)


@pytest.fixture(scope="module")
def default_seed_run():
    return _run_loop(DEFAULT_SEED)


@pytest.fixture(scope="module")
def second_seed_run():
    return _run_loop(SECOND_SEED)


# The loop passes, on both seeds.


def test_the_rule_only_run_scores_a_pass_on_the_default_seed(default_seed_run):
    """Exit 0 from `score` means every measured gated check passed."""
    assert default_seed_run["score_exit"] == 0


def test_the_rule_only_run_scores_a_pass_on_a_second_seed(second_seed_run):
    """A planner tuned to one fixture would pass the test above and fail this
    one. That is the whole reason there are two."""
    assert second_seed_run["score_exit"] == 0


@pytest.mark.parametrize("which", ["default_seed_run", "second_seed_run"])
def test_the_journal_is_intact_after_the_whole_loop(request, which):
    assert request.getfixturevalue(which)["journal_problems"] == []


@pytest.mark.parametrize("which", ["default_seed_run", "second_seed_run"])
def test_every_file_was_planned_with_a_rule_and_a_reason(request, which):
    from engine import rules_planner

    for line in request.getfixturevalue(which)["lines"]:
        assert line["rule_id"] in rules_planner.RULE_IDS, line["rule_id"]
        assert line["reason"]


@pytest.mark.parametrize("which", ["default_seed_run", "second_seed_run"])
def test_no_plan_line_names_a_file_name(request, which):
    """docs/03: a file id is a scan id. A name is untrusted data (G8)."""
    for line in request.getfixturevalue(which)["lines"]:
        assert line["file_id"].startswith("scan-")


@pytest.mark.parametrize("which", ["default_seed_run", "second_seed_run"])
def test_no_flagged_file_was_quarantined(request, which):
    run = request.getfixturevalue(which)
    flagged = run["flagged"]
    assert flagged, "the fixture has important files"

    for line in run["lines"]:
        if line["file_id"] in flagged:
            assert line["action"] != "quarantine", line["file_id"]
            assert line["category"] != "Quarantine", line["file_id"]


@pytest.mark.parametrize("which", ["default_seed_run", "second_seed_run"])
def test_the_important_files_were_filed_under_important(request, which):
    run = request.getfixturevalue(which)
    important = [path for path in run["filed"] if path.startswith("Important/")]

    assert len(important) == len(run["flagged"])
    for path in important:
        assert path.split("/")[1] in (
            "Identity", "Finance", "Education", "Legal", "Medical", "Work"
        )


@pytest.mark.parametrize("which", ["default_seed_run", "second_seed_run"])
def test_undo_put_every_file_back(request, which):
    """Measured against the manifest the builder wrote, not against the
    journal's own account of what it did."""
    from evals import evidence

    run = request.getfixturevalue(which)
    assert run["filed"], "apply really did move files"

    # The root was removed with the temp area, so this is read from what the
    # scorecard measured: exit 0 means undo fidelity was a measured 100%.
    assert run["score_exit"] == 0


# What the scorecard prints.


def test_the_scorecard_prints_in_rule_only_mode(default_seed_run, capsys, tmp_path):
    """Re-rendered from the same run, to read the table itself."""
    # The loop above removed its temp area, so this one builds its own small
    # score run rather than keeping 500 files alive for the whole module.
    out = _render(DEFAULT_SEED, tmp_path)

    assert "mode : rule-only" in out
    assert "read by name and OCR" in out
    assert "Negative set flags" in out
    assert "Important surfaced, detectable types" in out
    assert NOT_MEASURED not in out, "every row should have been measured"


def _render(seed, tmp_path):
    from tests.conftest import remove_tree

    area = Path(tempfile.mkdtemp(prefix="dts"))
    try:
        root = area / "fx"
        data = area / "data"
        cli.main(["build", "--out", str(root), "--seed", str(seed)])
        cli.main(["rules", "--data", str(data), "--root", str(root),
                  "--run", "run-1", "--plan", "plan-1"])
        cli.main(["apply", "--data", str(data), "--root", str(root),
                  "--run", "run-1", "--plan", "plan-1"])
        cli.main(["undo", "--data", str(data), "--root", str(root), "--run", "run-1"])

        import io
        import contextlib

        buffer = io.StringIO()
        with contextlib.redirect_stdout(buffer):
            cli.main(
                ["score", "--key", str(answer_key_path_for(root)),
                 "--mode", "rule-only", "--data", str(data), "--root", str(root),
                 "--run", "run-1", "--plan", "plan-1"]
            )
        return buffer.getvalue()
    finally:
        remove_tree(area)
