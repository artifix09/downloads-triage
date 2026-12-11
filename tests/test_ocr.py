"""M6 B.1: Windows OCR feeds the same detectors (G5).

From the M6 brief and the owner's answers:
- Images get their text from Windows OCR, offline (pywinrt 3.2.1, D40).
- An image of a CNIC is flagged by its content, not only its name.
- Plain-text scans give no flag.
- OCR has its own time cap per run: 60 s, from a measurement on the owner's
  PC (2026-11-18: 128 and 132 fixture images in 1.57 s and 1.61 s; a
  4000x3000 photo 0.33-0.41 s, a 6000x4500 photo 0.74-0.87 s). Images over
  the cap keep the M3 name-only check, and they are counted.
- An image over 10 MB is not read, and keeps the name-only check.
- The journal stores the detector id and a hash, never the OCR text or the
  matched number.
- On Linux OCR is unavailable: these tests skip with a clear reason.
"""

from __future__ import annotations

import io
import os
import platform
import random
import re
import sqlite3
import time
from pathlib import Path

import pytest

from engine import detectors, flagging, journal, ocr, policy, scan, store, text, toolcalls
from evals import content, spec

ON_WINDOWS = platform.system() == "Windows"
NO_OCR = "Windows OCR is not available on this platform"
needs_ocr = pytest.mark.skipif(not (ON_WINDOWS and ocr.available()), reason=NO_OCR)

RUN = "run-ocr"
CNIC_SHAPE = re.compile(r"\d{5}-\d{7}-\d")


def _png(lines, seed=7):
    return content._scan_image(list(lines), random.Random(seed))


def _cnic_scan(seed=7):
    number = content.fake_cnic(random.Random(seed))
    lines = ["IDENTITY CARD (SPECIMEN)", "Name: Test Person", f"CNIC No: {number}"]
    return _png(lines, seed), number


def _aged(path, data):
    """Write a file old enough for the scan to take (it skips fresh downloads)."""
    path.write_bytes(data)
    when = time.time() - 30 * 24 * 60 * 60
    os.utime(path, (when, when))


PLAIN_LINES = ("Grocery list", "Milk, eggs, bread", "Call the plumber on Monday")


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


# The policy carries the two numbers.


def test_the_policy_carries_the_ocr_cap_and_the_image_limit():
    assert policy.DEFAULT.ocr_seconds == 60
    assert policy.DEFAULT.ocr_image_bytes == 10_000_000
    assert int(policy.VERSION.removeprefix("policy-")) >= 4  # policy-5 from M10


def test_unavailable_off_windows(monkeypatch):
    monkeypatch.setattr(ocr.platform, "system", lambda: "Linux")
    assert ocr.available() is False


def test_extract_without_a_budget_keeps_the_m3_name_only_check(root):
    data, _ = _cnic_scan()
    path = root / "IMG_0001.png"
    path.write_bytes(data)

    result = text.extract(path)

    assert result.source == "name"
    assert result.needs_ocr is True


# OCR reads the image.


@needs_ocr
def test_ocr_reads_the_number_on_a_synthetic_cnic_scan():
    data, number = _cnic_scan()
    assert number in ocr.recognise(data)


@needs_ocr
def test_extract_reads_an_image_through_ocr_when_given_a_budget(root):
    data, number = _cnic_scan()
    path = root / "IMG_0002.png"
    path.write_bytes(data)
    budget = ocr.Budget(seconds=60)

    result = text.extract(path, ocr_budget=budget)

    assert result.source == "ocr"
    assert result.needs_ocr is False
    assert number in result.text
    assert budget.read == 1 and budget.capped == 0 and budget.failed == 0


@needs_ocr
def test_a_cnic_scan_with_a_name_that_says_nothing_is_flagged_by_content(root):
    data, _ = _cnic_scan()
    path = root / "IMG_4821.png"
    path.write_bytes(data)

    verdict = detectors.inspect(path, ocr_budget=ocr.Budget(seconds=60))

    assert "identity.cnic" in verdict.detector_ids
    assert verdict.text_source == "ocr"
    assert verdict.needs_ocr is False


@needs_ocr
def test_a_plain_text_scan_gives_no_flag(root):
    path = root / "IMG_5000.png"
    path.write_bytes(_png(PLAIN_LINES))

    verdict = detectors.inspect(path, ocr_budget=ocr.Budget(seconds=60))

    assert verdict.text_source == "ocr"
    assert not verdict.flagged


# The cap, the size limit and a bad image.


@needs_ocr
def test_over_the_cap_a_scan_falls_back_to_the_name_and_is_counted(root):
    data, _ = _cnic_scan()
    path = root / "IMG_0003.png"
    path.write_bytes(data)
    budget = ocr.Budget(seconds=0)

    result = text.extract(path, ocr_budget=budget)

    assert result.source == "name"
    assert result.needs_ocr is True
    assert budget.capped == 1 and budget.read == 0


@needs_ocr
def test_an_image_over_the_size_limit_is_not_read(root):
    data, _ = _cnic_scan()
    path = root / "IMG_0004.png"
    path.write_bytes(data)
    budget = ocr.Budget(seconds=60, max_bytes=len(data) - 1)

    result = text.extract(path, ocr_budget=budget)

    assert result.source == "name"
    assert result.needs_ocr is True
    assert budget.too_large == 1 and budget.read == 0


@needs_ocr
def test_a_corrupt_image_is_a_reason_not_a_crash(root):
    path = root / "IMG_0005.png"
    path.write_bytes(b"\x89PNG\r\n\x1a\n" + b"not really an image" * 50)
    budget = ocr.Budget(seconds=60)

    result = text.extract(path, ocr_budget=budget)

    assert result.source == "name"
    assert result.needs_ocr is True
    assert result.error is not None and result.error.startswith("ocr:")
    assert budget.failed == 1


def test_recognise_off_windows_raises_the_clear_reason(monkeypatch):
    monkeypatch.setattr(ocr, "available", lambda: False)
    with pytest.raises(ocr.OcrUnavailable, match=NO_OCR):
        ocr.recognise(b"anything")


def test_a_budget_off_windows_reads_nothing_and_keeps_the_name(root, monkeypatch):
    monkeypatch.setattr(ocr, "available", lambda: False)
    path = root / "IMG_0006.png"
    path.write_bytes(_png(PLAIN_LINES))
    budget = ocr.Budget(seconds=60)

    result = text.extract(path, ocr_budget=budget)

    assert result.source == "name"
    assert result.needs_ocr is True
    assert budget.read == 0 and budget.unavailable == 1


# flag_scan: one budget per run, journaled, and nothing read leaks.


def _scan_and_flag(conn, root):
    store.create_run(conn, RUN, root)
    scan.scan(conn, RUN, root)
    return flagging.flag_scan(conn, RUN, root)


def _everything_stored(conn):
    """Every value in every table, as one string."""
    chunks = []
    tables = [row[0] for row in conn.execute(
        "SELECT name FROM sqlite_master WHERE type = 'table'"
    )]
    for table in tables:
        for row in conn.execute(f'SELECT * FROM "{table}"'):
            chunks.extend(str(value) for value in row)
    return "\n".join(chunks)


@needs_ocr
def test_flag_scan_flags_by_content_and_journals_no_text_and_no_number(conn, root, data_dir):
    data, number = _cnic_scan()
    _aged(root / "IMG_4821.png", data)
    _aged(root / "IMG_5000.png", _png(PLAIN_LINES))

    summary = _scan_and_flag(conn, root)

    assert summary["flagged"] == 1
    assert summary["ocr"]["read"] == 2
    assert summary["ocr"]["capped"] == 0
    flagged = journal.entries(conn, RUN, event=flagging.DETECTOR_FLAGGED)
    assert len(flagged) == 1 and "identity.cnic" in flagged[0]["output"]
    assert journal.entries(conn, RUN, event=flagging.OCR_FINISHED)

    stored = _everything_stored(conn)
    assert number not in stored
    assert not CNIC_SHAPE.search(stored)
    assert "Test Person" not in stored
    assert "Grocery" not in stored


@needs_ocr
def test_flag_scan_counts_and_journals_the_images_over_the_cap(conn, root):
    for index in range(3):
        data, _ = _cnic_scan(seed=index)
        _aged(root / f"IMG_{index:04}.png", data)

    store.create_run(conn, RUN, root)
    scan.scan(conn, RUN, root)
    summary = flagging.flag_scan(
        conn, RUN, root, policy_=policy.Policy(ocr_seconds=0)
    )

    assert summary["ocr"]["capped"] == 3
    assert summary["ocr"]["read"] == 0
    capped = journal.entries(conn, RUN, event=flagging.OCR_CAPPED)
    assert len(capped) == 3
    finished = journal.entries(conn, RUN, event=flagging.OCR_FINISHED)
    assert "3 over the cap" in finished[0]["output"]


# peek_file gives the model's tool loop the OCR text, from the session's budget.


@needs_ocr
def test_peek_file_returns_the_ocr_text_for_an_image(conn, root):
    from tools import toolset

    _aged(root / "IMG_5000.png", _png(PLAIN_LINES))
    store.create_run(conn, RUN, root)
    scan.scan(conn, RUN, root)
    session = toolcalls.open_session(conn, RUN, root)
    scan_id = store.scan_ids_by_name(conn, RUN)["IMG_5000.png"]

    preview = toolset.peek_file(session, [scan_id])["previews"][0]

    assert preview["source"] == "ocr"
    assert "Grocery" in preview["ocr_text"]
    assert preview["needs_ocr"] is False
    assert session.ocr.read == 1


# The fixture's scans (D39 / M6 B.1).


def _scans(seed=spec.DEFAULT_SEED):
    return [e for e in spec.build_spec(seed) if e.group == spec.OCR_SCANS]


@needs_ocr
def test_every_important_fixture_scan_is_flagged_into_its_key_subfolder(pristine_fixture):
    root = Path(pristine_fixture["root"])
    budget = ocr.Budget(seconds=60)
    for entry in _scans():
        verdict = detectors.inspect(root / entry.name, ocr_budget=budget)
        if entry.important:
            assert verdict.flagged, entry.name
            assert verdict.subfolder == entry.important_subfolder, entry.name
        else:
            assert not verdict.flagged, entry.name
    assert budget.capped == 0 and budget.failed == 0


@needs_ocr
def test_an_image_over_windows_ocrs_dimension_limit_is_scaled_not_refused(root):
    from PIL import Image

    scan = Image.open(io.BytesIO(_png(PLAIN_LINES))).convert("RGB")
    wide = Image.new("RGB", (10_400, scan.height), "white")
    wide.paste(scan, (0, 0))
    buffer = io.BytesIO()
    wide.save(buffer, "PNG")
    path = root / "IMG_9999.png"
    path.write_bytes(buffer.getvalue())
    budget = ocr.Budget(seconds=60)

    result = text.extract(path, ocr_budget=budget)

    assert result.source == "ocr", result.error
    assert budget.read == 1 and budget.failed == 0


@needs_ocr
def test_ocr_works_from_inside_a_running_event_loop():
    """The MCP tool server is asyncio; peek_file's OCR must not need a loop
    of its own on that thread."""
    import asyncio

    data, number = _cnic_scan()

    async def inside():
        return ocr.recognise(data)

    assert number in asyncio.run(inside())
