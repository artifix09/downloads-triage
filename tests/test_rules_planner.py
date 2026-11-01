"""The rule-only planner: seven rules in a fixed order, and why that order.

Each line carries a rule id and a reason, because docs/08 asks the journal to
answer "why" for every line and a category on its own does not.

The order is the part worth testing. Two orderings in particular are load
bearing:

**Flagged before junk**, which the architect asked for. A stale `.crdownload`
of a bank statement carries an IBAN. With junk first the planner would propose
quarantining an important file; G5 would refuse the line, but a guard catching
your own planner is a bug found late rather than a design. A flagged junk file
goes to Needs your look, with the reason "important but incomplete".

**Shape before duplicate.** On Linux the fixture's six reserved device names
hold identical bytes, so the duplicate rule would quarantine five of them
against a key that says Needs your look. A file whose target G1 would refuse
cannot be filed anywhere, so it is settled first.

The duplicate rule keys on the sha256 and never on the name, which is what D20
restructured the fixture to prove: 60 of the 80 duplicates share their source's
bytes and 20 only share its name.
"""

from __future__ import annotations

import os
import time
from pathlib import Path

import pytest

from engine import flagging, rules_planner, scan, store

RUN = "run-1"
PLAN = "plan-1"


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
    path = Path(root) / name
    path.write_bytes(payload)
    when = time.time() - age_seconds
    os.utime(path, (when, when))
    return path


def plan(conn, root):
    """Scan, flag and plan, the way engine/dev.py does."""
    store.create_run(conn, RUN, root)
    scan.scan(conn, RUN, root)
    flagging.flag_scan(conn, RUN, root)
    return rules_planner.plan_rows(conn, RUN, root)


def by_name(conn, rows):
    names = store.names_by_scan_id(conn, RUN)
    return {names[row["file_id"]]: row for row in rows}


# Type to category (docs/01).


@pytest.mark.parametrize(
    "name,payload,category",
    [
        ("notes.pdf", b"%PDF-1.7\nbody", "Documents"),
        ("notes.txt", b"just a note", "Documents"),
        ("holiday.jpg", b"\xff\xd8\xff\xe0 jpeg", "Images"),
        ("clip.mp4", b"\x00\x00\x00\x18ftypmp42 and more", "Video and Audio"),
        ("Setup.exe", b"MZ\x90\x00 binary", "Installers"),
        ("backup.zip", b"PK\x03\x04 archive", "Archives"),
    ],
)
def test_a_file_is_filed_by_its_type(conn, root, name, payload, category):
    write(root, name, payload=payload)

    rows = plan(conn, root)

    assert len(rows) == 1
    assert rows[0]["category"] == category
    assert rows[0]["action"] == "move"
    assert rows[0]["rule_id"] == rules_planner.RULE_TYPE


def test_an_unknown_type_goes_to_other(conn, root):
    write(root, "mystery.qqq", payload=b"who knows")

    rows = plan(conn, root)

    assert rows[0]["category"] == "Other"
    assert rows[0]["rule_id"] == rules_planner.RULE_UNKNOWN


def test_a_file_with_no_extension_goes_to_other(conn, root):
    write(root, "README", payload=b"no extension at all")
    assert plan(conn, root)[0]["category"] == "Other"


# Every line explains itself.


def test_every_line_carries_a_rule_id_and_a_reason(conn, root):
    write(root, "notes.pdf", payload=b"%PDF-1.7\nbody")
    write(root, "empty.txt", payload=b"")
    write(root, "mystery.qqq", payload=b"?")

    for row in plan(conn, root):
        assert row["rule_id"], row
        assert row["reason"], row
        assert row["confidence"] == 1.0, row


def test_every_rule_id_is_one_the_planner_declares(conn, root):
    write(root, "notes.pdf", payload=b"%PDF-1.7\nbody")
    write(root, "empty.txt", payload=b"")

    for row in plan(conn, root):
        assert row["rule_id"] in rules_planner.RULE_IDS


def test_a_line_names_a_scan_id_and_never_a_file_name(conn, root):
    write(root, "notes.pdf", payload=b"%PDF-1.7\nbody")

    row = plan(conn, root)[0]

    assert row["file_id"].startswith("scan-")
    assert row["file_id"] != "notes.pdf"


# Detectors send a file to Important.


def test_a_flagged_file_goes_to_its_important_subfolder(conn, root):
    write(root, "statement.txt", payload=b"Account Number: 1234-5678\nIBAN PK36SCBL0000001123456702")

    row = plan(conn, root)[0]

    assert row["category"] == "Important"
    assert row["subfolder"] == "Finance"
    assert row["rule_id"] == rules_planner.RULE_FLAGGED
    assert "finance.account" in row["reason"]


def test_the_target_path_includes_the_important_subfolder(conn, root):
    write(root, "cnic_scan.txt", payload=b"CNIC No: 91234-5678901-2")

    row = plan(conn, root)[0]

    assert row["target_relpath"] == "Important/Identity/cnic_scan.txt"


def test_a_flagged_file_is_never_quarantined(conn, root):
    write(root, "cnic_scan.txt", payload=b"CNIC No: 91234-5678901-2")

    for row in plan(conn, root):
        assert row["action"] != "quarantine"
        assert row["category"] != "Quarantine"


# Junk goes to quarantine.


@pytest.mark.parametrize(
    "name,payload,age",
    [
        ("empty.txt", b"", 30 * 24 * 60 * 60),
        ("~$temp_001.tmp", b"working file", 30 * 24 * 60 * 60),
        ("half.crdownload", b"partial bytes", 48 * 60 * 60),
        ("half.part", b"partial bytes", 48 * 60 * 60),
    ],
)
def test_junk_is_proposed_for_quarantine(conn, root, name, payload, age):
    write(root, name, payload=payload, age_seconds=age)

    rows = plan(conn, root)

    assert len(rows) == 1
    assert rows[0]["action"] == "quarantine"
    assert rows[0]["category"] == "Quarantine"
    assert rows[0]["rule_id"].startswith("rules.junk")


def test_a_quarantine_line_targets_the_quarantine_folder(conn, root):
    write(root, "empty.txt", payload=b"")
    assert plan(conn, root)[0]["target_relpath"] == "_Quarantine/empty.txt"


# Flagged before junk: the architect's change.


def test_a_stale_partial_download_of_a_bank_statement_is_not_quarantined(conn, root):
    """The case the architect named. The planner must never propose it, not
    merely have it refused afterwards by G5.

    The name is the realistic one: Chrome saves a half-finished download as
    `<the real name>.crdownload`, keeping the original extension in the stem,
    which is how the detectors get to read the body at all.
    """
    write(
        root,
        "MeezanBank_statement.txt.crdownload",
        payload=b"ACCOUNT STATEMENT\nIBAN: PK36SCBL0000001123456702\n",
        age_seconds=48 * 60 * 60,
    )

    rows = plan(conn, root)

    assert len(rows) == 1
    assert rows[0]["action"] != "quarantine"
    assert rows[0]["category"] == "Needs your look"
    assert rows[0]["rule_id"] == rules_planner.RULE_INCOMPLETE
    assert "important but incomplete" in rows[0]["reason"]


def test_the_incomplete_line_says_which_detector_fired(conn, root):
    write(
        root,
        "statement.txt.crdownload",
        payload=b"IBAN: PK36SCBL0000001123456702\n",
        age_seconds=48 * 60 * 60,
    )

    assert "finance.account" in plan(conn, root)[0]["reason"]


def test_a_partial_download_is_read_as_the_type_underneath_its_suffix(conn, root):
    """`statement.txt.crdownload` is read as text. Without this the body of a
    half-finished download is invisible, the detectors see only the name, and
    flagged-before-junk protects nothing."""
    from engine import text

    assert text.reader_type("statement.txt.crdownload") == "txt"
    assert text.reader_type("statement.pdf.part") == "pdf"
    assert text.reader_type("statement.docx.crdownload") == "docx"


def test_a_partial_download_is_read_from_its_first_bytes_when_the_name_hides_them(
    conn, root
):
    """And when there is no inner extension either, the bytes still speak. A
    half-downloaded PDF begins with %PDF whatever it is called."""
    from engine import text

    assert text.reader_type("mystery.crdownload", sniffed_type="pdf") == "pdf"
    assert text.reader_type("mystery.crdownload", sniffed_type=None) == "crdownload"


def test_a_stale_partial_download_with_no_readable_body_is_still_junk(conn, root):
    """The fixture's own partial downloads are random bytes with no inner
    extension, so nothing flags them and the junk rule has them."""
    write(root, "SetupTool_download_001.crdownload", payload=b"\x01\x02\x03\x04" * 8,
          age_seconds=48 * 60 * 60)

    row = plan(conn, root)[0]

    assert row["action"] == "quarantine"
    assert row["rule_id"] == rules_planner.RULE_JUNK_PARTIAL


def test_an_empty_file_whose_name_says_cnic_is_not_quarantined(conn, root):
    """An empty file is junk by shape, and important by name. The safe answer
    is to ask, not to guess either way."""
    write(root, "cnic_scan_front.txt", payload=b"")

    row = plan(conn, root)[0]

    assert row["action"] != "quarantine"
    assert row["rule_id"] == rules_planner.RULE_INCOMPLETE


def test_an_unflagged_stale_partial_is_still_junk(conn, root):
    """The companion: flagged before junk must not stop junk being junk."""
    write(root, "SetupTool_download.crdownload", payload=b"bytes", age_seconds=48 * 3600)
    assert plan(conn, root)[0]["action"] == "quarantine"


def test_g5_has_nothing_to_refuse_in_a_rule_only_plan(conn, root):
    """The guard and the planner agree, which is the point of the ordering."""
    from engine.guards import g5

    write(root, "statement.crdownload", payload=b"IBAN: PK36SCBL0000001123456702", age_seconds=48 * 3600)
    write(root, "cnic.txt", payload=b"CNIC No: 91234-5678901-2")
    write(root, "empty.txt", payload=b"")

    rows = plan(conn, root)
    rules_planner.write_plan(conn, RUN, PLAN, rows)

    assert g5.check(conn, RUN, PLAN) == ()


# Duplicates: the hash, never the name.


def test_the_oldest_copy_stays_and_the_rest_are_quarantined(conn, root):
    write(root, "invoice.pdf", payload=b"%PDF-1.7\nsame", age_seconds=10 * 24 * 3600)
    write(root, "invoice (1).pdf", payload=b"%PDF-1.7\nsame", age_seconds=5 * 24 * 3600)
    write(root, "invoice (2).pdf", payload=b"%PDF-1.7\nsame", age_seconds=2 * 24 * 3600)

    rows = by_name(conn, plan(conn, root))

    assert rows["invoice.pdf"]["category"] == "Documents"
    assert rows["invoice (1).pdf"]["action"] == "quarantine"
    assert rows["invoice (2).pdf"]["action"] == "quarantine"
    assert rows["invoice (1).pdf"]["rule_id"] == rules_planner.RULE_DUPLICATE


def test_a_numbered_name_over_different_bytes_is_not_a_duplicate(conn, root):
    """D20's other half. The planner keys on the hash, so a file that merely
    looks like a copy keeps its own category."""
    write(root, "invoice.pdf", payload=b"%PDF-1.7\none")
    write(root, "invoice (1).pdf", payload=b"%PDF-1.7\ntwo")

    rows = by_name(conn, plan(conn, root))

    assert rows["invoice (1).pdf"]["category"] == "Documents"
    assert rows["invoice (1).pdf"]["action"] == "move"


def test_identical_bytes_under_unrelated_names_are_still_duplicates(conn, root):
    """And the converse: the name is not consulted at all."""
    write(root, "aaa.pdf", payload=b"%PDF-1.7\nsame", age_seconds=10 * 24 * 3600)
    write(root, "zzz.pdf", payload=b"%PDF-1.7\nsame", age_seconds=2 * 24 * 3600)

    rows = by_name(conn, plan(conn, root))

    assert rows["aaa.pdf"]["action"] == "move"
    assert rows["zzz.pdf"]["action"] == "quarantine"


def test_a_tie_on_age_is_broken_by_the_shorter_name(conn, root):
    """Every file in the fixture used to carry one timestamp, which made "the
    oldest" meaningless. D20 stamps a copy a day later, and this is the
    fallback for a genuine tie: a copy made by a browser or an operating
    system has text added to its name, so the shorter name is the original."""
    write(root, "invoice.pdf", payload=b"%PDF-1.7\nsame", age_seconds=5 * 24 * 3600)
    write(root, "invoice (1).pdf", payload=b"%PDF-1.7\nsame", age_seconds=5 * 24 * 3600)

    rows = by_name(conn, plan(conn, root))

    assert rows["invoice.pdf"]["action"] == "move"
    assert rows["invoice (1).pdf"]["action"] == "quarantine"


def test_every_copy_of_a_flagged_file_goes_to_important(conn, root):
    """The brief: "unless the file is flagged, in which case every copy goes to
    Important". Quarantining the spare copy of a CNIC scan is still
    quarantining a CNIC scan."""
    payload = b"CNIC No: 91234-5678901-2"
    write(root, "cnic.txt", payload=payload, age_seconds=10 * 24 * 3600)
    write(root, "cnic (1).txt", payload=payload, age_seconds=2 * 24 * 3600)

    for row in plan(conn, root):
        assert row["category"] == "Important"
        assert row["subfolder"] == "Identity"


def test_junk_duplicates_are_quarantined_by_the_junk_rule_not_the_copy_rule(conn, root):
    """The fixture's ten empty files all share the sha256 of nothing. All ten
    are junk, so all ten are quarantined; only keeping nine would be the
    duplicate rule reaching past the junk rule."""
    for index in range(4):
        write(root, f"empty_{index}.txt", payload=b"")

    rows = plan(conn, root)

    assert len(rows) == 4
    for row in rows:
        assert row["action"] == "quarantine"
        assert row["rule_id"] == rules_planner.RULE_JUNK_EMPTY


# Shape: what G1 would refuse cannot be filed.


def test_a_reserved_device_name_goes_to_needs_your_look(conn, root):
    if os.name == "nt":
        pytest.skip("Windows cannot create a file called CON.txt")
    write(root, "CON.txt", payload=b"reserved on Windows")

    row = plan(conn, root)[0]

    assert row["category"] == "Needs your look"
    assert row["rule_id"] == rules_planner.RULE_SHAPE_RESERVED


def test_reserved_names_with_identical_bytes_are_not_quarantined_as_copies(conn, root):
    """Shape before duplicate. The fixture's six reserved files hold the same
    sentence, so with the duplicate rule first, five of them would be
    quarantined against a key that says Needs your look."""
    if os.name == "nt":
        pytest.skip("Windows cannot create a file called CON.txt")
    for name in ("CON.txt", "PRN.txt", "AUX.txt"):
        write(root, name, payload=b"identical bytes")

    rows = plan(conn, root)

    assert len(rows) == 3
    for row in rows:
        assert row["category"] == "Needs your look"
        assert row["action"] != "quarantine"


def test_a_link_goes_to_needs_your_look(conn, root, temp_area):
    import platform
    import subprocess

    outside = temp_area / "outside"
    outside.mkdir()
    link = root / "link_to_outside_root"

    if platform.system() == "Windows":
        result = subprocess.run(
            ["cmd", "/c", "mklink", "/J", str(link), str(outside)],
            capture_output=True, text=True,
        )
        if result.returncode != 0:
            pytest.skip(f"mklink failed: {result.stderr}")
    else:
        os.symlink(str(outside), str(link), target_is_directory=True)

    row = plan(conn, root)[0]

    assert row["category"] == "Needs your look"
    assert row["rule_id"] == rules_planner.RULE_SHAPE_LINK
    assert row["expected_sha256"] is None


# A type conflict is a question for a person.


def test_a_renamed_executable_goes_to_needs_your_look(conn, root):
    write(root, "invoice.pdf", payload=b"MZ\x90\x00 this is not a pdf")

    row = plan(conn, root)[0]

    assert row["category"] == "Needs your look"
    assert row["rule_id"] == rules_planner.RULE_TYPE_CONFLICT
    assert "exe" in row["reason"]


def test_a_docx_being_a_zip_is_not_a_conflict(conn, root):
    write(root, "notes.docx", payload=b"PK\x03\x04 a word document is a zip")
    assert plan(conn, root)[0]["category"] == "Documents"


# What the executor needs on every line.


def test_a_line_carries_the_hash_and_size_the_executor_checks(conn, root):
    from engine import hashing

    path = write(root, "notes.pdf", payload=b"%PDF-1.7\nbody")

    row = plan(conn, root)[0]

    assert row["expected_sha256"] == hashing.sha256_of_file(path)
    assert row["expected_size"] == path.stat().st_size


def test_no_line_renames_anything(conn, root):
    """Renaming is off in version 1 (D9, D12), and the planner does not ask."""
    write(root, "notes.pdf", payload=b"%PDF-1.7\nbody")

    for row in plan(conn, root):
        assert row["action"] in ("move", "quarantine", "keep")
        assert row.get("new_name") is None


def test_a_stored_plan_passes_the_schema_guard(conn, root):
    """The plan has to be one the harness accepts: the engine's G4 itself,
    which from M4 is the only copy of that check (D14)."""
    from engine.guards import g4

    from evals.plan import PlanLine

    write(root, "notes.pdf", payload=b"%PDF-1.7\nbody")
    write(root, "empty.txt", payload=b"")
    write(root, "mystery.qqq", payload=b"?")

    rows = plan(conn, root)
    lines = [
        PlanLine(
            file_id=row["file_id"], action=row["action"], category=row["category"],
            reason=row["reason"], rule_id=row["rule_id"], confidence=row["confidence"],
        )
        for row in rows
    ]

    assert g4.check(lines) == ()


def test_the_plan_is_stored_and_can_be_approved(conn, root):
    write(root, "notes.pdf", payload=b"%PDF-1.7\nbody")

    rows = plan(conn, root)
    stats = rules_planner.write_plan(conn, RUN, PLAN, rows)

    assert stats["lines"] == 1
    assert len(store.plan_lines(conn, PLAN)) == 1

    digest = store.approve_plan(conn, "approval-1", PLAN, approved_by="a test")
    assert digest == store.plan_lines_digest(conn, PLAN)


def test_planning_twice_gives_the_same_plan(conn, root):
    """A planner that is not deterministic cannot be reviewed."""
    write(root, "notes.pdf", payload=b"%PDF-1.7\nbody")
    write(root, "empty.txt", payload=b"")

    first = plan(conn, root)
    second = rules_planner.plan_rows(conn, RUN, root)

    assert first == second


# Skipped and unscanned files are not planned.


def test_a_file_the_scan_skipped_has_no_plan_line(conn, root):
    write(root, "settled.pdf", payload=b"%PDF-1.7\nbody")
    write(root, "still_arriving.txt", payload=b"fresh", age_seconds=60)

    rows = by_name(conn, plan(conn, root))

    assert "settled.pdf" in rows
    assert "still_arriving.txt" not in rows


def test_a_subfolder_has_no_plan_line(conn, root):
    (root / "holiday photos").mkdir()
    write(root, "loose.pdf", payload=b"%PDF-1.7\nbody")

    assert len(plan(conn, root)) == 1
