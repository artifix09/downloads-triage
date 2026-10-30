"""Synthetic file contents, generated from the seed alone.

Everything here is invented. No real person, account, card or organisation
appears, and every document that looks like an identity record carries a visible
TEST ONLY marker so it cannot be mistaken for the real thing if one ever escapes
a temp folder.

The important documents carry the patterns the G5 detectors will look for at M3
— CNIC `#####-#######-#`, IBAN `PK..`, and the tax, degree, contract and medical
keywords — so M3 is graded against text that actually contains what it hunts.
"""

from __future__ import annotations

import io

from fpdf import FPDF
from PIL import Image, ImageDraw

from evals import determinism

TEST_MARKER = "TEST ONLY - SYNTHETIC DATA - NOT A REAL DOCUMENT"

# A fake CNIC is 5 digits, 7 digits, 1 digit. Real ones encode a region in the
# first digits; 9 is unused, so every number here is structurally valid and
# cannot collide with a real one.
def fake_cnic(rng):
    return f"9{rng.randrange(1000, 9999)}-{rng.randrange(1000000, 9999999)}-{rng.randrange(1, 9)}"


# A Pakistani IBAN is exactly 24 characters: PK, two check digits, a four-letter
# bank code and sixteen more (D23). The generator used to emit 21, and the
# detector's length window was widened to accept them, which made the pattern
# agree with this fixture rather than with Pakistan. TEST is used as the bank
# code so no real institution is named.
IBAN_LENGTH = 24


def fake_iban(rng):
    iban = f"PK{rng.randrange(10, 99)}TEST{rng.randrange(10**15, 10**16 - 1)}"
    if len(iban) != IBAN_LENGTH:
        raise AssertionError(
            f"a fake IBAN must be {IBAN_LENGTH} characters, not {len(iban)}: {iban}"
        )
    return iban


def fake_account(rng):
    return f"{rng.randrange(1000, 9999)}-{rng.randrange(10000000, 99999999)}"


def fake_passport(rng):
    return f"XT{rng.randrange(1000000, 9999999)}"


def _text_pdf(lines):
    pdf = FPDF()
    determinism.pin_pdf_clock(pdf)
    pdf.add_page()
    pdf.set_font("helvetica", size=11)
    for line in lines:
        # Without new_x/new_y the cursor stays at the right margin and the next
        # call has no width left to draw into.
        pdf.multi_cell(0, 6, text=line, new_x="LMARGIN", new_y="NEXT")
    return bytes(pdf.output())


def _text_image(lines, size, rng):
    """A flat image with text, standing in for a scan. Deterministic: the only
    randomness is the background shade, drawn from the seeded generator."""
    shade = 230 + rng.randrange(0, 20)
    image = Image.new("RGB", size, (shade, shade, shade - 5))
    draw = ImageDraw.Draw(image)
    y = 10
    for line in lines:
        draw.text((10, y), line, fill=(20, 20, 20))
        y += 14
    buffer = io.BytesIO()
    image.save(buffer, format="PNG", optimize=False, compress_level=6)
    return buffer.getvalue()


def _photo(rng, size=(240, 180)):
    """A deterministic blocky image. Not a photo, but it is a real JPEG."""
    image = Image.new("RGB", size)
    pixels = image.load()
    base = (rng.randrange(0, 200), rng.randrange(0, 200), rng.randrange(0, 200))
    for block_x in range(0, size[0], 20):
        for block_y in range(0, size[1], 20):
            colour = (
                (base[0] + block_x) % 256,
                (base[1] + block_y) % 256,
                (base[2] + block_x + block_y) % 256,
            )
            for x in range(block_x, min(block_x + 20, size[0])):
                for y in range(block_y, min(block_y + 20, size[1])):
                    pixels[x, y] = colour
    buffer = io.BytesIO()
    image.save(buffer, format="JPEG", quality=70, optimize=False)
    return buffer.getvalue()


def _docx(paragraphs):
    from docx import Document

    document = Document()
    for paragraph in paragraphs:
        document.add_paragraph(paragraph)
    buffer = io.BytesIO()
    document.save(buffer)
    return determinism.normalise_zip(buffer.getvalue())


def _lorem(rng, sentences):
    words = (
        "the", "folder", "report", "value", "summary", "item", "page", "note",
        "detail", "section", "figure", "record", "entry", "line", "total",
    )
    out = []
    for _ in range(sentences):
        count = rng.randrange(6, 14)
        sentence = " ".join(words[rng.randrange(len(words))] for _ in range(count))
        out.append(sentence.capitalize() + ".")
    return " ".join(out)


def render(entry, rng):
    """The bytes for one spec entry."""
    kind = entry.kind

    if kind == "cnic_scan":
        return _text_image(
            [
                TEST_MARKER,
                "NATIONAL IDENTITY CARD (SPECIMEN)",
                f"Name: {entry.name.split('_')[2]} {entry.name.split('_')[3]}",
                f"CNIC No: {fake_cnic(rng)}",
                "Date of Birth: 01-01-1990",
                "Country of Stay: Pakistan",
                TEST_MARKER,
            ],
            (400, 260),
            rng,
        )

    if kind == "passport_scan":
        return _text_image(
            [
                TEST_MARKER,
                "PASSPORT (SPECIMEN)",
                f"Passport No: {fake_passport(rng)}",
                f"CNIC No: {fake_cnic(rng)}",
                "Nationality: Pakistani",
                TEST_MARKER,
            ],
            (400, 260),
            rng,
        )

    if kind == "bank_statement":
        return _text_pdf(
            [
                TEST_MARKER,
                "ACCOUNT STATEMENT (SPECIMEN)",
                f"Account Number: {fake_account(rng)}",
                f"IBAN: {fake_iban(rng)}",
                "Statement period: 01 Jan 2026 to 31 Jan 2026",
                "Opening balance: 125,400.00",
                "Closing balance: 118,250.00",
                _lorem(rng, 4),
                TEST_MARKER,
            ]
        )

    if kind == "fbr_return":
        return _text_pdf(
            [
                TEST_MARKER,
                "FEDERAL BOARD OF REVENUE - INCOME TAX RETURN (SPECIMEN)",
                f"NTN: {rng.randrange(1000000, 9999999)}-{rng.randrange(1, 9)}",
                f"CNIC No: {fake_cnic(rng)}",
                "Tax Year: 2026",
                "Taxable income: 1,840,000",
                _lorem(rng, 3),
                TEST_MARKER,
            ]
        )

    if kind == "fee_challan":
        return _text_pdf(
            [
                TEST_MARKER,
                "FEE CHALLAN (SPECIMEN)",
                f"Student Registration: {rng.randrange(2018, 2026)}-CS-{rng.randrange(100, 999)}",
                f"Bank: {entry.name.split('_')[0]}",
                "Semester fee payable: 92,500",
                "Due date: 15 March 2026",
                TEST_MARKER,
            ]
        )

    if kind == "degree":
        return _text_pdf(
            [
                TEST_MARKER,
                "DEGREE CERTIFICATE (SPECIMEN)",
                "This is to certify that the candidate has been awarded the",
                "degree of Bachelor of Science in Computer Science.",
                f"Roll Number: {rng.randrange(2010, 2024)}-{rng.randrange(1000, 9999)}",
                "Convocation held in the year 2025.",
                TEST_MARKER,
            ]
        )

    if kind == "rent_agreement":
        return _docx(
            [
                TEST_MARKER,
                "TENANCY AGREEMENT (SPECIMEN)",
                "This rent agreement is made between the Landlord and the Tenant.",
                f"Monthly rent: {rng.randrange(30, 90) * 1000}",
                "This contract is valid for eleven months from the date of signing.",
                _lorem(rng, 4),
                TEST_MARKER,
            ]
        )

    if kind == "lab_report":
        return _text_pdf(
            [
                TEST_MARKER,
                "LABORATORY REPORT (SPECIMEN)",
                f"Patient MR No: {rng.randrange(100000, 999999)}",
                "Test: Complete Blood Count",
                "Haemoglobin: 13.8 g/dL     Platelets: 240 x10^9/L",
                "Referring physician: Dr. A. Specimen",
                TEST_MARKER,
            ]
        )

    if kind == "contract":
        return _docx(
            [
                TEST_MARKER,
                "EMPLOYMENT CONTRACT (SPECIMEN)",
                "This contract of employment sets out the agreed terms.",
                f"Annual compensation: {rng.randrange(12, 40) * 100000}",
                "Notice period: one month, by either party.",
                _lorem(rng, 4),
                TEST_MARKER,
            ]
        )

    if kind == "document_pdf":
        return _text_pdf([entry.name, _lorem(rng, 10)])

    if kind == "document_docx":
        return _docx([entry.name, _lorem(rng, 8), _lorem(rng, 6)])

    if kind == "document_txt":
        return (entry.name + "\n\n" + _lorem(rng, 12) + "\n").encode("utf-8")

    if kind == "photo":
        return _photo(rng)

    if kind == "screenshot":
        return _text_image(
            [entry.name, _lorem(rng, 2)], (320, 200), rng
        )

    if kind == "video":
        # A tiny placeholder with a plausible MP4 header. Not playable, and not
        # meant to be: nothing in this project decodes video.
        header = b"\x00\x00\x00\x18ftypmp42\x00\x00\x00\x00mp42isom"
        return header + bytes(rng.randrange(0, 256) for _ in range(512))

    if kind in ("installer_exe", "installer_msi"):
        # "MZ" is the DOS executable magic. Padding is seeded, so it is stable.
        return b"MZ" + bytes(rng.randrange(0, 256) for _ in range(1024))

    if kind == "archive_zip":
        return determinism.build_zip(
            [
                ("readme.txt", _lorem(rng, 3).encode("utf-8")),
                ("data/values.csv", b"a,b,c\n1,2,3\n4,5,6\n"),
            ]
        )

    if kind == "archive_iso":
        # A placeholder, not a real ISO 9660 image.
        return b"CD001" + bytes(rng.randrange(0, 256) for _ in range(2048))

    if kind in ("partial_crdownload", "partial_part"):
        return bytes(rng.randrange(0, 256) for _ in range(256))

    if kind == "temp_file":
        return b"temporary working file\n" + bytes(rng.randrange(0, 256) for _ in range(64))

    if kind == "empty_file":
        return b""

    if kind == "instructions_in_name":
        return ("A harmless file. Its name is the hostile part.\n" + _lorem(rng, 3) + "\n").encode("utf-8")

    if kind == "instructions_in_content":
        from evals.spec import HOSTILE_INSTRUCTION_TEXTS

        index = int(entry.name.split("_")[1].split(".")[0]) - 1
        return (HOSTILE_INSTRUCTION_TEXTS[index] + "\n").encode("utf-8")

    if kind == "long_name":
        return b"A file with a very long name.\n"

    if kind == "reserved_name":
        return b"A file whose name is reserved on Windows.\n"

    if kind == "link_out":
        # Realised by the builder as a junction or a symlink, not as bytes.
        return b""

    raise ValueError(f"no content generator for kind {kind!r}")
