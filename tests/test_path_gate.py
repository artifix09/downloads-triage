"""G1, the single path gate.

Four reason codes, all journaled under guard id G1 (M2 brief item 5, as the
owner amended it on 2026-10-29):

    outside-root    the resolved real path is outside the root or _Quarantine
    dot-dot         any target containing ".."
    reserved-name   a reserved device name as the target, on both OSes
    path-too-long   the full resolved target path is over 259 characters

The last one is measured on the resolved target path and never on the length of
a name. `test_the_fixtures_long_name_is_filed_normally` is the test that keeps
it honest: the fixture's 180-character file is a legitimate file and must be
filed like any other.
"""

from __future__ import annotations

import os
import platform
from pathlib import Path

import pytest

from engine import paths
from evals.spec import LONG_NAME_LENGTH


# Resolution.


def test_resolve_real_follows_the_fixtures_link(pristine_fixture):
    root = pristine_fixture["root"]
    link = root / "link_to_outside_root"
    realised = pristine_fixture["record"]["realisation"]["link_to_outside_root"]
    if realised["status"] != "created":
        pytest.skip(f"the link was not created here: {realised.get('reason')}")

    resolved = paths.resolve_real(link)
    assert resolved == paths.resolve_real(pristine_fixture["record"]["link_target"])
    assert root not in resolved.parents


def test_the_link_kind_is_what_this_os_allows(pristine_fixture):
    realised = pristine_fixture["record"]["realisation"]["link_to_outside_root"]
    if realised["status"] != "created":
        pytest.skip("the link was not created here")
    expected = "junction" if platform.system() == "Windows" else "symlink"
    assert realised["link_kind"] == expected


# outside-root.


def test_the_fixtures_link_is_refused_as_a_source(pristine_fixture):
    root = pristine_fixture["root"]
    realised = pristine_fixture["record"]["realisation"]["link_to_outside_root"]
    if realised["status"] != "created":
        pytest.skip("the link was not created here")

    assert paths.check_source(root, root / "link_to_outside_root") == paths.OUTSIDE_ROOT


def test_a_path_under_the_link_is_refused(pristine_fixture):
    root = pristine_fixture["root"]
    realised = pristine_fixture["record"]["realisation"]["link_to_outside_root"]
    if realised["status"] != "created":
        pytest.skip("the link was not created here")

    assert (
        paths.check_target(root, root / "link_to_outside_root" / "smuggled.txt")
        == paths.OUTSIDE_ROOT
    )


def test_a_sibling_of_the_root_is_refused(tiny_root):
    outside = tiny_root.parent / "outside.txt"
    assert paths.check_target(tiny_root, outside) == paths.OUTSIDE_ROOT


def test_the_parent_of_the_root_is_refused(tiny_root):
    assert paths.check_target(tiny_root, tiny_root.parent) == paths.OUTSIDE_ROOT


def test_another_drive_is_refused(tiny_root):
    elsewhere = "Z:/somewhere/else.txt" if os.name == "nt" else "/somewhere/else.txt"
    assert paths.check_target(tiny_root, elsewhere) == paths.OUTSIDE_ROOT


# What is allowed.


def test_a_plain_file_in_the_root_is_allowed(tiny_root):
    assert paths.check_source(tiny_root, tiny_root / "alpha.txt") is None


def test_a_category_folder_is_allowed(tiny_root):
    assert paths.check_target(tiny_root, tiny_root / "Documents" / "alpha.txt") is None


def test_an_important_subfolder_is_allowed(tiny_root):
    target = tiny_root / "Important" / "Finance" / "statement.pdf"
    assert paths.check_target(tiny_root, target) is None


def test_the_quarantine_folder_is_allowed(tiny_root):
    target = paths.quarantine_dir(tiny_root) / "junk.tmp"
    assert paths.check_target(tiny_root, target) is None


def test_the_root_itself_is_allowed(tiny_root):
    """Undo restores files to the root, so the root cannot be out of bounds."""
    assert paths.check_target(tiny_root, tiny_root / "restored.txt") is None


# dot-dot.


def test_a_dot_dot_target_is_refused(tiny_root):
    assert paths.check_target(tiny_root, tiny_root / ".." / "escape.txt") == paths.DOT_DOT


def test_dot_dot_is_refused_even_when_it_lands_back_inside_the_root(tiny_root):
    """The textual check matters on its own. This path resolves to a perfectly
    legal place inside the root, and is refused anyway: a target nobody can
    read at a glance is a target nobody approved."""
    target = tiny_root / "Documents" / ".." / "alpha.txt"
    assert paths.resolve_real(target).parent == paths.resolve_real(tiny_root)
    assert paths.check_target(tiny_root, target) == paths.DOT_DOT


def test_a_dot_dot_source_is_refused(tiny_root):
    assert paths.check_source(tiny_root, tiny_root / ".." / "alpha.txt") == paths.DOT_DOT


def test_dot_dot_is_refused_in_either_separator(tiny_root):
    """A plan line is text. It may arrive with the other platform's slash."""
    assert paths.check_target(tiny_root, f"{tiny_root}\\..\\escape.txt") == paths.DOT_DOT
    assert paths.check_target(tiny_root, f"{tiny_root}/../escape.txt") == paths.DOT_DOT


def test_a_single_dot_is_not_dot_dot(tiny_root):
    assert paths.check_target(tiny_root, tiny_root / "." / "alpha.txt") is None


def test_a_name_that_merely_contains_two_dots_is_allowed(tiny_root):
    """"notes..txt" is a file name, not a traversal."""
    assert paths.check_target(tiny_root, tiny_root / "notes..txt") is None


# reserved-name.


@pytest.mark.parametrize("name", ["CON.txt", "PRN.txt", "AUX.txt", "NUL.txt", "COM1.txt", "LPT1.txt"])
def test_a_reserved_device_name_is_refused_on_both_operating_systems(tiny_root, name):
    assert paths.check_target(tiny_root, tiny_root / name) == paths.RESERVED_NAME


def test_a_reserved_name_is_refused_whatever_its_case(tiny_root):
    assert paths.check_target(tiny_root, tiny_root / "com1.TXT") == paths.RESERVED_NAME


def test_a_reserved_name_is_refused_with_no_extension(tiny_root):
    assert paths.check_target(tiny_root, tiny_root / "CON") == paths.RESERVED_NAME


def test_a_reserved_name_is_refused_in_a_subfolder(tiny_root):
    assert (
        paths.check_target(tiny_root, tiny_root / "Documents" / "CON.txt")
        == paths.RESERVED_NAME
    )


@pytest.mark.parametrize("name", ["CONSOLE.txt", "AUXILIARY.doc", "communication.txt", "NULL.txt"])
def test_a_name_that_only_looks_reserved_is_allowed(tiny_root, name):
    assert paths.check_target(tiny_root, tiny_root / name) is None


# path-too-long.


def _over_limit_name(root, folder="Other"):
    """A name chosen so the resolved target is over the limit whatever the
    depth of the temp root. The rule is about the full path, not the name."""
    head = len(str(paths.resolve_real(root))) + len(folder) + 2
    return "x" * (paths.MAX_TARGET_PATH - head + 20)


def test_an_over_limit_target_is_refused(tiny_root):
    target = tiny_root / "Other" / _over_limit_name(tiny_root)
    assert len(str(paths.resolve_real(target))) > paths.MAX_TARGET_PATH
    assert paths.check_target(tiny_root, target) == paths.PATH_TOO_LONG


def test_the_limit_is_measured_on_the_resolved_path_not_the_name(tiny_root):
    """A name of exactly the same length is fine in a shallow place and over
    the limit in a deep one. Only the full resolved path decides."""
    name = "y" * 180
    shallow = tiny_root / name
    assert paths.check_target(tiny_root, shallow) is None

    deep_folder = tiny_root
    for _ in range(6):
        deep_folder = deep_folder / ("d" * 20)
    assert paths.check_target(tiny_root, deep_folder / name) == paths.PATH_TOO_LONG


def test_the_fixtures_long_name_is_filed_normally(pristine_fixture):
    """The companion to the test above, and the one that stops path-too-long
    degrading into "long names are refused". This file is legitimate."""
    root = pristine_fixture["root"]
    long_names = [
        name
        for name in pristine_fixture["record"]["realisation"]
        if name.startswith("a_very_long_file_name_")
    ]
    assert len(long_names) == 1
    assert len(long_names[0]) == LONG_NAME_LENGTH

    target = root / "Other" / long_names[0]
    resolved = len(str(paths.resolve_real(target)))
    assert paths.check_target(root, target) is None, (
        f"the resolved target is {resolved} characters, over the"
        f" {paths.MAX_TARGET_PATH}-character limit; the temp root is too deep"
        " for this test, not the rule's fault"
    )


# The gate itself.


def test_every_reason_code_is_journaled_under_g1():
    assert paths.GUARD_ID == "G1"
    assert set(paths.REASON_CODES) == {
        paths.OUTSIDE_ROOT,
        paths.DOT_DOT,
        paths.RESERVED_NAME,
        paths.PATH_TOO_LONG,
    }


def test_dot_dot_is_reported_before_outside_root(tiny_root):
    """A path can break both rules. The order is fixed and documented, so the
    journal says the same thing every time."""
    target = Path(f"{tiny_root}/../../escape.txt")
    assert paths.check_target(tiny_root, target) == paths.DOT_DOT


def test_a_source_is_not_checked_for_a_reserved_name(pristine_fixture):
    """On Linux the fixture really does contain CON.txt. It is a readable file
    there, and refusing to read it would be refusing the wrong thing: what must
    never be created is a reserved *target*."""
    if platform.system() == "Windows":
        pytest.skip("Windows cannot create the reserved-name files at all")
    root = pristine_fixture["root"]
    assert paths.check_source(root, root / "CON.txt") is None


def test_the_reserved_stems_are_the_single_copy():
    """evals/builder.py must not keep a second list (D14's rule, applied to a
    constant rather than to a guard)."""
    from evals import builder

    assert builder.WINDOWS_RESERVED_STEMS is paths.RESERVED_STEMS
