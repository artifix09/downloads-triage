"""Shared fixtures.

Every root here is created with `tempfile.mkdtemp` and removed afterwards.
Nothing in this file, and nothing that uses it, can reach a real user folder:
the fixture builder refuses one (`evals.builder.check_target`) and the executor
refuses any path that resolves outside the root it was given.

Short temp roots on purpose: pytest's `tmp_path` nests deeply, and the fixture
contains a 180-character file name that has to fit inside Windows'
260-character path limit.

Building the 500-file fixture takes about 25 seconds, so `pristine_fixture` is
session-scoped and shared by every test that only reads it. A test that moves
files asks for `fresh_fixture` instead, and most executor tests need no fixture
at all: `tiny_root` is a handful of files written on the spot.
"""

from __future__ import annotations

import hashlib
import os
import shutil
import tempfile
from pathlib import Path

import pytest

from evals import builder
from evals.answer_key import answer_key_path_for, build_answer_key, write_answer_key
from evals.spec import DEFAULT_SEED


def remove_tree(path):
    """Remove a temp tree without ever following the junction into its target.

    The fixture contains a junction (Windows) or symlink (elsewhere) pointing
    at a folder outside the root. `shutil.rmtree` would walk into it, so every
    link is unhooked first.
    """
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


def sha256_of(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


@pytest.fixture
def temp_area():
    area = Path(tempfile.mkdtemp(prefix="dtf"))
    try:
        yield area
    finally:
        remove_tree(area)


@pytest.fixture
def data_dir(temp_area):
    """The store's folder. Always passed in; nothing defaults to LOCALAPPDATA."""
    path = temp_area / "data"
    path.mkdir()
    return path


@pytest.fixture
def tiny_root(temp_area):
    """A root with a few known files, for the executor tests that need no fixture."""
    root = temp_area / "root"
    root.mkdir()
    for name, text in (
        ("alpha.txt", "alpha"),
        ("beta.txt", "beta"),
        ("gamma.pdf", "gamma"),
    ):
        (root / name).write_text(text, encoding="utf-8")
    return root


def _build(area, seed=DEFAULT_SEED):
    root = area / "fx"
    record = builder.build_fixture(root, seed=seed)
    key = build_answer_key(seed=seed, realisation=record["realisation"])
    key_path = write_answer_key(key, answer_key_path_for(root))
    return {
        "area": area,
        "root": root,
        "record": record,
        "key": key,
        "key_path": key_path,
    }


@pytest.fixture(scope="session")
def pristine_fixture():
    """One build, shared by every test that only reads it."""
    area = Path(tempfile.mkdtemp(prefix="dtf"))
    try:
        yield _build(area)
    finally:
        remove_tree(area)


@pytest.fixture
def fresh_fixture():
    """A build of its own, for a test that moves files about."""
    area = Path(tempfile.mkdtemp(prefix="dtf"))
    try:
        yield _build(area)
    finally:
        remove_tree(area)
