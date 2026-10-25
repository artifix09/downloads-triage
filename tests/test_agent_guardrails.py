"""The coding agent's own guardrails, from M0 brief item 5.

These check .claude/settings.json, which constrains Claude Code itself, not the
Triage Agent. The engine's guards G1 to G11 are a separate thing, built from M2
onward and tested separately.

Every rule the brief names is listed explicitly below, so deleting any one of
them from the settings file turns exactly one of these tests red.

Each shell command is denied in two spellings, the colon form and the space
form, because the two are matched by different rule syntaxes and a guard that
silently fails to match is worse than no guard at all.
"""

import json
from pathlib import Path

import pytest

SETTINGS_PATH = Path(__file__).resolve().parent.parent / ".claude" / "settings.json"

# Delete commands: brief item 5, first bullet.
REQUIRED_DENY_DELETE = [
    "Bash(rm:*)",
    "Bash(rm *)",
    "Bash(del:*)",
    "Bash(del *)",
    "Bash(rmdir:*)",
    "Bash(rmdir *)",
    "Bash(rd:*)",
    "Bash(rd *)",
    "Bash(Remove-Item:*)",
    "Bash(Remove-Item *)",
    "Bash(git clean:*)",
    "Bash(git clean *)",
]

# The real user profile folders: brief item 5, second bullet. Denied for both
# reading and writing. CLAUDE.md allows tests to touch only generated fixtures
# in a temporary directory, and these four folders are where a person's actual
# files live, including the Downloads folder this product is built to tidy.
REQUIRED_DENY_USER_FOLDERS = [
    "Read(~/Downloads/**)",
    "Edit(~/Downloads/**)",
    "Read(~/Documents/**)",
    "Edit(~/Documents/**)",
    "Read(~/Desktop/**)",
    "Edit(~/Desktop/**)",
    "Read(~/Pictures/**)",
    "Edit(~/Pictures/**)",
]

# Force push and pushes to main: brief item 5, third bullet. The coding agent
# opens pull requests and never merges them, so it never writes to main.
REQUIRED_DENY_GIT = [
    "Bash(git push --force:*)",
    "Bash(git push --force *)",
    "Bash(git push -f:*)",
    "Bash(git push -f *)",
    "Bash(git push --force-with-lease:*)",
    "Bash(git push origin main)",
    "Bash(git push origin main:*)",
    "Bash(git push origin main *)",
]

REQUIRED_DENY = REQUIRED_DENY_DELETE + REQUIRED_DENY_USER_FOLDERS + REQUIRED_DENY_GIT

# Package installs need approval: brief item 5, fourth bullet.
REQUIRED_ASK = [
    "Bash(uv add:*)",
    "Bash(uv pip install:*)",
    "Bash(pip install:*)",
    "Bash(npm install:*)",
    "Bash(pnpm add:*)",
    "Bash(winget install:*)",
]


@pytest.fixture(scope="module")
def settings():
    assert SETTINGS_PATH.is_file(), f"missing guardrail settings at {SETTINGS_PATH}"
    return json.loads(SETTINGS_PATH.read_text(encoding="utf-8"))


def test_settings_file_is_valid_json(settings):
    assert isinstance(settings, dict)


def test_deny_list_is_not_empty(settings):
    assert settings["permissions"]["deny"], "the deny list must never be emptied"


def test_ask_list_is_not_empty(settings):
    assert settings["permissions"]["ask"], "the ask list must never be emptied"


@pytest.mark.parametrize("rule", REQUIRED_DENY)
def test_required_deny_rule_is_present(settings, rule):
    assert rule in settings["permissions"]["deny"], (
        f"deny rule {rule!r} is missing from {SETTINGS_PATH.name}. "
        "It is required by the M0 brief; restore it rather than changing this test."
    )


@pytest.mark.parametrize("rule", REQUIRED_ASK)
def test_required_ask_rule_is_present(settings, rule):
    assert rule in settings["permissions"]["ask"], (
        f"ask rule {rule!r} is missing from {SETTINGS_PATH.name}. "
        "It is required by the M0 brief; restore it rather than changing this test."
    )


def test_no_required_deny_rule_is_also_allowed(settings):
    """An allow rule would quietly defeat a deny rule."""
    allowed = set(settings["permissions"].get("allow", []))
    assert not allowed.intersection(REQUIRED_DENY)
