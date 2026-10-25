"""The suite runs and the four packages from CLAUDE.md import.

M0 builds no features, so this is deliberately the whole of it.
"""

import importlib

import pytest

PACKAGES = ["engine", "tools", "executor", "evals"]


@pytest.mark.parametrize("name", PACKAGES)
def test_package_imports(name):
    assert importlib.import_module(name) is not None
