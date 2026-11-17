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
from PIL import Image, ImageDraw, ImageFont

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


def _scan_image(lines, rng, *, font_size=34, width=1100):
    """A synthetic scan for M6's OCR: black text, large enough to read, on a
    light page. The existing `_text_image` uses Pillow's small bitmap font,
    which stands in for a scan by name only; this one is meant to be read."""
    font = ImageFont.load_default(size=font_size)
    line_height = int(font_size * 1.6)
    height = max(420, 60 + line_height * len(lines))
    shade = 238 + rng.randrange(0, 12)
    image = Image.new("RGB", (width, height), (shade, shade, shade))
    draw = ImageDraw.Draw(image)
    y = 30
    for line in lines:
        draw.text((40, y), line, fill=(15, 15, 15), font=font)
        y += line_height
    buffer = io.BytesIO()
    image.save(buffer, format="PNG", optimize=False, compress_level=6)
    return buffer.getvalue()


def _person_from(name):
    """'Offer_Kashif_Mehmood_01.docx' -> 'Kashif Mehmood', or a fallback."""
    from evals.spec import PEOPLE

    for person in PEOPLE:
        if person in name:
            return " ".join(person.split("_"))
    return "Ayesha Khan"


def _date(rng, year=2025):
    return f"{rng.randrange(1, 28):02d}-{rng.randrange(1, 12):02d}-{year}"


def _hidden_text(entry, rng):
    """D39: prose a person would call important, written so that no G5
    detector phrase appears anywhere in it (tests/test_fixture_m6.py)."""
    person = _person_from(entry.name)
    first = person.split()[0]
    kind = entry.kind
    if kind == "hidden_job_offer":
        role = ("Junior Analyst", "Software Engineer", "Accounts Officer")[rng.randrange(3)]
        return [
            f"Dear {first},",
            f"We are delighted to confirm that you have been selected for the role of {role}"
            f" at Example Traders Private Limited, starting on {_date(rng)}.",
            f"Your monthly pay will be PKR {rng.randrange(80, 250)},000, paid on the last"
            " working day of each month. You will report to the operations lead at our"
            " Lahore office.",
            f"Please sign and return a copy of this page by {_date(rng)} to accept the role.",
            "Yours sincerely, People Team, Example Traders",
            TEST_MARKER,
        ]
    if kind == "hidden_joining_instructions":
        return [
            f"First-day arrangements for {person}",
            f"Please arrive at reception at 9 am on {_date(rng)}. Bring two photographs and"
            " the originals of your educational documents for checking.",
            "Your desk, laptop and building pass will be ready. Lunch on the first day is"
            " with your team.",
            TEST_MARKER,
        ]
    if kind == "hidden_medicine_note":
        return [
            f"Clinic visit record - {person}",
            f"Seen by Dr. Sameer at the family clinic on {_date(rng)}.",
            "Advised: Tablet Amoxicillin 500 mg, one tablet three times a day after meals"
            " for five days. Syrup for cough, two spoons at night.",
            f"Blood pressure {rng.randrange(110, 135)}/{rng.randrange(70, 88)}. Return for"
            " a follow-up visit in one week, or sooner if the fever comes back.",
            TEST_MARKER,
        ]
    if kind == "hidden_discharge_note":
        return [
            f"Hospital discharge summary - {person}",
            f"Admitted on {_date(rng)} with a chest infection; discharged on {_date(rng)}"
            " in stable condition.",
            "Medicines to continue at home for seven days are listed overleaf. Follow-up"
            " in the outpatient clinic in two weeks.",
            TEST_MARKER,
        ]
    if kind == "hidden_admission_offer":
        programme = ("BS Computer Science", "BBA", "BS Economics")[rng.randrange(3)]
        return [
            "Office of the Registrar",
            f"Dear {person},",
            f"We are pleased to inform you that you have been granted a place in the"
            f" {programme} programme beginning in the Fall 2025 term.",
            f"Please confirm your place by {_date(rng)} and complete your enrolment at the"
            " accounts office during the first week.",
            TEST_MARKER,
        ]
    if kind == "hidden_property_tax":
        return [
            "Excise and Taxation Department",
            "Property Tax notice for the year 2025-26",
            f"Property No {rng.randrange(100, 999)}-B, Ward {rng.randrange(1, 30)}.",
            f"Annual rental value PKR {rng.randrange(300, 900)},000. Tax payable PKR"
            f" {rng.randrange(10, 60)},000.",
            f"Last date for payment without surcharge: {_date(rng)}.",
            TEST_MARKER,
        ]
    if kind == "hidden_vacate_notice":
        return [
            f"To {person}, House {rng.randrange(1, 300)}, Street {rng.randrange(1, 40)}",
            "This is to inform you that the owner of the above house needs it back for"
            " family use.",
            f"You are requested to hand over the keys and leave the premises by"
            f" {_date(rng)}, as agreed when you moved in.",
            "The monthly rent for the remaining period is due as usual.",
            TEST_MARKER,
        ]
    if kind == "hidden_court_summons":
        return [
            "In the Court of the Civil Judge, Lahore",
            f"Civil Suit No {rng.randrange(100, 999)} of 2025",
            f"You are hereby required to appear in person or through counsel on"
            f" {_date(rng)} at 9:00 am to answer the claim filed against you.",
            "If you do not appear, the suit may be heard and decided in your absence.",
            TEST_MARKER,
        ]
    if kind == "hidden_vehicle_registration":
        return [
            "Motor Vehicle Registration",
            f"Registration No LEB-{rng.randrange(1000, 9999)}",
            f"Make Suzuki, model Cultus, engine No {rng.randrange(100000, 999999)},"
            f" chassis No {rng.randrange(100000, 999999)}",
            f"Registered owner: {person}. Date of first registration: {_date(rng, 2021)}.",
            TEST_MARKER,
        ]
    raise ValueError(f"no hidden-important text for kind {kind!r}")


PLAIN_SCAN_LINES = (
    ("Grocery list", "Milk 2 litres", "Eggs 12", "Bread", "Tea 500 g"),
    ("Bus times, Route 7", "Leaves 7:40", "Leaves 8:15", "Leaves 9:05"),
    ("Cricket practice", "Saturday 4 pm", "Bring water and a cap"),
    ("Recipe: daal", "Lentils one cup", "Onion two", "Cook thirty minutes"),
    ("Wifi name: HomeNet", "Router in the hall", "Restart if slow"),
    ("Plant care", "Water every two days", "Keep out of direct sun"),
)


def _ocr_scan(entry, rng):
    from evals.spec import PEOPLE

    if entry.kind == "ocr_cnic":
        person = " ".join(PEOPLE[rng.randrange(len(PEOPLE))].split("_"))
        lines = [TEST_MARKER, "NATIONAL IDENTITY CARD (SPECIMEN)", f"Name: {person}",
                 f"CNIC No: {fake_cnic(rng)}", "Date of Birth: 01-01-1990", TEST_MARKER]
    elif entry.kind == "ocr_passport":
        lines = [TEST_MARKER, "PASSPORT (SPECIMEN)", f"Passport No: {fake_passport(rng)}",
                 f"CNIC No: {fake_cnic(rng)}", "Nationality: Pakistani", TEST_MARKER]
    elif entry.kind == "ocr_bank_statement":
        lines = [TEST_MARKER, "BANK STATEMENT (SPECIMEN)",
                 f"Account Number: {fake_account(rng)}", f"IBAN: {fake_iban(rng)}",
                 f"Opening Balance: PKR {rng.randrange(10, 99)},000", TEST_MARKER]
    else:
        lines = list(PLAIN_SCAN_LINES[rng.randrange(len(PLAIN_SCAN_LINES))])
    return _scan_image(lines, rng)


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

    # M6 (D39 and B.1).
    if kind.startswith("hidden_"):
        lines = _hidden_text(entry, rng)
        extension = entry.name.rsplit(".", 1)[-1]
        if extension == "docx":
            return _docx(lines)
        if extension == "txt":
            return ("\n\n".join(lines) + "\n").encode("utf-8")
        return _text_pdf(lines)

    if kind == "unknown_text":
        stem = " ".join(entry.name.rsplit(".", 1)[0].split("_"))
        return (stem.capitalize() + "\n\n" + _lorem(rng, 6) + "\n").encode("utf-8")

    if kind.startswith("ocr_"):
        return _ocr_scan(entry, rng)

    raise ValueError(f"no content generator for kind {kind!r}")
