"""The PreToolUse hook from the M1 brief, Part A.

Every check here is a text check against the pure `decide()` function. Nothing
reads a real file, nothing runs git, and no protected folder is touched, which
is what the brief requires: proving the guard works must not mean exercising the
thing it guards against.

The hook lives in .claude/hooks/, outside the CLAUDE.md layout, because it is
development tooling rather than product, so it is loaded here by path.
"""

import importlib.util
from pathlib import Path

import pytest

HOOK_PATH = Path(__file__).resolve().parent.parent / ".claude" / "hooks" / "guard_paths.py"

_spec = importlib.util.spec_from_file_location("guard_paths", HOOK_PATH)
guard_paths = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(guard_paths)

# A stand-in home directory. Nothing below touches the real one.
HOME = r"C:\Users\testuser"
GOOD_HOOKS = ".githooks"

# Every spelling the brief names, for a read of Downloads.
DOWNLOADS_SPELLINGS = [
    r"cat C:\Users\testuser\Downloads\bank.pdf",
    "cat C:/Users/testuser/Downloads/bank.pdf",
    "cat ~/Downloads/bank.pdf",
    r"cat ~\Downloads\bank.pdf",
    r"type %USERPROFILE%\Downloads\bank.pdf",
    "type %userprofile%/downloads/bank.pdf",
    r"Get-Content $env:USERPROFILE\Downloads\bank.pdf",
    "Get-Content ${env:USERPROFILE}/Downloads/bank.pdf",
    "cat $HOME/Downloads/bank.pdf",
    "cat /c/Users/testuser/Downloads/bank.pdf",
    r"cat C:\USERS\TESTUSER\DOWNLOADS\BANK.PDF",
    r"more C:\Users\testuser\\Downloads\\bank.pdf",
    "ls ~/Downloads",
    "dir %USERPROFILE%\\Downloads",
]

ONEDRIVE_DOCUMENTS_SPELLINGS = [
    r"cat C:\Users\testuser\OneDrive\Documents\tax.pdf",
    "cat C:/Users/testuser/OneDrive/Documents/tax.pdf",
    "cat ~/OneDrive/Documents/tax.pdf",
    r"type %USERPROFILE%\OneDrive\Documents\tax.pdf",
    r"Get-Content $env:USERPROFILE\OneDrive\Documents\tax.pdf",
    "cat /c/Users/testuser/OneDrive/Documents/tax.pdf",
    r"cat C:\USERS\TESTUSER\ONEDRIVE\DOCUMENTS\TAX.PDF",
]

OTHER_PROTECTED = [
    r"cat ~\Desktop\notes.txt",
    "cat ~/Pictures/holiday.jpg",
    "cat ~/Documents/cv.docx",
    "cat ~/OneDrive/Desktop/notes.txt",
    "cat ~/OneDrive/Pictures/holiday.jpg",
]

ALLOWED = [
    "uv run pytest -q",
    "git status",
    "git log --oneline -5",
    "cat README.md",
    "cat docs/03-harness-spec.md",
    "python -m evals.cli build --seed 1 --out /tmp/fixture",
    r"cat C:\WINDOWS\TEMP\claude\scratchpad\throwaway.txt",
    "ls evals/",
    # Distinct from the protected folders despite the lookalike names.
    "cat ./downloaded_notes.txt",
    "cat docs/desktop-app-notes.md",
]


@pytest.mark.parametrize("command", DOWNLOADS_SPELLINGS)
def test_downloads_is_refused_in_every_spelling(command):
    assert guard_paths.decide(command, HOME, GOOD_HOOKS) is not None, command


@pytest.mark.parametrize("command", ONEDRIVE_DOCUMENTS_SPELLINGS)
def test_onedrive_documents_is_refused_in_every_spelling(command):
    assert guard_paths.decide(command, HOME, GOOD_HOOKS) is not None, command


@pytest.mark.parametrize("command", OTHER_PROTECTED)
def test_the_other_protected_folders_are_refused(command):
    assert guard_paths.decide(command, HOME, GOOD_HOOKS) is not None, command


@pytest.mark.parametrize("command", ALLOWED)
def test_ordinary_commands_are_allowed(command):
    assert guard_paths.decide(command, HOME, GOOD_HOOKS) is None, command


def test_the_refusal_says_which_folder():
    reason = guard_paths.decide(r"cat ~\Downloads\x.pdf", HOME, GOOD_HOOKS)
    assert "downloads" in reason.lower()


# Rule 2: git push needs the pre-push hook to be active.


@pytest.mark.parametrize("hooks_path", ["", None, ".git/hooks", "somewhere/else", " "])
def test_push_is_refused_while_hookspath_is_not_set(hooks_path):
    reason = guard_paths.decide("git push origin m1-fixture-eval", HOME, hooks_path)
    assert reason is not None
    assert "core.hooksPath" in reason


def test_push_is_allowed_once_hookspath_is_set():
    assert guard_paths.decide("git push origin m1-fixture-eval", HOME, GOOD_HOOKS) is None


def test_hookspath_is_accepted_with_surrounding_whitespace():
    assert guard_paths.decide("git push origin x", HOME, " .githooks\n") is None


def test_non_push_git_commands_do_not_need_hookspath():
    assert guard_paths.decide("git status", HOME, "") is None
    assert guard_paths.decide("git commit -m x", HOME, "") is None


def test_a_protected_path_is_refused_even_when_hookspath_is_fine():
    assert guard_paths.decide(r"cat ~\Downloads\x", HOME, GOOD_HOOKS) is not None


# normalise() is the part everything else rests on.


def test_normalise_folds_slashes_case_and_home():
    assert (
        guard_paths.normalise(r"CAT ~\Downloads\X.PDF", HOME)
        == "cat c:/users/testuser/downloads/x.pdf"
    )


def test_normalise_folds_the_git_bash_drive_form():
    assert "c:/users/testuser/downloads" in guard_paths.normalise(
        "cat /c/Users/testuser/Downloads/x", HOME
    )


def test_normalise_collapses_the_extended_length_prefix():
    assert "c:/users/testuser/downloads" in guard_paths.normalise(
        r"cat \\?\C:\Users\testuser\Downloads\x", HOME
    )


# A hook that exists but is not wired in guards nothing.

import json  # noqa: E402

SETTINGS = json.loads(
    (Path(__file__).resolve().parent.parent / ".claude" / "settings.json").read_text(
        encoding="utf-8"
    )
)


def _pre_tool_use_hooks():
    return SETTINGS.get("hooks", {}).get("PreToolUse", [])


def test_the_hook_is_wired_into_settings():
    assert _pre_tool_use_hooks(), "PreToolUse is not configured"


def test_the_hook_covers_both_shell_tools():
    matchers = [block.get("matcher", "") for block in _pre_tool_use_hooks()]
    assert any("Bash" in m and "PowerShell" in m for m in matchers), matchers


def test_the_hook_points_at_this_script():
    commands = [
        entry.get("command", "")
        for block in _pre_tool_use_hooks()
        for entry in block.get("hooks", [])
    ]
    assert any("guard_paths.py" in command for command in commands), commands


def test_a_failing_hook_blocks_rather_than_silently_allowing():
    """onFailure defaults to 'continue', which would turn a broken guard into no
    guard at all. For a safety hook the failure has to be the blocking case."""
    entries = [
        entry for block in _pre_tool_use_hooks() for entry in block.get("hooks", [])
    ]
    assert entries
    for entry in entries:
        assert entry.get("onFailure") == "block", entry
