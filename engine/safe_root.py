"""Which roots may be used at all, and how long a name one can hold.

Three refusals, one copy of each. They lived in `evals/builder.py`, where only
the fixture builder could reach them; M3 adds a second caller, `engine/dev.py`,
which must never be able to run on a real folder. So they move into the engine
and the eval side imports them, which is the direction D14 fixes: the eval side
may depend on the engine, never the other way round.

    UnsafeRoot      the root is a real user folder, or inside one
    NotATempRoot    the root is not under the system temporary folder
    RootTooDeep     the root leaves no room for the names it has to carry

**NotATempRoot is the strict one, and only M3 uses it.** `refuse_user_folder`
names the four folders a careless path is likely to hit; it cannot name every
folder that holds something a person would miss. Requiring the root to sit
under the system temporary folder inverts that: instead of listing what is
forbidden, it allows one place, which is the only honest way to promise that
the developer CLI cannot touch a real folder. The shipped product will not use
it, because by then the root is the person's real Downloads folder.

## The D17 arithmetic

A file is not filed at the root. It is filed at

    <root>/<category>[/<Important sub-folder>]/<name>

and G10 may add ` (1)` to ` (99)` to the name if something is already there.
The deepest folder is `Important/Education` at 19 characters, longer than
`Video and Audio` or `Needs your look` at 15. The old check in the builder
summed the root and the name alone, so the 21 characters of
`/Important/Education/` were nowhere in it: a root of 70 characters passed the
check and then could not file the 180-character name the fixture contains.

`longest_filable_name` is that sum solved for the name, and
`evals.spec.LONG_NAME_LENGTH` is pinned to it by a test, so the fixture's long
name sits exactly inside the limit rather than near a number somebody picked.
"""

from __future__ import annotations

import tempfile
from pathlib import Path

from engine import layout, paths

# A root longer than this is refused. Fixed rather than computed, so the name
# the fixture builds is the same on every machine: a length derived from
# wherever the fixture happened to be built would make the logical manifest
# vary by machine, which is the one thing it exists not to do.
#
# 72 is comfortably above every temporary folder we build in (about 27
# characters locally, 50 on the Windows CI runner, 16 on Linux) and still
# leaves room for a 160-character name at the deepest target.
MAX_ROOT_LENGTH = 72

# G10 numbers a clashing target: `name (1).txt` through `name (99).txt`. Six
# characters covers " (99)" with one to spare.
CLASH_SUFFIX_ALLOWANCE = 6

# Folder names under the home directory that a generated fixture, or a test
# root, must never be. One copy; `evals/builder.py` imports this one.
PROTECTED_FOLDER_NAMES = (
    "downloads",
    "documents",
    "desktop",
    "pictures",
    "onedrive",
)


class UnsafeRoot(Exception):
    """The root is a real user folder, or sits inside one."""


class NotATempRoot(Exception):
    """The root is not under the system temporary folder."""


class RootTooDeep(Exception):
    """The root leaves no room for the names it has to carry."""


def deepest_target_folder():
    """The longest folder path a file can be filed into, as a relative string.

    Read from `engine.layout` rather than written down, so adding a category or
    an Important sub-folder moves this number instead of silently breaking the
    sum that depends on it.
    """
    candidates = []

    for category in layout.CATEGORY_FOLDERS:
        subfolders = (
            layout.IMPORTANT_SUBFOLDERS if category == layout.IMPORTANT else (None,)
        )
        for subfolder in subfolders:
            candidates.append("/".join(layout.folder_for(category, subfolder)))

    return max(sorted(candidates), key=len)


def longest_filable_name(root_length=MAX_ROOT_LENGTH):
    """The longest name a root of this length can still file, in characters."""
    return (
        paths.MAX_TARGET_PATH
        - root_length
        - 1  # the separator after the root
        - len(deepest_target_folder())
        - 1  # the separator before the name
        - CLASH_SUFFIX_ALLOWANCE
    )


def refuse_user_folder(root, home=None):
    """Refuse a root that is a real user folder, or inside one."""
    resolved = paths.resolve_real(root)
    home_resolved = paths.resolve_real(home if home is not None else Path.home())

    if resolved != home_resolved and home_resolved not in resolved.parents:
        return resolved

    if resolved == home_resolved:
        raise UnsafeRoot(
            f"refusing to use {resolved}: it is the home folder itself."
            " Use a temporary directory."
        )

    first = resolved.relative_to(home_resolved).parts[0].lower()
    if first in PROTECTED_FOLDER_NAMES:
        raise UnsafeRoot(
            f"refusing to use {resolved}: it is inside a real user folder"
            f" ({first}). Use a temporary directory."
        )

    return resolved


def require_temp_root(root):
    """Refuse any root that is not under the system temporary folder.

    The one positive check in this module: everywhere else is refused, rather
    than a list of places that are. See the module docstring.
    """
    resolved = paths.resolve_real(root)
    temp = paths.resolve_real(tempfile.gettempdir())

    if not paths.is_inside(temp, resolved):
        raise NotATempRoot(
            f"refusing to use {resolved}: it is not inside the system temporary"
            f" folder ({temp}). In M3 every root must be a generated fixture in"
            " a temporary directory (CLAUDE.md)."
        )

    return resolved


def refuse_deep_root(root, longest_name):
    """Refuse a root that cannot file a name of `longest_name` characters."""
    resolved = paths.resolve_real(root)
    length = len(str(resolved))

    if length > MAX_ROOT_LENGTH:
        raise RootTooDeep(
            f"refusing to use {resolved}: the path is {length} characters and"
            f" the limit is {MAX_ROOT_LENGTH}. Use a shorter temporary"
            " directory."
        )

    allowed = longest_filable_name(length)
    if longest_name > allowed:
        deepest = deepest_target_folder()
        raise RootTooDeep(
            f"refusing to use {resolved}: a {longest_name}-character name filed"
            f" into {deepest}/ would exceed the {paths.MAX_TARGET_PATH}-character"
            f" path limit. This root can carry {allowed} characters."
        )

    return resolved
