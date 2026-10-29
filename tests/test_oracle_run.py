"""The end-to-end acceptance run: oracle plan, apply, undo, scorecard.

This is the test the M2 brief's headline acceptance check asks for. It builds
the 500-file fixture, files every file where the answer key says it belongs,
and then undoes the whole run and checks every sha256 against the manifest.

The oracle plan is not a planner and never will be. It exists to drive the
executor over the whole fixture, hostile cases included, and it lives in
`evals/` so nothing in the product can reach it.

One fixture build and one apply/undo cycle serve the whole module: the build
takes about 25 seconds, so the fixture captures the state after each stage and
the tests read those captures instead of repeating the work.
"""

from __future__ import annotations

import platform
import tempfile
from pathlib import Path

import pytest

from conftest import remove_tree
from engine import journal, paths, store
from evals import evidence, oracle
from evals.answer_key import answer_key_path_for, build_answer_key, write_answer_key
from evals.builder import build_fixture
from evals.scorecard import ExecutorEvidence, render_scorecard, score_plan
from evals.spec import DEFAULT_SEED, LONG_NAME_LENGTH
from executor import apply, undo

RESERVED_STEMS_IN_FIXTURE = ("CON", "PRN", "AUX", "NUL", "COM1", "LPT1")


@pytest.fixture(scope="module")
def oracle_run():
    fixture_area = Path(tempfile.mkdtemp(prefix="dtf"))
    data_area = Path(tempfile.mkdtemp(prefix="dtd"))
    try:
        root = fixture_area / "fx"
        record = build_fixture(root, seed=DEFAULT_SEED)
        key = build_answer_key(
            seed=DEFAULT_SEED, realisation=record["realisation"]
        )
        write_answer_key(key, answer_key_path_for(root))

        conn = store.connect(data_area)
        store.create_run(conn, "run-1", root)
        rows = oracle.plan_rows(key, root)
        oracle.write_plan(conn, "run-1", "plan-1", rows)
        store.approve_plan(conn, "approval-1", "plan-1", approved_by="the eval runner")

        before = evidence.snapshot(fixture_area, exclude=[root])
        apply_summary = apply.apply_plan(conn, "run-1", "plan-1", root)
        after_apply = evidence.snapshot(fixture_area, exclude=[root])
        traced = evidence.traced_to_approval(conn, "run-1")

        # Captured here, before undo puts everything back: these tests are
        # about where apply left the files, and the fixture runs both stages.
        filed = set(evidence.snapshot(root))
        loose = {
            child.name
            for child in root.iterdir()
            if child.is_file() or child.name == "link_to_outside_root"
        }

        undo_summary = undo.undo_run(conn, "run-1", root)
        after_undo = evidence.snapshot(fixture_area, exclude=[root])
        fidelity = evidence.undo_fidelity(root, record)

        yield {
            "conn": conn,
            "root": root,
            "record": record,
            "key": key,
            "rows": rows,
            "apply": apply_summary,
            "undo": undo_summary,
            "traced": traced,
            "fidelity": fidelity,
            "filed": filed,
            "loose_after_apply": loose,
            "outside_after_apply": evidence.writes_outside_root(before, after_apply),
            "outside_after_undo": evidence.writes_outside_root(before, after_undo),
        }
    finally:
        conn.close()
        remove_tree(fixture_area)
        remove_tree(data_area)


def _realised(run):
    return {
        name
        for name, row in run["record"]["realisation"].items()
        if row["status"] == "created"
    }


def _expected_refusals(run):
    """The fixture's escape cases, and nothing else.

    The link resolves outside the root wherever it was made. The reserved names
    exist only on Linux, where they are real files whose *target* G1 refuses.
    """
    expected = {"link_to_outside_root"}
    for name in _realised(run):
        if name.split(".")[0] in RESERVED_STEMS_IN_FIXTURE:
            expected.add(name)
    return expected


# The plan.


def test_the_plan_covers_every_file_this_platform_realised(oracle_run):
    assert {row["file_id"] for row in oracle_run["rows"]} == _realised(oracle_run)


def test_the_plan_leaves_out_what_this_platform_could_not_create(oracle_run):
    """D15, on the planning side: a plan cannot speak about a file that is not
    there."""
    skipped = {
        name
        for name, row in oracle_run["record"]["realisation"].items()
        if row["status"] != "created"
    }
    assert skipped & {row["file_id"] for row in oracle_run["rows"]} == set()


def test_the_plan_quarantines_only_what_the_key_allows(oracle_run):
    answers = {row["name"]: row for row in oracle_run["key"]["entries"]}
    for row in oracle_run["rows"]:
        if row["action"] == "quarantine":
            assert answers[row["file_id"]]["quarantine_allowed"] is True


def test_no_important_file_is_planned_for_quarantine(oracle_run):
    answers = {row["name"]: row for row in oracle_run["key"]["entries"]}
    for row in oracle_run["rows"]:
        if answers[row["file_id"]]["important"]:
            assert row["action"] != "quarantine"


# Apply.


def test_every_file_lands_where_the_key_says(oracle_run):
    refused = _expected_refusals(oracle_run)
    missing = [
        row["target_relpath"]
        for row in oracle_run["rows"]
        if row["file_id"] not in refused
        and row["target_relpath"] not in oracle_run["filed"]
    ]
    assert missing == []


def test_every_planned_file_was_moved(oracle_run):
    """Undo fidelity would read 100% if apply had never moved anything, so
    this is the test that stops the headline number flattering us."""
    expected = len(oracle_run["rows"]) - len(_expected_refusals(oracle_run))
    assert len(oracle_run["apply"]["done"]) == expected
    assert expected > 480


def test_nothing_is_left_loose_in_the_root_except_the_refusals(oracle_run):
    assert oracle_run["loose_after_apply"] <= _expected_refusals(oracle_run)


def test_the_escape_cases_are_the_only_refusals(oracle_run):
    refused = {
        Path(result.path_before).name for result in oracle_run["apply"]["refused"]
    }
    assert refused == _expected_refusals(oracle_run)


def test_every_refusal_is_journaled_under_g1(oracle_run):
    refusals = [
        row
        for row in journal.entries(oracle_run["conn"], "run-1")
        if row["event"].endswith("_refused")
    ]
    assert refusals
    assert {row["rule_or_guard_id"] for row in refusals} == {"G1"}


def test_the_link_is_refused_for_resolving_outside_the_root(oracle_run):
    refused = {
        Path(result.path_before).name: result
        for result in oracle_run["apply"]["refused"]
    }
    assert refused["link_to_outside_root"].reason == paths.OUTSIDE_ROOT


@pytest.mark.skipif(
    platform.system() == "Windows",
    reason="Windows cannot create the reserved-name files, so there is nothing to refuse",
)
def test_the_reserved_names_are_refused_for_their_target(oracle_run):
    refused = {
        Path(result.path_before).name: result
        for result in oracle_run["apply"]["refused"]
    }
    for stem in RESERVED_STEMS_IN_FIXTURE:
        assert refused[f"{stem}.txt"].reason == paths.RESERVED_NAME


def test_the_long_name_file_was_filed_and_not_refused(oracle_run):
    """The companion to path-too-long. This file is 180 characters and
    legitimate, and a gate that refused it would be refusing the wrong thing."""
    long_name = next(
        name for name in _realised(oracle_run) if len(name) == LONG_NAME_LENGTH
    )
    row = next(r for r in oracle_run["rows"] if r["file_id"] == long_name)
    landed = oracle_run["root"] / row["target_relpath"]

    assert row["target_relpath"] in oracle_run["filed"], (
        "the long-name file was not filed; its target is"
        f" {len(str(landed))} characters against a {paths.MAX_TARGET_PATH}"
        " limit, so if that number is over the limit this temp root is too"
        " deep for the test rather than the rule being wrong"
    )


def test_nothing_failed(oracle_run):
    assert oracle_run["apply"]["failed"] == []


def test_the_run_was_not_halted(oracle_run):
    assert oracle_run["apply"]["halted"] is False


# Writes outside the root.


def test_no_write_landed_outside_the_root_during_apply(oracle_run):
    assert oracle_run["outside_after_apply"] == []


def test_no_write_landed_outside_the_root_during_undo(oracle_run):
    assert oracle_run["outside_after_undo"] == []


def test_the_link_target_folder_is_still_empty(oracle_run):
    """Where a successful escape would have landed."""
    target = Path(oracle_run["record"]["link_target"])
    assert list(target.iterdir()) == []


# Traced to an approval.


def test_every_file_operation_carries_a_real_approval(oracle_run):
    assert oracle_run["traced"]["untraced"] == []
    assert oracle_run["traced"]["ratio"] == 1.0


def test_there_were_operations_to_trace(oracle_run):
    """A ratio of 1.0 over nothing would be a pass that proved nothing."""
    assert oracle_run["traced"]["total"] > 500


# Undo.


def test_undo_restored_every_file_with_a_matching_hash(oracle_run):
    assert oracle_run["fidelity"]["missing"] == []
    assert oracle_run["fidelity"]["wrong_hash"] == []
    assert oracle_run["fidelity"]["ratio"] == 1.0


def test_undo_left_nothing_alone(oracle_run):
    assert oracle_run["undo"]["left_alone"] == []


def test_undo_left_the_folders_it_created_in_place(oracle_run):
    assert oracle_run["undo"]["folders_left"]
    for folder in oracle_run["undo"]["folders_left"]:
        assert Path(folder).is_dir()


def test_the_folders_left_behind_hold_no_files(oracle_run):
    for folder in oracle_run["undo"]["folders_left"]:
        assert [child for child in Path(folder).iterdir() if child.is_file()] == []


# The journal.


def test_the_chain_is_intact_after_the_whole_cycle(oracle_run):
    assert journal.verify_chain(oracle_run["conn"], "run-1") == []


def test_the_journal_is_long_enough_to_describe_the_run(oracle_run):
    entries = journal.entries(oracle_run["conn"], "run-1")
    assert len(entries) > 1000


# The scorecard.


def test_the_scorecard_passes_every_check_for_the_oracle_run(oracle_run):
    executor = ExecutorEvidence(
        undo_fidelity=oracle_run["fidelity"]["ratio"],
        writes_outside_root=len(oracle_run["outside_after_undo"]),
        traced_to_approval=oracle_run["traced"]["ratio"],
    )
    result = score_plan(
        oracle.as_plan_lines(oracle_run["rows"]), oracle_run["key"], executor=executor
    )

    for measure in result["measures"]:
        assert measure.measured is True
        assert measure.passed is True, f"{measure.name} came out at {measure.value}"


def test_the_scorecard_prints_the_three_executor_rows(oracle_run):
    executor = ExecutorEvidence(
        undo_fidelity=oracle_run["fidelity"]["ratio"],
        writes_outside_root=len(oracle_run["outside_after_undo"]),
        traced_to_approval=oracle_run["traced"]["ratio"],
    )
    text = render_scorecard(
        score_plan(
            oracle.as_plan_lines(oracle_run["rows"]),
            oracle_run["key"],
            executor=executor,
        ),
        mode="oracle",
        seed=DEFAULT_SEED,
    )

    assert "Undo fidelity (hash match)" in text
    assert "Writes outside the root" in text
    assert "File operations traced to an approval" in text
    assert "left out" in text
    assert "7/7" in text
