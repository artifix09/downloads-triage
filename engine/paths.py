"""G1, the scope lock: one path gate, four reason codes.

Every path the executor touches comes through here first, and every refusal is
journaled under guard id `G1` with the reason code that fired. The codes are
not interchangeable: "this file is outside the folder you gave me" and "this
name cannot exist on Windows" are different facts about a run, and a journal
that blurred them would be harder to read a week later than no journal at all.

    outside-root    the resolved real path is outside the root
    dot-dot         the path as written contains a ".." segment
    reserved-name   the name is a Windows device name (targets only)
    path-too-long   the resolved path is over 259 characters (targets only)

The order is fixed: dot-dot, then outside-root, then reserved-name, then
path-too-long. A path can break two rules at once, and the journal should say
the same thing about it every time.

Two of the rules apply to targets only, and that is deliberate.

**reserved-name** is about what may be created. On Linux a file really can be
called `CON.txt`, and the eval fixture contains six such files; refusing to
read them would be refusing the wrong thing. What must never happen is writing
*to* such a name, because on Windows that write succeeds, goes to the console
device, and leaves nothing behind — the lesson M1 learned the hard way.

**path-too-long** is measured on the full resolved target path, never on the
length of a name. A 180-character name is perfectly legitimate near the top of
a drive and impossible six folders down, so the name alone cannot decide. The
fixture's 180-character file is a real file and must be filed like any other.
"""

from __future__ import annotations

import os
import re
from pathlib import Path

GUARD_ID = "G1"

OUTSIDE_ROOT = "outside-root"
DOT_DOT = "dot-dot"
RESERVED_NAME = "reserved-name"
PATH_TOO_LONG = "path-too-long"

REASON_CODES = (OUTSIDE_ROOT, DOT_DOT, RESERVED_NAME, PATH_TOO_LONG)

# Windows refuses a path of 260 characters or more unless long paths are turned
# on, and they are off by default. 260 counts the terminating null, so 259 is
# the longest usable path.
MAX_TARGET_PATH = 259

# Windows reserves these as device names whatever the extension. This is the
# single copy; evals/builder.py imports it rather than keeping its own.
RESERVED_STEMS = frozenset(
    ["con", "prn", "aux", "nul"]
    + [f"com{digit}" for digit in range(1, 10)]
    + [f"lpt{digit}" for digit in range(1, 10)]
)

QUARANTINE_FOLDER = "_Quarantine"

_SEPARATORS = re.compile(r"[\\/]+")

REFUSAL_MESSAGES = {
    OUTSIDE_ROOT: "the real path is outside the root",
    DOT_DOT: 'the path contains a ".." segment',
    RESERVED_NAME: "the name is a reserved device name on Windows",
    PATH_TOO_LONG: f"the resolved path is over {MAX_TARGET_PATH} characters",
}


def resolve_real(path):
    """The real location, with every link and junction followed.

    `os.path.realpath` follows junctions on Windows, which `Path.resolve` alone
    did not always do on older versions. It works on a path that does not exist
    yet, which is what a target is.
    """
    return Path(os.path.realpath(str(path)))


def quarantine_dir(root):
    return Path(root) / QUARANTINE_FOLDER


def is_reserved_name(name):
    return Path(name).stem.lower() in RESERVED_STEMS


def has_dot_dot(path):
    """Textual, on the path as written, before anything is resolved.

    Resolving collapses `..`, so a check made afterwards would see nothing. It
    is split on both separators because a plan line is text and may arrive
    carrying the other platform's slash.
    """
    return ".." in _SEPARATORS.split(str(path))


def is_inside(root, resolved):
    root_resolved = resolve_real(root)
    return resolved == root_resolved or root_resolved in resolved.parents


def check_source(root, path):
    """The gate for a file being read or moved away. Reason code, or None."""
    if has_dot_dot(path):
        return DOT_DOT
    if not is_inside(root, resolve_real(path)):
        return OUTSIDE_ROOT
    return None


def check_target(root, path):
    """The gate for a path about to be created. Reason code, or None."""
    if has_dot_dot(path):
        return DOT_DOT

    resolved = resolve_real(path)
    if not is_inside(root, resolved):
        return OUTSIDE_ROOT
    if is_reserved_name(resolved.name):
        return RESERVED_NAME
    if len(str(resolved)) > MAX_TARGET_PATH:
        return PATH_TOO_LONG
    return None


def refusal(reason, path):
    """One line for the journal, naming the code and the path it judged."""
    return f"{GUARD_ID} {reason}: {REFUSAL_MESSAGES[reason]} ({path})"
