"""Where a category's files go, from docs/01-product-and-scope.md.

One copy, in the engine, because M3's planner and M2's oracle plan both need
the same answer and two copies would drift. Nothing here touches a filesystem:
it maps a category to a relative path and stops there.

`Quarantine` is the one category whose folder name differs from it. The folder
is `_Quarantine`, which docs/02 fixes, and the leading underscore keeps it
first in a sorted listing and out of the way of a real download.
"""

from __future__ import annotations

from engine.paths import QUARANTINE_FOLDER

IMPORTANT = "Important"

# Every category from docs/01, and the folder each one files into. Nothing else
# exists, and a category that is not in here is a bug rather than an Other.
CATEGORY_FOLDERS = {
    "Important": "Important",
    "Documents": "Documents",
    "Images": "Images",
    "Video and Audio": "Video and Audio",
    "Installers": "Installers",
    "Archives": "Archives",
    "Other": "Other",
    "Needs your look": "Needs your look",
    "Quarantine": QUARANTINE_FOLDER,
}

IMPORTANT_SUBFOLDERS = ("Identity", "Finance", "Education", "Legal", "Medical", "Work")


def folder_for(category, subfolder=None):
    """The relative folder a category files into, as a list of parts."""
    if category not in CATEGORY_FOLDERS:
        raise ValueError(
            f"unknown category {category!r};"
            f" docs/01 allows {', '.join(sorted(CATEGORY_FOLDERS))}"
        )

    parts = [CATEGORY_FOLDERS[category]]

    if subfolder is None:
        return parts
    if category != IMPORTANT:
        raise ValueError(
            f"only {IMPORTANT} has sub-folders; {category!r} was given {subfolder!r}"
        )
    if subfolder not in IMPORTANT_SUBFOLDERS:
        raise ValueError(
            f"unknown {IMPORTANT} sub-folder {subfolder!r};"
            f" docs/01 allows {', '.join(IMPORTANT_SUBFOLDERS)}"
        )

    parts.append(subfolder)
    return parts


def target_relpath(category, name, subfolder=None):
    """The relative path a file ends up at, with forward slashes.

    Forward slashes because this is stored in the plan and compared across two
    operating systems. The executor joins it onto the root itself.
    """
    return "/".join(folder_for(category, subfolder) + [name])
