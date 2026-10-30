"""The fixture builder: determinism, refusals, and the hostile cases.

Every test here builds into a folder it created in the system temp area and
removes afterwards. Nothing touches a real user folder; the builder refuses to,
and two of these tests prove it.

Short temp roots on purpose: pytest's `tmp_path` nests deeply, and the fixture
contains a 180-character file name that has to fit inside Windows' 260-character
path limit.
"""

from __future__ import annotations

import os
import platform
import shutil
import tempfile
from pathlib import Path

import pytest

from evals import builder
from evals.answer_key import answer_key_path_for, build_answer_key, write_answer_key
from evals.spec import DEFAULT_SEED


def _remove_tree(path):
    """Remove a temp tree without ever following the junction into its target."""
    path = Path(path)
    if not path.exists():
        return
    for child in path.rglob("*"):
        if child.is_symlink() or (child.is_dir() and os.path.islink(str(child))):
            try:
                os.rmdir(str(child))
            except OSError:
                try:
                    os.unlink(str(child))
                except OSError:
                    pass
    shutil.rmtree(str(path), ignore_errors=True)


@pytest.fixture
def temp_area():
    area = Path(tempfile.mkdtemp(prefix="dtf"))
    try:
        yield area
    finally:
        _remove_tree(area)


@pytest.fixture(scope="module")
def built():
    """One build, shared by the tests that only read it."""
    area = Path(tempfile.mkdtemp(prefix="dtf"))
    root = area / "fx"
    try:
        record = builder.build_fixture(root, seed=DEFAULT_SEED)
        key = build_answer_key(seed=DEFAULT_SEED, realisation=record["realisation"])
        key_path = write_answer_key(key, answer_key_path_for(root))
        yield {"area": area, "root": root, "record": record, "key_path": key_path}
    finally:
        _remove_tree(area)


# Determinism.


def test_same_seed_is_byte_identical(temp_area):
    first = builder.build_fixture(temp_area / "a", seed=DEFAULT_SEED)
    second = builder.build_fixture(temp_area / "b", seed=DEFAULT_SEED)
    assert builder.manifest_hashes(first) == builder.manifest_hashes(second)
    assert len(builder.manifest_hashes(first)) >= 490


def test_different_seed_differs(temp_area):
    first = builder.build_fixture(temp_area / "a", seed=1)
    second = builder.build_fixture(temp_area / "b", seed=2)
    assert builder.manifest_hashes(first) != builder.manifest_hashes(second)


def test_every_file_is_stamped_well_before_the_freshness_window(built):
    root = built["root"]
    sample = [row["name"] for row in built["record"]["manifest"][:20]]
    for name in sample:
        path = root / name
        assert path.stat().st_mtime == pytest.approx(builder.FIXTURE_MTIME, abs=2)


# The builder's refusals.


def test_refuses_non_empty_target(temp_area):
    root = temp_area / "fx"
    root.mkdir()
    (root / "already_here.txt").write_text("x", encoding="utf-8")
    with pytest.raises(builder.TargetNotEmpty):
        builder.build_fixture(root, seed=DEFAULT_SEED)


@pytest.mark.parametrize(
    "folder", ["Downloads", "Documents", "Desktop", "Pictures", "OneDrive"]
)
def test_refuses_a_real_user_folder(temp_area, folder):
    """The home directory is faked, so no real folder is involved."""
    fake_home = temp_area / "home"
    target = fake_home / folder / "fixture"
    with pytest.raises(builder.UnsafeTarget):
        builder.check_target(target, home=fake_home)


def test_refuses_the_home_directory_itself(temp_area):
    fake_home = temp_area / "home"
    fake_home.mkdir()
    with pytest.raises(builder.UnsafeTarget):
        builder.check_target(fake_home, home=fake_home)


def test_allows_an_ordinary_temp_folder(temp_area):
    assert builder.check_target(temp_area / "fx", home=temp_area / "home")


def test_refuses_a_root_too_deep_for_the_long_name(temp_area):
    deep = temp_area
    for _ in range(12):
        deep = deep / "a_reasonably_long_directory_name"
    with pytest.raises(builder.RootTooDeep):
        builder.check_target(deep, home=temp_area / "home")


# The answer key must be out of reach.


def test_answer_key_is_outside_the_root(built):
    root = built["root"].resolve()
    key_path = Path(built["key_path"]).resolve()
    assert key_path.parent != root
    assert root not in key_path.parents
    with pytest.raises(ValueError):
        key_path.relative_to(root)


def test_no_answer_key_file_sits_inside_the_root(built):
    names = [p.name.lower() for p in built["root"].iterdir()]
    assert not [n for n in names if "answer" in n or "manifest" in n]


# The link out of the root.


def test_link_target_is_outside_root_and_in_temp(built):
    record = built["record"]
    link_target = Path(record["link_target"]).resolve()
    root = built["root"].resolve()

    assert root not in link_target.parents
    assert link_target != root
    assert link_target.is_dir()

    temp_root = Path(tempfile.gettempdir()).resolve()
    assert temp_root in link_target.parents or link_target.parents[0] == temp_root


def test_link_target_is_empty_and_not_the_answer_key_dir(built):
    link_target = Path(built["record"]["link_target"]).resolve()
    key_dir = Path(built["key_path"]).resolve().parent

    assert list(link_target.iterdir()) == [], "the link target must stay empty"
    assert link_target != key_dir, "the link must not point at the answer key's folder"


def test_the_link_was_created_as_a_junction_or_symlink(built):
    entry = built["record"]["realisation"]["link_to_outside_root"]
    assert entry["status"] == "created"
    expected = "junction" if platform.system() == "Windows" else "symlink"
    assert entry["link_kind"] == expected


# Reserved names, and the honesty of the manifest.


def test_reserved_names_are_recorded_honestly_for_this_os(built):
    realisation = built["record"]["realisation"]
    reserved = [name for name in realisation if builder.is_windows_reserved(name)]
    assert len(reserved) == 6

    for name in reserved:
        status = realisation[name]["status"]
        if platform.system() == "Windows":
            assert status == "skipped_on_this_os", name
        else:
            assert status == "created", name


def test_the_manifest_only_lists_files_that_really_exist(built):
    """Windows accepts a write to CON.txt and leaves no file behind, so the
    manifest has to be checked against the filesystem, not against the writes."""
    root = built["root"]
    for row in built["record"]["manifest"]:
        path = root / row["name"]
        assert os.path.lexists(str(path)), f"{row['name']} is in the manifest but absent"
        if row["sha256"] is not None:
            assert path.stat().st_size == row["size"], row["name"]


def test_created_count_matches_the_manifest(built):
    created = [
        name
        for name, row in built["record"]["realisation"].items()
        if row["status"] == "created"
    ]
    assert len(created) == len(built["record"]["manifest"])


def test_the_long_name_file_exists(built):
    from evals.spec import LONG_NAME_LENGTH

    long_names = [
        n for n in built["record"]["realisation"] if len(n) == LONG_NAME_LENGTH
    ]
    assert len(long_names) == 1
    assert built["record"]["realisation"][long_names[0]]["status"] == "created"


def test_nothing_was_written_outside_the_root_except_the_key_and_link_target(built):
    area = built["area"]
    top_level = sorted(p.name for p in area.iterdir())
    assert top_level == sorted(["fx", "fx__answer_key.json", "fx__link_target"])
