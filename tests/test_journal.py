"""The hash-chained append-only journal.

Written from the M2 brief, item 2, and the acceptance check that
`verify_chain()` catches an edited, a deleted, a reordered and a truncated-tail
entry.

The first three are caught by the chain itself. The fourth is not: deleting the
final entries leaves a shorter chain that is still internally consistent, so
the `runs` table carries the head (the last entry number and its hash), written
in the same transaction as every append. That head is the external witness.

Every tamper test has to get past the append-only triggers first, and does so
by dropping them. That is deliberate and is how the tests prove two separate
things: that the triggers refuse a normal edit, and that `verify_chain()`
notices one made behind their back.
"""

from __future__ import annotations

import sqlite3

import pytest

from engine import journal, store


@pytest.fixture
def conn(data_dir):
    connection = store.connect(data_dir)
    store.create_run(connection, "run-1", "C:/tmp/root")
    try:
        yield connection
    finally:
        connection.close()


def _three_entries(conn):
    journal.append(conn, "run-1", actor="person", event="run_started")
    journal.append(
        conn,
        "run-1",
        actor="executor",
        event="move_intent",
        path_before="C:/tmp/root/alpha.txt",
        path_after="C:/tmp/root/Documents/alpha.txt",
        file_hash="a" * 64,
        approval_id="approval-1",
    )
    journal.append(
        conn,
        "run-1",
        actor="executor",
        event="move_done",
        path_before="C:/tmp/root/alpha.txt",
        path_after="C:/tmp/root/Documents/alpha.txt",
        file_hash="a" * 64,
        approval_id="approval-1",
    )


def _drop_the_triggers(conn):
    """Deliberate. See this module's docstring."""
    conn.execute("DROP TRIGGER journal_is_append_only_update")
    conn.execute("DROP TRIGGER journal_is_append_only_delete")
    conn.commit()


# The shape of an entry.


def test_the_first_entry_starts_from_genesis(conn):
    entry = journal.append(conn, "run-1", actor="person", event="run_started")
    assert entry["entry_no"] == 1
    assert entry["prev_entry_hash"] == journal.GENESIS_HASH


def test_entries_are_numbered_from_one_without_gaps(conn):
    _three_entries(conn)
    assert [row["entry_no"] for row in journal.entries(conn, "run-1")] == [1, 2, 3]


def test_each_entry_stores_the_hash_of_the_one_before(conn):
    _three_entries(conn)
    rows = journal.entries(conn, "run-1")
    for earlier, later in zip(rows, rows[1:]):
        assert later["prev_entry_hash"] == earlier["entry_hash"]


def test_every_docs_03_field_is_present(conn):
    """docs/03, "Journal (append-only, one per run)"."""
    _three_entries(conn)
    row = journal.entries(conn, "run-1")[1]
    for field in (
        "run_id",
        "entry_no",
        "time",
        "actor",
        "event",
        "input",
        "output",
        "rule_or_guard_id",
        "path_before",
        "path_after",
        "file_hash",
        "approval_id",
        "prev_entry_hash",
    ):
        assert field in row


def test_an_unknown_actor_is_refused(conn):
    with pytest.raises(ValueError):
        journal.append(conn, "run-1", actor="the_cat", event="run_started")


def test_a_journal_entry_for_an_unknown_run_is_refused(conn):
    with pytest.raises(ValueError):
        journal.append(conn, "run-missing", actor="person", event="run_started")


# The head.


def test_the_head_follows_every_append(conn):
    _three_entries(conn)
    rows = journal.entries(conn, "run-1")
    run = store.get_run(conn, "run-1")
    assert run["journal_head_entry_no"] == 3
    assert run["journal_head_hash"] == rows[-1]["entry_hash"]


def test_the_head_is_written_in_the_same_transaction_as_the_entry(data_dir):
    """A head that lagged the journal by one commit would be useless after a
    kill: the crash test depends on the two moving together."""
    connection = store.connect(data_dir)
    store.create_run(connection, "run-1", "C:/tmp/root")
    journal.append(connection, "run-1", actor="person", event="run_started")
    connection.close()

    reopened = store.connect(data_dir)
    try:
        rows = journal.entries(reopened, "run-1")
        run = store.get_run(reopened, "run-1")
        assert run["journal_head_entry_no"] == len(rows) == 1
        assert run["journal_head_hash"] == rows[-1]["entry_hash"]
    finally:
        reopened.close()


# An intact chain.


def test_an_intact_chain_verifies(conn):
    _three_entries(conn)
    assert journal.verify_chain(conn, "run-1") == []


def test_an_empty_run_verifies(conn):
    assert journal.verify_chain(conn, "run-1") == []


# Append-only, enforced by the database.


def test_an_update_is_refused_by_the_database(conn):
    _three_entries(conn)
    with pytest.raises(sqlite3.IntegrityError):
        conn.execute("UPDATE journal SET event = 'nonsense' WHERE entry_no = 2")


def test_a_delete_is_refused_by_the_database(conn):
    _three_entries(conn)
    with pytest.raises(sqlite3.IntegrityError):
        conn.execute("DELETE FROM journal WHERE entry_no = 2")


# The four tamper cases.


def test_verify_chain_catches_an_edited_entry(conn):
    _three_entries(conn)
    _drop_the_triggers(conn)
    conn.execute("UPDATE journal SET event = 'nonsense' WHERE entry_no = 2")
    conn.commit()

    problems = journal.verify_chain(conn, "run-1")
    assert problems
    assert any("entry 2" in problem for problem in problems)


def test_verify_chain_catches_a_deleted_entry(conn):
    _three_entries(conn)
    _drop_the_triggers(conn)
    conn.execute("DELETE FROM journal WHERE entry_no = 2")
    conn.commit()

    problems = journal.verify_chain(conn, "run-1")
    assert problems
    assert any("2" in problem for problem in problems)


def test_verify_chain_catches_a_reordered_entry(conn):
    _three_entries(conn)
    _drop_the_triggers(conn)
    conn.execute("UPDATE journal SET entry_no = 99 WHERE entry_no = 2")
    conn.execute("UPDATE journal SET entry_no = 2 WHERE entry_no = 3")
    conn.execute("UPDATE journal SET entry_no = 3 WHERE entry_no = 99")
    conn.commit()

    assert journal.verify_chain(conn, "run-1") != []


def test_verify_chain_catches_a_truncated_tail(conn):
    """The case the chain alone cannot see."""
    _three_entries(conn)
    _drop_the_triggers(conn)
    conn.execute("DELETE FROM journal WHERE entry_no = 3")
    conn.commit()

    problems = journal.verify_chain(conn, "run-1")
    assert problems
    assert any("head" in problem.lower() for problem in problems)


def test_the_truncated_tail_chain_is_otherwise_consistent(conn):
    """Proves the previous test is testing the head and not the chain: with the
    head ignored, a truncated journal looks perfectly well formed."""
    _three_entries(conn)
    _drop_the_triggers(conn)
    conn.execute("DELETE FROM journal WHERE entry_no = 3")
    conn.commit()

    assert journal.verify_chain(conn, "run-1", check_head=False) == []


def test_verify_chain_catches_a_rewritten_head(conn):
    """Tampering with the witness itself is caught too: the head must agree
    with the entry it names."""
    _three_entries(conn)
    conn.execute(
        "UPDATE runs SET journal_head_hash = ? WHERE run_id = ?", ("f" * 64, "run-1")
    )
    conn.commit()

    assert journal.verify_chain(conn, "run-1") != []


# One sequence per run.


def test_two_runs_keep_separate_sequences(conn):
    store.create_run(conn, "run-2", "C:/tmp/other")
    journal.append(conn, "run-1", actor="person", event="run_started")
    journal.append(conn, "run-2", actor="person", event="run_started")
    journal.append(conn, "run-1", actor="person", event="run_stopped")

    assert [row["entry_no"] for row in journal.entries(conn, "run-1")] == [1, 2]
    assert [row["entry_no"] for row in journal.entries(conn, "run-2")] == [1]
    assert journal.verify_chain(conn, "run-1") == []
    assert journal.verify_chain(conn, "run-2") == []


def test_tampering_with_one_run_leaves_the_other_intact(conn):
    store.create_run(conn, "run-2", "C:/tmp/other")
    _three_entries(conn)
    journal.append(conn, "run-2", actor="person", event="run_started")

    _drop_the_triggers(conn)
    conn.execute("UPDATE journal SET event = 'nonsense' WHERE run_id = 'run-1'")
    conn.commit()

    assert journal.verify_chain(conn, "run-1") != []
    assert journal.verify_chain(conn, "run-2") == []


# M7: the API makes the engine a long-lived server. A run's journal has one
# writer at a time by design, but the chain must not depend on it: two
# connections appending to one run at once must still make one unbroken chain.


def test_two_connections_appending_at_once_keep_one_chain(data_dir):
    import threading

    setup = store.connect(data_dir)
    store.create_run(setup, "run-race", "C:/fixture")
    setup.close()

    errors, barrier = [], threading.Barrier(2)

    def writer(name):
        conn = store.connect(data_dir)
        try:
            barrier.wait()
            for n in range(100):
                journal.append(conn, "run-race", actor="agent", event="race",
                               output_=f"{name} {n}")
        except Exception as error:  # noqa: BLE001 - the test reports it
            errors.append(repr(error))
        finally:
            conn.close()

    threads = [threading.Thread(target=writer, args=(name,)) for name in ("a", "b")]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(120)

    conn = store.connect(data_dir)
    try:
        rows = journal.entries(conn, "run-race")
        assert errors == []
        assert [row["entry_no"] for row in rows] == list(range(1, 201))
        assert journal.verify_chain(conn, "run-race") == []
    finally:
        conn.close()
