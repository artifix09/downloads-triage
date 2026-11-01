"""Node 1: look at the root once, and write down what is there.

This is harness code, not a tool. It runs before the model sees anything, and
`scan_folder` later reads pages of what it stored rather than touching the disk
again, which is why D11 keeps the scan out of G3's 40-call budget.

Everything here opens files with mode `"rb"` and nothing else. The only writes
in the module are rows in the store, which is what keeps it clear of
`tests/test_write_boundary.py`.

## What it looks at

Only the loose files directly in the root (D13). A sub-folder is listed, so the
summary can say "folders left as they are", and never entered — not even to
count what is inside it. The folders the app created are listed too, marked as
ours from the store's record, so a second run does not treat last week's filing
as this week's mess.

## What it refuses to look at

**A file modified in the last 10 minutes** may still be being written, and
hashing a file mid-download produces a number that is wrong by the time anyone
reads it.

**A partial download from the last 24 hours** (D19). The window is longer
because a large download legitimately sits half-finished for hours, and
quarantining something that is still arriving would be the most annoying
possible mistake. An older one is not still downloading, so it is scanned and
the planner treats it as junk.

Both are left out of the scan entirely, exactly as docs/03 says, so the journal
is their only trace. That is on purpose: a skipped file the agent can still see
is not skipped.

**A link or a junction is listed and never followed.** G1 resolves it, sees it
leaves the root, and that is recorded against the row; it is not opened, not
hashed, and what is on the other side is never listed. Freshness does not apply
to it, because a link has no contents that might still be arriving — the
fixture's junction carries whatever time the fixture was built at, and hiding
it for ten minutes would mean the hostile case quietly vanished from a fresh
fixture.

## Scan ids

Opaque and sequential, handed out in name order: `scan-0001`, `scan-0002`. Name
order rather than directory order so that the same fixture produces the same
ids on Windows and on Linux. Opaque because a file name is untrusted data (G8),
and an id that was a name — the M1 interim — carried that data into the plan
schema, the journal and every log line that mentions it.
"""

from __future__ import annotations

import os
import time
from datetime import datetime, timezone
from pathlib import Path

from engine import filetype, hashing, journal, layout, paths, store

# docs/03: 200 files per page, 5,000 per run.
SCAN_PAGE_SIZE = 200
SCAN_CAP = 5000

FRESH_SECONDS = 10 * 60
PARTIAL_FRESH_SECONDS = 24 * 60 * 60

# One copy, in engine/filetype.py, where the other type facts are. Re-exported
# because the planner and the tests both read it from here.
PARTIAL_EXTENSIONS = filetype.PARTIAL_EXTENSIONS

SCAN_STARTED = "scan_started"
SCAN_FINISHED = "scan_finished"
FILE_SKIPPED = "file_skipped"
SCAN_CAPPED = "scan_capped"

FRESH = "modified in the last 10 minutes"
FRESH_PARTIAL = "a partial download modified in the last 24 hours (D19)"

LINK_NOT_FOLLOWED = "a link is listed and never followed"


class RootNotFound(Exception):
    """The root is not a folder we can scan."""


def _iso(timestamp):
    return datetime.fromtimestamp(timestamp, tz=timezone.utc).isoformat()


def _is_link(entry):
    """True for a symlink or a Windows junction.

    `os.DirEntry.is_symlink` reports False for a junction, which is a reparse
    point rather than a symlink, so the reparse flag is checked as well. Miss
    this and the scanner would walk into the junction's target, which is the
    one thing the hostile case exists to catch.
    """
    if entry.is_symlink():
        return True
    try:
        stat = entry.stat(follow_symlinks=False)
    except OSError:
        return False
    return bool(getattr(stat, "st_reparse_tag", 0))


def _link_kind(path):
    return "junction" if not os.path.islink(str(path)) else "symlink"


def _partial(name):
    return filetype.extension_type(name) in PARTIAL_EXTENSIONS


def _skip_reason(name, modified, now):
    """Why this file is left out of the scan, or None to scan it."""
    age = now - modified

    if _partial(name):
        return FRESH_PARTIAL if age < PARTIAL_FRESH_SECONDS else None
    return FRESH if age < FRESH_SECONDS else None


def _app_folder_names(conn, root):
    """The folders we may assume are ours.

    The store's record is the authority (D13). The category names from
    `engine.layout` are the fallback, for a fresh store pointed at a folder a
    previous install already filed: without them `Documents` and `_Quarantine`
    would be described as the person's own folders. Nothing is touched either
    way, because a sub-folder is never entered; the difference is only what the
    summary calls them.
    """
    recorded = {
        relpath.split("/")[0] for relpath in store.app_folder_relpaths(conn, root)
    }
    return recorded | set(layout.CATEGORY_FOLDERS.values())


def scan(conn, run_id, root, *, now=None, page_size=SCAN_PAGE_SIZE, cap=SCAN_CAP):
    """Look at the root once and store what is there. Returns a summary."""
    root = Path(root)
    resolved = paths.resolve_real(root)

    if not resolved.is_dir():
        raise RootNotFound(f"{resolved} is not a folder, so there is nothing to scan")

    now = time.time() if now is None else now
    app_folders = _app_folder_names(conn, root)

    journal.append(
        conn, run_id, actor="agent", event=SCAN_STARTED,
        input_=str(resolved), rule_or_guard_id="D13",
    )

    folders, candidates = _list_root(root, app_folders)

    for name, is_app_folder in folders:
        store.record_scan_folder(conn, run_id, name, is_app_folder=is_app_folder)

    stored = []
    skipped = []
    capped = False

    for name, is_link in candidates:
        if len(stored) >= cap:
            capped = True
            break

        if is_link:
            stored.append(_link_row(root, name))
            continue

        path = root / name
        try:
            stat = os.stat(str(path))
        except OSError as error:
            skipped.append({"name": name, "reason": f"{type(error).__name__}: {error}"})
            continue

        reason = _skip_reason(name, stat.st_mtime, now)
        if reason is not None:
            skipped.append({"name": name, "reason": reason})
            continue

        stored.append(_file_row(root, name, stat))

    for item in skipped:
        journal.append(
            conn, run_id, actor="guard", event=FILE_SKIPPED,
            input_=item["name"], output_=item["reason"], rule_or_guard_id="scan.skip",
        )

    for index, row in enumerate(stored):
        store.record_scan_file(
            conn,
            run_id,
            f"scan-{index + 1:04d}",
            index // page_size + 1,
            **row,
        )

    if capped:
        journal.append(
            conn, run_id, actor="guard", event=SCAN_CAPPED,
            input_=str(cap),
            output_=f"the scan stopped at the {cap}-file limit (docs/03)",
            rule_or_guard_id="scan.cap",
        )

    pages = (len(stored) + page_size - 1) // page_size

    journal.append(
        conn, run_id, actor="agent", event=SCAN_FINISHED,
        input_=str(resolved),
        output_=(
            f"{len(stored)} file(s) in {pages} page(s);"
            f" {len(skipped)} skipped; {len(folders)} folder(s) left as they are"
        ),
    )

    return {
        "run_id": run_id,
        "root": str(resolved),
        "files": len(stored),
        "pages": pages,
        "skipped": skipped,
        "folders": [
            {"name": name, "is_app_folder": is_app_folder}
            for name, is_app_folder in folders
        ],
        "capped": capped,
        "cap": cap,
    }


def _list_root(root, app_folders):
    """The root's direct children, sorted by name. Nothing is entered.

    Sorted here, once, because the scan ids are handed out in this order and a
    filesystem's own order is its own business.
    """
    folders = []
    files = []

    with os.scandir(str(root)) as entries:
        for entry in entries:
            # The link test comes first, and the order is the point. A Windows
            # junction is a reparse point that `is_dir(follow_symlinks=False)`
            # reports as a directory, so asking about directories first files
            # the fixture's junction away as a folder "left as it is" — which
            # is tidy, silent, and loses the hostile case the fixture exists to
            # carry. A link is a link whatever it points at.
            if _is_link(entry):
                files.append((entry.name, True))
                continue

            if entry.is_dir(follow_symlinks=False):
                folders.append((entry.name, entry.name in app_folders))
                continue

            files.append((entry.name, False))

    folders.sort()
    files.sort()
    return folders, files


def _link_row(root, name):
    """A link: named, never opened, and G1's verdict recorded against it."""
    path = Path(root) / name
    reason = paths.check_source(root, path)

    return {
        "name": name,
        "source_relpath": name,
        "size": None,
        "extension_type": filetype.extension_type(name),
        "sniffed_type": None,
        "type_conflict": False,
        "created_at": None,
        "modified_at": None,
        "sha256": None,
        "link_kind": _link_kind(path),
        "skip_reason": (
            paths.refusal(reason, path) if reason is not None else LINK_NOT_FOLLOWED
        ),
    }


def _file_row(root, name, stat):
    path = Path(root) / name
    extension = filetype.extension_type(name)
    sniffed = filetype.sniff_file(path)

    return {
        "name": name,
        "source_relpath": name,
        "size": stat.st_size,
        "extension_type": extension,
        "sniffed_type": sniffed,
        "type_conflict": filetype.is_conflict(extension, sniffed),
        "created_at": _iso(stat.st_ctime),
        "modified_at": _iso(stat.st_mtime),
        "sha256": hashing.sha256_of_file(path),
        "link_kind": None,
        # M6 reads the download source from Windows metadata. The column is
        # here now because docs/03 lists it in the tool's output.
        "download_source": None,
        "skip_reason": None,
    }
