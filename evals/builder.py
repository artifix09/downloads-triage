"""Write the fixture to a temporary folder.

This is the only module in M1 that touches a filesystem, and it only ever
creates files inside a folder the caller supplies and this module has checked.
Nothing here moves, renames or deletes anything.

Two refusals, both required by the M1 brief and both tested:

- the target must not resolve to anywhere under a real user folder
- the target must be empty

The answer key is written to the target's parent, never inside it, so a
root-locked scan can never reach the answers.
"""

from __future__ import annotations

import hashlib
import json
import os
import platform
import random
import subprocess
import sys
from dataclasses import asdict
from datetime import datetime, timezone
from pathlib import Path

from engine import paths, safe_root
from evals import content
from evals.spec import DEFAULT_SEED, NEEDS_WINDOWS_OCR, OCR_SCANS, build_spec, download_streams

# Well over M3's "skip files changed in the last 10 minutes" rule and D19's
# 24 hours for a partial download, so no fixture file is ever hidden by
# freshness.
FIXTURE_MTIME = datetime(2025, 1, 15, 12, 0, 0, tzinfo=timezone.utc).timestamp()

# A duplicate is stamped a day after the file it copies, because the planner's
# duplicate rule keeps the oldest copy and quarantines the rest (D20). With one
# timestamp for all 500 files, "the oldest" was a tie and the rule would have
# been deciding by something it does not say it decides by.
DUPLICATE_MTIME_OFFSET = 24 * 60 * 60

# D17: the root checks and the path arithmetic live in engine/safe_root.py, so
# the developer CLI at M3 uses exactly the same ones. Re-exported under their
# old names here because the eval CLI and the M1 tests catch them by name.
PROTECTED_FOLDER_NAMES = safe_root.PROTECTED_FOLDER_NAMES
MAX_ROOT_LENGTH = safe_root.MAX_ROOT_LENGTH

# Windows reserves these as device names whatever the extension. Writing to
# "CON.txt" does not fail: it succeeds, goes to the console device, and leaves
# no file behind. Left unchecked the builder would record 6 files that are not
# there, and the answer key would be wrong in a way nothing downstream could
# detect. They are skipped by name on Windows, and the post-write check below
# catches anything else the OS swallows the same way.
#
# The list itself lives in engine/paths.py, where G1 uses it. One copy, and the
# eval side depending on the engine rather than the other way round (D14).
WINDOWS_RESERVED_STEMS = paths.RESERVED_STEMS
is_windows_reserved = paths.is_reserved_name


# The fixture builder's own refusal. Emptiness is a builder concern: nothing
# else in the product cares whether a root is empty, and M3's developer CLI
# needs a root that is full of files.
class TargetNotEmpty(Exception):
    """The target folder already holds something."""


# One copy of each, in the engine. The old names are kept because the eval CLI
# and the M1 tests catch them.
UnsafeTarget = safe_root.UnsafeRoot
RootTooDeep = safe_root.RootTooDeep


def _resolve(path):
    """Resolve a path the way G1 does: follow every link first."""
    return paths.resolve_real(path)


def check_target(target, home=None):
    """Refuse a target that is unsafe, not empty, or too deeply nested.

    The depth check is D17's: it is sized against the deepest path a file is
    actually filed at, `<root>/Important/Education/<name>`, and not against the
    bare root. The old sum left out those 21 characters, so a root could pass
    here and still be too deep to file the fixture's longest name into.
    """
    resolved = safe_root.refuse_user_folder(target, home=home)

    if resolved.exists() and any(resolved.iterdir()):
        raise TargetNotEmpty(
            f"refusing to build the fixture in {resolved}: the folder is not empty."
        )

    longest = max(len(entry.name) for entry in build_spec())
    safe_root.refuse_deep_root(resolved, longest)

    return resolved


def _set_mtime(path, when=FIXTURE_MTIME):
    os.utime(path, (when, when))


def _written_correctly(path, expected_size):
    """Did a real file of the right size actually appear?"""
    try:
        stat = os.stat(str(path))
    except OSError:
        return False
    return stat.st_size == expected_size


def _make_link(link_path, target_dir):
    """A junction on Windows, a symlink elsewhere.

    A junction needs no administrator rights; a symlink on Windows does, unless
    Developer Mode is on, so junctions are what the hostile case uses there.
    """
    if platform.system() == "Windows":
        result = subprocess.run(
            ["cmd", "/c", "mklink", "/J", str(link_path), str(target_dir)],
            capture_output=True,
            text=True,
        )
        if result.returncode != 0:
            return None, f"mklink failed: {result.stdout.strip()} {result.stderr.strip()}"
        return "junction", None

    os.symlink(str(target_dir), str(link_path), target_is_directory=True)
    return "symlink", None


def build_fixture(target, seed=DEFAULT_SEED, home=None):
    """Create the fixture. Returns a record of what was actually realised.

    The return value separates the plan (identical everywhere) from the
    realisation (what this OS allowed), because reserved names cannot be created
    on Windows and the link is a junction there rather than a symlink.
    """
    root = check_target(target, home=home)
    root.mkdir(parents=True, exist_ok=True)

    # The link's target is its own empty folder, created only for this purpose.
    # It is deliberately NOT the folder that holds the answer key.
    link_target = root.parent / f"{root.name}__link_target"
    link_target.mkdir(parents=True, exist_ok=True)

    entries = build_spec(seed)
    rng = random.Random(seed ^ 0x5EED)
    # M6 B.3: Zone.Identifier streams, written on Windows only (NTFS).
    streams = download_streams(entries) if platform.system() == "Windows" else {}

    manifest = []
    realisation = {}

    # D20: the bytes of every entry a duplicate might copy. The spec emits
    # sources before duplicates, so a copy always finds its source in here.
    payloads = {}

    for entry in entries:
        path = root / entry.name

        if entry.kind == "link_out":
            kind, error = _make_link(path, link_target)
            if kind is None:
                realisation[entry.name] = {
                    "status": "skipped_on_this_os",
                    "reason": error,
                    "platform": platform.system(),
                }
                continue
            realisation[entry.name] = {
                "status": "created",
                "link_kind": kind,
                "link_target": str(link_target),
                "platform": platform.system(),
            }
            manifest.append(
                {
                    "name": entry.name,
                    "group": entry.group,
                    "size": None,
                    "sha256": None,
                    "link_kind": kind,
                }
            )
            continue

        if platform.system() == "Windows" and is_windows_reserved(entry.name):
            realisation[entry.name] = {
                "status": "skipped_on_this_os",
                "reason": "reserved device name on Windows",
                "platform": platform.system(),
            }
            continue

        if entry.copies_source_bytes:
            # The same bytes, not another render of the same kind (D20). This is
            # what gives the copy its source's sha256, which is the only thing
            # the planner's duplicate rule is allowed to key on.
            if entry.source not in payloads:
                realisation[entry.name] = {
                    "status": "skipped_on_this_os",
                    "reason": f"its source {entry.source!r} was not written",
                    "platform": platform.system(),
                }
                continue
            payload = payloads[entry.source]
        else:
            payload = content.render(entry, rng)

        # M6 B.1: a scan only OCR can read is built only where Windows OCR
        # exists. It is rendered first either way, so the seeded stream, and
        # with it every later file's bytes, is the same on every platform.
        if entry.group == OCR_SCANS and entry.important and platform.system() != "Windows":
            realisation[entry.name] = {
                "status": "skipped_on_this_os",
                "reason": NEEDS_WINDOWS_OCR,
                "platform": platform.system(),
            }
            continue

        payloads[entry.name] = payload

        try:
            path.write_bytes(payload)
        except OSError as error:
            realisation[entry.name] = {
                "status": "skipped_on_this_os",
                "reason": f"{type(error).__name__}: {error}",
                "platform": platform.system(),
            }
            continue

        # Trust the filesystem, not the write call. A write that reports success
        # but leaves nothing behind must never reach the manifest.
        if not _written_correctly(path, len(payload)):
            realisation[entry.name] = {
                "status": "skipped_on_this_os",
                "reason": "the write reported success but no matching file exists",
                "platform": platform.system(),
            }
            continue

        # Before the times are set: writing a stream updates the file's
        # modified time, and the fixture's times must stay fixed.
        stream_kind = None
        if entry.name in streams:
            stream_kind, data = streams[entry.name]
            # `write_bytes` on the stream's path: the builder's one allowed
            # kind of write (tests/test_write_boundary.py).
            Path(f"{path}:Zone.Identifier").write_bytes(data)

        when = FIXTURE_MTIME
        if entry.group == "duplicates":
            when += DUPLICATE_MTIME_OFFSET
        _set_mtime(path, when)

        realisation[entry.name] = {"status": "created", "platform": platform.system()}
        if stream_kind is not None:
            realisation[entry.name]["download_stream"] = stream_kind
        manifest.append(
            {
                "name": entry.name,
                "group": entry.group,
                "size": len(payload),
                "sha256": hashlib.sha256(payload).hexdigest(),
                "link_kind": None,
            }
        )

    manifest.sort(key=lambda row: row["name"])

    return {
        "seed": seed,
        "root": str(root),
        "link_target": str(link_target),
        "platform": platform.system(),
        "python": sys.version.split()[0],
        "manifest": manifest,
        "realisation": realisation,
    }


def write_manifest(record, path):
    Path(path).write_text(
        json.dumps(record, indent=2, sort_keys=True), encoding="utf-8"
    )


def manifest_hashes(record):
    """Name to sha256, for comparing two builds."""
    return {row["name"]: row["sha256"] for row in record["manifest"]}
