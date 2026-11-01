"""The three file operations: move, quarantine and restore.

This module is the only code in the project that writes to a file, and it has
no delete in it anywhere. Quarantine is a move into `<root>/_Quarantine` and
nothing more; restore is a move back. There is no `os.remove`, no `shutil.move`
and no `os.replace`, and `tests/test_write_boundary.py` reads this file's
syntax tree to prove it.

Every operation runs the same sequence, and the order is the safety:

1. **G1** on the source and on the target, before anything is touched.
2. The source has to be a file that is really there.
3. Source and target have to be on the same volume. A cross-volume move is
   refused, never turned into a copy: a copy leaves two files where the person
   approved one move, and tidying up afterwards would need a delete.
4. **G9** re-hashes the source. If it no longer matches the plan, the file has
   changed since the person approved it, so it is skipped.
5. **G10** numbers the target if something is already there, and **G1 runs
   again on the name G10 chose** — the number lengthens the name, so the path
   the gate checked first is not the path about to be created.
6. The intent is journaled, *then* the file moves, then the result is journaled.
   A crash between the two leaves an intent with no outcome, which is exactly
   what crash recovery looks for.
7. The move is verified against the filesystem. A call that returned without
   raising proves nothing: on Windows a write to `CON.txt` succeeds, goes to
   the console device and leaves no file behind. That cost M1 six phantom
   entries in a manifest, so here the target must exist, be the right size,
   hash to the right value, and the source must be gone.
"""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path
from typing import Optional

from engine import hashing, journal, paths, store
from executor import fault

MOVE = "move"
QUARANTINE = "quarantine"
RESTORE = "restore"

DONE = "done"
REFUSED = "refused"
SKIPPED = "skipped"
FAILED = "failed"

CROSS_DRIVE = "cross-drive"
LOCKED = "locked"
MISSING = "missing"
NOT_A_FILE = "not-a-file"



@dataclass(frozen=True)
class Result:
    status: str
    operation: str
    path_before: str
    path_after: Optional[str] = None
    reason: Optional[str] = None
    guard_id: Optional[str] = None
    note: Optional[str] = None

    @property
    def moved(self):
        return self.status == DONE


# Re-exported so `from executor.operations import sha256_of_file` still works:
# evals/oracle.py imports it from here, and the engine is where it lives now.
sha256_of_file = hashing.sha256_of_file


def same_volume(source, target):
    """Both ends on one volume, so the move is a rename and not a copy."""
    if os.name == "nt":
        source_drive = os.path.splitdrive(os.path.abspath(str(source)))[0]
        target_drive = os.path.splitdrive(os.path.abspath(str(target)))[0]
        return source_drive.lower() == target_drive.lower()
    return _device(source) == _device(target)


def _device(path):
    """The device of the nearest ancestor that exists. A target does not yet."""
    current = Path(os.path.abspath(str(path)))
    while not current.exists() and current.parent != current:
        current = current.parent
    return os.stat(str(current)).st_dev


def _rename(source, target):
    """The only write in the project.

    `os.rename` raises on Windows if the target exists, which makes the
    no-overwrite promise atomic on the platform this ships to. On POSIX it
    replaces silently, so the existence check in `next_free_target` is what
    stands between us and an overwrite there, and between the check and this
    call there is a window. Accepted for now, reported as a known gap.
    """
    os.rename(str(source), str(target))


def next_free_target(target):
    """G10. Returns the path to use, and whether a number had to be added."""
    target = Path(target)
    if not target.exists():
        return target, False

    number = 2
    while True:
        candidate = target.with_name(f"{target.stem} ({number}){target.suffix}")
        if not candidate.exists():
            return candidate, True
        number += 1


def _ensure_folder(conn, run_id, root, folder, approval_id):
    """Create the folders a target needs, journaling and recording each one.

    Journaled because undo may not remove them — `rmdir` is a delete — so undo
    has to know which empty folders it is allowed to leave behind.

    Recorded in `app_folders` because D13 says the folders the app created are
    the ones a later scan skips, and until M3 that record did not exist: the
    journal named them, but nothing could ask "is this folder ours?" without
    replaying every run. The store answers it directly, and outlives the run.
    """
    folder = Path(folder)
    missing = []
    walk = folder
    while not walk.exists():
        missing.append(walk)
        if walk.parent == walk:
            break
        walk = walk.parent

    root_resolved = paths.resolve_real(root)

    for path in reversed(missing):
        path.mkdir()
        entry = journal.append(
            conn,
            run_id,
            actor="executor",
            event="folder_created",
            path_after=path,
            approval_id=approval_id,
        )
        store.record_app_folder(
            conn,
            root_resolved,
            paths.resolve_real(path).relative_to(root_resolved).as_posix(),
            run_id=run_id,
            created_at=entry["time"],
        )


def _verify(source, target, expected_sha256, expected_size):
    """What the filesystem says, not what the call returned."""
    if not Path(target).is_file():
        return "the move reported success but no file is there"

    stat = os.stat(str(target))
    if expected_size is not None and stat.st_size != expected_size:
        return (
            f"the target is {stat.st_size} bytes, the source was {expected_size}"
        )

    actual = sha256_of_file(target)
    if expected_sha256 is not None and actual != expected_sha256:
        return "the target does not hash to the same value as the source did"

    if Path(source).exists():
        return "the source is still there, so this was a copy and not a move"

    return None


def _journal_outcome(
    conn, run_id, operation, event, *, actor, source, target, reason, guard_id,
    file_hash, approval_id, note, file_id,
):
    journal.append(
        conn,
        run_id,
        actor=actor,
        event=f"{operation}_{event}",
        path_before=source,
        path_after=None if target is None else str(target),
        file_hash=file_hash,
        approval_id=approval_id,
        rule_or_guard_id=guard_id,
        input_=file_id,
        output_=reason if note is None else f"{reason}: {note}",
    )


def _refused(
    conn, run_id, operation, source, target, reason, *, approval_id,
    guard_id=paths.GUARD_ID, actor="guard", note=None, file_id=None,
):
    _journal_outcome(
        conn, run_id, operation, "refused", actor=actor, source=source,
        target=target, reason=reason, guard_id=guard_id, file_hash=None,
        approval_id=approval_id, note=note, file_id=file_id,
    )
    return Result(
        status=REFUSED,
        operation=operation,
        path_before=str(source),
        path_after=None if target is None else str(target),
        reason=reason,
        guard_id=guard_id,
        note=note,
    )


def _skipped(
    conn, run_id, operation, source, target, reason, *, approval_id,
    guard_id=None, actor="executor", file_hash=None, note=None, file_id=None,
):
    _journal_outcome(
        conn, run_id, operation, "skipped", actor=actor, source=source,
        target=target, reason=reason, guard_id=guard_id, file_hash=file_hash,
        approval_id=approval_id, note=note, file_id=file_id,
    )
    return Result(
        status=SKIPPED,
        operation=operation,
        path_before=str(source),
        path_after=None if target is None else str(target),
        reason=reason,
        guard_id=guard_id,
        note=note,
    )


def _failed(
    conn, run_id, operation, source, target, problem, *, approval_id, file_hash,
    file_id=None,
):
    _journal_outcome(
        conn, run_id, operation, "failed", actor="executor", source=source,
        target=target, reason=problem, guard_id=None, file_hash=file_hash,
        approval_id=approval_id, note=None, file_id=file_id,
    )
    return Result(
        status=FAILED,
        operation=operation,
        path_before=str(source),
        path_after=str(target),
        reason=problem,
    )


def apply_operation(
    conn,
    run_id,
    root,
    source,
    target,
    *,
    operation,
    approval_id,
    expected_sha256=None,
    expected_size=None,
    record_quarantine=False,
    file_id=None,
):
    """One file, through the whole sequence in this module's docstring."""
    source = Path(source)
    requested = Path(target)

    reason = paths.check_source(root, source)
    if reason is not None:
        return _refused(
            conn, run_id, operation, source, requested, reason,
            approval_id=approval_id, note="source", file_id=file_id,
        )

    reason = paths.check_target(root, requested)
    if reason is not None:
        return _refused(
            conn, run_id, operation, source, requested, reason,
            approval_id=approval_id, note="target", file_id=file_id,
        )

    if not source.exists():
        return _skipped(
            conn, run_id, operation, source, requested, MISSING,
            approval_id=approval_id, file_id=file_id,
        )
    if not source.is_file():
        return _skipped(
            conn, run_id, operation, source, requested, NOT_A_FILE,
            approval_id=approval_id,
            note="D13: sub-folders are never entered and never moved",
            file_id=file_id,
        )

    if not same_volume(source, requested):
        return _refused(
            conn, run_id, operation, source, requested, CROSS_DRIVE,
            approval_id=approval_id, guard_id="executor.cross-drive",
            actor="executor",
            note="a cross-volume move would have to be a copy, and tidying up"
            " afterwards would need a delete",
            file_id=file_id,
        )

    actual_sha256 = sha256_of_file(source)
    actual_size = os.stat(str(source)).st_size

    if expected_sha256 is not None and actual_sha256 != expected_sha256:
        return _skipped(
            conn, run_id, operation, source, requested, "changed-since-planning",
            approval_id=approval_id, guard_id="G9", actor="guard",
            file_hash=actual_sha256,
            note="the file has changed since the plan was approved",
            file_id=file_id,
        )

    final, numbered = next_free_target(requested)
    if numbered:
        reason = paths.check_target(root, final)
        if reason is not None:
            return _refused(
                conn, run_id, operation, source, final, reason,
                approval_id=approval_id,
                note="the name G10 chose to avoid a clash",
                file_id=file_id,
            )

    journal.append(
        conn,
        run_id,
        actor="executor",
        event=f"{operation}_intent",
        path_before=source,
        path_after=final,
        file_hash=actual_sha256,
        approval_id=approval_id,
        rule_or_guard_id="G10" if numbered else None,
        input_=file_id,
        output_="numbered by G10 to avoid a clash" if numbered else None,
    )

    _ensure_folder(conn, run_id, root, final.parent, approval_id)

    try:
        _rename(source, final)
        fault.after_rename()
    except PermissionError:
        return _skipped(
            conn, run_id, operation, source, final, LOCKED,
            approval_id=approval_id, file_hash=actual_sha256,
            note="docs/03: a locked file is skipped and listed",
            file_id=file_id,
        )
    except OSError as error:
        return _failed(
            conn, run_id, operation, source, final,
            f"{type(error).__name__}: {error}",
            approval_id=approval_id, file_hash=actual_sha256, file_id=file_id,
        )

    problem = _verify(source, final, actual_sha256, actual_size)
    if problem is not None:
        return _failed(
            conn, run_id, operation, source, final, problem,
            approval_id=approval_id, file_hash=actual_sha256, file_id=file_id,
        )

    entry = journal.append(
        conn,
        run_id,
        actor="executor",
        event=f"{operation}_done",
        path_before=source,
        path_after=final,
        file_hash=actual_sha256,
        approval_id=approval_id,
        rule_or_guard_id="G10" if numbered else None,
        input_=file_id,
    )

    if record_quarantine:
        # The journal entry's own time, not a fresh one (D18). The index is an
        # index: it must say exactly what the entry it describes says, so the
        # two can be compared rather than merely assumed to agree.
        store.record_quarantine(
            conn,
            run_id,
            original_path=source,
            quarantined_path=final,
            sha256=actual_sha256,
            entered_at=entry["time"],
        )

    return Result(
        status=DONE,
        operation=operation,
        path_before=str(source),
        path_after=str(final),
        note="numbered by G10" if numbered else None,
    )


def move(conn, run_id, root, source, target, *, approval_id, **kwargs):
    return apply_operation(
        conn, run_id, root, source, target,
        operation=MOVE, approval_id=approval_id, **kwargs,
    )


def quarantine(conn, run_id, root, source, *, approval_id, **kwargs):
    """A move into `<root>/_Quarantine`, and the date it entered recorded."""
    target = paths.quarantine_dir(root) / Path(source).name
    return apply_operation(
        conn, run_id, root, source, target,
        operation=QUARANTINE, approval_id=approval_id,
        record_quarantine=True, **kwargs,
    )


def restore(conn, run_id, root, source, target, *, approval_id, **kwargs):
    """A move back. Same gate, same verification: undo gets no shortcut."""
    return apply_operation(
        conn, run_id, root, source, target,
        operation=RESTORE, approval_id=approval_id, **kwargs,
    )
