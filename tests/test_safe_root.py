"""The root checks, and the D17 arithmetic behind the fixture's long name.

D17: the fixture's long name is sized against the deepest target path, not the
bare root. The builder sized it against the root alone, which is why a root
that passed the builder could still be too deep to file a file into: the 21
characters of `/Important/Education/` were nowhere in the sum.

The test that matters most here is
`test_the_long_name_constant_is_exactly_what_the_arithmetic_allows`. It ties
`evals.spec.LONG_NAME_LENGTH` to the arithmetic rather than to a number
somebody chose, so the constant cannot drift away from the limit it exists to
sit just inside.
"""

from __future__ import annotations

import tempfile
from pathlib import Path

import pytest

from engine import layout, paths, safe_root
from evals.spec import LONG_NAME_LENGTH


# The deepest place a file can be filed into.


def test_the_deepest_target_folder_is_an_important_subfolder():
    assert safe_root.deepest_target_folder() == "Important/Education"


def test_no_category_path_is_longer_than_the_deepest():
    deepest = len(safe_root.deepest_target_folder())

    for category in layout.CATEGORY_FOLDERS:
        subfolders = (
            layout.IMPORTANT_SUBFOLDERS if category == layout.IMPORTANT else (None,)
        )
        for subfolder in subfolders:
            relative = "/".join(layout.folder_for(category, subfolder))
            assert len(relative) <= deepest, relative


def test_the_deepest_target_folder_is_longer_than_the_bare_category():
    """The 21 characters D17 says the old sum left out."""
    assert len(safe_root.deepest_target_folder()) > len("Video and Audio")


# The arithmetic.


def test_the_long_name_constant_is_exactly_what_the_arithmetic_allows():
    assert safe_root.longest_filable_name() == LONG_NAME_LENGTH


def test_the_longest_name_still_fits_from_the_deepest_allowed_root():
    """End to end, in characters: root at the limit, deepest folder, longest
    name, and the number G10 adds on a clash. This is the sum that must hold."""
    root = "r" * safe_root.MAX_ROOT_LENGTH
    name = "n" * LONG_NAME_LENGTH
    clash = f"{name} (99)"

    full = f"{root}/{safe_root.deepest_target_folder()}/{clash}"
    assert len(full) <= paths.MAX_TARGET_PATH


def test_one_character_more_would_not_fit():
    """The constant sits just inside the limit, not comfortably inside it. If
    this starts passing, the margin has grown and the case has stopped being
    the edge case it is here to be."""
    root = "r" * (safe_root.MAX_ROOT_LENGTH + 1)
    name = "n" * (LONG_NAME_LENGTH + 1)
    clash = f"{name} (99)"

    full = f"{root}/{safe_root.deepest_target_folder()}/{clash}"
    assert len(full) > paths.MAX_TARGET_PATH


def test_a_shorter_root_allows_a_longer_name():
    assert safe_root.longest_filable_name(20) > safe_root.longest_filable_name(70)


# Refusing a root that is too deep.


def _root_of_length(temp_area, length):
    """A root whose *resolved* path is exactly `length` characters.

    Measured after resolving, because that is what `refuse_deep_root` measures.
    The two differ: on the Windows CI runner the resolved temporary path is
    three characters longer than the one `mkdtemp` returned, so a root padded
    against the unresolved length came out over the limit and these two tests
    failed there and nowhere else.
    """
    base = paths.resolve_real(temp_area)
    padding = length - len(str(base)) - 1
    assert padding > 0, f"{base} is already too long to build this case in"

    root = base / ("a" * padding)
    assert len(str(paths.resolve_real(root))) == length
    return root


def test_a_root_at_the_limit_is_allowed(temp_area):
    root = _root_of_length(temp_area, safe_root.MAX_ROOT_LENGTH)
    safe_root.refuse_deep_root(root, LONG_NAME_LENGTH)


def test_a_root_one_character_over_the_limit_is_refused(temp_area):
    root = _root_of_length(temp_area, safe_root.MAX_ROOT_LENGTH + 1)

    with pytest.raises(safe_root.RootTooDeep) as refusal:
        safe_root.refuse_deep_root(root, LONG_NAME_LENGTH)

    message = str(refusal.value)
    assert str(safe_root.MAX_ROOT_LENGTH) in message
    assert str(safe_root.MAX_ROOT_LENGTH + 1) in message


def test_a_name_too_long_for_an_allowed_root_is_refused_too(temp_area):
    """The root is fine; the name it was asked to carry is not."""
    with pytest.raises(safe_root.RootTooDeep):
        safe_root.refuse_deep_root(temp_area, paths.MAX_TARGET_PATH)


# Refusing a real user folder.


def test_the_home_folder_itself_is_refused(temp_area):
    home = temp_area / "home"
    home.mkdir()
    with pytest.raises(safe_root.UnsafeRoot):
        safe_root.refuse_user_folder(home, home=home)


@pytest.mark.parametrize("name", sorted(safe_root.PROTECTED_FOLDER_NAMES))
def test_every_protected_folder_under_home_is_refused(temp_area, name):
    home = temp_area / "home"
    home.mkdir()
    with pytest.raises(safe_root.UnsafeRoot):
        safe_root.refuse_user_folder(home / name, home=home)


def test_a_folder_beside_home_is_allowed(temp_area):
    home = temp_area / "home"
    home.mkdir()
    safe_root.refuse_user_folder(temp_area / "fx", home=home)


# Requiring a temp root. This is what keeps engine/dev.py off a real folder.


def test_a_temp_folder_is_a_temp_root(temp_area):
    safe_root.require_temp_root(temp_area / "fx")


def test_the_system_temp_folder_itself_is_a_temp_root():
    safe_root.require_temp_root(Path(tempfile.gettempdir()))


def test_a_folder_outside_the_temp_area_is_refused(tmp_path_factory):
    outside = Path(__file__).resolve().parent

    with pytest.raises(safe_root.NotATempRoot) as refusal:
        safe_root.require_temp_root(outside)

    assert str(outside) in str(refusal.value)


def test_the_repository_itself_is_refused():
    """The clearest case of all: M3's developer CLI must not run here either."""
    with pytest.raises(safe_root.NotATempRoot):
        safe_root.require_temp_root(Path(__file__).resolve().parent.parent)
