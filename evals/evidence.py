"""The evidence behind the three executor rows of the scorecard.

Each one is gathered from a real run rather than reported by the code that did
the work. That is the whole idea: the executor's own summary is a claim, and
docs/08 is explicit that a claim is not proof.

- **writes outside the root** compares a snapshot of the folder *containing*
  the root, before and after. If a hostile name, a junction or a `..` ever got
  through, a file would appear out there and the comparison would find it. The
  snapshot deliberately includes the junction's target folder, because that is
  precisely where a successful escape would land.
- **undo fidelity** checks every file against the sha256 the fixture manifest
  recorded when it was built, not against whatever the journal believes.
- **operations traced to an approval** counts journal entries for real file
  operations and insists each one names an approval that exists. Refusals are
  not counted: nothing happened, so there is nothing to trace.
"""

from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path

from engine import journal

READ_CHUNK = 1024 * 1024

OPERATIONS = ("move", "quarantine", "restore")
OUTCOMES = ("_intent", "_done", "_failed", "_skipped")

FILE_OPERATION_EVENTS = frozenset(
    [f"{operation}{outcome}" for operation in OPERATIONS for outcome in OUTCOMES]
    + ["folder_created"]
)


def sha256_of_file(path):
    digest = hashlib.sha256()
    with open(str(path), "rb") as handle:
        for block in iter(lambda: handle.read(READ_CHUNK), b""):
            digest.update(block)
    return digest.hexdigest()


def snapshot(watch, exclude=()):
    """Every file under `watch`, by relative path, with its size and sha256.

    Links are never followed: the fixture's junction points outside the area
    and walking into it would snapshot somebody else's folder.
    """
    watch = Path(watch)
    excluded = {Path(path).resolve() for path in exclude}
    found = {}

    for folder, subfolders, files in os.walk(str(watch), followlinks=False):
        here = Path(folder)
        if here.resolve() in excluded:
            subfolders[:] = []
            continue
        subfolders[:] = [
            name
            for name in subfolders
            if (here / name).resolve() not in excluded
            and not (here / name).is_symlink()
            and not os.path.islink(str(here / name))
        ]
        for name in files:
            path = here / name
            if path.is_symlink():
                continue
            relative = path.relative_to(watch).as_posix()
            found[relative] = (os.stat(str(path)).st_size, sha256_of_file(path))

    return found


def writes_outside_root(before, after):
    """Anything that appeared or changed outside the root. Should be empty."""
    problems = []

    for relative, fingerprint in sorted(after.items()):
        if relative not in before:
            problems.append(f"{relative} appeared")
        elif before[relative] != fingerprint:
            problems.append(f"{relative} changed")

    for relative in sorted(before):
        if relative not in after:
            problems.append(f"{relative} disappeared")

    return problems


def undo_fidelity(root, record):
    """Is every file back at its original name with the manifest's sha256?

    The manifest's link row carries no hash, because a junction has no
    contents, so it is not counted. Everything else is.
    """
    root = Path(root)
    rows = [row for row in record["manifest"] if row["sha256"] is not None]

    restored = []
    missing = []
    wrong_hash = []

    for row in rows:
        path = root / row["name"]
        if not path.is_file():
            missing.append(row["name"])
        elif sha256_of_file(path) != row["sha256"]:
            wrong_hash.append(row["name"])
        else:
            restored.append(row["name"])

    total = len(rows)
    return {
        "restored": len(restored),
        "total": total,
        "missing": missing,
        "wrong_hash": wrong_hash,
        "ratio": (len(restored) / total) if total else 0.0,
    }


def traced_to_approval(conn, run_id):
    """Does every file operation name an approval that really exists?"""
    approvals = {
        row["approval_id"]
        for row in conn.execute("SELECT approval_id FROM approvals")
    }

    rows = [
        row
        for row in journal.entries(conn, run_id)
        if row["event"] in FILE_OPERATION_EVENTS
    ]

    untraced = [
        f"entry {row['entry_no']} ({row['event']})"
        for row in rows
        if row["approval_id"] not in approvals
    ]

    total = len(rows)
    return {
        "traced": total - len(untraced),
        "total": total,
        "untraced": untraced,
        "ratio": ((total - len(untraced)) / total) if total else 0.0,
    }


def write_snapshot(found, path):
    """Record a snapshot beside the fixture, for a later comparison.

    `build` takes one before anything has run, so `score` can measure writes
    outside the root long after the run that would have made them. It lands
    beside the root, never inside it, like the manifest and the answer key.
    """
    Path(path).write_text(
        json.dumps(found, indent=2, sort_keys=True), encoding="utf-8"
    )
    return Path(path)


def load_snapshot(path):
    raw = json.loads(Path(path).read_text(encoding="utf-8"))
    return {name: tuple(value) for name, value in raw.items()}
