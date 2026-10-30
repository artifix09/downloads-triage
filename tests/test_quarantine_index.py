"""D18: the journal is the source of truth, the table is an index.

The quarantine table answers one question quickly — what has been in quarantine
less than 30 days — and that is all it is for. Every fact in it is already in
the journal, which is append-only and hash-chained; the table is neither. So if
the two ever disagree, the journal is right and the table is wrong.

That is only worth saying if it can be checked, which is what
`journal.quarantine_index_rows` is for: it derives what the index should hold
from the journal alone, and the tests here rebuild the table from it and
compare, field by field.

The timestamps have to match exactly, not approximately. `record_quarantine`
used to call `store.now()` for itself, a few microseconds after the journal
entry it describes, so the two were always slightly different and a comparison
could only ever have been a tolerance. The index now carries the journal
entry's own time, so "they match" means what it says.
"""

from __future__ import annotations

from pathlib import Path

import pytest

from engine import journal, layout, paths, store
from executor import operations

APPROVAL = "approval-1"
RUN = "run-1"


@pytest.fixture
def run(data_dir, tiny_root):
    conn = store.connect(data_dir)
    store.create_run(conn, RUN, tiny_root)
    store.create_plan(conn, "plan-1", RUN)
    store.approve_plan(conn, APPROVAL, "plan-1", approved_by="a test")
    try:
        yield conn
    finally:
        conn.close()


def _quarantine(conn, root, name):
    return operations.quarantine(
        conn, RUN, root, Path(root) / name, approval_id=APPROVAL, file_id=name
    )


# What the journal says the index should hold.


def test_the_index_is_rebuilt_from_the_journal_and_matches(run, tiny_root):
    for name in ("alpha.txt", "beta.txt", "gamma.pdf"):
        assert _quarantine(run, tiny_root, name).status == operations.DONE

    stored = store.quarantine_entries(run, RUN)
    rebuilt = journal.quarantine_index_rows(run, RUN)

    assert len(stored) == 3
    assert len(rebuilt) == 3

    for actual, expected in zip(stored, rebuilt):
        assert actual["original_path"] == expected["original_path"]
        assert actual["quarantined_path"] == expected["quarantined_path"]
        assert actual["sha256"] == expected["sha256"]
        assert actual["entered_at"] == expected["entered_at"]


def test_the_rebuild_is_empty_when_nothing_was_quarantined(run):
    assert journal.quarantine_index_rows(run, RUN) == []
    assert store.quarantine_entries(run, RUN) == []


def test_a_move_is_not_a_quarantine(run, tiny_root):
    """Only `quarantine_done` counts. A move into a category folder is a move."""
    target = Path(tiny_root) / layout.target_relpath("Documents", "alpha.txt")
    result = operations.move(
        run, RUN, tiny_root, Path(tiny_root) / "alpha.txt", target,
        approval_id=APPROVAL, file_id="alpha.txt",
    )
    assert result.status == operations.DONE

    assert journal.quarantine_index_rows(run, RUN) == []
    assert store.quarantine_entries(run, RUN) == []


def test_a_refused_quarantine_is_in_neither(run, tiny_root):
    """Nothing happened, so there is nothing to index and nothing to rebuild."""
    outside = Path(tiny_root).parent / "elsewhere.txt"
    result = operations.quarantine(
        run, RUN, tiny_root, outside, approval_id=APPROVAL, file_id="elsewhere.txt"
    )
    assert result.status == operations.REFUSED
    assert result.reason == paths.OUTSIDE_ROOT

    assert journal.quarantine_index_rows(run, RUN) == []
    assert store.quarantine_entries(run, RUN) == []


# The index carries the journal's own time, not one of its own.


def test_the_index_time_is_the_journal_entry_time(run, tiny_root):
    _quarantine(run, tiny_root, "alpha.txt")

    entry = journal.entries(run, RUN, event="quarantine_done")[0]
    row = store.quarantine_entries(run, RUN)[0]

    assert row["entered_at"] == entry["time"]


def test_the_index_hash_is_the_hash_the_journal_recorded(run, tiny_root):
    _quarantine(run, tiny_root, "beta.txt")

    entry = journal.entries(run, RUN, event="quarantine_done")[0]
    row = store.quarantine_entries(run, RUN)[0]

    assert row["sha256"] == entry["file_hash"]
    assert row["sha256"] is not None


# The point of the whole arrangement: the table can be wrong, the journal cannot.


def test_a_tampered_index_is_caught_by_the_rebuild(run, tiny_root):
    """The table takes an UPDATE without complaint, which is exactly why it is
    not the source of truth. The journal refuses one outright."""
    _quarantine(run, tiny_root, "alpha.txt")

    run.execute(
        "UPDATE quarantine_entries SET entered_at = ? WHERE run_id = ?",
        ("1999-01-01T00:00:00.000000+00:00", RUN),
    )
    run.commit()

    stored = store.quarantine_entries(run, RUN)[0]
    rebuilt = journal.quarantine_index_rows(run, RUN)[0]

    assert stored["entered_at"] != rebuilt["entered_at"]
    assert journal.verify_chain(run, RUN) == []


def test_a_deleted_index_row_is_caught_by_the_rebuild(run, tiny_root):
    _quarantine(run, tiny_root, "alpha.txt")
    _quarantine(run, tiny_root, "beta.txt")

    run.execute("DELETE FROM quarantine_entries WHERE run_id = ?", (RUN,))
    run.commit()

    assert store.quarantine_entries(run, RUN) == []
    assert len(journal.quarantine_index_rows(run, RUN)) == 2
    assert journal.verify_chain(run, RUN) == []


def test_the_journal_refuses_the_edit_the_table_allowed(run, tiny_root):
    """The asymmetry stated as a test, so "source of truth" is a property of
    the database and not a sentence in a document."""
    _quarantine(run, tiny_root, "alpha.txt")

    with pytest.raises(Exception, match="append-only"):
        run.execute("UPDATE journal SET file_hash = 'x' WHERE run_id = ?", (RUN,))
