"""Run the detectors over a stored scan and record what they found.

A separate step from the scan itself, and from the planner, for two reasons.

**It happens before the model sees anything.** G5's promise is that a flagged
file can never be quarantined, and that is only worth something if the flagging
is already done and written down before anyone is asked for an opinion. The
flags are in the store when the planner starts, and G5 reads them from there
rather than from whoever is proposing the plan.

**It is the step that reads file contents**, so it is the one place to look for
how much of a person's files this product opens. The answer is: the first pages
of documents whose type we can read, and nothing else. See `engine/text.py`.

A link is never inspected. The scan already recorded that it leaves the root,
and opening it is exactly what G1 exists to prevent.
"""

from __future__ import annotations

from pathlib import Path

from engine import detectors, journal, ocr, store
from engine import policy as policy_module

DETECTOR_FLAGGED = "detector_flagged"
DETECTOR_FAILED = "detector_failed"
# M6 B.1: an image left when the run's OCR time was spent, and the run's OCR
# counts. Scan ids and counts only, never text.
OCR_CAPPED = "ocr_capped"
OCR_FINISHED = "ocr_finished"

GUARD_ID = "G5"


def flag_scan(conn, run_id, root, *, policy_=None):
    """Inspect every scanned file and record its flags. Returns a summary.

    One OCR budget per run (M6 B.1): `policy.ocr_seconds` of Windows OCR and
    images up to `policy.ocr_image_bytes`. An image past either keeps the M3
    name-only check; one left when the time is spent is journaled as
    `ocr_capped`, and the run's counts as `ocr_finished`.
    """
    root = Path(root)
    policy_ = policy_ or policy_module.DEFAULT
    budget = ocr.Budget(seconds=policy_.ocr_seconds, max_bytes=policy_.ocr_image_bytes)

    flagged = []
    needs_ocr = []
    failures = []
    capped_before = 0

    for row in store.scan_files(conn, run_id):
        if row["link_kind"] is not None:
            continue

        verdict = detectors.inspect(
            root / row["name"],
            name=row["name"],
            extension_type=row["extension_type"],
            sniffed_type=row["sniffed_type"],
            ocr_budget=budget,
        )

        if budget.capped > capped_before:
            capped_before = budget.capped
            journal.append(
                conn, run_id, actor="guard", event=OCR_CAPPED,
                input_=row["scan_id"],
                output_=f"over the {policy_.ocr_seconds} s OCR cap; name-only check",
                rule_or_guard_id=GUARD_ID, path_before=row["name"],
            )

        if verdict.error is not None:
            failures.append({"scan_id": row["scan_id"], "error": verdict.error})
            journal.append(
                conn, run_id, actor="guard", event=DETECTOR_FAILED,
                input_=row["scan_id"], output_=verdict.error,
                rule_or_guard_id=GUARD_ID,
            )

        if not verdict.flagged:
            continue

        for flag in verdict.flags:
            store.record_scan_flag(
                conn, run_id, row["scan_id"],
                detector_id=flag.detector_id,
                subfolder=flag.subfolder,
                evidence_sha256=flag.evidence_sha256,
            )

        flagged.append(row["scan_id"])
        if verdict.needs_ocr:
            needs_ocr.append(row["scan_id"])

        journal.append(
            conn,
            run_id,
            actor="guard",
            event=DETECTOR_FLAGGED,
            rule_or_guard_id=GUARD_ID,
            input_=row["scan_id"],
            # The detector ids and the sub-folder. Never the match, and not the
            # evidence hash either: that is in the flag table, and a journal
            # line is the thing a person reads.
            output_=(
                f"{', '.join(verdict.detector_ids)} -> Important/{verdict.subfolder}"
                + (" (from the name only; not read by OCR)" if verdict.needs_ocr else "")
            ),
            path_before=row["name"],
        )

    counts = budget.summary()
    if any(counts[k] for k in ("read", "capped", "too_large", "failed", "unavailable")):
        journal.append(
            conn, run_id, actor="guard", event=OCR_FINISHED,
            rule_or_guard_id=GUARD_ID,
            output_=(
                f"{counts['read']} image(s) read in {counts['seconds']} s of"
                f" {counts['cap_seconds']} s; {counts['capped']} over the cap,"
                f" {counts['too_large']} over the size limit,"
                f" {counts['failed']} unreadable, {counts['unavailable']} with no OCR here"
            ),
        )

    return {
        "ocr": counts,
        "flagged": len(flagged),
        "needs_ocr": len(needs_ocr),
        "from_content": len(flagged) - len(needs_ocr),
        "failures": failures,
    }


def subfolder_for(conn, run_id, scan_id):
    """The Important sub-folder this file's first detector chose, or None.

    Read back from the store rather than recomputed, so the planner files a
    file where the recorded flag says and the two can never drift apart. The
    first flag wins, and `store.scan_flags` returns them in detector id order,
    so "first" has to mean the one `detectors.DETECTORS` ranked highest.
    """
    flags = store.scan_flags(conn, run_id, scan_id=scan_id)
    if not flags:
        return None, ()

    order = {detector.id: index for index, detector in enumerate(detectors.DETECTORS)}
    ranked = sorted(flags, key=lambda flag: order.get(flag["detector_id"], 999))

    return ranked[0]["subfolder"], tuple(flag["detector_id"] for flag in ranked)
