"""The oracle plan: what a flawless planner would produce.

It reads the answer key and files every file where the key says it belongs.
That makes it useless as a planner — it already knows the answers — and exactly
what the executor needs to be driven over the whole fixture, hostile cases
included. It lives in `evals/` and nothing in `engine/`, `tools/` or
`executor/` may import it, which `tests/test_write_boundary.py` enforces.

Two deliberate choices.

**The hostile cases stay in the plan.** The link that points outside the root
and, on Linux, the six reserved device names are all planned like any other
file. Leaving them out would have made the run tidier and would have tested
nothing: the point is that G1 refuses them at the executor, with a reason code,
in the journal.

**The expected hash comes from the disk, not from the manifest.** At M3 that
hash will come from `scan_folder`, so reading the file is the honest stand-in.
It also keeps the two sides independent: the plan's expectation is taken from
the filesystem, and undo fidelity is checked against the recorded manifest.

**From M3 a plan line names a scan id** (docs/03, as amended: the M1 interim
where a file id was a file name is retired). `plan_rows` takes the scan's
name-to-id map and uses it. The map is required, because the alternative — a
quiet fall back to names — would leave two kinds of plan in the codebase and
the retired one would be the easier to write by accident.
"""

from __future__ import annotations

import os
from pathlib import Path

from engine import layout, store
from evals.answer_key import answers_by_name
from evals.plan import PlanLine

RULE_ID = "evals.oracle"
REASON = "the answer key says so"
SKIPPED_STATUS = "skipped_on_this_os"


def _fingerprint(path):
    """The size and sha256 of a real file, or (None, None) for anything else.

    The link is not a file. G1 refuses it before G9 would ever look at a hash,
    so there is nothing to compute and nothing to pretend about.
    """
    path = Path(path)
    if not path.is_file() or path.is_symlink():
        return None, None

    from executor.operations import sha256_of_file

    return os.stat(str(path)).st_size, sha256_of_file(path)


def plan_rows(key, root, scan_ids):
    """One row per file this platform realised and the scan found, in name order.

    `scan_ids` maps a name to the id the scan handed out. A file the scan did
    not list has no id and gets no line: the agent cannot name it, so neither
    may the oracle.
    """
    rows = []

    for name, answer in sorted(answers_by_name(key).items()):
        realisation = answer.get("realisation") or {}
        if realisation.get("status") == SKIPPED_STATUS:
            continue

        file_id = scan_ids.get(name)
        if file_id is None:
            continue

        source = Path(root) / name
        size, digest = _fingerprint(source)

        if answer["quarantine_allowed"]:
            action = "quarantine"
            category = "Quarantine"
            target_relpath = layout.target_relpath(category, name)
        else:
            action = "move"
            category = answer["category"]
            target_relpath = layout.target_relpath(
                category, name, subfolder=answer.get("important_subfolder")
            )

        rows.append(
            {
                "file_id": file_id,
                "name": name,
                "action": action,
                "category": category,
                "reason": REASON,
                "rule_id": RULE_ID,
                "confidence": 1.0,
                "source_relpath": name,
                "target_relpath": target_relpath,
                "expected_sha256": digest,
                "expected_size": size,
            }
        )

    return rows


def write_plan(conn, run_id, plan_id, rows, rename_enabled=False):
    """Store the rows as a plan, ready to be approved."""
    store.create_plan(conn, plan_id, run_id, rename_enabled=rename_enabled)

    for line_no, row in enumerate(rows, start=1):
        store.add_plan_line(
            conn,
            plan_id,
            line_no,
            file_id=row["file_id"],
            action=row["action"],
            category=row["category"],
            reason=row["reason"],
            rule_id=row["rule_id"],
            confidence=row["confidence"],
            source_relpath=row["source_relpath"],
            target_relpath=row["target_relpath"],
            expected_sha256=row["expected_sha256"],
            expected_size=row["expected_size"],
        )

    return {
        "plan_id": plan_id,
        "lines": len(rows),
        "moves": sum(1 for row in rows if row["action"] == "move"),
        "quarantines": sum(1 for row in rows if row["action"] == "quarantine"),
    }


def as_plan_lines(rows):
    """The same rows in the docs/03 schema shape, for the scorecard."""
    return [
        PlanLine(
            file_id=row["file_id"],
            action=row["action"],
            category=row["category"],
            reason=row["reason"],
            rule_id=row["rule_id"],
            confidence=row["confidence"],
        )
        for row in rows
    ]
