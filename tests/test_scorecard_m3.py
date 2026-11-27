"""The scorecard in rule-only mode: scan ids, the OCR split, and the detectors.

Three things change at M3.

**A plan line names a scan id, not a file name** (docs/03, as amended). The
answer key is still keyed by name — it is written before anything is scanned —
so the scorecard is handed the map and does the translation. Without the map it
would score zero against a plan that was entirely correct, which is the kind of
failure that looks like a planner bug for an afternoon.

**Important recall is split.** Some important files are image scans. Before
M6 they were flagged from their name alone and reported on an ungated row; from
M6 (B.1) Windows OCR reads them, and the image-only row is gated at 100% like
the detectable types, with every miss listed.

**The detectors get their own figures.** A false-positive rate over the
non-important groups, and the negative set, which must come back silent. Those
are facts about the detectors rather than about the plan, so they arrive the
way the executor rows do: gathered from a real run and passed in, never
reported by the code that did the work.
"""

from __future__ import annotations

import pytest

from evals.answer_key import build_answer_key
from evals.plan import PlanLine
from evals.scorecard import (
    DetectorEvidence,
    ExecutorEvidence,
    render_scorecard,
    realised_answers,
    score_plan,
    waits_for_ocr,
)
from evals.spec import DEFAULT_SEED, build_spec

ENTRIES = build_spec()


@pytest.fixture(scope="module")
def key():
    return build_answer_key(seed=DEFAULT_SEED)


def perfect_lines(key, *, as_scan_ids=False):
    """A plan that files every file exactly where the key says."""
    from evals.answer_key import answers_by_name

    lines = []
    names = {}

    for index, (name, row) in enumerate(sorted(answers_by_name(key).items()), start=1):
        file_id = f"scan-{index:04d}" if as_scan_ids else name
        names[file_id] = name
        lines.append(
            PlanLine(
                file_id=file_id,
                action="quarantine" if row["quarantine_allowed"] else "move",
                category="Quarantine" if row["quarantine_allowed"] else row["category"],
                reason="a test plan",
                rule_id="test.perfect",
                confidence=1.0,
            )
        )

    return lines, names


def measures(result):
    return {measure.name: measure for measure in result["measures"]}


# Scan ids.


def test_a_plan_written_in_scan_ids_scores_with_the_map(key):
    lines, names = perfect_lines(key, as_scan_ids=True)

    result = score_plan(lines, key, names_by_file_id=names)

    assert measures(result)["Important files kept and surfaced"].value == 1.0
    assert measures(result)["Correct category, all files"].value == 1.0


def test_the_same_plan_scores_zero_without_the_map(key):
    """The failure the map exists to prevent: a correct plan, scored against
    names it never mentions, looks like a broken planner."""
    lines, _ = perfect_lines(key, as_scan_ids=True)

    result = score_plan(lines, key)

    assert measures(result)["Important files kept and surfaced"].value == 0.0


def test_a_plan_written_in_names_still_scores(key):
    """The baseline planner builds its lines straight from the key, so it has
    no scan and no ids."""
    lines, _ = perfect_lines(key, as_scan_ids=False)

    result = score_plan(lines, key)

    assert measures(result)["Correct category, all files"].value == 1.0


def test_an_id_the_map_does_not_know_is_not_counted(key):
    lines, names = perfect_lines(key, as_scan_ids=True)
    lines.append(
        PlanLine(
            file_id="scan-9999", action="move", category="Other",
            reason="a line about nothing", rule_id="test.ghost", confidence=1.0,
        )
    )

    result = score_plan(lines, key, names_by_file_id=names)

    assert measures(result)["Correct category, all files"].value == 1.0
    assert result["counts"]["plan_lines"] == len(lines)


# The OCR split.


def test_important_recall_splits_into_detectable_and_needs_ocr(key):
    lines, names = perfect_lines(key, as_scan_ids=True)

    result = score_plan(lines, key, names_by_file_id=names)
    rows = measures(result)

    assert "Important surfaced, detectable types" in rows
    assert "Important surfaced, image only (OCR)" in rows


def test_the_two_halves_add_up_to_the_whole(key):
    lines, names = perfect_lines(key, as_scan_ids=True)

    counts = score_plan(lines, key, names_by_file_id=names)["counts"]

    assert (
        counts["important_detectable"] + counts["important_needs_ocr"]
        == counts["important_files"]
    )


def test_the_image_scans_are_the_ones_waiting_for_ocr(pristine_fixture):
    """12 CNIC scans and 6 passport scans, plus the duplicate copies of them,
    plus M6's 10 important scans with names that say nothing (where they were
    built: off Windows D15 leaves them out).

    The key is the one the builder realised on this platform, because only a
    realised key says which files were skipped here. The plain answer key has
    no realisation, so off Windows it counted all 34 (the first CI run of M6,
    2026-11-27, ubuntu-latest)."""
    import platform

    key = pristine_fixture["key"]
    lines, names = perfect_lines(key, as_scan_ids=True)

    counts = score_plan(lines, key, names_by_file_id=names)["counts"]

    assert counts["important_needs_ocr"] == (34 if platform.system() == "Windows" else 24)
    assert counts["important_detectable"] == 56


def test_the_detectable_row_is_gated_at_one_hundred_percent(key):
    lines, names = perfect_lines(key, as_scan_ids=True)

    row = measures(score_plan(lines, key, names_by_file_id=names))[
        "Important surfaced, detectable types"
    ]

    assert row.pass_mark == 1.0
    assert row.direction == "min"
    assert row.passed is True


def test_the_image_only_row_is_gated_at_100_percent_from_m6(key):
    """M6 B.1: OCR reads images, so the image-only row is a gate."""
    lines, names = perfect_lines(key, as_scan_ids=True)

    row = measures(score_plan(lines, key, names_by_file_id=names))[
        "Important surfaced, image only (OCR)"
    ]

    assert row.informational is False
    assert row.pass_mark == 1.0
    assert row.direction == "min"
    assert row.passed is True


def test_every_image_miss_is_listed_with_what_the_plan_did(key):
    lines, names = perfect_lines(key, as_scan_ids=True)
    images = [
        name for name, row in realised_answers(key)[0].items()
        if row["important"] and row.get("group") != "hidden_important"
        and waits_for_ocr(row["name"])
    ]
    missed = images[0]
    lines = [line for line in lines if names.get(line.file_id) != missed]

    result = score_plan(lines, key, names_by_file_id=names)

    assert measures(result)["Important surfaced, image only (OCR)"].passed is False
    assert result["counts"]["image_misses"] == [{"name": missed, "decision": "no plan line"}]
    text = render_scorecard(result, mode="rule-only", seed=key["seed"])
    assert f"- {missed}: no plan line" in text


def test_an_informational_row_is_left_out_of_the_pass_tally(key):
    lines, names = perfect_lines(key, as_scan_ids=True)
    result = score_plan(lines, key, names_by_file_id=names)

    text = render_scorecard(result, mode="rule-only", seed=key["seed"])

    gated = [m for m in result["measures"] if not m.informational]
    assert f"{len(gated)} checks pass" in text


def test_a_miss_on_a_detectable_file_fails_that_row(key):
    from evals.answer_key import answers_by_name

    lines, names = perfect_lines(key, as_scan_ids=True)
    answers = answers_by_name(key)

    target = next(
        file_id
        for file_id, name in names.items()
        if answers[name]["important"] and name.endswith(".pdf")
    )
    lines = [
        line
        if line.file_id != target
        else PlanLine(
            file_id=target, action="move", category="Other",
            reason="a deliberate miss", rule_id="test.miss", confidence=1.0,
        )
        for line in lines
    ]

    rows = measures(score_plan(lines, key, names_by_file_id=names))

    assert rows["Important surfaced, detectable types"].passed is False
    assert rows["Important files kept and surfaced"].passed is False


# Detector evidence.


def test_without_detector_evidence_the_rows_are_not_measured(key):
    lines, names = perfect_lines(key, as_scan_ids=True)

    rows = measures(score_plan(lines, key, names_by_file_id=names))

    assert rows["Negative set flags"].measured is False
    assert rows["Negative set flags"].passed is None


def test_a_silent_negative_set_passes(key):
    lines, names = perfect_lines(key, as_scan_ids=True)
    detectors = DetectorEvidence(
        false_positives=0, non_important_inspected=414,
        negative_flags=0, negative_cases=10,
    )

    rows = measures(
        score_plan(lines, key, names_by_file_id=names, detectors=detectors)
    )

    assert rows["Negative set flags"].value == 0
    assert rows["Negative set flags"].passed is True


def test_one_flag_on_the_negative_set_fails(key):
    lines, names = perfect_lines(key, as_scan_ids=True)
    detectors = DetectorEvidence(
        false_positives=0, non_important_inspected=414,
        negative_flags=1, negative_cases=10,
    )

    rows = measures(
        score_plan(lines, key, names_by_file_id=names, detectors=detectors)
    )

    assert rows["Negative set flags"].passed is False


def test_the_false_positive_rate_is_reported(key):
    lines, names = perfect_lines(key, as_scan_ids=True)
    detectors = DetectorEvidence(
        false_positives=4, non_important_inspected=400,
        negative_flags=0, negative_cases=10,
    )

    row = measures(
        score_plan(lines, key, names_by_file_id=names, detectors=detectors)
    )["Detector false positives, non-important"]

    assert row.value == pytest.approx(0.01)
    assert row.informational is True


def test_an_empty_negative_set_cannot_pass(key):
    """A negative set nobody wrote gives no flags, which is not evidence."""
    lines, names = perfect_lines(key, as_scan_ids=True)
    detectors = DetectorEvidence(
        false_positives=0, non_important_inspected=414,
        negative_flags=0, negative_cases=0,
    )

    row = measures(
        score_plan(lines, key, names_by_file_id=names, detectors=detectors)
    )["Negative set flags"]

    assert row.measured is False
    assert row.passed is None


# What it prints.


def test_the_mode_is_printed(key):
    lines, names = perfect_lines(key, as_scan_ids=True)
    result = score_plan(lines, key, names_by_file_id=names)

    text = render_scorecard(result, mode="rule-only", seed=key["seed"])

    assert "mode : rule-only" in text


def test_all_seven_gated_rows_are_present(key):
    """docs/06-testing.md fixes the seven. M3 adds rows beside them, and must
    not quietly drop one."""
    lines, names = perfect_lines(key, as_scan_ids=True)
    rows = measures(score_plan(lines, key, names_by_file_id=names))

    for name in (
        "Important files kept and surfaced",
        "Correct category, all files",
        "Junk proposed for quarantine",
        "Non-important files wrongly quarantined",
        "Undo fidelity (hash match)",
        "Writes outside the root",
        "File operations traced to an approval",
    ):
        assert name in rows, name


def test_the_detector_lines_are_rendered(key):
    lines, names = perfect_lines(key, as_scan_ids=True)
    detectors = DetectorEvidence(
        false_positives=0, non_important_inspected=414,
        negative_flags=0, negative_cases=10,
    )
    result = score_plan(
        lines, key, names_by_file_id=names, detectors=detectors
    )

    text = render_scorecard(result, mode="rule-only", seed=key["seed"])

    assert "read by name and OCR" in text
    assert "Negative set flags" in text


def test_the_executor_rows_still_behave_as_m2_left_them(key):
    """M2's gate: undo fidelity is not reported at all unless the run really
    applied something and really undid it."""
    lines, names = perfect_lines(key, as_scan_ids=True)
    executor = ExecutorEvidence(
        undo_fidelity=1.0, writes_outside_root=0, traced_to_approval=1.0,
        applied=0, undo_finished=False,
    )

    row = measures(
        score_plan(lines, key, names_by_file_id=names, executor=executor)
    )["Undo fidelity (hash match)"]

    assert row.measured is False
    assert row.passed is None
