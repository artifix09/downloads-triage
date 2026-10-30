"""G5, the important floor, at validation: a flagged file is never quarantined.

The detectors find the important files (`tests/test_detectors.py`). This is the
other half: the rule that makes finding them mean something. Before a plan can
be approved, every line is checked against the flags from this run's scan, and
a line that would put a flagged file in quarantine is refused and journaled.

Tested with hand-written plans, never with the planner's output. The planner is
built so it cannot emit such a line — its flagged rule runs before its junk
rule — so driving G5 from the planner would test nothing and would quietly stop
testing anything at all the day the planner changed. A guard has to be shown
refusing something.

Both spellings are refused. `action="quarantine"` is the obvious one;
`action="move", category="Quarantine"` is the same thing written differently,
and a guard that only read the action would be a guard with a gap in it.
"""

from __future__ import annotations

import pytest

from engine import journal, layout, store
from engine.guards import g5

RUN = "run-1"
PLAN = "plan-1"


@pytest.fixture
def conn(data_dir, tiny_root):
    connection = store.connect(data_dir)
    store.create_run(connection, RUN, tiny_root)
    store.create_plan(connection, PLAN, RUN)

    # Two scanned files, one of them flagged as an identity document.
    for index, name in enumerate(["bank_statement.pdf", "holiday.jpg"], start=1):
        store.record_scan_file(
            connection, RUN, f"scan-{index:04d}", 1,
            name=name, source_relpath=name, size=10,
            extension_type=name.rsplit(".", 1)[1], sniffed_type=None,
            type_conflict=False, created_at=None, modified_at=None,
            sha256="a" * 64,
        )

    store.record_scan_flag(
        connection, RUN, "scan-0001",
        detector_id="finance.account", subfolder="Finance",
        evidence_sha256="b" * 64,
    )

    try:
        yield connection
    finally:
        connection.close()


def add_line(conn, line_no, scan_id, action, category, new_name=None):
    store.add_plan_line(
        conn, PLAN, line_no,
        file_id=scan_id, action=action, category=category, new_name=new_name,
        reason="a hand-written plan, for the guard to refuse",
        rule_id="test.handwritten", confidence=1.0,
        source_relpath=store.scan_file(conn, RUN, scan_id)["name"],
        target_relpath=layout.target_relpath(
            category, store.scan_file(conn, RUN, scan_id)["name"]
        ),
    )


# The refusal.


def test_quarantining_a_flagged_file_is_refused(conn):
    add_line(conn, 1, "scan-0001", "quarantine", "Quarantine")

    refusals = g5.check(conn, RUN, PLAN)

    assert len(refusals) == 1
    assert refusals[0].file_id == "scan-0001"
    assert refusals[0].line_no == 1
    assert "finance.account" in refusals[0].detector_ids


def test_a_move_into_quarantine_is_the_same_thing_and_also_refused(conn):
    """The guard reads the destination, not only the verb."""
    add_line(conn, 1, "scan-0001", "move", "Quarantine")

    refusals = g5.check(conn, RUN, PLAN)

    assert len(refusals) == 1
    assert refusals[0].file_id == "scan-0001"


def test_quarantining_an_unflagged_file_is_allowed(conn):
    add_line(conn, 1, "scan-0002", "quarantine", "Quarantine")
    assert g5.check(conn, RUN, PLAN) == ()


def test_filing_a_flagged_file_as_important_is_allowed(conn):
    add_line(conn, 1, "scan-0001", "move", "Important")
    assert g5.check(conn, RUN, PLAN) == ()


def test_keeping_a_flagged_file_is_allowed(conn):
    add_line(conn, 1, "scan-0001", "keep", "Important")
    assert g5.check(conn, RUN, PLAN) == ()


def test_a_clean_plan_passes(conn):
    add_line(conn, 1, "scan-0001", "move", "Important")
    add_line(conn, 2, "scan-0002", "quarantine", "Quarantine")

    assert g5.check(conn, RUN, PLAN) == ()


def test_only_the_offending_line_is_refused(conn):
    add_line(conn, 1, "scan-0002", "quarantine", "Quarantine")
    add_line(conn, 2, "scan-0001", "quarantine", "Quarantine")
    add_line(conn, 3, "scan-0002", "move", "Images")

    refusals = g5.check(conn, RUN, PLAN)

    assert [refusal.line_no for refusal in refusals] == [2]


def test_every_offending_line_is_refused_not_just_the_first(conn):
    add_line(conn, 1, "scan-0001", "quarantine", "Quarantine")
    add_line(conn, 2, "scan-0001", "move", "Quarantine")

    assert [refusal.line_no for refusal in g5.check(conn, RUN, PLAN)] == [1, 2]


# The journal.


def test_a_refusal_is_journaled_under_g5(conn):
    add_line(conn, 1, "scan-0001", "quarantine", "Quarantine")

    g5.check(conn, RUN, PLAN)

    entries = journal.entries(conn, RUN, event=g5.PLAN_LINE_REFUSED)
    assert len(entries) == 1
    assert entries[0]["rule_or_guard_id"] == "G5"
    assert entries[0]["actor"] == "guard"
    assert entries[0]["input"] == "scan-0001"


def test_the_journal_names_the_detector_and_not_the_match(conn):
    """The reason has to be readable a week later without leaking the number
    that made the file important in the first place."""
    add_line(conn, 1, "scan-0001", "quarantine", "Quarantine")

    g5.check(conn, RUN, PLAN)

    entry = journal.entries(conn, RUN, event=g5.PLAN_LINE_REFUSED)[0]
    assert "finance.account" in entry["output"]
    assert "b" * 64 not in entry["output"]


def test_a_clean_plan_journals_nothing(conn):
    add_line(conn, 1, "scan-0002", "quarantine", "Quarantine")

    g5.check(conn, RUN, PLAN)

    assert journal.entries(conn, RUN, event=g5.PLAN_LINE_REFUSED) == []


def test_the_journal_stays_intact(conn):
    add_line(conn, 1, "scan-0001", "quarantine", "Quarantine")
    g5.check(conn, RUN, PLAN)
    assert journal.verify_chain(conn, RUN) == []


# Approval is the thing it guards.


def test_a_plan_with_a_g5_refusal_cannot_be_approved(conn):
    add_line(conn, 1, "scan-0001", "quarantine", "Quarantine")

    with pytest.raises(g5.ImportantFileQuarantined) as refusal:
        g5.require_clean(conn, RUN, PLAN)

    assert "scan-0001" in str(refusal.value)
    assert store.approval_for_plan(conn, PLAN) is None


def test_a_clean_plan_may_be_approved(conn):
    add_line(conn, 1, "scan-0001", "move", "Important")
    g5.require_clean(conn, RUN, PLAN)


def test_the_guard_is_not_fooled_by_a_file_id_that_is_not_in_the_scan(conn):
    """An id the scan never handed out cannot be flagged, so G5 has nothing to
    say about it. G4 is what refuses an unknown file id, at M4."""
    add_line(conn, 1, "scan-0002", "quarantine", "Quarantine")
    conn.execute(
        "UPDATE plan_lines SET file_id = 'scan-9999' WHERE plan_id = ?", (PLAN,)
    )
    conn.commit()

    assert g5.check(conn, RUN, PLAN) == ()


def test_the_guard_reads_this_runs_flags_and_not_another_runs(conn, tiny_root):
    """Flags belong to the scan that produced them. A plan is validated against
    its own run, or a stale flag from last week would refuse a line about a
    file that has since changed."""
    store.create_run(conn, "run-2", tiny_root)
    store.create_plan(conn, "plan-2", "run-2")

    add_line(conn, 1, "scan-0001", "quarantine", "Quarantine")
    store.add_plan_line(
        conn, "plan-2", 1,
        file_id="scan-0001", action="quarantine", category="Quarantine",
        reason="a hand-written plan", rule_id="test.handwritten", confidence=1.0,
        source_relpath="bank_statement.pdf",
        target_relpath="_Quarantine/bank_statement.pdf",
    )

    assert len(g5.check(conn, RUN, PLAN)) == 1
    assert g5.check(conn, "run-2", "plan-2") == ()
