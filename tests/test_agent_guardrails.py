"""The coding agent's own guardrails, from M0 brief item 5.

These check .claude/settings.json, which constrains Claude Code itself, not the
Triage Agent. The engine's guards G1 to G11 are a separate thing, built from M2
onward and tested separately.

Every rule the brief names is listed explicitly below, so deleting any one of
them from the settings file turns exactly one of these tests red.

Each shell command is denied for both the Bash and the PowerShell tool, since
each tool matches rules under its own name, and in both the colon and the space
spelling. The Claude Code docs state the two spellings are equivalent, so the
pairs are deliberate redundancy in a file where a silent non-match is the whole
failure mode.
"""

import json
import subprocess
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parent.parent
SETTINGS_PATH = REPO_ROOT / ".claude" / "settings.json"
PRE_PUSH_HOOK = REPO_ROOT / ".githooks" / "pre-push"

# Delete commands: brief item 5, first bullet. PowerShell resolves ri, rm, del,
# erase, rd and rmdir to Remove-Item, and the docs say aliases are canonicalized
# before matching, but each is listed anyway rather than relied on.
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
    "PowerShell(Remove-Item *)",
    "PowerShell(ri *)",
    "PowerShell(rm *)",
    "PowerShell(del *)",
    "PowerShell(erase *)",
    "PowerShell(rd *)",
    "PowerShell(rmdir *)",
    "PowerShell(git clean *)",
]

# The real user profile folders: brief item 5, second bullet. Denied for both
# reading and writing. CLAUDE.md allows tests to touch only generated fixtures
# in a temporary directory, and these folders are where a person's actual files
# live, including the Downloads folder this product is built to tidy.
#
# On this machine Documents, Desktop and Pictures are redirected into OneDrive
# (HKCU User Shell Folders), so the ~/ forms alone would guard empty paths. Both
# locations are denied: the OneDrive ones because that is where the files are,
# the plain ones because that is where they live on a machine without
# redirection. Downloads is not redirected.
REQUIRED_DENY_USER_FOLDERS = [
    "Read(~/Downloads/**)",
    "Edit(~/Downloads/**)",
    "Read(~/Documents/**)",
    "Edit(~/Documents/**)",
    "Read(~/Desktop/**)",
    "Edit(~/Desktop/**)",
    "Read(~/Pictures/**)",
    "Edit(~/Pictures/**)",
    "Read(~/OneDrive/Documents/**)",
    "Edit(~/OneDrive/Documents/**)",
    "Read(~/OneDrive/Desktop/**)",
    "Edit(~/OneDrive/Desktop/**)",
    "Read(~/OneDrive/Pictures/**)",
    "Edit(~/OneDrive/Pictures/**)",
]

# Force push and pushes to main: brief item 5, third bullet. The coding agent
# opens pull requests and never merges them, so it never writes to main.
# A bare "git push" is denied too, because on main it would push main, which no
# pattern on the arguments can tell apart. The pre-push hook is the backstop.
REQUIRED_DENY_GIT = [
    "Bash(git push)",
    "Bash(git push --force:*)",
    "Bash(git push --force *)",
    "Bash(git push -f:*)",
    "Bash(git push -f *)",
    "Bash(git push --force-with-lease:*)",
    "Bash(git push --no-verify:*)",
    "Bash(git push --no-verify *)",
    "Bash(git push origin main)",
    "Bash(git push origin main:*)",
    "Bash(git push origin main *)",
    "Bash(git push -u origin main)",
    "Bash(git push -u origin main:*)",
    "Bash(git push origin HEAD:main)",
    "Bash(git push origin HEAD:main *)",
    "PowerShell(git push)",
    "PowerShell(git push --force *)",
    "PowerShell(git push -f *)",
    "PowerShell(git push --no-verify *)",
    "PowerShell(git push origin main)",
    "PowerShell(git push origin main *)",
    "PowerShell(git push -u origin main)",
    "PowerShell(git push origin HEAD:main)",
]

REQUIRED_DENY = REQUIRED_DENY_DELETE + REQUIRED_DENY_USER_FOLDERS + REQUIRED_DENY_GIT

# Package installs need approval: brief item 5, fourth bullet. npx is here
# because it fetches and runs a package; Install-Module is the PowerShell one.
REQUIRED_ASK = [
    "Bash(uv add:*)",
    "Bash(uv pip install:*)",
    "Bash(uv tool install:*)",
    "Bash(pip install:*)",
    "Bash(npm install:*)",
    "Bash(npx:*)",
    "Bash(pnpm add:*)",
    "Bash(winget install:*)",
    "PowerShell(uv add *)",
    "PowerShell(uv pip install *)",
    "PowerShell(uv tool install *)",
    "PowerShell(pip install *)",
    "PowerShell(npm install *)",
    "PowerShell(npx *)",
    "PowerShell(pnpm add *)",
    "PowerShell(winget install *)",
    "PowerShell(Install-Module *)",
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


# The pre-push hook: the second layer behind the deny rules. Pattern rules match
# the text of a command, so they can be spelled around; the hook reads the refs
# git is actually about to send.


def test_pre_push_hook_exists():
    assert PRE_PUSH_HOOK.is_file(), f"missing pre-push hook at {PRE_PUSH_HOOK}"


def _run_hook(ref_line):
    return subprocess.run(
        ["sh", str(PRE_PUSH_HOOK)],
        input=ref_line,
        capture_output=True,
        text=True,
    )


def test_pre_push_hook_refuses_main():
    result = _run_hook("refs/heads/main aaa refs/heads/main bbb\n")
    assert result.returncode != 0, "the hook must refuse a push to main"
    assert "refusing to push to main" in result.stderr


def test_pre_push_hook_refuses_main_pushed_from_another_branch():
    """Catches `git push origin HEAD:main` and `git push origin other:main`."""
    result = _run_hook("refs/heads/m0-setup aaa refs/heads/main bbb\n")
    assert result.returncode != 0
    assert "refusing to push to main" in result.stderr


def test_pre_push_hook_allows_a_feature_branch():
    result = _run_hook("refs/heads/m0-setup aaa refs/heads/m0-setup bbb\n")
    assert result.returncode == 0, result.stderr
