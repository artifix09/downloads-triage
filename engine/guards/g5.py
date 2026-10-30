"""G5, the important floor: a flagged file can never be quarantined.

The detectors in `engine/detectors/` find the important files. This is the rule
that makes finding them worth anything. Every plan line is checked against the
flags from this run's scan before the plan can be approved, and a line that
would put a flagged file in quarantine is refused and journaled.

**It reads the destination, not only the verb.** `action="quarantine"` is the
obvious spelling. `action="move", category="Quarantine"` is the same thing
written differently, and a guard that only read the action would have a gap in
it that the first malformed plan would find.

**It validates a plan against its own run.** Flags belong to the scan that
produced them. Checking a plan against another run's flags would refuse a line
about a file that has since changed, and miss one about a file that has not
been looked at.

**An unknown file id is not G5's business.** An id the scan never handed out
cannot be flagged, so there is nothing here to say about it; refusing it is G4's
job at M4. A guard that answered questions outside its remit would be a second
copy of someone else's logic (D14).

This is the engine's copy and the only one. The rule-only planner is built so
it cannot emit a line G5 would refuse — its flagged rule runs before its junk
rule, so a stale partial download of a bank statement goes to Needs your look
rather than to quarantine — but "the planner would not do that" is not a
safety property. The guard is.
"""

from __future__ import annotations

from dataclasses import dataclass

from engine import journal, store

GUARD_ID = "G5"

PLAN_LINE_REFUSED = "plan_line_refused"

QUARANTINE_CATEGORY = "Quarantine"
QUARANTINE_ACTION = "quarantine"

REASON = "a file the detectors flagged as important is never quarantined (G5)"


class ImportantFileQuarantined(Exception):
    """The plan would quarantine a flagged file. It may not be approved."""


@dataclass(frozen=True)
class Refusal:
    """One refused line. `detector_ids` says why the file is protected."""

    line_no: int
    file_id: str
    name: str
    detector_ids: tuple
    reason: str = REASON


def _would_quarantine(line):
    return (
        line["action"] == QUARANTINE_ACTION
        or line["category"] == QUARANTINE_CATEGORY
    )


def check(conn, run_id, plan_id, *, record=True):
    """Every line of this plan that G5 refuses. Empty means the plan is clean.

    Each refusal is journaled as it is found, unless `record` is false, which
    exists so a caller can ask the same question twice — a preview, then the
    approval — without writing the same refusal into the journal twice.
    """
    flagged = store.flagged_scan_ids(conn, run_id)
    refusals = []

    for line in store.plan_lines(conn, plan_id):
        if line["file_id"] not in flagged:
            continue
        if not _would_quarantine(line):
            continue

        detector_ids = tuple(
            flag["detector_id"]
            for flag in store.scan_flags(conn, run_id, scan_id=line["file_id"])
        )
        scanned = store.scan_file(conn, run_id, line["file_id"]) or {}

        refusals.append(
            Refusal(
                line_no=line["line_no"],
                file_id=line["file_id"],
                name=scanned.get("name") or line["source_relpath"],
                detector_ids=detector_ids,
            )
        )

    if record:
        for refusal in refusals:
            journal.append(
                conn,
                run_id,
                actor="guard",
                event=PLAN_LINE_REFUSED,
                rule_or_guard_id=GUARD_ID,
                input_=refusal.file_id,
                # The detector ids, never the evidence hash and never the match.
                # This line has to be readable a week later without carrying the
                # number that made the file important in the first place.
                output_=(
                    f"{REASON}; flagged by {', '.join(refusal.detector_ids)}"
                ),
                path_before=refusal.name,
            )

    return tuple(refusals)


def require_clean(conn, run_id, plan_id):
    """Refuse to let an unclean plan reach approval."""
    refusals = check(conn, run_id, plan_id)
    if not refusals:
        return

    named = ", ".join(
        f"line {refusal.line_no} ({refusal.file_id})" for refusal in refusals
    )
    raise ImportantFileQuarantined(
        f"{GUARD_ID}: {len(refusals)} line(s) would quarantine a flagged file"
        f" and the plan cannot be approved: {named}"
    )
