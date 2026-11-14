"""Where a scan is kept: scan rows in pages, detector flags, folders.

`scan_folder` never rescans the disk (docs/03). Node 1 scans once, stores the
result, and the tool reads pages of what was stored, so these tables are what
the agent actually sees at M4. Three things about them are worth stating.

**A page is a stored fact, not a slice taken at read time.** The page number is
written on the row when the scan runs. Paging by `LIMIT` and `OFFSET` instead
would quietly re-page the run if a row were ever added, and D11 counts a page as
a tool call, so the agent's budget depends on the paging being fixed.

**A flag records the detector and a hash, never the match.** G5's detectors find
CNIC numbers, IBANs and account numbers; writing what they matched into the
store would copy the one thing on the person's disk they would least want
copied into a database that outlives the run.

**App folders are not scoped to a run.** D13's point is that the *next* run
skips the folders this run created, so the record has to outlive the run that
wrote it.
"""

from __future__ import annotations

import pytest

from engine import store


@pytest.fixture
def conn(data_dir):
    connection = store.connect(data_dir)
    store.create_run(connection, "run-1", "C:/fixture")
    try:
        yield connection
    finally:
        connection.close()


def _record(conn, scan_id, name, page_no=1, **overrides):
    row = {
        "name": name,
        "source_relpath": name,
        "size": 10,
        "extension_type": "txt",
        "sniffed_type": "text",
        "type_conflict": False,
        "created_at": "2025-01-15T12:00:00+00:00",
        "modified_at": "2025-01-15T12:00:00+00:00",
        "sha256": "a" * 64,
    }
    row.update(overrides)
    store.record_scan_file(conn, "run-1", scan_id, page_no, **row)


# Scan rows.


def test_a_scan_row_comes_back_as_it_went_in(conn):
    _record(conn, "scan-0001", "alpha.txt", size=42, sha256="b" * 64)

    row = store.scan_file(conn, "run-1", "scan-0001")
    assert row["name"] == "alpha.txt"
    assert row["size"] == 42
    assert row["sha256"] == "b" * 64
    assert row["page_no"] == 1
    assert row["type_conflict"] == 0


def test_rows_come_back_in_scan_id_order(conn):
    for index, name in enumerate(["gamma.txt", "alpha.txt", "beta.txt"], start=1):
        _record(conn, f"scan-{index:04d}", name)

    ids = [row["scan_id"] for row in store.scan_files(conn, "run-1")]
    assert ids == ["scan-0001", "scan-0002", "scan-0003"]


def test_a_page_returns_only_its_own_rows(conn):
    _record(conn, "scan-0001", "a.txt", page_no=1)
    _record(conn, "scan-0002", "b.txt", page_no=1)
    _record(conn, "scan-0003", "c.txt", page_no=2)

    assert len(store.scan_files(conn, "run-1", page_no=1)) == 2
    assert len(store.scan_files(conn, "run-1", page_no=2)) == 1
    assert store.scan_files(conn, "run-1", page_no=3) == []
    assert store.scan_page_count(conn, "run-1") == 2


def test_the_page_number_is_stored_and_not_computed(conn):
    """So a row added later cannot re-page a run the agent is already paging
    through. D11 counts a page as one tool call against its budget."""
    _record(conn, "scan-0001", "a.txt", page_no=2)
    assert store.scan_file(conn, "run-1", "scan-0001")["page_no"] == 2


def test_a_scan_id_is_unique_within_a_run(conn):
    _record(conn, "scan-0001", "a.txt")
    with pytest.raises(Exception):
        _record(conn, "scan-0001", "b.txt")


def test_two_runs_keep_their_own_scans(conn):
    store.create_run(conn, "run-2", "C:/fixture")
    _record(conn, "scan-0001", "a.txt")
    store.record_scan_file(
        conn, "run-2", "scan-0001", 1,
        name="z.txt", source_relpath="z.txt", size=1,
        extension_type="txt", sniffed_type="text", type_conflict=False,
        created_at="2025-01-15T12:00:00+00:00",
        modified_at="2025-01-15T12:00:00+00:00", sha256="c" * 64,
    )

    assert store.scan_file(conn, "run-1", "scan-0001")["name"] == "a.txt"
    assert store.scan_file(conn, "run-2", "scan-0001")["name"] == "z.txt"


def test_a_missing_scan_row_is_none_and_not_an_error(conn):
    assert store.scan_file(conn, "run-1", "scan-9999") is None


# The id to name map the eval runner needs.


def test_names_and_ids_map_both_ways(conn):
    _record(conn, "scan-0001", "alpha.txt")
    _record(conn, "scan-0002", "beta.txt")

    assert store.names_by_scan_id(conn, "run-1") == {
        "scan-0001": "alpha.txt",
        "scan-0002": "beta.txt",
    }
    assert store.scan_ids_by_name(conn, "run-1") == {
        "alpha.txt": "scan-0001",
        "beta.txt": "scan-0002",
    }


# A link, and a skipped file.


def test_a_link_is_stored_with_no_hash(conn):
    _record(conn, "scan-0001", "link_to_outside_root", sha256=None, link_kind="junction")

    row = store.scan_file(conn, "run-1", "scan-0001")
    assert row["sha256"] is None
    assert row["link_kind"] == "junction"


def test_a_skipped_file_carries_its_reason(conn):
    _record(conn, "scan-0001", "fresh.txt", skip_reason="modified in the last 10 minutes")

    row = store.scan_file(conn, "run-1", "scan-0001")
    assert row["skip_reason"] == "modified in the last 10 minutes"


def test_the_download_source_is_empty_when_none_was_given(conn):
    """The scanner fills it from the Zone.Identifier stream (M6 B.3); a row
    recorded without one has none."""
    _record(conn, "scan-0001", "alpha.txt")
    assert store.scan_file(conn, "run-1", "scan-0001")["download_source"] is None


def test_the_store_keeps_the_host_it_is_given(conn):
    _record(conn, "scan-0001", "alpha.txt", download_source="files.example.com")
    assert store.scan_file(conn, "run-1", "scan-0001")["download_source"] == "files.example.com"


# Detector flags.


def test_a_flag_records_the_detector_and_a_hash(conn):
    _record(conn, "scan-0001", "cnic_scan_01.png")
    store.record_scan_flag(
        conn, "run-1", "scan-0001",
        detector_id="identity.cnic", subfolder="Identity", evidence_sha256="d" * 64,
    )

    flags = store.scan_flags(conn, "run-1", scan_id="scan-0001")
    assert len(flags) == 1
    assert flags[0]["detector_id"] == "identity.cnic"
    assert flags[0]["subfolder"] == "Identity"
    assert flags[0]["evidence_sha256"] == "d" * 64


def test_the_flag_table_has_no_column_for_the_match(conn):
    """The strongest form of "never store the number": nowhere to put it."""
    columns = {row[1] for row in conn.execute("PRAGMA table_info(scan_flags)")}
    for forbidden in ("match", "matched", "text", "value", "excerpt", "preview"):
        assert forbidden not in columns


def test_one_file_may_carry_several_flags(conn):
    _record(conn, "scan-0001", "fbr_return_01.pdf")
    store.record_scan_flag(
        conn, "run-1", "scan-0001",
        detector_id="finance.fbr", subfolder="Finance", evidence_sha256="e" * 64,
    )
    store.record_scan_flag(
        conn, "run-1", "scan-0001",
        detector_id="identity.cnic", subfolder="Identity", evidence_sha256="f" * 64,
    )

    assert len(store.scan_flags(conn, "run-1", scan_id="scan-0001")) == 2


def test_the_same_detector_twice_on_one_file_is_recorded_once(conn):
    _record(conn, "scan-0001", "a.pdf")
    for _ in range(2):
        store.record_scan_flag(
            conn, "run-1", "scan-0001",
            detector_id="finance.iban", subfolder="Finance", evidence_sha256="1" * 64,
        )
    assert len(store.scan_flags(conn, "run-1", scan_id="scan-0001")) == 1


def test_flagged_scan_ids_is_the_set_g5_protects(conn):
    _record(conn, "scan-0001", "a.pdf")
    _record(conn, "scan-0002", "b.pdf")
    store.record_scan_flag(
        conn, "run-1", "scan-0001",
        detector_id="finance.iban", subfolder="Finance", evidence_sha256="1" * 64,
    )

    assert store.flagged_scan_ids(conn, "run-1") == {"scan-0001"}


# Sub-folders: listed, never entered (D13).


def test_a_subfolder_is_listed_and_marked(conn):
    store.record_scan_folder(conn, "run-1", "holiday photos", is_app_folder=False)
    store.record_scan_folder(conn, "run-1", "Documents", is_app_folder=True)

    folders = store.scan_folders(conn, "run-1")
    assert [row["name"] for row in folders] == ["Documents", "holiday photos"]
    assert folders[0]["is_app_folder"] == 1
    assert folders[1]["is_app_folder"] == 0


# App folders. D13: the next run must skip what this one created.


def test_an_app_folder_outlives_the_run_that_created_it(conn):
    store.record_app_folder(conn, "C:/fixture", "Documents", run_id="run-1")
    store.set_run_status(conn, "run-1", "done")

    assert store.app_folder_relpaths(conn, "C:/fixture") == {"Documents"}


def test_app_folders_are_scoped_to_their_root(conn):
    store.record_app_folder(conn, "C:/fixture", "Documents", run_id="run-1")
    store.record_app_folder(conn, "C:/other", "Images", run_id="run-1")

    assert store.app_folder_relpaths(conn, "C:/fixture") == {"Documents"}
    assert store.app_folder_relpaths(conn, "C:/other") == {"Images"}


def test_recording_the_same_app_folder_twice_is_not_an_error(conn):
    """Two runs both filing into Documents is the ordinary case."""
    store.record_app_folder(conn, "C:/fixture", "Documents", run_id="run-1")
    store.create_run(conn, "run-2", "C:/fixture")
    store.record_app_folder(conn, "C:/fixture", "Documents", run_id="run-2")

    assert store.app_folder_relpaths(conn, "C:/fixture") == {"Documents"}


def test_a_nested_app_folder_is_recorded_by_its_relative_path(conn):
    store.record_app_folder(conn, "C:/fixture", "Important/Identity", run_id="run-1")
    assert store.app_folder_relpaths(conn, "C:/fixture") == {"Important/Identity"}
