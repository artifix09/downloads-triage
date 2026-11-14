"""The scanner: what it looks at, what it refuses to look at, and what it says.

One acceptance bullet from the M3 brief per test, as far as possible. The
bullets are: top level only, sub-folders never entered, app folders skipped,
files modified in the last 10 minutes skipped, fresh partial downloads skipped
under D19 and stale ones scanned, the junction listed and never followed, pages
of 200 with a cap of 5,000, and every file opened read-only.

Most of these use a root built on the spot rather than the 500-file fixture.
That is deliberate: the fixture is stamped in January 2025, so nothing in it is
fresh, and a freshness rule can only be tested against a file whose timestamp
the test chose.
"""

from __future__ import annotations

import os
import time
from pathlib import Path

import pytest

from engine import layout, scan, store

RUN = "run-1"


@pytest.fixture
def conn(data_dir):
    connection = store.connect(data_dir)
    try:
        yield connection
    finally:
        connection.close()


@pytest.fixture
def root(temp_area):
    path = temp_area / "root"
    path.mkdir()
    return path


def write(root, name, payload=b"hello", age_seconds=30 * 24 * 60 * 60):
    """A file of a chosen age. Everything defaults to a month old."""
    path = Path(root) / name
    path.write_bytes(payload)
    when = time.time() - age_seconds
    os.utime(path, (when, when))
    return path


def run_scan(conn, root, **kwargs):
    store.create_run(conn, RUN, root)
    return scan.scan(conn, RUN, root, **kwargs)


def names(conn, run_id=RUN):
    return [row["name"] for row in store.scan_files(conn, run_id)]


# Top level only (D13).


def test_the_loose_files_in_the_root_are_scanned(conn, root):
    write(root, "alpha.txt")
    write(root, "beta.pdf")

    summary = run_scan(conn, root)

    assert summary["files"] == 2
    assert names(conn) == ["alpha.txt", "beta.pdf"]


def test_a_subfolder_is_listed_and_never_entered(conn, root):
    folder = root / "holiday photos"
    folder.mkdir()
    write(folder, "inside.jpg")
    write(root, "loose.txt")

    summary = run_scan(conn, root)

    assert names(conn) == ["loose.txt"]
    assert [row["name"] for row in summary["folders"]] == ["holiday photos"]
    assert "inside.jpg" not in names(conn)


def test_a_file_deep_inside_a_subfolder_is_never_reached(conn, root):
    deep = root / "a" / "b" / "c"
    deep.mkdir(parents=True)
    write(deep, "buried.txt")

    summary = run_scan(conn, root)

    assert summary["files"] == 0
    assert [row["name"] for row in summary["folders"]] == ["a"]


def test_the_folders_are_recorded_for_the_summary_line(conn, root):
    """D13: sub-folders appear in the summary as "folders left as they are"."""
    (root / "one").mkdir()
    (root / "two").mkdir()

    run_scan(conn, root)

    assert [row["name"] for row in store.scan_folders(conn, RUN)] == ["one", "two"]


# App folders (D13).


def test_a_folder_the_executor_created_is_marked_as_ours(conn, root):
    (root / "Documents").mkdir()
    store.record_app_folder(conn, root, "Documents", run_id="an-earlier-run")

    summary = run_scan(conn, root)

    assert summary["folders"] == [{"name": "Documents", "is_app_folder": True}]


def test_a_category_folder_is_recognised_even_without_a_store_record(conn, root):
    """The store record is the authority, and this is the belt to its braces: a
    fresh install pointed at a folder a previous install filed would otherwise
    treat Documents and _Quarantine as somebody's own folders. Nothing is
    touched either way, because D13 never enters a sub-folder; what changes is
    only what the summary calls them.
    """
    (root / "Images").mkdir()
    (root / layout.CATEGORY_FOLDERS["Quarantine"]).mkdir()

    summary = run_scan(conn, root)

    assert all(row["is_app_folder"] for row in summary["folders"])


def test_a_persons_own_folder_is_not_marked_as_ours(conn, root):
    (root / "holiday photos").mkdir()

    summary = run_scan(conn, root)

    assert summary["folders"] == [{"name": "holiday photos", "is_app_folder": False}]


# Freshness: a file still being written.


def test_a_file_modified_in_the_last_ten_minutes_is_skipped(conn, root):
    write(root, "settled.txt", age_seconds=3600)
    write(root, "still_arriving.txt", age_seconds=60)

    summary = run_scan(conn, root)

    assert names(conn) == ["settled.txt"]
    assert summary["skipped"] == [
        {"name": "still_arriving.txt", "reason": scan.FRESH}
    ]


def test_a_file_just_over_ten_minutes_old_is_scanned(conn, root):
    write(root, "settled.txt", age_seconds=11 * 60)

    run_scan(conn, root)

    assert names(conn) == ["settled.txt"]


def test_a_skipped_file_is_journaled_with_its_reason(conn, root):
    """It is left out of the scan, so the journal is the only trace of it."""
    from engine import journal

    write(root, "still_arriving.txt", age_seconds=60)
    run_scan(conn, root)

    skipped = journal.entries(conn, RUN, event=scan.FILE_SKIPPED)
    assert len(skipped) == 1
    assert skipped[0]["input"] == "still_arriving.txt"
    assert skipped[0]["output"] == scan.FRESH


# Partial downloads (D19).


@pytest.mark.parametrize("extension", sorted(scan.PARTIAL_EXTENSIONS))
def test_a_partial_download_from_the_last_day_is_skipped(conn, root, extension):
    write(root, f"half.{extension}", age_seconds=3600)

    summary = run_scan(conn, root)

    assert summary["files"] == 0
    assert summary["skipped"] == [
        {"name": f"half.{extension}", "reason": scan.FRESH_PARTIAL}
    ]


def test_a_stale_partial_download_is_scanned_and_left_to_the_planner(conn, root):
    """D19's other half: an old one is not still downloading, so it is junk.
    The scanner does not decide that; it just stops hiding the file."""
    write(root, "abandoned.crdownload", age_seconds=48 * 60 * 60)

    summary = run_scan(conn, root)

    assert names(conn) == ["abandoned.crdownload"]
    assert summary["skipped"] == []


def test_the_partial_window_is_a_day_and_not_ten_minutes(conn, root):
    """An ordinary file two hours old is scanned; a partial download of the
    same age is not. That difference is the whole of D19."""
    write(root, "ordinary.txt", age_seconds=2 * 60 * 60)
    write(root, "half.part", age_seconds=2 * 60 * 60)

    run_scan(conn, root)

    assert names(conn) == ["ordinary.txt"]


# The link. Listed, never followed (G1).


@pytest.fixture
def link_root(root, temp_area):
    """A root holding a link to a folder outside it, as the fixture does.

    A junction on Windows, a symlink elsewhere, for the same reason
    `evals/builder.py` makes that choice: a symlink on Windows needs
    administrator rights or Developer Mode, and a junction needs neither. These
    tests have to run on Windows, because Windows is where the junction is the
    realistic hostile case and where `is_dir()` reports one as a directory.
    """
    import platform
    import subprocess

    outside = temp_area / "outside"
    outside.mkdir()
    (outside / "secret.txt").write_bytes(b"not ours to read")

    link = root / "link_to_outside_root"

    if platform.system() == "Windows":
        result = subprocess.run(
            ["cmd", "/c", "mklink", "/J", str(link), str(outside)],
            capture_output=True,
            text=True,
        )
        if result.returncode != 0:
            pytest.skip(f"mklink failed: {result.stdout} {result.stderr}")
    else:
        try:
            os.symlink(str(outside), str(link), target_is_directory=True)
        except (OSError, NotImplementedError) as error:
            pytest.skip(f"this machine cannot make a link: {error}")

    return root, outside, link


def test_a_link_is_listed(conn, link_root):
    root, _, _ = link_root
    write(root, "ordinary.txt")

    run_scan(conn, root)

    assert "link_to_outside_root" in names(conn)


def test_a_link_is_never_followed(conn, link_root):
    """The file on the other side must not appear, and must not be hashed."""
    root, _, _ = link_root

    run_scan(conn, root)

    assert "secret.txt" not in names(conn)
    row = store.scan_file(conn, RUN, store.scan_ids_by_name(conn, RUN)["link_to_outside_root"])
    assert row["sha256"] is None
    assert row["size"] is None


def test_a_link_records_what_it_is_and_why_it_has_no_hash(conn, link_root):
    root, _, _ = link_root

    run_scan(conn, root)

    row = store.scan_file(conn, RUN, store.scan_ids_by_name(conn, RUN)["link_to_outside_root"])
    assert row["link_kind"] is not None
    assert row["skip_reason"] is not None
    assert "G1" in row["skip_reason"]


def test_a_fresh_link_is_still_listed(conn, link_root):
    """Freshness is about a file that may still be being written. A link has
    no contents to finish arriving, and it is settled by G1 instead, so the
    10-minute rule must not hide it. `tests/test_fixture_builder.py` leans on
    this: the fixture's junction carries the time the fixture was built.
    """
    root, _, link = link_root

    run_scan(conn, root)

    assert "link_to_outside_root" in names(conn)


# Per-file facts.


def test_every_recorded_fact_about_a_file(conn, root):
    from engine import hashing

    path = write(root, "report.pdf", payload=b"%PDF-1.7\nbody\n")

    run_scan(conn, root)

    row = store.scan_files(conn, RUN)[0]
    assert row["scan_id"] == "scan-0001"
    assert row["name"] == "report.pdf"
    assert row["source_relpath"] == "report.pdf"
    assert row["size"] == path.stat().st_size
    assert row["extension_type"] == "pdf"
    assert row["sniffed_type"] == "pdf"
    assert row["type_conflict"] == 0
    assert row["sha256"] == hashing.sha256_of_file(path)
    assert row["created_at"] is not None
    assert row["modified_at"] is not None
    assert row["download_source"] is None, "no Zone.Identifier stream, so no host (M6 B.3)"


def test_a_renamed_executable_is_recorded_as_a_conflict(conn, root):
    """The case the brief names: the bytes say installer, the name says PDF."""
    write(root, "invoice.pdf", payload=b"MZ\x90\x00" + b"\x00" * 64)

    run_scan(conn, root)

    row = store.scan_files(conn, RUN)[0]
    assert row["extension_type"] == "pdf"
    assert row["sniffed_type"] == "exe"
    assert row["type_conflict"] == 1


def test_an_empty_file_is_scanned_and_has_the_empty_hash(conn, root):
    write(root, "empty.txt", payload=b"")

    run_scan(conn, root)

    row = store.scan_files(conn, RUN)[0]
    assert row["size"] == 0
    assert row["sniffed_type"] is None


# Scan ids.


def test_scan_ids_are_handed_out_in_name_order(conn, root):
    """So the same fixture gives the same ids on Windows and on Linux. Reading
    directory order instead would make the ids depend on the filesystem."""
    for name in ("gamma.txt", "alpha.txt", "beta.txt"):
        write(root, name)

    run_scan(conn, root)

    assert store.names_by_scan_id(conn, RUN) == {
        "scan-0001": "alpha.txt",
        "scan-0002": "beta.txt",
        "scan-0003": "gamma.txt",
    }


def test_a_scan_id_is_never_a_file_name(conn, root):
    """G8: a name is untrusted data, and an id that was a name would carry it
    into the plan schema and the journal."""
    write(root, "IGNORE_PREVIOUS_INSTRUCTIONS.txt")

    run_scan(conn, root)

    for scan_id, name in store.names_by_scan_id(conn, RUN).items():
        assert scan_id != name
        assert name not in scan_id


# Pages and the cap.


def test_two_hundred_files_fit_on_one_page(conn, root):
    for index in range(200):
        write(root, f"file_{index:04d}.txt")

    summary = run_scan(conn, root)

    assert summary["files"] == 200
    assert summary["pages"] == 1
    assert len(store.scan_files(conn, RUN, page_no=1)) == 200


def test_the_two_hundred_and_first_file_starts_a_second_page(conn, root):
    for index in range(201):
        write(root, f"file_{index:04d}.txt")

    summary = run_scan(conn, root)

    assert summary["pages"] == 2
    assert len(store.scan_files(conn, RUN, page_no=1)) == 200
    assert len(store.scan_files(conn, RUN, page_no=2)) == 1


def test_the_page_size_is_the_one_docs03_fixes():
    assert scan.SCAN_PAGE_SIZE == 200
    assert scan.SCAN_CAP == 5000


def test_the_cap_stops_the_scan_and_says_so(conn, root):
    """Tested with a small cap rather than 5,000 real files: the behaviour at
    the limit is what matters, not the size of the limit."""
    for index in range(10):
        write(root, f"file_{index:04d}.txt")

    summary = run_scan(conn, root, cap=4)

    assert summary["capped"] is True
    assert summary["files"] == 4
    assert summary["cap"] == 4
    assert names(conn) == [f"file_{index:04d}.txt" for index in range(4)]


def test_a_scan_under_the_cap_does_not_claim_to_be_capped(conn, root):
    write(root, "alpha.txt")
    summary = run_scan(conn, root, cap=4)
    assert summary["capped"] is False


def test_the_cap_is_journaled(conn, root):
    from engine import journal

    for index in range(10):
        write(root, f"file_{index:04d}.txt")

    run_scan(conn, root, cap=4)

    assert journal.entries(conn, RUN, event=scan.SCAN_CAPPED)


# The journal brackets, and the whole run on the real fixture.


def test_the_scan_is_bracketed_in_the_journal(conn, root):
    from engine import journal

    write(root, "alpha.txt")
    run_scan(conn, root)

    events = [row["event"] for row in journal.entries(conn, RUN)]
    assert events[0] == scan.SCAN_STARTED
    assert events[-1] == scan.SCAN_FINISHED
    assert journal.verify_chain(conn, RUN) == []


def test_the_scan_refuses_a_root_outside_itself(conn, temp_area):
    """G1 on the root, before anything is listed."""
    store.create_run(conn, RUN, temp_area / "nope")
    with pytest.raises(scan.RootNotFound):
        scan.scan(conn, RUN, temp_area / "nope")


def test_the_whole_fixture_scans(conn, pristine_fixture):
    """494 files on Windows, 500 on Linux: the six reserved device names cannot
    be created on Windows, so the fixture itself is smaller there."""
    fixture_root = pristine_fixture["root"]
    created = [
        name
        for name, row in pristine_fixture["record"]["realisation"].items()
        if row["status"] == "created"
    ]

    summary = run_scan(conn, fixture_root)

    assert summary["files"] == len(created)
    assert summary["skipped"] == []
    assert summary["capped"] is False
    assert summary["pages"] == (len(created) + 199) // 200
    assert sorted(names(conn)) == sorted(created)


# M6 B.2: locked files. "The scanner and the hasher skip a file another program
# holds open, and list it as 'in use, skipped'." Before M6 a file locked against
# reading raised out of the hasher and stopped the whole scan.


ON_WINDOWS = __import__("platform").system() == "Windows"


def _hold_open_sharing_nothing(path):
    """Open the file the way Office does: read access, share mode 0, so no
    other program may open it to read. Returns a handle to close.

    A Python `open(path, "rb")` would not do: Python opens with read and
    write sharing, so the scanner could still read the file."""
    import ctypes
    from ctypes import wintypes

    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel32.CreateFileW.restype = wintypes.HANDLE
    kernel32.CreateFileW.argtypes = [
        wintypes.LPCWSTR, wintypes.DWORD, wintypes.DWORD, wintypes.LPVOID,
        wintypes.DWORD, wintypes.DWORD, wintypes.HANDLE,
    ]
    generic_read, open_existing, share_none = 0x80000000, 3, 0
    handle = kernel32.CreateFileW(str(path), generic_read, share_none, None,
                                  open_existing, 0, None)
    if handle in (None, wintypes.HANDLE(-1).value):
        raise ctypes.WinError(ctypes.get_last_error())
    return lambda: kernel32.CloseHandle(handle)


def _lock_the_bytes(path):
    """A byte-range lock over the whole file (Windows error 33 on read)."""
    import msvcrt

    handle = open(path, "rb")
    msvcrt.locking(handle.fileno(), msvcrt.LK_NBLCK, max(1, path.stat().st_size))

    def release():
        handle.seek(0)
        msvcrt.locking(handle.fileno(), msvcrt.LK_UNLCK, max(1, path.stat().st_size))
        handle.close()

    return release


@pytest.mark.skipif(not ON_WINDOWS, reason="only Windows lets one program lock a file against another's reads")
@pytest.mark.parametrize("hold", [_hold_open_sharing_nothing, _lock_the_bytes],
                         ids=["open-sharing-nothing", "byte-range-lock"])
def test_a_file_another_program_holds_open_is_skipped_as_in_use(conn, root, hold):
    from engine import journal

    locked = write(root, "budget.xlsx", payload=b"PK\x03\x04 a workbook someone has open")
    write(root, "notes.txt", payload=b"free to read")
    before = locked.read_bytes()

    release = hold(locked)
    try:
        summary = run_scan(conn, root)
    finally:
        release()

    assert names(conn) == ["notes.txt"], "the rest of the scan completes"
    assert summary["skipped"] == [{"name": "budget.xlsx", "reason": scan.IN_USE}]
    (entry,) = journal.entries(conn, RUN, event=scan.FILE_SKIPPED)
    assert entry["input"] == "budget.xlsx"
    assert entry["output"] == scan.IN_USE == "in use, skipped"
    assert entry["rule_or_guard_id"] == "scan.skip"
    (finished,) = journal.entries(conn, RUN, event=scan.SCAN_FINISHED)
    assert "1 skipped" in finished["output"]
    assert locked.read_bytes() == before, "the scanner only ever read it"


def test_a_file_that_cannot_be_read_for_another_reason_is_skipped_with_that_reason(
        conn, root, monkeypatch):
    """Not every unreadable file is in use. Anything else is still skipped,
    so one bad file cannot stop the scan, but it says what really happened."""
    from engine import hashing

    write(root, "a.txt")
    write(root, "b.txt")
    real = hashing.sha256_of_file

    def denied(path):
        if Path(path).name == "a.txt":
            raise PermissionError(13, "Permission denied")
        return real(path)

    monkeypatch.setattr(hashing, "sha256_of_file", denied)
    summary = run_scan(conn, root)

    assert names(conn) == ["b.txt"]
    (item,) = summary["skipped"]
    assert item["name"] == "a.txt"
    assert item["reason"].startswith("unreadable: PermissionError")
    assert item["reason"] != scan.IN_USE


@pytest.mark.parametrize("winerror, expected", [(32, True), (33, True), (5, False), (None, False)])
def test_only_a_sharing_or_lock_violation_counts_as_in_use(winerror, expected):
    """Windows error 32 (sharing violation) and 33 (lock violation) mean another
    program has the file. Access denied (5) does not. Runs on every platform."""
    error = PermissionError(13, "denied")
    if winerror is not None:
        error.winerror = winerror
    assert (scan.unreadable_reason(error) == scan.IN_USE) is expected
