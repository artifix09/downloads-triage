"""M9, D71: uninstall restores the quarantine, and nothing else.

The uninstaller runs the packaged engine once with `--restore-quarantine`.
That calls the executor's own undo for every `quarantine_done` entry not yet
undone, on every run on this Downloads folder, newest run first. It is an undo
like any other: G1's path gate, G9's hash check (a file the person changed is
left alone and reported), G10's numbering when the old place is taken. The
tidy-up itself is not undone: a moved file stays where it was filed.
"""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

import pytest

from conftest import sha256_of
from engine import journal, paths, store
from executor import apply, undo

REPO = Path(__file__).resolve().parents[1]

RUN_1 = (
    ("alpha.txt", "move", "Documents", "Documents/alpha.txt"),
    ("beta.txt", "quarantine", "Quarantine", None),
)
RUN_2 = (
    ("gamma.pdf", "move", "Important", "Important/Finance/gamma.pdf"),
    ("delta.tmp", "quarantine", "Quarantine", None),
    ("epsilon.crdownload", "quarantine", "Quarantine", None),
)


def apply_run(conn, root, run_id, lines, started_at):
    store.create_run(conn, run_id, root, started_at=started_at)
    plan_id = f"{run_id}-plan"
    store.create_plan(conn, plan_id, run_id)
    for line_no, (name, action, category, target) in enumerate(lines, start=1):
        store.add_plan_line(
            conn, plan_id, line_no, file_id=name, action=action, category=category,
            reason="for the test", rule_id="test.plan", confidence=0.9,
            source_relpath=name, target_relpath=target,
            expected_sha256=sha256_of(root / name),
            expected_size=(root / name).stat().st_size,
        )
    store.approve_plan(conn, f"{run_id}-approval", plan_id, approved_by="person")
    summary = apply.apply_plan(conn, run_id, plan_id, root)
    assert len(summary["done"]) == len(lines)


@pytest.fixture
def two_runs(data_dir, tiny_root):
    # Runs are stored under the root's real spelling, as the API stores them
    # (EngineContext resolves it once) and as the command line looks them up.
    tiny_root = paths.resolve_real(tiny_root)
    for name in ("delta.tmp", "epsilon.crdownload"):
        (tiny_root / name).write_text(name, encoding="utf-8")
    before = {p.name: sha256_of(p) for p in tiny_root.iterdir() if p.is_file()}
    conn = store.connect(data_dir)
    apply_run(conn, tiny_root, "run-1", RUN_1, "2026-11-28T09:00:00")
    apply_run(conn, tiny_root, "run-2", RUN_2, "2026-11-28T10:00:00")
    try:
        yield {"conn": conn, "root": tiny_root, "before": before}
    finally:
        conn.close()


QUARANTINED = ("beta.txt", "delta.tmp", "epsilon.crdownload")


def test_every_quarantined_file_goes_back_to_the_root(two_runs):
    root = two_runs["root"]
    summary = undo.restore_quarantine(two_runs["conn"], root)
    assert summary["restored"] == 3 and summary["left_alone"] == 0
    for name in QUARANTINED:
        assert sha256_of(root / name) == two_runs["before"][name]
    assert not [p for p in (root / "_Quarantine").rglob("*") if p.is_file()]


def test_the_tidy_up_itself_stays(two_runs):
    root = two_runs["root"]
    undo.restore_quarantine(two_runs["conn"], root)
    assert (root / "Documents" / "alpha.txt").is_file()
    assert (root / "Important" / "Finance" / "gamma.pdf").is_file()
    assert not (root / "alpha.txt").exists() and not (root / "gamma.pdf").exists()


def test_the_newest_run_is_restored_first(two_runs):
    summary = undo.restore_quarantine(two_runs["conn"], two_runs["root"])
    assert summary["runs"] == ["run-2", "run-1"]


def test_a_second_restore_does_nothing(two_runs):
    undo.restore_quarantine(two_runs["conn"], two_runs["root"])
    again = undo.restore_quarantine(two_runs["conn"], two_runs["root"])
    assert again["restored"] == 0 and again["left_alone"] == 0


def test_a_file_the_person_changed_is_left_alone_and_counted(two_runs):
    root = two_runs["root"]
    held = next(p for p in (root / "_Quarantine").rglob("delta.tmp"))
    held.write_text("changed since", encoding="utf-8")
    summary = undo.restore_quarantine(two_runs["conn"], root)
    assert summary["restored"] == 2 and summary["left_alone"] == 1
    assert held.read_text(encoding="utf-8") == "changed since"
    assert not (root / "delta.tmp").exists()


def test_a_quarantine_already_undone_is_not_touched_again(two_runs):
    conn, root = two_runs["conn"], two_runs["root"]
    undo.undo_run(conn, "run-1", root)
    summary = undo.restore_quarantine(conn, root)
    assert summary["restored"] == 2  # run-2's two; run-1's beta.txt is back already
    assert sha256_of(root / "beta.txt") == two_runs["before"]["beta.txt"]


def test_runs_on_another_folder_are_not_touched(two_runs, temp_area):
    other = temp_area / "other-root"
    other.mkdir()
    summary = undo.restore_quarantine(two_runs["conn"], other)
    assert summary == {"restored": 0, "left_alone": 0, "runs": []}
    assert not (two_runs["root"] / "beta.txt").exists()


def test_the_chain_is_intact_after_a_restore(two_runs):
    undo.restore_quarantine(two_runs["conn"], two_runs["root"])
    for run_id in ("run-1", "run-2"):
        assert journal.verify_chain(two_runs["conn"], run_id) == []


def test_the_command_line_restores_and_starts_no_server(two_runs, data_dir):
    root = two_runs["root"]
    two_runs["conn"].close()
    done = subprocess.run(
        [sys.executable, "-m", "engine.api.server", "--dev-root", str(root),
         "--data", str(data_dir), "--restore-quarantine"],
        cwd=REPO, capture_output=True, text=True, timeout=120)
    assert done.returncode == 0, done.stderr
    assert done.stdout.strip() == "restored 3, left alone 0"
    assert "ready" not in done.stdout
    for name in QUARANTINED:
        assert sha256_of(root / name) == two_runs["before"][name]
    two_runs["conn"] = store.connect(data_dir)  # for the fixture's close


def test_the_command_line_names_no_file(two_runs, data_dir):
    root = two_runs["root"]
    held = next(p for p in (root / "_Quarantine").rglob("delta.tmp"))
    held.write_text("changed since", encoding="utf-8")
    two_runs["conn"].close()
    done = subprocess.run(
        [sys.executable, "-m", "engine.api.server", "--dev-root", str(root),
         "--data", str(data_dir), "--restore-quarantine"],
        cwd=REPO, capture_output=True, text=True, timeout=120)
    # 2: done, but a file was left alone; the uninstaller says so (D71).
    assert done.returncode == 2, done.stderr
    assert done.stdout.strip() == "restored 2, left alone 1"
    for name in QUARANTINED + ("alpha.txt", "gamma.pdf"):
        assert name not in done.stdout and name not in done.stderr
    two_runs["conn"] = store.connect(data_dir)
