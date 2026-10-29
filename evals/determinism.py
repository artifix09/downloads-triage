"""Strip the embedded clocks out of generated files.

The fixture is worthless if the same seed produces different bytes on different
runs, because then no later milestone can be compared with an earlier one. Two
of the three generators embed the current time:

- `python-docx` stamps every zip entry with the moment it was written. Its
  docProps/core.xml dates come from a fixed template, so the zip is the only
  problem.
- `fpdf2` writes a /CreationDate, and derives the document /ID from it, so
  pinning the date pins both.

Pillow writes no timestamp into a PNG or JPEG by default.

Byte identity is promised on one machine, not between Windows and Linux: the
encoders in Pillow, fpdf2 and zlib are free to differ by platform and version.
The logical manifest in spec.py is what must match across the two.
"""

from __future__ import annotations

import datetime
import io
import zipfile

# Not the epoch: the zip format cannot store a year before 1980.
FIXED_ZIP_DATE = (1980, 1, 1, 0, 0, 0)
FIXED_PDF_DATE = datetime.datetime(2020, 1, 1, tzinfo=datetime.timezone.utc)


def normalise_zip(data):
    """Rebuild a zip with sorted entries, a fixed date and fixed attributes."""
    out = io.BytesIO()
    with zipfile.ZipFile(io.BytesIO(data)) as source:
        names = sorted(source.namelist())
        payloads = [(name, source.read(name)) for name in names]

    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED, compresslevel=9) as target:
        for name, payload in payloads:
            info = zipfile.ZipInfo(name, FIXED_ZIP_DATE)
            info.compress_type = zipfile.ZIP_DEFLATED
            info.external_attr = 0o600 << 16
            info.create_system = 0
            target.writestr(info, payload)
    return out.getvalue()


def build_zip(members):
    """A deterministic zip from (name, bytes) pairs."""
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED, compresslevel=9) as target:
        for name, payload in sorted(members):
            info = zipfile.ZipInfo(name, FIXED_ZIP_DATE)
            info.compress_type = zipfile.ZIP_DEFLATED
            info.external_attr = 0o600 << 16
            info.create_system = 0
            target.writestr(info, payload)
    return out.getvalue()


def pin_pdf_clock(pdf):
    """Pin an fpdf2 document's creation date, which also pins its /ID."""
    pdf.set_creation_date(FIXED_PDF_DATE)
    return pdf


def zip_entry_dates(data):
    """Every distinct entry timestamp in a zip. Used by the tests."""
    with zipfile.ZipFile(io.BytesIO(data)) as archive:
        return sorted({info.date_time for info in archive.infolist()})
