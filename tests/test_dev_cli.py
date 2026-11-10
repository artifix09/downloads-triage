"""The developer CLI, and the one thing it must never be able to do.

M3's brief: "In M3 it must never be able to run on a real Downloads folder."
That is not a matter of being careful with arguments. Every command here
resolves the root and refuses it unless it sits under the system temporary
folder, and the refusal is the first thing that happens, before the store is
opened or anything is listed.

`engine/safe_root.py` has the two checks and `tests/test_safe_root.py` covers
them directly. What is tested here is that the CLI actually calls them, on
every command, including the ones that take no `--root` argument and read it
back off the run instead — because a run stored last week with a root that is
now somebody's real folder is exactly the case an argument check would miss.

`--yes` exists for these tests. Without it, approving waits for a person.
"""

from __future__ import annotations

import os
import time
from pathlib import Path

import pytest

from engine import dev, store

RUN = "run-1"
PLAN = "plan-1"


@pytest.fixture
def root(temp_area):
    path = temp_area / "root"
    path.mkdir()

    for name, payload in (
        ("notes.pdf", b"%PDF-1.7\nan ordinary document\n"),
        ("holiday.jpg", b"\xff\xd8\xff\xe0 a photo"),
        ("statement.txt", b"ACCOUNT STATEMENT\nIBAN: PK36SCBL0000001123456702\n"),
        ("empty.txt", b""),
        ("Setup.exe", b"MZ\x90\x00 an installer"),
    ):
        path_to = path / name
        path_to.write_bytes(payload)
        old = time.time() - 30 * 24 * 60 * 60
        os.utime(path_to, (old, old))

    return path


def run_cli(*args):
    return dev.main([str(arg) for arg in args])


# The refusal that matters.


def test_a_root_outside_the_temp_area_is_refused(temp_area, capsys):
    outside = Path(__file__).resolve().parent

    code = run_cli("scan", "--data", temp_area / "data", "--root", outside, "--run", RUN)

    assert code != 0
    assert "temporary" in capsys.readouterr().err.lower()


def test_the_repository_itself_is_refused(temp_area, capsys):
    repo = Path(__file__).resolve().parent.parent

    code = run_cli("scan", "--data", temp_area / "data", "--root", repo, "--run", RUN)

    assert code != 0


def test_nothing_is_written_when_the_root_is_refused(temp_area):
    """The refusal comes before the store is opened, so a refused command
    leaves no database behind to suggest it got somewhere."""
    data = temp_area / "data"
    outside = Path(__file__).resolve().parent

    run_cli("scan", "--data", data, "--root", outside, "--run", RUN)

    assert not (data / store.DB_NAME).exists()


# Only the arguments each command actually declares. Passing one it does not
# take would make argparse exit before the root was ever looked at, which would
# have turned these into tests of argparse.
WITH_ROOT = {
    "scan": ["--run", RUN],
    "plan": ["--run", RUN, "--plan", PLAN],
    "apply": ["--run", RUN, "--plan", PLAN],
    "run": ["--run", RUN, "--plan", PLAN, "--yes"],
}

WITHOUT_ROOT = {
    "preview": ["--run", RUN, "--plan", PLAN],
    "approve": ["--run", RUN, "--plan", PLAN, "--yes"],
    "summary": ["--run", RUN, "--plan", PLAN],
    "why": ["--run", RUN, "--plan", PLAN, "--file", "x.txt"],
}


@pytest.mark.parametrize("command", sorted(WITH_ROOT))
def test_every_command_taking_a_root_refuses_a_bad_one(temp_area, command, capsys):
    outside = Path(__file__).resolve().parent

    code = run_cli(
        command, "--data", temp_area / "data", "--root", outside, *WITH_ROOT[command]
    )

    assert code != 0, command
    assert "temporary" in capsys.readouterr().err.lower(), command


@pytest.mark.parametrize("command", sorted(WITHOUT_ROOT))
def test_a_command_with_no_root_argument_still_checks_the_stored_root(
    temp_area, command, capsys
):
    """It reads the root off the run. A run stored earlier, whose root is now a
    real folder, is the case an argument check would miss."""
    data = temp_area / "data"
    conn = store.connect(data)
    store.create_run(conn, RUN, Path(__file__).resolve().parent)
    conn.close()

    code = run_cli(command, "--data", data, *WITHOUT_ROOT[command])

    assert code != 0, command
    assert "temporary" in capsys.readouterr().err.lower(), command


def test_the_commands_covered_above_are_all_of_them():
    """So a new command cannot be added without a root check and go unnoticed."""
    declared = set(WITH_ROOT) | set(WITHOUT_ROOT)
    assert declared == set(dev.COMMANDS)


def test_a_real_user_folder_is_refused_even_if_it_were_in_the_temp_area(
    temp_area, capsys
):
    """The other check: `refuse_user_folder`. Here the home directory is
    pointed at the temp area so the case can be built at all."""
    from engine import safe_root

    with pytest.raises(safe_root.UnsafeRoot):
        safe_root.refuse_user_folder(temp_area / "Downloads", home=temp_area)


# The loop.


def test_scan_then_plan_then_approve_then_apply(temp_area, root, capsys):
    data = temp_area / "data"

    assert run_cli("scan", "--data", data, "--root", root, "--run", RUN) == 0
    assert run_cli(
        "plan", "--data", data, "--root", root, "--run", RUN, "--plan", PLAN
    ) == 0
    assert run_cli("preview", "--data", data, "--run", RUN, "--plan", PLAN) == 0
    assert run_cli(
        "approve", "--data", data, "--run", RUN, "--plan", PLAN, "--yes"
    ) == 0
    assert run_cli(
        "apply", "--data", data, "--root", root, "--run", RUN, "--plan", PLAN
    ) == 0

    assert (root / "Documents" / "notes.pdf").is_file()
    assert (root / "Images" / "holiday.jpg").is_file()
    assert (root / "Important" / "Finance" / "statement.txt").is_file()
    assert (root / "Installers" / "Setup.exe").is_file()
    assert (root / "_Quarantine" / "empty.txt").is_file()


def test_the_whole_loop_in_one_command(temp_area, root):
    data = temp_area / "data"

    code = run_cli(
        "run", "--data", data, "--root", root, "--run", RUN, "--plan", PLAN, "--yes"
    )

    assert code == 0
    assert (root / "Important" / "Finance" / "statement.txt").is_file()


def test_nothing_moves_before_approval(temp_area, root):
    data = temp_area / "data"
    run_cli("scan", "--data", data, "--root", root, "--run", RUN)
    run_cli("plan", "--data", data, "--root", root, "--run", RUN, "--plan", PLAN)

    code = run_cli(
        "apply", "--data", data, "--root", root, "--run", RUN, "--plan", PLAN
    )

    assert code != 0
    assert (root / "notes.pdf").is_file()
    assert not (root / "Documents").exists()


def test_approving_without_yes_does_not_approve(temp_area, root, monkeypatch, capsys):
    """Without --yes it waits for a person. With no one there, it declines."""
    data = temp_area / "data"
    run_cli("scan", "--data", data, "--root", root, "--run", RUN)
    run_cli("plan", "--data", data, "--root", root, "--run", RUN, "--plan", PLAN)

    monkeypatch.setattr("builtins.input", lambda *_: "no")
    code = run_cli("approve", "--data", data, "--run", RUN, "--plan", PLAN)

    assert code != 0

    conn = store.connect(data)
    assert store.approval_for_plan(conn, PLAN) is None
    conn.close()


def test_a_typed_yes_approves(temp_area, root, monkeypatch):
    data = temp_area / "data"
    run_cli("scan", "--data", data, "--root", root, "--run", RUN)
    run_cli("plan", "--data", data, "--root", root, "--run", RUN, "--plan", PLAN)

    monkeypatch.setattr("builtins.input", lambda *_: "yes")
    assert run_cli("approve", "--data", data, "--run", RUN, "--plan", PLAN) == 0

    conn = store.connect(data)
    assert store.approval_for_plan(conn, PLAN) is not None
    conn.close()


# What it prints.


def test_the_preview_explains_every_line(temp_area, root, capsys):
    data = temp_area / "data"
    run_cli("scan", "--data", data, "--root", root, "--run", RUN)
    run_cli("plan", "--data", data, "--root", root, "--run", RUN, "--plan", PLAN)
    capsys.readouterr()

    run_cli("preview", "--data", data, "--run", RUN, "--plan", PLAN)
    out = capsys.readouterr().out

    assert "statement.txt" in out
    assert "Important/Finance" in out
    assert "rules.important.flagged" in out
    assert "finance.account" in out


def test_the_scan_summary_names_the_folders_left_alone(temp_area, root, capsys):
    (root / "holiday photos").mkdir()
    data = temp_area / "data"

    run_cli("scan", "--data", data, "--root", root, "--run", RUN)
    out = capsys.readouterr().out

    assert "holiday photos" in out
    assert "folders left as they are" in out


def test_the_summary_reports_the_run(temp_area, root, capsys):
    data = temp_area / "data"
    run_cli("run", "--data", data, "--root", root, "--run", RUN, "--plan", PLAN, "--yes")
    capsys.readouterr()

    assert run_cli("summary", "--data", data, "--run", RUN, "--plan", PLAN) == 0
    out = capsys.readouterr().out

    assert "flagged" in out.lower()
    assert "journal" in out.lower()


def test_the_journal_is_intact_after_the_whole_loop(temp_area, root):
    from engine import journal

    data = temp_area / "data"
    run_cli("run", "--data", data, "--root", root, "--run", RUN, "--plan", PLAN, "--yes")

    conn = store.connect(data)
    assert journal.verify_chain(conn, RUN) == []
    conn.close()


# G5 stands between the plan and the approval.


def test_a_plan_that_would_quarantine_a_flagged_file_cannot_be_approved(
    temp_area, root, capsys
):
    """Hand-edited after planning, which is the only way to get such a plan:
    the planner does not produce one."""
    data = temp_area / "data"
    run_cli("scan", "--data", data, "--root", root, "--run", RUN)
    run_cli("plan", "--data", data, "--root", root, "--run", RUN, "--plan", PLAN)

    conn = store.connect(data)
    flagged = sorted(store.flagged_scan_ids(conn, RUN))
    assert flagged, "the fixture root has a flagged file"
    conn.execute(
        "UPDATE plan_lines SET action = 'quarantine', category = 'Quarantine'"
        " WHERE plan_id = ? AND file_id = ?",
        (PLAN, flagged[0]),
    )
    conn.commit()
    conn.close()

    code = run_cli("approve", "--data", data, "--run", RUN, "--plan", PLAN, "--yes")

    assert code != 0
    assert "G5" in capsys.readouterr().err

    conn = store.connect(data)
    assert store.approval_for_plan(conn, PLAN) is None
    conn.close()
