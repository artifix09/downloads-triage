"""Get text out of a file, for the detectors, and nothing more than that.

Four sources, and the file's own name is always one of them: a file called
`cnic_scan_of_mine.pdf` with an unreadable body is still worth flagging, and
for an image the name is all there is unless the caller passes an OCR budget
(M6 B.1, `engine/ocr.py`).

    name    the name, with its separators read as spaces
    txt     decoded, with the encoding guessed in a fixed order
    docx    the standard library's zipfile and ElementTree
    pdf     pypdf (D21)
    ocr     an image, through Windows OCR (M6 B.1), when given a budget

Three things this deliberately does not do.

**It does not open an archive.** A `.zip` gets its name read and nothing else.
Reading inside an archive to decide where to file it would be reading contents
nobody asked us to read, and it is the kind of helpfulness that turns into a
privacy incident. `.docx` is the exception, and only because a Word document
*is* a zip: the one member read is `word/document.xml`, which is the document
the person would have expected us to read.

**It does not guess from content.** A file with no recognisable type gets its
name read. Sniffing text out of arbitrary bytes produces mojibake that then
matches patterns by accident, which is worse than finding nothing.

**It never raises.** There are 500 files in a run and one of them being
truncated, locked or hostile is ordinary. A failure comes back as
`source="name"` with the error recorded, so the scan carries on and the journal
says what happened.

Everything is capped at `MAX_CHARS`. A detector looking for a CNIC does not
need a 2 GB text file read into memory, and a cap is also what stops a crafted
file from making the scan expensive.
"""

from __future__ import annotations

import xml.etree.ElementTree as ElementTree
import zipfile
from dataclasses import dataclass
from pathlib import Path
from typing import Optional

from engine import filetype

# Enough for the first pages of a real document, far more than any pattern
# here needs, and small enough that 500 of them is nothing.
MAX_CHARS = 20_000

# How many pages of a PDF to read. A bank statement puts the account number on
# page one; a hundred-page PDF is not worth the time.
MAX_PDF_PAGES = 5

# Word's main document part, and the namespace its paragraphs and runs live in.
DOCX_DOCUMENT = "word/document.xml"
DOCX_NAMESPACE = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"

TEXT_TYPES = frozenset({"txt", "md", "csv", "log", "ini", "json", "xml", "rtf"})
DOCX_TYPES = frozenset({"docx"})
PDF_TYPES = frozenset({"pdf"})
READABLE_TYPES = TEXT_TYPES | DOCX_TYPES | PDF_TYPES
IMAGE_CATEGORY = "Images"

# A half-finished download keeps its real extension in the stem:
# `statement.pdf.crdownload`.
PARTIAL_SUFFIXES = filetype.PARTIAL_EXTENSIONS

# Tried in order. utf-8 first because it is almost always right; cp1252 next
# because it is what Windows writes; latin-1 last because it cannot fail, so
# there is always an answer.
ENCODINGS = ("utf-8", "cp1252", "latin-1")

SEPARATORS = str.maketrans({"_": " ", "-": " ", ".": " ", "(": " ", ")": " "})


@dataclass(frozen=True)
class Extracted:
    """The text, where it came from, and what went wrong if anything did."""

    text: str
    source: str
    error: Optional[str] = None
    needs_ocr: bool = False


def readable_name(name):
    """The name with separators read as spaces.

    So a pattern written as `lab report` matches `ChughtaiLab_lab_report_01.pdf`
    without every pattern having to know about underscores.
    """
    return str(name).translate(SEPARATORS)


def _decode(raw):
    for encoding in ENCODINGS:
        try:
            return raw.decode(encoding)
        except UnicodeDecodeError:
            continue
    return raw.decode("latin-1", errors="replace")


def _from_txt(path):
    with open(str(path), "rb") as handle:
        return _decode(handle.read(MAX_CHARS * 4))


def _from_docx(path):
    """The main document part, through the standard library.

    python-docx is an eval-only dependency and the engine may not import it
    (docs/02), which is no loss: a Word document is a zip with one XML part in
    it, and `itertext` over the paragraph elements is the whole job.
    """
    with zipfile.ZipFile(str(path)) as archive:
        xml = archive.read(DOCX_DOCUMENT)

    root = ElementTree.fromstring(xml)
    paragraphs = []

    for paragraph in root.iter(f"{DOCX_NAMESPACE}p"):
        runs = [node.text or "" for node in paragraph.iter(f"{DOCX_NAMESPACE}t")]
        line = "".join(runs).strip()
        if line:
            paragraphs.append(line)
        if sum(len(item) for item in paragraphs) > MAX_CHARS:
            break

    return "\n".join(paragraphs)


def _from_pdf(path):
    from pypdf import PdfReader

    reader = PdfReader(str(path))
    pages = []

    for page in reader.pages[:MAX_PDF_PAGES]:
        pages.append(page.extract_text() or "")
        if sum(len(item) for item in pages) > MAX_CHARS:
            break

    return "\n".join(pages)


def _from_image(path, heading, budget):
    """An image through Windows OCR, under the run's budget (M6 B.1)."""
    from engine import ocr

    body, reason = ocr.read_image(path, budget)
    if body is None:
        error = reason if reason is not None and reason.startswith("ocr:") else None
        return Extracted(text=heading, source="name", error=error, needs_ocr=True)
    return Extracted(
        text=f"{heading}\n\n{body}"[: MAX_CHARS + len(heading) + 2],
        source="ocr",
        needs_ocr=False,
    )


def page_count(path, *, name=None, extension_type=None, sniffed_type=None):
    """How many pages this file has, or None if the question does not apply.

    docs/03 lists a page count among `peek_file`'s output, and a PDF is the one
    type here that can answer it cheaply and honestly. A Word document has no
    page count until something lays it out, and a text file has none at all, so
    both answer None rather than a number somebody might rely on.

    Like everything else in this module it never raises: a truncated or
    encrypted PDF answers None.
    """
    reader = reader_type(
        name if name is not None else Path(path).name, extension_type, sniffed_type
    )
    if reader not in PDF_TYPES:
        return None

    try:
        from pypdf import PdfReader

        return len(PdfReader(str(path)).pages)
    except Exception:  # noqa: BLE001 - see the module docstring
        return None


def reader_type(name, extension_type=None, sniffed_type=None):
    """Which reader to use for this file, which is not always its extension.

    Three steps, in order:

    1. The extension, when we have a reader for it.
    2. The extension *underneath* a partial-download suffix. Chrome saves a
       half-finished download as `statement.pdf.crdownload`, keeping the real
       extension in the stem, so a stale partial download of a bank statement
       can be read as the PDF it is. This is what lets the planner see that
       such a file is important before its junk rule sees that it is
       incomplete, which is the whole point of running the detectors first.
    3. What the first bytes said. A file with a misleading name or none at all
       is better described by its contents, and this is the one place where
       trusting the bytes over the name costs nothing.
    """
    extension = (
        extension_type if extension_type is not None else filetype.extension_type(name)
    )

    if extension in READABLE_TYPES:
        return extension

    if extension in PARTIAL_SUFFIXES:
        inner = filetype.extension_type(Path(name).stem)
        if inner in READABLE_TYPES:
            return inner

    if sniffed_type in READABLE_TYPES:
        return sniffed_type

    return extension


def extract(path, *, name=None, extension_type=None, sniffed_type=None,
            ocr_budget=None):
    """The text for one file: always its name, plus its body where we can.

    Never raises. A body we cannot read comes back as `source="name"` with the
    error recorded, because one unreadable file among 500 is ordinary and a
    scan that stopped for it would be useless.

    An image is read by Windows OCR (M6 B.1) only when the caller passes the
    run's `ocr_budget` (`engine.ocr.Budget`). Without one, or off Windows,
    over the time cap or over the size limit, it keeps the M3 name-only check
    and `needs_ocr` stays true.
    """
    path = Path(path)
    name = name if name is not None else path.name
    extension = (
        extension_type if extension_type is not None else filetype.extension_type(name)
    )

    heading = readable_name(name)
    needs_ocr = filetype.category_for_type(extension) == IMAGE_CATEGORY
    extension = reader_type(name, extension, sniffed_type)

    if extension in TEXT_TYPES:
        reader, source = _from_txt, "txt"
    elif extension in DOCX_TYPES:
        reader, source = _from_docx, "docx"
    elif extension in PDF_TYPES:
        reader, source = _from_pdf, "pdf"
    elif needs_ocr and ocr_budget is not None:
        return _from_image(path, heading, ocr_budget)
    else:
        # An image, an archive, an installer, a partial download, or something
        # we do not know. The name is what we have.
        return Extracted(text=heading, source="name", needs_ocr=needs_ocr)

    try:
        body = reader(path)
    except Exception as error:  # noqa: BLE001 - see the module docstring
        return Extracted(
            text=heading,
            source="name",
            error=f"{type(error).__name__}: {error}",
            needs_ocr=needs_ocr,
        )

    return Extracted(
        text=f"{heading}\n\n{body}"[: MAX_CHARS + len(heading) + 2],
        source=source,
        needs_ocr=needs_ocr,
    )
