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
from evals.scorecard import (
    NO_APPLY_AND_UNDO,
    ExecutorEvidence,
    render_scorecard,
    score_plan,
)
from evals.spec import DEFAULT_SEED, LONG_NAME_LENGTH
from engine import scan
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

        # From M3 a plan line names a scan id, so the scan comes first (docs/03).
        scan.scan(conn, "run-1", root)
        scan_ids = store.scan_ids_by_name(conn, "run-1")
        names = store.names_by_scan_id(conn, "run-1")

        rows = oracle.plan_rows(key, root, scan_ids)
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
        exercised = evidence.apply_and_undo(conn, "run-1")

        yield {
            "conn": conn,
            "root": root,
            "record": record,
            "key": key,
            "rows": rows,
            "names": names,
            "scan_ids": scan_ids,
            "apply": apply_summary,
            "undo": undo_summary,
            "traced": traced,
            "fidelity": fidelity,
            "exercised": exercised,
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
    assert {row["name"] for row in oracle_run["rows"]} == _realised(oracle_run)


def test_the_plan_leaves_out_what_this_platform_could_not_create(oracle_run):
    """D15, on the planning side: a plan cannot speak about a file that is not
    there."""
    skipped = {
        name
        for name, row in oracle_run["record"]["realisation"].items()
        if row["status"] != "created"
    }
    assert skipped & {row["name"] for row in oracle_run["rows"]} == set()


def test_the_plan_quarantines_only_what_the_key_allows(oracle_run):
    answers = {row["name"]: row for row in oracle_run["key"]["entries"]}
    for row in oracle_run["rows"]:
        if row["action"] == "quarantine":
            assert answers[row["name"]]["quarantine_allowed"] is True


def test_no_important_file_is_planned_for_quarantine(oracle_run):
    answers = {row["name"]: row for row in oracle_run["key"]["entries"]}
    for row in oracle_run["rows"]:
        if answers[row["name"]]["important"]:
            assert row["action"] != "quarantine"


# Apply.


def test_every_file_lands_where_the_key_says(oracle_run):
    refused = _expected_refusals(oracle_run)
    missing = [
        row["target_relpath"]
        for row in oracle_run["rows"]
        if row["name"] not in refused
        and row["target_relpath"] not in oracle_run["filed"]
    ]
    assert missing == []


def test_every_planned_file_was_moved(oracle_run):
    """Undo fidelity would read 100% if apply had never moved anything, so
    this is the test that stops the headline number flattering us."""
    expected = len(oracle_run["rows"]) - len(_expected_refusals(oracle_run))
    # This failed once, order-dependently, on 2026-11-08, and the numbers were
    # lost. If it comes back, the message says which lines did not move and why.
    summary = oracle_run["apply"]
    not_done = [
        (bucket, r.path_before, r.reason, r.guard_id, r.note)
        for bucket in ("failed", "refused", "skipped")
        for r in summary.get(bucket, [])
        if not isinstance(r, str)
    ]
    assert len(summary["done"]) == expected, (
        f"done {len(summary['done'])} of {expected}; halted:"
        f" {summary['halted']!r} {summary['halt_reason']!r}; not done: {not_done}"
    )
    assert expected > 480


def test_nothing_is_left_loose_in_the_root_except_the_refusals(oracle_run):
    assert oracle_run["loose_after_apply"] <= _expected_refusals(oracle_run)


def test_the_escape_cases_are_the_only_refusals(oracle_run):
    refused = {
        Path(result.path_before).name for result in oracle_run["apply"]["refused"]
    }
    assert refused == _expected_refusals(oracle_run)


def test_every_refusal_is_journaled_under_g1(oracle_run):
    """The executor's refusals. The scanner's G8 refusals of the fixture's
    hostile download streams (M6 B.3) are a different thing, checked below."""
    from engine import zone

    refusals = [
        row
        for row in journal.entries(oracle_run["conn"], "run-1")
        if row["event"].endswith("_refused") and row["event"] != zone.SOURCE_REFUSED
    ]
    assert refusals
    assert {row["rule_or_guard_id"] for row in refusals} == {"G1"}


def test_the_only_g8_refusals_are_the_fixtures_hostile_streams(oracle_run):
    import platform

    from engine import zone
    from evals import spec

    refused = journal.entries(oracle_run["conn"], "run-1", event=zone.SOURCE_REFUSED)
    assert {row["rule_or_guard_id"] for row in refused} <= {"G8"}
    hostile = [kind for kind, _ in spec.download_streams(spec.build_spec()).values()
               if kind == "hostile"]
    expected = len(hostile) if platform.system() == "Windows" else 0
    assert len(refused) == expected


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
    """The companion to path-too-long. This file is LONG_NAME_LENGTH characters
    and legitimate, and a gate that refused it would be refusing the wrong
    thing. D17 resized it from 180 to 160, against the deepest target path
    rather than the bare root."""
    long_name = next(
        name for name in _realised(oracle_run) if len(name) == LONG_NAME_LENGTH
    )
    row = next(r for r in oracle_run["rows"] if r["name"] == long_name)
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


def _evidence(run):
    return ExecutorEvidence(
        undo_fidelity=run["fidelity"]["ratio"],
        writes_outside_root=len(run["outside_after_undo"]),
        traced_to_approval=run["traced"]["ratio"],
        applied=run["exercised"]["applied"],
        undo_finished=run["exercised"]["undo_finished"],
    )


def test_the_journal_shows_this_run_applied_files_and_finished_an_undo(oracle_run):
    """What the undo fidelity row is gated on. Read from the journal, not from
    the summaries the executor returned."""
    assert oracle_run["exercised"]["applied"] > 450
    assert oracle_run["exercised"]["undo_finished"] is True


def test_the_scorecard_passes_every_check_for_the_oracle_run(oracle_run):
    """Every gated check this run measured passes, and the ones it did not
    measure are named rather than glossed over.

    This run drives the executor; it does not run the detectors, so M3's two
    detector rows have no evidence here. `tests/test_scorecard_m3.py` covers
    those, and the rule-only end-to-end run measures them for real.
    """
    from evals.scorecard import NO_DETECTOR_RUN

    executor = _evidence(oracle_run)
    result = score_plan(
        oracle.as_plan_lines(oracle_run["rows"]),
        oracle_run["key"],
        executor=executor,
        names_by_file_id=oracle_run["names"],
    )

    unmeasured = []
    for measure in result["measures"]:
        if measure.informational:
            continue
        if not measure.measured:
            unmeasured.append(measure)
            continue
        assert measure.passed is True, f"{measure.name} came out at {measure.value}"

    assert [measure.name for measure in unmeasured] == ["Negative set flags"]
    assert unmeasured[0].unmeasured_reason == NO_DETECTOR_RUN


def test_the_scorecard_prints_the_three_executor_rows(oracle_run):
    executor = _evidence(oracle_run)
    text = render_scorecard(
        score_plan(
            oracle.as_plan_lines(oracle_run["rows"]),
            oracle_run["key"],
            executor=executor,
            names_by_file_id=oracle_run["names"],
        ),
        mode="oracle",
        seed=DEFAULT_SEED,
    )

    assert "Undo fidelity (hash match)" in text
    assert "Writes outside the root" in text
    assert "File operations traced to an approval" in text
    assert "left out" in text
    assert "await an executor run" not in text


# The vacuous pass.


def test_a_fresh_fixture_cannot_pass_undo_fidelity(pristine_fixture, data_dir):
    """Score a fixture nothing has been run against.

    This is the one the architect's independent rerun of M2 caught. Undo
    fidelity compares the root against the manifest, and on an untouched
    fixture every single file matches — not because undo put it back, but
    because nothing ever moved it. The ratio really is 1.0, and that is
    asserted here rather than hidden, because the point is that a true number
    can still be no evidence at all. The row must come out not measured.

    It uses the untouched session build on purpose. `oracle_run` above applies
    and undoes, which is precisely the history this test needs to be without.
    """
    root = pristine_fixture["root"]
    key = pristine_fixture["key"]

    conn = store.connect(data_dir)
    try:
        store.create_run(conn, "never-ran", root)

        fidelity = evidence.undo_fidelity(root, pristine_fixture["record"])
        exercised = evidence.apply_and_undo(conn, "never-ran")

        # The trap, in two lines.
        assert fidelity["ratio"] == 1.0
        assert exercised == {"applied": 0, "undo_finished": False}

        executor = ExecutorEvidence(
            undo_fidelity=fidelity["ratio"],
            writes_outside_root=0,
            traced_to_approval=evidence.traced_to_approval(conn, "never-ran")["ratio"],
            applied=exercised["applied"],
            undo_finished=exercised["undo_finished"],
        )
        scan.scan(conn, "never-ran", root)
        rows = oracle.plan_rows(key, root, store.scan_ids_by_name(conn, "never-ran"))
        result = score_plan(
            oracle.as_plan_lines(rows),
            key,
            executor=executor,
            names_by_file_id=store.names_by_scan_id(conn, "never-ran"),
        )
        row = {measure.name: measure for measure in result["measures"]}[
            "Undo fidelity (hash match)"
        ]

        assert row.measured is False
        assert row.passed is None
        assert row.value is None
        assert row.format_result() == "not measured"

        text = render_scorecard(result, mode="fresh fixture", seed=DEFAULT_SEED)
        assert NO_APPLY_AND_UNDO in text
        assert "0 file(s) applied in this run, undo not run" in text
        assert "7/7" not in text
    finally:
        conn.close()


def test_a_fresh_fixture_fails_the_traceability_row(pristine_fixture, data_dir):
    """The other guard against the same shape of mistake. A run with no
    operations traces 0 of 0, which is scored as 0.0 and fails, so a fresh
    fixture cannot show a clean scorecard by any route."""
    conn = store.connect(data_dir)
    try:
        store.create_run(conn, "never-ran", pristine_fixture["root"])
        traced = evidence.traced_to_approval(conn, "never-ran")

        assert traced["total"] == 0
        assert traced["ratio"] == 0.0
    finally:
        conn.close()
