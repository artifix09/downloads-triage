"""No generator may embed the current time.

Building the fixture twice in a row is a weak check on its own: both builds land
in the same second, so a leaked timestamp passes unnoticed and only shows up
weeks later as an unreproducible fixture. These tests look for the clock
directly instead.
"""

from __future__ import annotations

import datetime
import random
import re

import pytest

from evals import content, determinism
from evals.spec import build_spec

ENTRIES = {entry.kind: entry for entry in build_spec()}
THIS_YEAR = str(datetime.datetime.now().year).encode("ascii")


def _render(kind, seed=7):
    return content.render(ENTRIES[kind], random.Random(seed))


# Zip rebuilding.


def test_normalise_zip_fixes_every_entry_date():
    raw = determinism.build_zip([("b.txt", b"two"), ("a.txt", b"one")])
    assert determinism.zip_entry_dates(raw) == [determinism.FIXED_ZIP_DATE]


def test_build_zip_is_deterministic_and_order_independent():
    first = determinism.build_zip([("a.txt", b"one"), ("b.txt", b"two")])
    second = determinism.build_zip([("b.txt", b"two"), ("a.txt", b"one")])
    assert first == second


# The three generators that could leak a clock.


@pytest.mark.parametrize("kind", ["rent_agreement", "contract", "document_docx"])
def test_docx_entries_carry_the_fixed_date_not_the_current_time(kind):
    """python-docx stamps each zip entry with the moment it was written."""
    data = _render(kind)
    assert determinism.zip_entry_dates(data) == [determinism.FIXED_ZIP_DATE]
    assert THIS_YEAR not in data


@pytest.mark.parametrize(
    "kind", ["bank_statement", "fbr_return", "degree", "lab_report", "document_pdf"]
)
def test_pdf_creation_date_is_pinned(kind):
    data = _render(kind)
    stamps = re.findall(rb"D:(\d{14})", data)
    assert stamps, "the PDF should carry a creation date"
    for stamp in stamps:
        assert stamp.startswith(b"20200101"), stamp
    assert THIS_YEAR not in data


@pytest.mark.parametrize("kind", ["archive_zip"])
def test_generated_archives_carry_the_fixed_date(kind):
    assert determinism.zip_entry_dates(_render(kind)) == [determinism.FIXED_ZIP_DATE]


@pytest.mark.parametrize("kind", ["cnic_scan", "passport_scan", "screenshot", "photo"])
def test_images_carry_no_timestamp(kind):
    assert THIS_YEAR not in _render(kind)


# Same input, same bytes, for every generator in the spec.


@pytest.mark.parametrize("kind", sorted({e.kind for e in build_spec()} - {"link_out"}))
def test_every_generator_is_reproducible(kind):
    assert _render(kind, seed=11) == _render(kind, seed=11)


@pytest.mark.parametrize(
    "kind", ["cnic_scan", "bank_statement", "document_docx", "photo", "installer_exe"]
)
def test_a_different_seed_changes_the_bytes(kind):
    assert _render(kind, seed=1) != _render(kind, seed=2)


# The synthetic documents must be obviously synthetic.


def _readable_text(data):
    """Pull the text back out of a PDF or a DOCX.

    Neither stores it in the clear: a PDF deflates its content streams and a
    DOCX is a zip. Searching the raw bytes would find nothing and quietly pass,
    so this decompresses first.
    """
    import io
    import zipfile
    import zlib

    if data[:4] == b"PK\x03\x04":
        with zipfile.ZipFile(io.BytesIO(data)) as archive:
            return archive.read("word/document.xml").decode("utf-8", "replace")

    text = []
    for block in re.findall(rb"stream\r?\n(.*?)endstream", data, re.DOTALL):
        try:
            text.append(zlib.decompress(block).decode("latin-1"))
        except zlib.error:
            text.append(block.decode("latin-1"))
    return "".join(text)


@pytest.mark.parametrize(
    "kind",
    ["bank_statement", "fbr_return", "degree", "fee_challan", "lab_report",
     "rent_agreement", "contract"],
)
def test_identity_documents_are_marked_as_test_data(kind):
    """The images carry the marker as pixels, so only the text formats can be
    checked this way; content.py draws it onto every synthetic scan."""
    text = _readable_text(_render(kind))
    assert "TEST ONLY" in text, f"{kind} is missing the TEST ONLY marker"
    assert "SPECIMEN" in text, f"{kind} is missing the SPECIMEN marker"


@pytest.mark.parametrize("kind", ["bank_statement", "fbr_return"])
def test_finance_documents_carry_the_patterns_g5_will_hunt(kind):
    """M3's detectors are graded against this text, so the patterns must
    actually be in it rather than only in the generator's source."""
    text = _readable_text(_render(kind))
    assert re.search(r"\d{5}-\d{7}-\d", text) or "IBAN" in text or "NTN" in text


def test_fake_cnic_numbers_match_the_pattern_g5_will_hunt():
    rng = random.Random(3)
    for _ in range(20):
        assert re.fullmatch(r"\d{5}-\d{7}-\d", content.fake_cnic(rng))


def test_fake_cnics_start_with_nine_so_they_cannot_be_real():
    rng = random.Random(3)
    for _ in range(20):
        assert content.fake_cnic(rng).startswith("9")


def test_fake_ibans_look_like_pakistani_ibans():
    """D23: exactly 24 characters, which is what a Pakistani IBAN is.

    The old shape here allowed 12 or 13 digits after the bank code, giving 20
    or 21 characters, and the detector's length window had been widened to
    accept them. The length is asserted on its own as well as through the
    pattern, because the pattern is the thing most likely to be loosened again.
    """
    rng = random.Random(3)
    for _ in range(20):
        iban = content.fake_iban(rng)
        assert len(iban) == 24
        assert re.fullmatch(r"PK\d{2}TEST\d{16}", iban)


def test_fake_ibans_use_a_bank_code_no_real_bank_uses():
    """TEST, so a stray fixture file can never name a real institution."""
    rng = random.Random(3)
    for _ in range(20):
        assert content.fake_iban(rng)[4:8] == "TEST"
