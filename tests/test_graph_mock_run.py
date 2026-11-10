"""The graph with the M4 mock models, on the 500-file fixture, two seeds.

M5 brief B.5: "CI has no model. CI runs the graph with the M4 mock models."
Acceptance: CI is green using the mock models. The architect's answer 2: the
model mode must not score below rule-only on any measure; with the good mock
the graph must therefore reproduce the rule-only plan line for line, and its
scorecard row for row, and then pass every gated row after a real apply and
undo through the graph.
"""

from __future__ import annotations

import contextlib
import io
import json
import tempfile
from pathlib import Path

import pytest

from engine import graph, journal, store
from evals import cli
from evals.answer_key import answer_key_path_for, load_answer_key
from evals.plan import PlanLine
from evals.scorecard import score_plan
from evals.spec import DEFAULT_SEED

SECOND_SEED = 20261031
RULES_RUN, RULES_PLAN = "run-rules", "plan-rules"
GRAPH_RUN = "run-graph"
GRAPH_PLAN = f"{GRAPH_RUN}-plan"

COMPARED = (
    "line_no", "file_id", "action", "category", "new_name", "reason", "rule_id",
    "confidence", "source_relpath", "target_relpath", "expected_sha256", "expected_size",
)


def _lines(conn, plan_id, run_id):
    names = store.names_by_scan_id(conn, run_id)
    # Scan ids carry the run id, so compare on the file's name instead.
    return [
        {**{c: row[c] for c in COMPARED if c != "file_id"}, "name": names[row["file_id"]]}
        for row in store.plan_lines(conn, plan_id)
    ]


def _for_scoring(conn, plan_id):
    return [
        PlanLine(file_id=r["file_id"], action=r["action"], category=r["category"],
                 reason=r["reason"], rule_id=r["rule_id"], confidence=r["confidence"])
        for r in store.plan_lines(conn, plan_id)
    ]


def _rows(result):
    return [(m.name, m.format_value(), m.format_result()) for m in result["measures"]]


def _run(seed):
    from tests.conftest import remove_tree

    area = Path(tempfile.mkdtemp(prefix="dtg"))
    try:
        root, data = area / "fx", area / "data"
        assert cli.main(["build", "--out", str(root), "--seed", str(seed)]) == 0
        assert cli.main(["rules", "--data", str(data), "--root", str(root),
                         "--run", RULES_RUN, "--plan", RULES_PLAN]) == 0

        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            code = cli.main(["model", "--mock", "--data", str(data), "--root", str(root),
                             "--run", GRAPH_RUN])
        assert code == 0, out.getvalue()
        report = json.loads(out.getvalue().split("report   : ", 1)[1])

        key_path = answer_key_path_for(root)
        key = load_answer_key(key_path)
        conn = store.connect(data)
        rules_lines = _lines(conn, RULES_PLAN, RULES_RUN)
        graph_lines = _lines(conn, GRAPH_PLAN, GRAPH_RUN)
        rules_rows = _rows(score_plan(_for_scoring(conn, RULES_PLAN), key,
                                      names_by_file_id=store.names_by_scan_id(conn, RULES_RUN)))
        graph_rows = _rows(score_plan(_for_scoring(conn, GRAPH_PLAN), key,
                                      names_by_file_id=store.names_by_scan_id(conn, GRAPH_RUN)))
        entered = [e["output"] for e in journal.entries(conn, GRAPH_RUN, event=graph.NODE_ENTERED)]
        conn.close()

        # The graph applied the plan; undo it, then score for real.
        assert cli.main(["undo", "--data", str(data), "--root", str(root), "--run", GRAPH_RUN]) == 0
        scored = io.StringIO()
        with contextlib.redirect_stdout(scored):
            score_exit = cli.main(["score", "--key", str(key_path), "--mode", "model",
                                   "--data", str(data), "--root", str(root),
                                   "--run", GRAPH_RUN, "--plan", GRAPH_PLAN])
        conn = store.connect(data)
        problems = journal.verify_chain(conn, GRAPH_RUN)
        conn.close()
        return {
            "report": report, "rules_lines": rules_lines, "graph_lines": graph_lines,
            "rules_rows": rules_rows, "graph_rows": graph_rows, "entered": entered,
            "score_exit": score_exit, "scorecard": scored.getvalue(), "problems": problems,
        }
    finally:
        remove_tree(area)


@pytest.fixture(scope="module", params=[DEFAULT_SEED, SECOND_SEED], ids=["seed1729", "seed20261031"])
def run(request):
    return _run(request.param)


def test_the_graph_ran_every_node_in_order(run):
    assert run["entered"] == ["scan", "classify", "validate", "approve", "apply", "done"]


def test_the_graph_applied_the_plan(run):
    assert run["report"]["status"] == graph.APPLIED
    assert run["report"]["classifier"] == "tool-loop"
    assert run["report"]["whole_plan_refusals"] == 0


def test_the_plan_is_the_rule_only_plan_line_for_line(run):
    assert len(run["graph_lines"]) == len(run["rules_lines"]) > 480
    assert run["graph_lines"] == run["rules_lines"]


def test_the_scorecard_equals_the_rule_only_scorecard(run):
    assert run["graph_rows"] == run["rules_rows"]


def test_every_gated_row_passes_after_apply_and_undo(run):
    assert run["score_exit"] == 0, run["scorecard"]
    assert "mode : model" in run["scorecard"]
    assert "FAIL" not in run["scorecard"]


def test_the_journal_is_intact(run):
    assert run["problems"] == []
