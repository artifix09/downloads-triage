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

from evals import content
from evals.spec import DEFAULT_SEED, build_spec

# Well over the 30 days M3's "skip files changed in the last 10 minutes" rule
# cares about, so no fixture file is ever hidden by freshness.
FIXTURE_MTIME = datetime(2025, 1, 15, 12, 0, 0, tzinfo=timezone.utc).timestamp()

# Windows refuses a path of 260 characters or more unless long paths are turned
# on, and they are off by default. The longest fixture name is 200, so the root
# has to leave room for it.
WINDOWS_MAX_PATH = 260
PATH_SAFETY_MARGIN = 10

PROTECTED_FOLDER_NAMES = (
    "downloads",
    "documents",
    "desktop",
    "pictures",
    "onedrive",
)

# Windows reserves these as device names whatever the extension. Writing to
# "CON.txt" does not fail: it succeeds, goes to the console device, and leaves
# no file behind. Left unchecked the builder would record 6 files that are not
# there, and the answer key would be wrong in a way nothing downstream could
# detect. They are skipped by name on Windows, and the post-write check below
# catches anything else the OS swallows the same way.
WINDOWS_RESERVED_STEMS = frozenset(
    ["con", "prn", "aux", "nul"]
    + [f"com{digit}" for digit in range(1, 10)]
    + [f"lpt{digit}" for digit in range(1, 10)]
)


def is_windows_reserved(name):
    return Path(name).stem.lower() in WINDOWS_RESERVED_STEMS


class UnsafeTarget(Exception):
    """The target folder is somewhere the fixture must never be written."""


class TargetNotEmpty(Exception):
    """The target folder already holds something."""


class RootTooDeep(Exception):
    """The target path leaves no room for the long-name case."""


def _resolve(path):
    """Resolve a path the way G1 will at M2: follow every link first."""
    return Path(os.path.realpath(str(path)))


def check_target(target, home=None):
    """Refuse a target that is unsafe, not empty, or too deeply nested."""
    resolved = _resolve(target)
    home_resolved = _resolve(home if home is not None else Path.home())

    if resolved == home_resolved or home_resolved in resolved.parents:
        relative = resolved.relative_to(home_resolved) if resolved != home_resolved else Path()
        first = relative.parts[0].lower() if relative.parts else ""
        if first in PROTECTED_FOLDER_NAMES or resolved == home_resolved:
            raise UnsafeTarget(
                f"refusing to build the fixture in {resolved}: it is inside a real "
                "user folder. Use a temporary directory."
            )

    if resolved.exists() and any(resolved.iterdir()):
        raise TargetNotEmpty(
            f"refusing to build the fixture in {resolved}: the folder is not empty."
        )

    longest = max(len(entry.name) for entry in build_spec())
    if len(str(resolved)) + 1 + longest + PATH_SAFETY_MARGIN > WINDOWS_MAX_PATH:
        raise RootTooDeep(
            f"the target path {resolved} is too long: with a {longest}-character "
            f"file name it would exceed the {WINDOWS_MAX_PATH}-character limit. "
            "Use a shorter temporary directory."
        )

    return resolved


def _set_mtime(path):
    os.utime(path, (FIXTURE_MTIME, FIXTURE_MTIME))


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

    manifest = []
    realisation = {}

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

        payload = content.render(entry, rng)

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

        _set_mtime(path)
        realisation[entry.name] = {"status": "created", "platform": platform.system()}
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
