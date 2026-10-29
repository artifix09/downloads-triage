"""The category folders (docs/01)."""

from __future__ import annotations

import pytest

from engine import layout
from evals.spec import CATEGORIES, IMPORTANT_SUBFOLDERS


def test_every_category_from_docs_01_has_a_folder():
    assert set(layout.CATEGORY_FOLDERS) == set(CATEGORIES)


def test_the_important_subfolders_match_docs_01():
    assert layout.IMPORTANT_SUBFOLDERS == IMPORTANT_SUBFOLDERS


def test_quarantine_files_into_the_underscore_folder():
    assert layout.target_relpath("Quarantine", "junk.tmp") == "_Quarantine/junk.tmp"


def test_a_plain_category_files_into_its_own_name():
    assert layout.target_relpath("Documents", "notes.pdf") == "Documents/notes.pdf"


def test_a_category_with_a_space_keeps_it():
    assert layout.target_relpath("Needs your look", "odd.txt") == "Needs your look/odd.txt"


def test_an_important_file_files_into_its_subfolder():
    assert (
        layout.target_relpath("Important", "cnic.png", subfolder="Identity")
        == "Important/Identity/cnic.png"
    )


def test_an_important_file_may_have_no_subfolder():
    assert layout.target_relpath("Important", "cnic.png") == "Important/cnic.png"


def test_an_unknown_category_is_refused():
    with pytest.raises(ValueError):
        layout.target_relpath("Rubbish", "x.txt")


def test_only_important_takes_a_subfolder():
    with pytest.raises(ValueError):
        layout.target_relpath("Documents", "x.txt", subfolder="Finance")


def test_an_unknown_subfolder_is_refused():
    with pytest.raises(ValueError):
        layout.target_relpath("Important", "x.txt", subfolder="Nonsense")


def test_the_separator_is_a_forward_slash_on_every_platform():
    """The relative path is stored in the plan and compared across two
    operating systems, so it cannot carry a platform's own separator."""
    assert "\\" not in layout.target_relpath("Important", "x.png", subfolder="Finance")
