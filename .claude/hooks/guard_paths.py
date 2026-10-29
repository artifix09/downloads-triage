#!/usr/bin/env python3
"""PreToolUse hook for the Bash and PowerShell tools.

Two refusals, both approved in the M1 brief, Part A:

1. Any command whose text names a protected user folder. The deny rules in
   .claude/settings.json bind only the Read and Edit tools, so before this hook
   existed `cat`, `type` and `Get-Content` could still read a person's real
   Downloads, Documents, Desktop or Pictures.
2. Any `git push` while `core.hooksPath` is not `.githooks`, so the pre-push
   backstop in .githooks/pre-push cannot be left silently inactive.

This is still pattern matching on command text, not a sandbox. A path built up
from a variable, or wrapped in `bash -c`, gets past it. It raises the cost of a
careless command; it does not contain a determined one.

`decide()` is pure: it takes the command, the home directory and the hooksPath
value as arguments and touches nothing. That is what lets the tests cover every
spelling with text checks alone, reading no real file and running no git.

Stdlib only, so it runs under whatever Python is on PATH.
"""

import json
import os
import re
import subprocess
import sys

# Folder names under the home directory that must never be reached from a shell.
# Documents, Desktop and Pictures are listed twice because OneDrive redirection
# moves them: on a redirected machine the plain path holds nothing and the
# OneDrive one holds everything, and on an unredirected machine the reverse.
PROTECTED_RELATIVE = (
    "downloads",
    "documents",
    "desktop",
    "pictures",
    "onedrive/documents",
    "onedrive/desktop",
    "onedrive/pictures",
)

# Matched without a home prefix. Only Downloads is distinctive enough for this:
# a bare "documents/" would fire on innocent project folders. See the module
# docstring on what this does and does not cover.
PROTECTED_BARE = ("downloads/",)

REQUIRED_HOOKS_PATH = ".githooks"

_ENV_HOME_SPELLINGS = (
    r"%userprofile%",
    r"\$\{env:userprofile\}",
    r"\$env:userprofile",
    r"\$\{home\}",
    r"\$home",
    r"~",
)


def normalise(command, home):
    """Fold a command's many ways of spelling a path into one.

    Lowercases, turns backslashes into forward slashes, expands the home
    directory spellings, folds the Git Bash `/c/...` form into `c:/...`, and
    collapses repeated slashes so `\\\\?\\C:\\Users` and `C:/Users` end up the same.
    """
    text = command.replace("\\", "/").lower()
    home_normalised = home.replace("\\", "/").lower().rstrip("/")

    for spelling in _ENV_HOME_SPELLINGS:
        text = re.sub(spelling, home_normalised, text)

    # Git Bash spells C:\ as /c/. Fold it to the drive form.
    text = re.sub(r"(?<![a-z0-9])/([a-z])/", r"\1:/", text)
    text = re.sub(r"/{2,}", "/", text)
    return text


def protected_paths(home):
    home_normalised = home.replace("\\", "/").lower().rstrip("/")
    return tuple(f"{home_normalised}/{name}" for name in PROTECTED_RELATIVE)


def decide(command, home, hooks_path):
    """Return None to allow the command, or a reason string to refuse it."""
    text = normalise(command, home)

    for path in protected_paths(home):
        if path in text:
            return (
                f"Refused: this command names {path}, a real user folder. "
                "Tests and tools may only touch generated fixtures in a "
                "temporary directory (CLAUDE.md)."
            )

    for bare in PROTECTED_BARE:
        if bare in text:
            return (
                f"Refused: this command names {bare!r}, a real user folder. "
                "Tests and tools may only touch generated fixtures in a "
                "temporary directory (CLAUDE.md)."
            )

    if "git push" in text and (hooks_path or "").strip() != REQUIRED_HOOKS_PATH:
        return (
            "Refused: core.hooksPath is "
            f"{hooks_path!r}, not {REQUIRED_HOOKS_PATH!r}, so the pre-push hook "
            "that blocks pushes to main is not active. Run: "
            "git config core.hooksPath .githooks"
        )

    return None


def read_hooks_path(cwd):
    try:
        result = subprocess.run(
            ["git", "-C", cwd, "config", "core.hooksPath"],
            capture_output=True,
            text=True,
            timeout=10,
        )
    except (OSError, subprocess.SubprocessError):
        return ""
    return result.stdout.strip()


def main():
    try:
        payload = json.load(sys.stdin)
    except (ValueError, OSError):
        # A payload we cannot read is not a payload we can clear.
        payload = {}

    command = (payload.get("tool_input") or {}).get("command") or ""
    cwd = payload.get("cwd") or os.getcwd()
    home = os.path.expanduser("~")

    reason = decide(command, home, read_hooks_path(cwd))
    if reason is None:
        return 0

    json.dump(
        {
            "hookSpecificOutput": {
                "hookEventName": "PreToolUse",
                "permissionDecision": "deny",
                "permissionDecisionReason": reason,
            }
        },
        sys.stdout,
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
