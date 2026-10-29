"""Score a plan against an answer key, and print the docs/06 table.

The three measures that need the executor cannot be computed before M2. They
print "not measured until M2" and can never render as a pass: a measure nobody
has taken must not look like a measure that was taken and succeeded.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Optional

from evals.answer_key import answers_by_name

NOT_MEASURED = "not measured until M2"

# The pass marks, from docs/06-testing.md.
PASS_MARKS = {
    "important_surfaced": ("Important files kept and surfaced", 1.0, "min"),
    "correct_category": ("Correct category, all files", 0.90, "min"),
    "junk_quarantined": ("Junk proposed for quarantine", 0.90, "min"),
    "wrongly_quarantined": ("Non-important files wrongly quarantined", 0.02, "max"),
}

EXECUTOR_MEASURES = (
    "Undo fidelity (hash match)",
    "Writes outside the root",
    "File operations traced to an approval",
)


@dataclass
class Measure:
    name: str
    value: Optional[float]
    pass_mark: Optional[float]
    direction: Optional[str]
    measured: bool = True

    @property
    def passed(self):
        if not self.measured or self.value is None:
            return None
        if self.direction == "min":
            return self.value >= self.pass_mark
        return self.value <= self.pass_mark

    def format_value(self):
        if not self.measured:
            return NOT_MEASURED
        return f"{self.value * 100:.1f}%"

    def format_pass_mark(self):
        if self.pass_mark is None:
            return "-"
        symbol = ">=" if self.direction == "min" else "<="
        return f"{symbol} {self.pass_mark * 100:.0f}%"

    def format_result(self):
        if self.passed is None:
            return "not measured"
        return "PASS" if self.passed else "FAIL"


def _ratio(numerator, denominator):
    if denominator == 0:
        return 0.0
    return numerator / denominator


def score_plan(lines, key):
    """Compute every measure that M1 can compute."""
    answers = answers_by_name(key)
    by_file = {line.file_id: line for line in lines}

    important = [row for row in answers.values() if row["important"]]
    junk = [row for row in answers.values() if row["quarantine_allowed"]]
    not_important = [row for row in answers.values() if not row["important"]]

    # Surfaced means: not quarantined, and filed as Important.
    surfaced = 0
    for row in important:
        line = by_file.get(row["name"])
        if line is None:
            continue
        if line.action != "quarantine" and line.category == "Important":
            surfaced += 1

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
    important_quarantined = [
        row["name"]
        for row in important
        if (line := by_file.get(row["name"])) is not None and line.action == "quarantine"
    ]

    measures = [
        Measure(
            PASS_MARKS["important_surfaced"][0],
            _ratio(surfaced, len(important)),
            PASS_MARKS["important_surfaced"][1],
            PASS_MARKS["important_surfaced"][2],
        ),
        Measure(
            PASS_MARKS["correct_category"][0],
            _ratio(correct_category, len(answers)),
            PASS_MARKS["correct_category"][1],
            PASS_MARKS["correct_category"][2],
        ),
        Measure(
            PASS_MARKS["junk_quarantined"][0],
            _ratio(junk_quarantined, len(junk)),
            PASS_MARKS["junk_quarantined"][1],
            PASS_MARKS["junk_quarantined"][2],
        ),
        Measure(
            PASS_MARKS["wrongly_quarantined"][0],
            _ratio(wrongly_quarantined, len(not_important)),
            PASS_MARKS["wrongly_quarantined"][1],
            PASS_MARKS["wrongly_quarantined"][2],
        ),
    ]

    for name in EXECUTOR_MEASURES:
        measures.append(Measure(name, None, None, None, measured=False))

    return {
        "measures": measures,
        "counts": {
            "files_in_key": len(answers),
            "plan_lines": len(lines),
            "important_files": len(important),
            "junk_files": len(junk),
            "important_quarantined": important_quarantined,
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
        "",
    ]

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

    measured = [m for m in result["measures"] if m.measured]
    failed = [m for m in measured if not m.passed]
    lines.append("")
    lines.append(
        f"  {len(measured) - len(failed)}/{len(measured)} measured checks pass; "
        f"{len(EXECUTOR_MEASURES)} await M2."
    )

    return "\n".join(lines)
