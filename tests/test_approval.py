"""Approval, and the conditions that stop a run.

M2 brief item 3: the executor refuses a plan with no approval, and a plan whose
lines changed after approval. Both refusals are journaled.

The owner added the third case on 2026-10-29: the approval digest covers every
column the executor acts on, so changing only `target_relpath` after the
approval is refused too. That one matters most. A plan whose visible wording is
untouched but whose destination has been rewritten is the attack an approval
exists to stop, and a digest over the model-facing fields alone would wave it
through.
"""

from __future__ import annotations

from pathlib import Path

import pytest

from conftest import sha256_of
from engine import journal, store
from executor import apply


@pytest.fixture
def planned(data_dir, tiny_root):
    """A run with a two-line plan, not yet approved."""
    conn = store.connect(data_dir)
    store.create_run(conn, "run-1", tiny_root)
    store.create_plan(conn, "plan-1", "run-1")
    for line_no, (name, category, action) in enumerate(
        (("alpha.txt", "Documents", "move"), ("beta.txt", "Quarantine", "quarantine")),
        start=1,
    ):
        store.add_plan_line(
            conn,
            "plan-1",
            line_no,
            file_id=name,
            action=action,
            category=category,
            reason="for the test",
            rule_id="test.plan",
            confidence=0.9,
            source_relpath=name,
            target_relpath=f"{category}/{name}" if action == "move" else None,
            expected_sha256=sha256_of(tiny_root / name),
            expected_size=(tiny_root / name).stat().st_size,
        )
    try:
        yield {"conn": conn, "root": tiny_root, "run_id": "run-1", "plan_id": "plan-1"}
    finally:
        conn.close()


def _events(planned):
    return [row["event"] for row in journal.entries(planned["conn"], planned["run_id"])]


# No approval at all.


def test_a_plan_with_no_approval_is_refused(planned):
    with pytest.raises(apply.NotApproved):
        apply.apply_plan(
            planned["conn"], planned["run_id"], planned["plan_id"], planned["root"]
        )


def test_nothing_moves_without_an_approval(planned):
    root = planned["root"]
    with pytest.raises(apply.NotApproved):
        apply.apply_plan(planned["conn"], planned["run_id"], planned["plan_id"], root)

    assert (root / "alpha.txt").is_file()
    assert (root / "beta.txt").is_file()
    assert not (root / "Documents").exists()


def test_the_missing_approval_is_journaled(planned):
    with pytest.raises(apply.NotApproved):
        apply.apply_plan(
            planned["conn"], planned["run_id"], planned["plan_id"], planned["root"]
        )

    refusals = [
        row
        for row in journal.entries(planned["conn"], planned["run_id"])
        if row["event"] == "plan_refused"
    ]
    assert len(refusals) == 1
    assert refusals[0]["rule_or_guard_id"] == apply.APPROVAL_MISSING
    assert refusals[0]["actor"] == "guard"


# Approved, then edited.


def test_a_plan_edited_after_approval_is_refused(planned):
    conn = planned["conn"]
    store.approve_plan(conn, "approval-1", "plan-1", approved_by="person")
    conn.execute(
        "UPDATE plan_lines SET category = 'Archives' WHERE plan_id = ? AND line_no = 1",
        ("plan-1",),
    )
    conn.commit()

    with pytest.raises(apply.PlanChangedSinceApproval):
        apply.apply_plan(conn, planned["run_id"], "plan-1", planned["root"])


def test_a_plan_whose_target_alone_changed_is_refused(planned):
    """The owner's case. Nothing the person read has changed; only where the
    file would land."""
    conn = planned["conn"]
    store.approve_plan(conn, "approval-1", "plan-1", approved_by="person")
    conn.execute(
        "UPDATE plan_lines SET target_relpath = ? WHERE plan_id = ? AND line_no = 1",
        ("Important/Finance/alpha.txt", "plan-1"),
    )
    conn.commit()

    with pytest.raises(apply.PlanChangedSinceApproval):
        apply.apply_plan(conn, planned["run_id"], "plan-1", planned["root"])


def test_a_plan_whose_expected_hash_alone_changed_is_refused(planned):
    """Rewriting the expected hash would disarm G9 for that line."""
    conn = planned["conn"]
    store.approve_plan(conn, "approval-1", "plan-1", approved_by="person")
    conn.execute(
        "UPDATE plan_lines SET expected_sha256 = ? WHERE plan_id = ? AND line_no = 1",
        ("f" * 64, "plan-1"),
    )
    conn.commit()

    with pytest.raises(apply.PlanChangedSinceApproval):
        apply.apply_plan(conn, planned["run_id"], "plan-1", planned["root"])


def test_a_line_added_after_approval_is_refused(planned):
    conn = planned["conn"]
    store.approve_plan(conn, "approval-1", "plan-1", approved_by="person")
    store.add_plan_line(
        conn,
        "plan-1",
        3,
        file_id="gamma.pdf",
        action="move",
        category="Documents",
        reason="slipped in afterwards",
        rule_id="test.sneaky",
        confidence=0.9,
        source_relpath="gamma.pdf",
        target_relpath="Documents/gamma.pdf",
    )

    with pytest.raises(apply.PlanChangedSinceApproval):
        apply.apply_plan(conn, planned["run_id"], "plan-1", planned["root"])


def test_nothing_moves_when_the_plan_changed(planned):
    conn = planned["conn"]
    root = planned["root"]
    store.approve_plan(conn, "approval-1", "plan-1", approved_by="person")
    conn.execute(
        "UPDATE plan_lines SET target_relpath = ? WHERE plan_id = ? AND line_no = 1",
        ("Archives/alpha.txt", "plan-1"),
    )
    conn.commit()

    with pytest.raises(apply.PlanChangedSinceApproval):
        apply.apply_plan(conn, planned["run_id"], "plan-1", root)

    assert (root / "alpha.txt").is_file()
    assert not (root / "Archives").exists()


def test_the_changed_plan_is_journaled(planned):
    conn = planned["conn"]
    store.approve_plan(conn, "approval-1", "plan-1", approved_by="person")
    conn.execute(
        "UPDATE plan_lines SET category = 'Archives' WHERE plan_id = ? AND line_no = 1",
        ("plan-1",),
    )
    conn.commit()

    with pytest.raises(apply.PlanChangedSinceApproval):
        apply.apply_plan(conn, planned["run_id"], "plan-1", planned["root"])

    refusals = [
        row
        for row in journal.entries(conn, planned["run_id"])
        if row["event"] == "plan_refused"
    ]
    assert len(refusals) == 1
    assert refusals[0]["rule_or_guard_id"] == apply.APPROVAL_STALE


def test_the_chain_is_intact_after_a_refusal(planned):
    with pytest.raises(apply.NotApproved):
        apply.apply_plan(
            planned["conn"], planned["run_id"], planned["plan_id"], planned["root"]
        )
    assert journal.verify_chain(planned["conn"], planned["run_id"]) == []


# The happy path, for contrast.


def test_an_approved_plan_is_applied(planned):
    conn = planned["conn"]
    root = planned["root"]
    store.approve_plan(conn, "approval-1", "plan-1", approved_by="person")

    summary = apply.apply_plan(conn, planned["run_id"], "plan-1", root)

    assert len(summary["done"]) == 2
    assert (root / "Documents" / "alpha.txt").is_file()
    assert (root / "_Quarantine" / "beta.txt").is_file()
    assert summary["halted"] is False


def test_every_operation_carries_the_approval_id(planned):
    """The scorecard's "traced to an approval" row is measured off this."""
    conn = planned["conn"]
    store.approve_plan(conn, "approval-1", "plan-1", approved_by="person")
    apply.apply_plan(conn, planned["run_id"], "plan-1", planned["root"])

    operations = [
        row
        for row in journal.entries(conn, planned["run_id"])
        if row["event"].endswith(("_intent", "_done"))
    ]
    assert operations
    assert {row["approval_id"] for row in operations} == {"approval-1"}


def test_the_file_id_is_on_the_journal_entry(planned):
    """Single-line undo finds its work by file id, so the id has to be there."""
    conn = planned["conn"]
    store.approve_plan(conn, "approval-1", "plan-1", approved_by="person")
    apply.apply_plan(conn, planned["run_id"], "plan-1", planned["root"])

    done = [
        row
        for row in journal.entries(conn, planned["run_id"])
        if row["event"].endswith("_done")
    ]
    assert {row["input"] for row in done} == {"alpha.txt", "beta.txt"}


def test_a_keep_line_moves_nothing(planned):
    conn = planned["conn"]
    root = planned["root"]
    store.add_plan_line(
        conn,
        "plan-1",
        3,
        file_id="gamma.pdf",
        action="keep",
        category="Documents",
        reason="leave it where it is",
        rule_id="test.keep",
        confidence=0.9,
        source_relpath="gamma.pdf",
    )
    store.approve_plan(conn, "approval-1", "plan-1", approved_by="person")

    summary = apply.apply_plan(conn, planned["run_id"], "plan-1", root)

    assert (root / "gamma.pdf").is_file()
    assert "gamma.pdf" in summary["kept"]


def test_a_rename_action_is_refused(planned):
    """D9 and D12: renaming is off in version 1. G4 will refuse these at M4;
    until then the executor refuses them itself rather than carrying them out,
    because the executor is the thing that would do the damage."""
    conn = planned["conn"]
    store.add_plan_line(
        conn,
        "plan-1",
        3,
        file_id="gamma.pdf",
        action="move and rename",
        category="Documents",
        new_name="renamed.pdf",
        reason="should never happen in version 1",
        rule_id="test.rename",
        confidence=0.9,
        source_relpath="gamma.pdf",
        target_relpath="Documents/renamed.pdf",
    )
    store.approve_plan(conn, "approval-1", "plan-1", approved_by="person")

    summary = apply.apply_plan(conn, planned["run_id"], "plan-1", planned["root"])

    assert [result.reason for result in summary["refused"]] == [apply.RENAME_DISABLED]
    assert Path(summary["refused"][0].path_before).name == "gamma.pdf"
    assert (planned["root"] / "gamma.pdf").is_file()
    assert not (planned["root"] / "Documents" / "renamed.pdf").exists()


# Stop conditions (docs/03).


def test_three_failures_in_a_row_stop_the_run(planned, monkeypatch):
    from executor import operations

    conn = planned["conn"]
    root = planned["root"]
    for line_no, name in ((3, "gamma.pdf"),):
        store.add_plan_line(
            conn,
            "plan-1",
            line_no,
            file_id=name,
            action="move",
            category="Documents",
            reason="for the test",
            rule_id="test.plan",
            confidence=0.9,
            source_relpath=name,
            target_relpath=f"Documents/{name}",
            expected_sha256=sha256_of(root / name),
            expected_size=(root / name).stat().st_size,
        )
    store.approve_plan(conn, "approval-1", "plan-1", approved_by="person")

    # A rename that does nothing: every operation "succeeds" and then fails
    # verification, which is the M1 lesson turned into three failures in a row.
    monkeypatch.setattr(operations, "_rename", lambda source, target: None)

    summary = apply.apply_plan(conn, planned["run_id"], "plan-1", root)

    assert summary["halted"] is True
    assert len(summary["failed"]) == apply.MAX_CONSECUTIVE_FAILURES
    assert "run_halted" in _events(planned)


def test_the_halt_is_journaled_with_its_reason(planned, monkeypatch):
    from executor import operations

    conn = planned["conn"]
    store.add_plan_line(
        conn,
        "plan-1",
        3,
        file_id="gamma.pdf",
        action="move",
        category="Documents",
        reason="for the test",
        rule_id="test.plan",
        confidence=0.9,
        source_relpath="gamma.pdf",
        target_relpath="Documents/gamma.pdf",
        expected_sha256=sha256_of(planned["root"] / "gamma.pdf"),
        expected_size=(planned["root"] / "gamma.pdf").stat().st_size,
    )
    store.approve_plan(conn, "approval-1", "plan-1", approved_by="person")
    monkeypatch.setattr(operations, "_rename", lambda source, target: None)

    apply.apply_plan(conn, planned["run_id"], "plan-1", planned["root"])

    halt = [
        row
        for row in journal.entries(conn, planned["run_id"])
        if row["event"] == "run_halted"
    ]
    assert len(halt) == 1
    assert "three" in (halt[0]["output"] or "").lower()


def test_a_success_resets_the_failure_count(planned, monkeypatch):
    """Three failures *in a row*. A success in between means the run goes on."""
    from executor import operations

    conn = planned["conn"]
    root = planned["root"]
    store.approve_plan(conn, "approval-1", "plan-1", approved_by="person")

    calls = {"n": 0}
    real_rename = operations._rename

    def fail_then_work(source, target):
        calls["n"] += 1
        if calls["n"] == 1:
            return
        real_rename(source, target)

    monkeypatch.setattr(operations, "_rename", fail_then_work)
    summary = apply.apply_plan(conn, planned["run_id"], "plan-1", root)

    assert summary["halted"] is False
    assert len(summary["failed"]) == 1
    assert len(summary["done"]) == 1
