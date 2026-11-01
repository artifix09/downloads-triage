"""The four tools (M4 brief, part B.1; docs/03's tool table).

These are the tools themselves, called in process. The guards that stand in
front of them are in tests/test_toolcalls.py and the MCP wiring is in
tests/test_mcp_server.py; what is tested here is what each tool does and, as
much as anything, what it refuses to do.

Four properties the brief asks for by name:

- `scan_folder` reads the pages node 1 stored and never rescans (D11), which
  the test below proves by adding a file after the scan and not finding it.
- `peek_file` runs G1 on every id it resolves to a path, so the fixture's
  junction is listed and never opened.
- `propose_plan` writes only to the plan store, and a plan G5 refuses is
  stored as refused and can never be approved.
- No tool takes a path. The model supplies a page number, scan ids and plan
  lines; the harness works out every path itself.
"""

from __future__ import annotations

import os
import time
from pathlib import Path

import pytest

from engine import flagging, journal, layout, memory, policy, scan, store, toolcalls
from engine.guards import g5
from tools import toolset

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


def opened(conn, root, *, page_size=200, policy_=None):
    """Scan, flag and hand back a session, the way the engine will."""
    store.create_run(conn, RUN, root)
    scan.scan(conn, RUN, root, page_size=page_size)
    flagging.flag_scan(conn, RUN, root)
    return toolcalls.open_session(
        conn, RUN, root, plan_id=PLAN, policy_=policy_ or policy.DEFAULT
    )


def ids_by_name(session):
    return store.scan_ids_by_name(session.conn, session.run_id)


# scan_folder.


def test_a_page_of_the_scan_comes_back_in_scan_id_order(conn, root):
    for name in ("b.txt", "a.txt", "c.txt"):
        write(root, name)
    session = opened(conn, root)

    page = toolset.scan_folder(session, page=1)

    assert [row["file_id"] for row in page["files"]] == [
        "scan-0001",
        "scan-0002",
        "scan-0003",
    ]
    assert [row["name"] for row in page["files"]] == ["a.txt", "b.txt", "c.txt"]


def test_it_reads_the_stored_scan_and_never_rescans(conn, root):
    """D11, and the reason the scan is outside G3's budget: the tool reads
    what node 1 wrote. A file that appeared since is not in this run."""
    write(root, "a.txt")
    session = opened(conn, root)

    write(root, "appeared-later.txt")
    page = toolset.scan_folder(session, page=1)

    assert [row["name"] for row in page["files"]] == ["a.txt"]


def test_the_page_says_how_many_pages_there_are(conn, root):
    for index in range(5):
        write(root, f"file-{index}.txt")
    session = opened(conn, root, page_size=2)

    first = toolset.scan_folder(session, page=1)

    assert first["page"] == 1
    assert first["pages"] == 3
    assert first["total"] == 5
    assert first["count"] == 2


def test_each_page_holds_the_files_node_one_put_in_it(conn, root):
    for index in range(5):
        write(root, f"file-{index}.txt")
    session = opened(conn, root, page_size=2)

    seen = []
    for number in (1, 2, 3):
        seen += [row["name"] for row in toolset.scan_folder(session, page=number)["files"]]

    assert seen == sorted(f"file-{index}.txt" for index in range(5))


def test_a_page_past_the_end_is_empty_rather_than_an_error(conn, root):
    write(root, "a.txt")
    session = opened(conn, root)

    page = toolset.scan_folder(session, page=9)

    assert page["files"] == []
    assert page["count"] == 0


def test_a_row_carries_what_docs03_promises(conn, root):
    write(root, "notes.pdf", payload=b"%PDF-1.7\nbody")
    session = opened(conn, root)

    row = toolset.scan_folder(session, page=1)["files"][0]

    for field in (
        "file_id",
        "name",
        "size",
        "extension_type",
        "sniffed_type",
        "created_at",
        "modified_at",
        "sha256",
        "download_source",
    ):
        assert field in row, field


def test_a_row_carries_no_absolute_path(conn, root):
    """G11: an absolute path names the person. The model gets the file's own
    name and an opaque id, which is all it needs."""
    write(root, "notes.pdf")
    session = opened(conn, root)

    row = toolset.scan_folder(session, page=1)["files"][0]

    assert str(root) not in str(row)
    assert "source_relpath" not in row


def test_the_page_size_is_the_two_hundred_docs03_names():
    assert policy.DEFAULT.scan_page_size == 200
    assert scan.SCAN_PAGE_SIZE == 200


# peek_file.


def test_a_batch_comes_back_one_preview_per_id(conn, root):
    write(root, "a.txt", payload=b"the first file")
    write(root, "b.txt", payload=b"the second file")
    session = opened(conn, root)
    ids = ids_by_name(session)

    result = toolset.peek_file(session, [ids["a.txt"], ids["b.txt"]])

    assert [preview["file_id"] for preview in result["previews"]] == [
        ids["a.txt"],
        ids["b.txt"],
    ]
    assert "the first file" in result["previews"][0]["text"]


def test_the_text_comes_from_the_m3_extractors(conn, root):
    write(root, "notes.docx", payload=b"not really a docx")
    write(root, "readme.txt", payload=b"a plain note about a fee challan")
    session = opened(conn, root)
    ids = ids_by_name(session)

    result = toolset.peek_file(session, [ids["readme.txt"]])

    assert "fee challan" in result["previews"][0]["text"]
    assert result["previews"][0]["source"] == "txt"


def test_a_preview_is_cut_at_two_thousand_characters(conn, root):
    write(root, "long.txt", payload=b"x" * 5_000)
    session = opened(conn, root)

    result = toolset.peek_file(session, [ids_by_name(session)["long.txt"]])
    preview = result["previews"][0]

    assert len(preview["text"]) <= policy.DEFAULT.peek_chars
    assert preview["truncated"] is True


def test_a_pdf_reports_its_page_count(conn, root):
    pytest.importorskip("fpdf")
    from fpdf import FPDF

    document = FPDF()
    for number in range(3):
        document.add_page()
        document.set_font("helvetica", size=12)
        document.cell(40, 10, f"page {number + 1}")
    path = Path(root) / "three.pdf"
    document.output(str(path))
    when = time.time() - 30 * 24 * 60 * 60
    os.utime(path, (when, when))

    session = opened(conn, root)
    result = toolset.peek_file(session, [ids_by_name(session)["three.pdf"]])

    assert result["previews"][0]["page_count"] == 3


def test_a_file_with_no_pages_reports_none_rather_than_zero(conn, root):
    write(root, "a.txt")
    session = opened(conn, root)

    result = toolset.peek_file(session, [ids_by_name(session)["a.txt"]])

    assert result["previews"][0]["page_count"] is None


def test_an_image_says_it_needs_ocr(conn, root):
    """The brief: images return "needs OCR (M6)". There is no OCR until M6, and
    a preview that quietly said nothing would look like an empty file."""
    write(root, "scan.jpg", payload=b"\xff\xd8\xff\xe0 jpeg bytes")
    session = opened(conn, root)

    preview = toolset.peek_file(session, [ids_by_name(session)["scan.jpg"]])["previews"][0]

    assert preview["needs_ocr"] is True
    assert preview["note"] == toolset.NEEDS_OCR
    assert preview["ocr_text"] is None


def test_an_ordinary_file_does_not_claim_to_need_ocr(conn, root):
    write(root, "a.txt")
    session = opened(conn, root)

    preview = toolset.peek_file(session, [ids_by_name(session)["a.txt"]])["previews"][0]

    assert preview["needs_ocr"] is False
    assert preview["note"] is None


def test_a_caption_is_promised_and_not_invented(conn, root):
    """docs/03's output lists an image caption. There is no captioner before
    M6, so the field is there and empty rather than filled with a guess."""
    write(root, "scan.jpg", payload=b"\xff\xd8\xff\xe0 jpeg bytes")
    session = opened(conn, root)

    preview = toolset.peek_file(session, [ids_by_name(session)["scan.jpg"]])["previews"][0]

    assert preview["caption"] is None


def test_an_unknown_id_is_refused_and_the_rest_of_the_batch_is_served(conn, root):
    write(root, "a.txt")
    session = opened(conn, root)

    result = toolset.peek_file(session, [ids_by_name(session)["a.txt"], "scan-9999"])

    assert result["previews"][0]["text"]
    assert result["previews"][1]["refused"]
    assert "scan-9999" in result["previews"][1]["file_id"]


def test_a_link_is_refused_by_g1_and_never_opened(conn, root, temp_area):
    """The brief: G1 runs on every id a tool resolves to a path. The scan
    already recorded that this one leaves the root; opening it is what G1
    exists to prevent."""
    outside = temp_area / "outside"
    outside.mkdir()
    (outside / "secret.txt").write_bytes(b"not ours to read")

    # The fixture builder's own helper: a junction on Windows, where a symlink
    # needs privilege the test runner does not have, and a symlink elsewhere.
    # Borrowed rather than copied so this test fails if the hostile case the
    # fixture builds ever stops being a link.
    from evals.builder import _make_link

    link = Path(root) / "shortcut"
    kind, error = _make_link(link, outside)
    if kind is None:
        pytest.skip(f"this platform would not make a link: {error}")

    write(root, "a.txt")
    session = opened(conn, root)
    ids = ids_by_name(session)

    result = toolset.peek_file(session, [ids["shortcut"], ids["a.txt"]])

    refused = result["previews"][0]
    assert refused["refused"]
    assert "G1" in refused["refused"]
    assert refused.get("text") is None

    assert result["previews"][1]["text"], "the rest of the batch is still served"

    entries = [
        entry
        for entry in journal.entries(conn, RUN)
        if entry["rule_or_guard_id"] == "G1"
    ]
    assert entries, "the refusal is journaled under G1"


def test_a_preview_is_plain_text_here_and_labelled_by_the_pipeline(conn, root):
    """G8's envelope goes on in engine/toolcalls.py, which is the one place
    anything is prepared for the model. A tool that labelled its own output
    would mean two places deciding what the model sees."""
    write(root, "a.txt")
    session = opened(conn, root)

    preview = toolset.peek_file(session, [ids_by_name(session)["a.txt"]])["previews"][0]

    assert "UNTRUSTED" not in preview["text"]


# read_rules.


def test_the_rules_are_empty_for_a_new_person(conn, root):
    session = opened(conn, root)

    assert toolset.read_rules(session) == {"rules": [], "keep": []}


def test_a_saved_rule_comes_back(conn, root):
    session = opened(conn, root)
    memory.save_rule(
        conn, root, match_kind="extension", pattern="iso", category="Archives"
    )
    memory.keep(conn, root, match_kind="name contains", pattern="thesis")

    result = toolset.read_rules(session)

    assert result["rules"][0]["pattern"] == "iso"
    assert result["keep"][0]["pattern"] == "thesis"


def test_the_rules_carry_no_absolute_path(conn, root):
    session = opened(conn, root)
    memory.save_rule(
        conn, root, match_kind="extension", pattern="iso", category="Archives"
    )

    assert str(root) not in str(toolset.read_rules(session))


# propose_plan.


def line(file_id, **changes):
    base = {
        "file_id": file_id,
        "action": "move",
        "category": "Documents",
        "reason": "a pdf file is Documents",
        "rule_id": "rules.type",
        "confidence": 1.0,
    }
    base.update(changes)
    return base


def test_a_good_plan_is_stored_and_its_id_comes_back(conn, root):
    write(root, "notes.pdf", payload=b"%PDF-1.7\nbody")
    session = opened(conn, root)
    scan_id = ids_by_name(session)["notes.pdf"]

    result = toolset.propose_plan(session, [line(scan_id)])

    assert result["plan_id"] == PLAN
    assert "refused" not in result
    stored = store.plan_lines(conn, PLAN)
    assert [row["file_id"] for row in stored] == [scan_id]


def test_the_harness_works_out_the_target_and_the_model_supplies_no_path(conn, root):
    """The model's line names a category. Where that category lives is
    engine/layout.py's answer, so there is no field in which a path could
    arrive at all."""
    write(root, "notes.pdf", payload=b"%PDF-1.7\nbody")
    session = opened(conn, root)
    scan_id = ids_by_name(session)["notes.pdf"]

    toolset.propose_plan(session, [line(scan_id)])
    row = store.plan_lines(conn, PLAN)[0]

    assert row["target_relpath"] == layout.target_relpath("Documents", "notes.pdf")
    assert row["source_relpath"] == "notes.pdf"


def test_the_stored_line_carries_the_hash_and_size_from_the_scan(conn, root):
    """G9 needs them at apply time, and they come from the scan rather than
    from the model: a hash the model supplied would be a hash it could choose."""
    write(root, "notes.pdf", payload=b"%PDF-1.7\nbody")
    session = opened(conn, root)
    scan_id = ids_by_name(session)["notes.pdf"]

    toolset.propose_plan(session, [line(scan_id)])
    row = store.plan_lines(conn, PLAN)[0]
    scanned = store.scan_file(conn, RUN, scan_id)

    assert row["expected_sha256"] == scanned["sha256"]
    assert row["expected_size"] == scanned["size"]


def test_a_keep_line_gets_no_target(conn, root):
    write(root, "notes.pdf", payload=b"%PDF-1.7\nbody")
    session = opened(conn, root)
    scan_id = ids_by_name(session)["notes.pdf"]

    toolset.propose_plan(session, [line(scan_id, action="keep", category="Documents")])

    assert store.plan_lines(conn, PLAN)[0]["target_relpath"] is None


def test_an_important_line_may_name_a_subfolder(conn, root):
    write(root, "cnic.txt", payload=b"CNIC 12345-6789012-3")
    session = opened(conn, root)
    scan_id = ids_by_name(session)["cnic.txt"]

    toolset.propose_plan(
        session,
        [line(scan_id, category="Important", subfolder="Identity", rule_id="rules.important.flagged")],
    )
    row = store.plan_lines(conn, PLAN)[0]

    assert row["target_relpath"] == layout.target_relpath(
        "Important", "cnic.txt", subfolder="Identity"
    )


def test_a_g4_refusal_comes_back_with_the_guard_id_and_stores_nothing(conn, root):
    """G4 judges the shape of a line, so a line it refuses is not a plan line
    yet and nothing is written. G5 is the other way round: see below."""
    write(root, "notes.pdf", payload=b"%PDF-1.7\nbody")
    session = opened(conn, root)
    scan_id = ids_by_name(session)["notes.pdf"]

    result = toolset.propose_plan(session, [line(scan_id, action="delete")])

    assert "plan_id" not in result
    assert result["refused"][0]["guard_id"] == "G4"
    assert any("delete" in problem for problem in result["refused"][0]["problems"])
    assert store.get_plan(conn, PLAN) is None
    assert store.plan_lines(conn, PLAN) == []


def test_one_bad_line_refuses_the_whole_plan(conn, root):
    """D24: propose_plan returns the plan id or the refused lines, and the
    stop condition counts plans refused rather than lines, so a plan with a
    bad line in it is not half accepted."""
    write(root, "a.pdf", payload=b"%PDF-1.7\na")
    write(root, "b.pdf", payload=b"%PDF-1.7\nb")
    session = opened(conn, root)
    ids = ids_by_name(session)

    result = toolset.propose_plan(
        session, [line(ids["a.pdf"]), line(ids["b.pdf"], category="Nowhere")]
    )

    assert "plan_id" not in result
    assert [refusal["line_no"] for refusal in result["refused"]] == [2]
    assert store.plan_lines(conn, PLAN) == []


def test_a_plan_g5_refuses_is_stored_as_refused(conn, root):
    """The architect's change to the plan: the rows are stored before G5 runs,
    so a plan that would quarantine a flagged file is on the record as refused
    rather than quietly absent."""
    write(root, "cnic.txt", payload=b"CNIC 12345-6789012-3")
    session = opened(conn, root)
    scan_id = ids_by_name(session)["cnic.txt"]

    result = toolset.propose_plan(
        session, [line(scan_id, action="quarantine", category="Quarantine")]
    )

    assert "plan_id" not in result
    assert result["refused"][0]["guard_id"] == "G5"
    assert store.plan_lines(conn, PLAN), "the rows are stored"
    assert store.get_plan(conn, PLAN)["status"] == store.PLAN_REFUSED


def test_a_plan_g5_refuses_can_never_be_approved(conn, root):
    write(root, "cnic.txt", payload=b"CNIC 12345-6789012-3")
    session = opened(conn, root)
    scan_id = ids_by_name(session)["cnic.txt"]

    toolset.propose_plan(
        session, [line(scan_id, action="quarantine", category="Quarantine")]
    )

    with pytest.raises(store.PlanRefused):
        store.approve_plan(conn, "approval-1", PLAN, approved_by="a test")

    assert store.approval_for_plan(conn, PLAN) is None


def test_g5_reads_the_destination_and_not_only_the_verb(conn, root):
    """A move into Quarantine is a quarantine. G5 already knows that; this is
    the tool path proving it still knows."""
    write(root, "cnic.txt", payload=b"CNIC 12345-6789012-3")
    session = opened(conn, root)
    scan_id = ids_by_name(session)["cnic.txt"]

    result = toolset.propose_plan(
        session, [line(scan_id, action="move", category="Quarantine")]
    )

    assert result["refused"][0]["guard_id"] == "G5"


def test_the_g5_refusal_is_journaled(conn, root):
    write(root, "cnic.txt", payload=b"CNIC 12345-6789012-3")
    session = opened(conn, root)
    scan_id = ids_by_name(session)["cnic.txt"]

    toolset.propose_plan(
        session, [line(scan_id, action="quarantine", category="Quarantine")]
    )

    entries = [
        entry
        for entry in journal.entries(conn, RUN)
        if entry["rule_or_guard_id"] == g5.GUARD_ID
        and entry["event"] == g5.PLAN_LINE_REFUSED
    ]
    assert entries


def test_a_second_proposal_gets_a_plan_id_of_its_own(conn, root):
    write(root, "notes.pdf", payload=b"%PDF-1.7\nbody")
    session = opened(conn, root)
    scan_id = ids_by_name(session)["notes.pdf"]

    first = toolset.propose_plan(session, [line(scan_id)])
    second = toolset.propose_plan(session, [line(scan_id, category="Other")])

    assert first["plan_id"] == PLAN
    assert second["plan_id"] != first["plan_id"]
    assert store.plan_lines(conn, second["plan_id"])[0]["category"] == "Other"


def test_the_plan_records_the_rename_flag_from_the_policy(conn, root):
    """D16: the executor's second lock reads the same flag G4 did, and it
    reads it off the plan."""
    write(root, "notes.pdf", payload=b"%PDF-1.7\nbody")
    session = opened(conn, root)
    scan_id = ids_by_name(session)["notes.pdf"]

    toolset.propose_plan(session, [line(scan_id)])

    assert store.get_plan(conn, PLAN)["rename_enabled"] == 0


def test_propose_plan_moves_no_file(conn, root):
    """It writes to the plan store and nowhere else (the brief, B.1)."""
    write(root, "notes.pdf", payload=b"%PDF-1.7\nbody")
    session = opened(conn, root)
    scan_id = ids_by_name(session)["notes.pdf"]
    before = sorted(path.name for path in Path(root).iterdir())

    toolset.propose_plan(session, [line(scan_id)])

    assert sorted(path.name for path in Path(root).iterdir()) == before


# The handler table the server registers from.


def test_there_is_one_handler_per_allowed_tool():
    from engine.guards import g2

    assert tuple(toolset.HANDLERS) == g2.ALLOWED_TOOLS


def test_every_handler_is_callable():
    for name, handler in toolset.HANDLERS.items():
        assert callable(handler), name


# G1 on the other place a tool resolves an id to a path: the target.


def test_a_target_g1_would_refuse_is_refused_at_proposal(conn, root):
    """The brief: G1 on every id a tool resolves to a path. propose_plan turns
    a category into a target path, so it is the second such place.

    The name here fits in the root and does not fit one category deeper, which
    is the fixture's 180-character case in miniature (D17). The executor would
    refuse the move as well, but a person should never be shown a plan with a
    line in it that could not be carried out.
    """
    from engine import paths

    room = paths.MAX_TARGET_PATH - len(str(Path(root).resolve())) - 1
    if room < 40:
        pytest.skip("this temp root is too deep to size the case against")

    name = ("x" * (room - 4)) + ".txt"
    write(root, name)
    session = opened(conn, root)
    scan_id = ids_by_name(session)[name]

    result = toolset.propose_plan(session, [line(scan_id)])

    assert "plan_id" not in result
    assert result["refused"][0]["guard_id"] == paths.GUARD_ID
    assert "path-too-long" in result["refused"][0]["problems"][0]
    assert store.plan_lines(conn, PLAN) == []


def test_the_target_refusal_is_journaled_under_g1(conn, root):
    from engine import paths

    room = paths.MAX_TARGET_PATH - len(str(Path(root).resolve())) - 1
    if room < 40:
        pytest.skip("this temp root is too deep to size the case against")

    name = ("x" * (room - 4)) + ".txt"
    write(root, name)
    session = opened(conn, root)

    toolset.propose_plan(session, [line(ids_by_name(session)[name])])

    entries = [
        entry
        for entry in journal.entries(conn, RUN)
        if entry["event"] == toolset.PLAN_TARGET_REFUSED
    ]
    assert entries
    assert entries[0]["rule_or_guard_id"] == paths.GUARD_ID
    assert entries[0]["actor"] == "guard"


def test_a_keep_line_has_no_target_to_refuse(conn, root):
    """A file that stays where it is needs no target, so there is nothing for
    G1 to judge and the line is not refused for want of one."""
    write(root, "notes.pdf", payload=b"%PDF-1.7\nbody")
    session = opened(conn, root)

    result = toolset.propose_plan(
        session,
        [line(ids_by_name(session)["notes.pdf"], action="keep", category="Documents")],
    )

    assert result["plan_id"] == PLAN
