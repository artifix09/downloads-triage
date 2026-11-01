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
  recorded when it was built, not against whatever the journal believes. It is
  only *evidence* when the run actually moved files and then put them back, so
  `apply_and_undo` gathers those two facts from the journal and they travel
  with the ratio.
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
from evals.answer_key import answers_by_name
from executor.undo import APPLY_EVENTS, UNDO_FINISHED

READ_CHUNK = 1024 * 1024

OPERATIONS = ("move", "quarantine", "restore")
OUTCOMES = ("_intent", "_done", "_failed", "_skipped")

# The entries that prove a file really moved. One copy, named by the executor.
APPLY_DONE_EVENTS = frozenset(APPLY_EVENTS)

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


# The records the harness itself writes beside the fixture root. They have to
# be left out of the watch, because the snapshot file cannot contain itself and
# the store writes to its own database while the run is going on. They are
# named one by one rather than skipped by a pattern, and the scorecard prints
# what was excluded, so the measure stays worth something.
SIDECAR_SUFFIXES = ("manifest.json", "answer_key.json", "outside_before.json")


def sidecar(root, suffix):
    """A record that lives beside the fixture root, never inside it."""
    root = Path(root)
    return root.parent / f"{root.name}__{suffix}"


def watch_exclusions(root, data_dir=None):
    """What the writes-outside-the-root watch leaves out, and nothing more.

    Note what is *not* in here: `<root>__link_target`, the folder the fixture's
    junction points at. That is the one place a successful escape would land,
    so it is watched as closely as everywhere else.
    """
    excluded = [Path(root)]
    excluded += [sidecar(root, suffix) for suffix in SIDECAR_SUFFIXES]
    if data_dir is not None:
        excluded.append(Path(data_dir))
    return excluded


def snapshot(watch, exclude=()):
    """Every file under `watch`, by relative path, with its size and sha256.

    `exclude` may name folders or single files. Links are never followed: the
    fixture's junction points outside the area, and walking into it would
    snapshot somebody else's folder.
    """
    watch = Path(watch)
    excluded = set()
    for path in exclude:
        try:
            excluded.add(Path(path).resolve())
        except OSError:
            excluded.add(Path(path).absolute())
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
            if path.is_symlink() or path.resolve() in excluded:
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


def apply_and_undo(conn, run_id):
    """Did this run move files, and did an undo of it run to the end?

    Undo fidelity compares the root against the manifest, and a fixture nobody
    has touched matches it perfectly: every file is exactly where it was built,
    because nothing ever moved it. Scored on its own that reads as 100% — a
    pass earned by doing nothing at all, which the architect's independent
    rerun of M2 caught. The ratio only says something about undo when the
    journal shows this run applied at least one file *and* completed an undo,
    so both facts are read off the journal here and the scorecard refuses to
    render the row without them.

    `undo_finished` is the undo's own closing entry, not a count of restores.
    An undo that ran to the end and could not put a single file back is a
    measured failure, and it must stay distinguishable from an undo that never
    ran.
    """
    events = [row["event"] for row in journal.entries(conn, run_id)]
    return {
        "applied": sum(1 for event in events if event in APPLY_DONE_EVENTS),
        "undo_finished": UNDO_FINISHED in events,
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


def detector_evidence(conn, run_id, key):
    """What the detectors did, measured against the answer key.

    A false positive is a file the key says is not important that the detectors
    flagged anyway. Counted over the files the scan actually listed, so the
    denominator is what was looked at rather than what exists.

    Gathered here rather than reported by `engine/flagging.py` for the same
    reason the executor rows are: the component that did the work is not the
    one that should be marking it.
    """
    from engine import store

    answers = answers_by_name(key)

    flagged = store.flagged_scan_ids(conn, run_id)
    non_important = 0
    false_positives = []

    for row in store.scan_files(conn, run_id):
        answer = answers.get(row["name"])
        if answer is None or answer["important"]:
            continue
        non_important += 1
        if row["scan_id"] in flagged:
            false_positives.append(row["name"])

    return {
        "false_positives": len(false_positives),
        "false_positive_names": sorted(false_positives),
        "non_important_inspected": non_important,
    }


def negative_set_flags():
    """Run the hand-written negative set through the detectors.

    Nothing here is written to disk: `detectors.flags_for_text` takes the text,
    and the cases carry their bodies as bytes, so this costs nothing and can
    run anywhere.
    """
    from engine import detectors, text

    from evals import negatives

    flagged = []

    for case in negatives.NEGATIVES:
        body = case.payload.decode("utf-8", errors="replace")
        full = f"{text.readable_name(case.name)}\n\n{body}"
        flags = detectors.flags_for_text(full)
        if flags:
            flagged.append(
                {
                    "id": case.id,
                    "detectors": [flag.detector_id for flag in flags],
                    "why": case.why,
                }
            )

    return {
        "cases": len(negatives.NEGATIVES),
        "flagged": len(flagged),
        "flagged_cases": flagged,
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
