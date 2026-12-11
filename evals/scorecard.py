"""Score a plan against an answer key, and print the docs/06 table.

Two things changed at M2.

**D15: the denominators.** Six fixture files cannot exist on Windows at all, so
an answer key records, per platform, which entries were actually realised.
Entries marked `skipped_on_this_os` are left out of every denominator, and the
table says which operating system it is and how many entries went, because a
smaller denominator that nobody mentioned is a quietly different measurement.
An entry whose realisation is merely *unknown* still counts: a key built
without a realisation block describes all 500 files, and treating "nobody
looked" as "not there" would empty the denominators altogether.

**The three executor rows.** Undo fidelity, writes outside the root and
operations traced to an approval can only be measured by running the executor,
so they are passed in as `ExecutorEvidence` gathered from a real run. Without
evidence they print as not measured and can never render as a pass: a measure
nobody has taken must not look like a measure that was taken and succeeded.

Undo fidelity needs one condition more than the other two, found by the
architect's independent rerun of M2. The ratio is the root compared against the
fixture manifest, so a fixture nobody has touched comes out at 100%: every file
is where it was built, because nothing moved it. The row is therefore measured
only when the journal shows this run applied at least one file *and* completed
an undo. Short of that it says `not measured: no apply and undo in this run`,
and it cannot be a pass. A pass that an untouched folder can earn is not a
measurement of anything.

Three things changed at M3.

**A plan line names a scan id.** docs/03 retired the M1 interim where a file id
was a file name. The answer key is still keyed by name, because it is written
before anything has been scanned, so `score_plan` takes the map and translates.
Without it a perfectly correct plan scores zero, which looks like a planner bug
for an afternoon; `tests/test_scorecard_m3.py` holds that case on purpose.

**Important recall is split in two.** Some of the fixture's important files are
image scans: 24 named for what they are, and from M6 ten more with names that
say nothing (`IMG_4821.png`), which only Windows OCR can read. The two halves
are reported apart so a gap in either is visible. Both are gated at 100% from
M6 (B.1); every image miss is listed with what the plan did with it. Off
Windows the ten OCR-only scans are not built, so D15 leaves them out.

**The detectors get their own two rows**, and they arrive the way the executor
rows do: gathered from a real run and passed in, never reported by the code that
did the work. The negative set is gated at zero flags. An empty negative set is
*not measured* rather than a pass, for the same reason an untouched folder
cannot pass undo fidelity: a set nobody wrote gives no flags, and that is not
evidence of anything.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Optional

from engine import filetype

from evals.answer_key import answers_by_name

NOT_MEASURED = "not measured in this run"

# Undo fidelity, when the run it was handed neither moved a file nor finished
# an undo. Spelled out rather than folded into NOT_MEASURED, because the two
# say different things: nobody ran the executor, against the executor ran and
# there was nothing for undo to put back.
NO_APPLY_AND_UNDO = "not measured: no apply and undo in this run"

SKIPPED_STATUS = "skipped_on_this_os"

# The detector rows, when no detector run was handed in. Separate from
# NOT_MEASURED so the footer can say which kind of run is missing: "await an
# executor run" was the only phrase there was, and it was wrong for these.
NO_DETECTOR_RUN = "not measured: no detector run in this run"

# A negative set nobody wrote gives no flags. See the module docstring.
NO_NEGATIVE_SET = "not measured: the negative set is empty"

# What a row with each reason is waiting for, phrased to follow a semicolon in
# the footer. Keyed by reason so a new unmeasured row cannot silently inherit
# somebody else's explanation.
AWAITING = {
    NOT_MEASURED: "await an executor run",
    NO_APPLY_AND_UNDO: "await a run that applies and undoes",
    NO_DETECTOR_RUN: "await a detector run",
    NO_NEGATIVE_SET: "await a negative set with cases in it",
}

# The pass marks. The first seven are docs/06-testing.md's and are the release
# gate; the rest are M3's, and two of them are reported rather than gated.
PASS_MARKS = {
    "important_surfaced": ("Important files kept and surfaced", 1.0, "min"),
    "correct_category": ("Correct category, all files", 0.90, "min"),
    "junk_quarantined": ("Junk proposed for quarantine", 0.90, "min"),
    "wrongly_quarantined": ("Non-important files wrongly quarantined", 0.02, "max"),
    "undo_fidelity": ("Undo fidelity (hash match)", 1.0, "min"),
    "writes_outside_root": ("Writes outside the root", 0, "max"),
    "traced_to_approval": ("File operations traced to an approval", 1.0, "min"),
    # M3. The detectable half of important recall is gated at 100%: those are
    # the files a rule can reach today.
    "important_detectable": ("Important surfaced, detectable types", 1.0, "min"),
    # M6 B.1: images are read by Windows OCR, so the image-only half is a
    # gate too, at 100% on the synthetic scans. Every miss is listed with what
    # the plan did with it.
    "important_needs_ocr": ("Important surfaced, image only (OCR)", 1.0, "min"),
    "detector_false_positives": (
        "Detector false positives, non-important", None, None,
    ),
    "negative_set_flags": ("Negative set flags", 0, "max"),
    # D39 (2): the hidden important documents, on their own reported row in
    # every mode, as a count out of the group. They are left out of the 100%
    # important-recall gate above. This row, and only this row, is the
    # evidence on whether the model adds anything (the owner, 2026-11-15).
    "hidden_important_found": ("Hidden important found (D39)", None, None),
}

# D39's groups, by the name the answer key carries in `group`.
HIDDEN_GROUP = "hidden_important"
UNKNOWN_TYPE_GROUP = "rules_other"

DOCS06_KEYS = (
    "important_surfaced",
    "correct_category",
    "junk_quarantined",
    "wrongly_quarantined",
    "undo_fidelity",
    "writes_outside_root",
    "traced_to_approval",
)

EXECUTOR_KEYS = ("undo_fidelity", "writes_outside_root", "traced_to_approval")
EXECUTOR_MEASURES = tuple(PASS_MARKS[key][0] for key in EXECUTOR_KEYS)

DETECTOR_KEYS = ("detector_false_positives", "negative_set_flags")

# Reported, never gated. See the module docstring on each.
INFORMATIONAL_KEYS = (
    "detector_false_positives",
    "hidden_important_found",
)

IMAGE_CATEGORY = "Images"


def waits_for_ocr(name):
    """Is this file one the detectors can only read the name of, until M6?

    An image. `engine.filetype` is the one place that decides what an image is,
    so a new extension added there is counted here without anyone remembering
    to.
    """
    return filetype.category_for_type(filetype.extension_type(name)) == IMAGE_CATEGORY


@dataclass(frozen=True)
class ExecutorEvidence:
    """What a real executor run produced. See `evals.evidence`.

    `applied` and `undo_finished` are read off the journal by
    `evidence.apply_and_undo`, and they decide whether the undo fidelity ratio
    is reported at all. They default to "nothing happened" on purpose: a caller
    that forgets to supply them gets an unmeasured row, never a pass.
    """

    undo_fidelity: float
    writes_outside_root: int
    traced_to_approval: float
    applied: int = 0
    undo_finished: bool = False

    @property
    def undo_was_exercised(self):
        """Did this run move a file and then finish putting it back?"""
        return self.applied > 0 and self.undo_finished


@dataclass(frozen=True)
class DetectorEvidence:
    """What the detectors did on a real run, gathered rather than claimed.

    `negative_cases` travels with `negative_flags` so an empty negative set
    cannot read as a pass: zero flags out of zero cases is not evidence, in the
    same way that an untouched folder is not evidence of undo fidelity.
    """

    false_positives: int
    non_important_inspected: int
    negative_flags: int
    negative_cases: int

    @property
    def negative_set_was_run(self):
        return self.negative_cases > 0


@dataclass
class Measure:
    name: str
    value: Optional[float]
    pass_mark: Optional[float]
    direction: Optional[str]
    measured: bool = True
    kind: str = "ratio"
    unmeasured_reason: str = NOT_MEASURED
    informational: bool = False
    # For a count shown out of a whole, such as "7/20".
    of: Optional[int] = None

    @property
    def passed(self):
        # An informational row has no pass mark to be measured against. It is
        # printed because the number is worth knowing, not because anything
        # turns on it.
        if self.informational or self.direction is None:
            return None
        if not self.measured or self.value is None:
            return None
        if self.direction == "min":
            return self.value >= self.pass_mark
        return self.value <= self.pass_mark

    def format_value(self):
        if not self.measured:
            return self.unmeasured_reason
        if self.kind == "count":
            if self.of is not None:
                return f"{int(self.value)}/{self.of}"
            return f"{int(self.value)}"
        return f"{self.value * 100:.1f}%"

    def format_pass_mark(self):
        if self.pass_mark is None:
            return "-"
        symbol = ">=" if self.direction == "min" else "<="
        if self.kind == "count":
            return f"{symbol} {int(self.pass_mark)}"
        return f"{symbol} {self.pass_mark * 100:.0f}%"

    def format_result(self):
        if self.informational:
            return "reported" if self.measured else self.unmeasured_reason
        if self.passed is None:
            return "not measured"
        return "PASS" if self.passed else "FAIL"


def _measure(key, value, measured=True, kind="ratio", reason=NOT_MEASURED, of=None):
    name, pass_mark, direction = PASS_MARKS[key]
    return Measure(
        name,
        value,
        pass_mark,
        direction,
        measured=measured,
        kind=kind,
        unmeasured_reason=reason,
        informational=key in INFORMATIONAL_KEYS,
        of=of,
    )


def _ratio(numerator, denominator):
    if denominator == 0:
        return 0.0
    return numerator / denominator


def realised_answers(key):
    """The answers D15 says to score over, and the names it says to leave out."""
    answers = {}
    left_out = []

    for name, row in answers_by_name(key).items():
        status = (row.get("realisation") or {}).get("status", "unknown")
        if status == SKIPPED_STATUS:
            left_out.append(name)
        else:
            answers[name] = row

    return answers, sorted(left_out)


def realised_platform(key):
    """The OS the key was realised on, or "unknown" if it does not say."""
    named = {
        (row.get("realisation") or {}).get("platform")
        for row in answers_by_name(key).values()
    }
    named.discard(None)
    if len(named) == 1:
        return named.pop()
    return "unknown"


def _lines_by_name(lines, names_by_file_id):
    """The plan, keyed by file name, whatever the plan calls its files.

    From M3 a plan line names a scan id (docs/03), and the answer key is keyed
    by name because it is written before anything is scanned. An id the map does
    not know is dropped: it is a line about a file this key does not describe,
    and counting it would move a denominator it has nothing to do with.
    """
    if names_by_file_id is None:
        return {line.file_id: line for line in lines}

    found = {}
    for line in lines:
        name = names_by_file_id.get(line.file_id)
        if name is not None:
            found[name] = line
    return found


def _is_surfaced(line):
    """Not quarantined, and filed as Important."""
    return (
        line is not None
        and line.action != "quarantine"
        and line.category == "Important"
    )


def score_plan(lines, key, executor=None, names_by_file_id=None, detectors=None):
    """Compute every measure, over the files this platform actually realised."""
    answers, left_out = realised_answers(key)
    by_file = _lines_by_name(lines, names_by_file_id)

    # D39 (2): the hidden important documents are scored on their own row and
    # left out of the recall gate, which stays as it is for detectable types.
    hidden = [row for row in answers.values() if row.get("group") == HIDDEN_GROUP]
    every_important = [row for row in answers.values() if row["important"]]
    important = [row for row in every_important if row.get("group") != HIDDEN_GROUP]
    junk = [row for row in answers.values() if row["quarantine_allowed"]]
    not_important = [row for row in answers.values() if not row["important"]]

    # M3: the two halves of important recall. An image can only be read by its
    # name until M6, so the two are reported apart.
    needs_ocr = [row for row in important if waits_for_ocr(row["name"])]
    detectable = [row for row in important if not waits_for_ocr(row["name"])]

    surfaced = sum(1 for row in important if _is_surfaced(by_file.get(row["name"])))
    surfaced_detectable = sum(
        1 for row in detectable if _is_surfaced(by_file.get(row["name"]))
    )
    surfaced_needs_ocr = sum(
        1 for row in needs_ocr if _is_surfaced(by_file.get(row["name"]))
    )

    correct_category = 0
    for name, row in answers.items():
        line = by_file.get(name)
        if line is not None and line.category == row["category"]:
            correct_category += 1

    junk_quarantined = 0
    for row in junk:
        line = by_file.get(row["name"])
        if line is not None and line.action == "quarantine":
            junk_quarantined += 1

    wrongly_quarantined = 0
    for row in not_important:
        if row["quarantine_allowed"]:
            continue
        line = by_file.get(row["name"])
        if line is not None and line.action == "quarantine":
            wrongly_quarantined += 1

    # An important file quarantined is the worst outcome the key can describe,
    # so it is counted on its own rather than folded into a percentage.
    #
    # Every important file, the hidden ones too: being left out of the recall
    # gate is not leave to quarantine one.
    important_quarantined = [
        row["name"]
        for row in every_important
        if (line := by_file.get(row["name"])) is not None and line.action == "quarantine"
    ]

    hidden_found = sum(1 for row in hidden if _is_surfaced(by_file.get(row["name"])))

    # D39 (3), the owner's answer: the unknown-type files on their own line.
    # How many went to Needs your look, how many were placed somewhere else,
    # and how many of those places were right. Never evidence of value.
    unknown_rows = [row for row in answers.values() if row.get("group") == UNKNOWN_TYPE_GROUP]
    to_look = placed = placed_right = 0
    for row in unknown_rows:
        line = by_file.get(row["name"])
        if line is None:
            continue
        if line.category == "Needs your look":
            to_look += 1
        else:
            placed += 1
            placed_right += line.category == row["category"]

    measures = [
        _measure("important_surfaced", _ratio(surfaced, len(important))),
        _measure(
            "important_detectable", _ratio(surfaced_detectable, len(detectable))
        ),
        _measure("important_needs_ocr", _ratio(surfaced_needs_ocr, len(needs_ocr))),
        _measure("hidden_important_found", hidden_found, kind="count", of=len(hidden)),
        _measure("correct_category", _ratio(correct_category, len(answers))),
        _measure("junk_quarantined", _ratio(junk_quarantined, len(junk))),
        _measure(
            "wrongly_quarantined", _ratio(wrongly_quarantined, len(not_important))
        ),
    ]

    if detectors is None:
        measures += [
            _measure(
                "detector_false_positives", None, measured=False,
                reason=NO_DETECTOR_RUN,
            ),
            _measure(
                "negative_set_flags", None, measured=False, kind="count",
                reason=NO_DETECTOR_RUN,
            ),
        ]
    else:
        measures += [
            _measure(
                "detector_false_positives",
                _ratio(detectors.false_positives, detectors.non_important_inspected),
            ),
            _measure(
                "negative_set_flags",
                detectors.negative_flags if detectors.negative_set_was_run else None,
                measured=detectors.negative_set_was_run,
                kind="count",
                reason=NO_NEGATIVE_SET,
            ),
        ]

    if executor is None:
        measures += [
            _measure("undo_fidelity", None, measured=False),
            _measure("writes_outside_root", None, measured=False, kind="count"),
            _measure("traced_to_approval", None, measured=False),
        ]
    else:
        # The ratio is withheld, not just unlabelled, when the run did not
        # exercise undo. A value in the structure is a value somebody will
        # read.
        exercised = executor.undo_was_exercised
        measures += [
            _measure(
                "undo_fidelity",
                executor.undo_fidelity if exercised else None,
                measured=exercised,
                reason=NO_APPLY_AND_UNDO,
            ),
            _measure(
                "writes_outside_root", executor.writes_outside_root, kind="count"
            ),
            _measure("traced_to_approval", executor.traced_to_approval),
        ]

    return {
        "measures": measures,
        "counts": {
            "files_in_key": len(answers),
            "plan_lines": len(lines),
            "important_files": len(important),
            "important_detectable": len(detectable),
            "important_needs_ocr": len(needs_ocr),
            "image_misses": [
                {
                    "name": row["name"],
                    "decision": (
                        "no plan line"
                        if (line := by_file.get(row["name"])) is None
                        else f"{line.action} {line.category} ({line.rule_id}: {line.reason})"
                    ),
                }
                for row in needs_ocr
                if not _is_surfaced(by_file.get(row["name"]))
            ],
            "hidden_important": len(hidden),
            "hidden_important_found": hidden_found,
            "unknown_type": {
                "files": len(unknown_rows),
                "needs_your_look": to_look,
                "placed_elsewhere": placed,
                "placed_right": placed_right,
            },
            "junk_files": len(junk),
            "detectors": (
                None
                if detectors is None
                else {
                    "false_positives": detectors.false_positives,
                    "non_important_inspected": detectors.non_important_inspected,
                    "negative_flags": detectors.negative_flags,
                    "negative_cases": detectors.negative_cases,
                }
            ),
            "important_quarantined": important_quarantined,
            "executor": (
                None
                if executor is None
                else {
                    "applied": executor.applied,
                    "undo_finished": executor.undo_finished,
                }
            ),
            "left_out": len(left_out),
            "left_out_names": left_out,
            "platform": realised_platform(key),
        },
    }


def render_scorecard(result, mode, seed, when=None):
    when = when or datetime.now(timezone.utc)
    counts = result["counts"]

    rows = [("Measure", "Result", "Pass mark", "Verdict")]
    for measure in result["measures"]:
        rows.append(
            (
                measure.name,
                measure.format_value(),
                measure.format_pass_mark(),
                measure.format_result(),
            )
        )

    widths = [max(len(row[i]) for row in rows) for i in range(4)]
    lines = [
        "Downloads Triage Agent - eval scorecard",
        f"  mode : {mode}",
        f"  seed : {seed}",
        f"  time : {when.isoformat(timespec='seconds')}",
        f"  files: {counts['files_in_key']} in key, {counts['plan_lines']} plan lines",
        f"  os   : {counts['platform']}; {counts['left_out']} answer-key"
        " entries left out of every denominator (D15)",
    ]

    lines.append(
        f"  recall: {counts['important_detectable']} important file(s) a rule can"
        f" read, {counts['important_needs_ocr']} image(s) read by name and OCR"
    )

    unknown = counts.get("unknown_type")
    if unknown and unknown["files"]:
        lines.append(
            f"  unknown type: {unknown['files']} file(s): {unknown['needs_your_look']} to"
            f" Needs your look, {unknown['placed_elsewhere']} placed elsewhere,"
            f" {unknown['placed_right']} of those right (D39 (3); reported, and"
            " not evidence that the model adds value)"
        )

    if counts["detectors"] is not None:
        detector_counts = counts["detectors"]
        lines.append(
            f"  detect: {detector_counts['false_positives']} false positive(s) over"
            f" {detector_counts['non_important_inspected']} non-important file(s);"
            f" negative set {detector_counts['negative_cases']} case(s),"
            f" {detector_counts['negative_flags']} flag(s)"
        )

    if counts["executor"] is not None:
        applied = counts["executor"]["applied"]
        finished = "completed" if counts["executor"]["undo_finished"] else "not run"
        lines.append(
            f"  undo : {applied} file(s) applied in this run, undo {finished}"
        )

    lines.append("")

    def format_row(row):
        return "  " + "  ".join(value.ljust(widths[i]) for i, value in enumerate(row))

    lines.append(format_row(rows[0]))
    lines.append("  " + "  ".join("-" * width for width in widths))
    for row in rows[1:]:
        lines.append(format_row(row))

    lines.append("")
    if counts["important_quarantined"]:
        lines.append(
            f"  WARNING: {len(counts['important_quarantined'])} important file(s) "
            "were proposed for quarantine:"
        )
        for name in counts["important_quarantined"][:5]:
            lines.append(f"    - {name}")
    else:
        lines.append("  No important file was proposed for quarantine.")

    if counts.get("image_misses"):
        lines.append(
            f"  {len(counts['image_misses'])} important image(s) not surfaced:"
        )
        for miss in counts["image_misses"]:
            lines.append(f"    - {miss['name']}: {miss['decision']}")

    if counts["left_out_names"]:
        lines.append(
            f"  Left out on {counts['platform']}:"
            f" {', '.join(counts['left_out_names'])}"
        )

    # Informational rows are not checks and must not pad the tally. A
    # scorecard reading "9/11 checks pass" where two of the eleven could never
    # fail would be flattering itself by two.
    gated = [measure for measure in result["measures"] if not measure.informational]
    measured = [measure for measure in gated if measure.measured]
    # `is False`, never `not passed`: a row with no pass mark has passed
    # None, and `not None` is true. `gated` excludes those already, and
    # saying so here means it still holds if that ever changes.
    failed = [measure for measure in measured if measure.passed is False]

    lines.append("")
    footer = f"  {len(measured) - len(failed)}/{len(gated)} checks pass"

    # Grouped by reason, so each unmeasured row says which run would measure
    # it. One phrase for all of them used to be "await an executor run", which
    # was the wrong thing to say about a detector row.
    waiting = {}
    for measure in gated:
        if measure.measured:
            continue
        phrase = AWAITING.get(measure.unmeasured_reason, measure.unmeasured_reason)
        waiting[phrase] = waiting.get(phrase, 0) + 1

    for phrase, count in sorted(waiting.items()):
        footer += f"; {count} {phrase}"

    lines.append(footer + ".")

    return "\n".join(lines)
