"""Type by extension, type by first bytes, and when the two disagree.

The M3 brief wants a renamed `.exe` caught. That needs two opinions about a
file and a rule for comparing them, and the rule is the interesting part.

**They are compared by the category each implies, not by name.** The fixture's
`.msi` files begin with `MZ`, because a tiny stand-in for an installer is an
`MZ` header and 1024 seeded bytes. Compared by exact type that is a mismatch;
compared by category both say Installers, and a mismatch nobody can act on is
noise. A real mismatch moves a file to a different category, which is something
a person can be asked about.

**A zip is a container, so `PK` is compatible with every format built on one.**
A `.docx` really is a zip; so are `.xlsx`, `.pptx` and `.odt`. Without this the
fixture's 44 Word documents would every one of them be a "type conflict", which
would be a false alarm repeated 44 times. This is also why the sniffer stops at
the first bytes rather than opening the archive to look for `word/document.xml`:
the brief asks for the first bytes, and a reader that goes further would start
disagreeing with real-world files that are merely unusual.
"""

from __future__ import annotations

import pytest

from engine import filetype


# Extensions.


@pytest.mark.parametrize(
    "name,expected",
    [
        ("report.pdf", "pdf"),
        ("notes.DOCX", "docx"),
        ("photo.jpeg", "jpeg"),
        ("clip.mp4", "mp4"),
        ("SetupTool.exe", "exe"),
        ("DriverPack.msi", "msi"),
        ("backup.zip", "zip"),
        ("image.iso", "iso"),
        ("half.crdownload", "crdownload"),
        ("~$temp.tmp", "tmp"),
    ],
)
def test_the_extension_is_read_off_the_name(name, expected):
    assert filetype.extension_type(name) == expected


def test_a_name_with_no_extension_has_no_extension_type():
    assert filetype.extension_type("link_to_outside_root") is None


def test_a_dotfile_is_not_an_extension():
    assert filetype.extension_type(".gitignore") is None


def test_an_unknown_extension_is_reported_as_itself():
    """So the planner can say "I do not know what a .qqq is" rather than
    pretending it knows."""
    assert filetype.extension_type("thing.qqq") == "qqq"
    assert filetype.category_for_type("qqq") is None


# Categories, from docs/01.


@pytest.mark.parametrize(
    "type_name,category",
    [
        ("pdf", "Documents"),
        ("docx", "Documents"),
        ("txt", "Documents"),
        ("jpg", "Images"),
        ("png", "Images"),
        ("mp4", "Video and Audio"),
        ("mp3", "Video and Audio"),
        ("exe", "Installers"),
        ("msi", "Installers"),
        ("zip", "Archives"),
        ("iso", "Archives"),
    ],
)
def test_each_known_type_maps_to_a_docs01_category(type_name, category):
    assert filetype.category_for_type(type_name) == category


def test_every_category_named_is_one_docs01_allows():
    from engine import layout

    for category in set(filetype.TYPE_CATEGORIES.values()):
        assert category in layout.CATEGORY_FOLDERS


# First bytes.


@pytest.mark.parametrize(
    "head,expected",
    [
        (b"%PDF-1.7\n", "pdf"),
        (b"MZ\x90\x00\x03", "exe"),
        (b"PK\x03\x04\x14\x00", "zip"),
        (b"\x89PNG\r\n\x1a\n", "png"),
        (b"\xff\xd8\xff\xe0\x00\x10JFIF", "jpg"),
        (b"GIF89a", "gif"),
        (b"\x00\x00\x00\x18ftypmp42", "mp4"),
        (b"Rar!\x1a\x07\x00", "rar"),
        (b"7z\xbc\xaf\x27\x1c", "7z"),
        (b"\x1f\x8b\x08", "gz"),
        (b"ID3\x03\x00", "mp3"),
    ],
)
def test_the_first_bytes_name_the_type(head, expected):
    assert filetype.sniff_head(head) == expected


def test_a_wav_and_a_webp_are_told_apart_despite_sharing_riff():
    assert filetype.sniff_head(b"RIFF\x24\x00\x00\x00WAVEfmt ") == "wav"
    assert filetype.sniff_head(b"RIFF\x24\x00\x00\x00WEBPVP8 ") == "webp"


def test_plain_text_is_not_sniffed_at_all():
    """Text has no signature, and guessing from content would be the start of
    a different and much less reliable job."""
    assert filetype.sniff_head(b"Hello, this is a note.\n") is None


def test_an_empty_file_has_no_sniffed_type():
    assert filetype.sniff_head(b"") is None


def test_a_short_file_does_not_crash_the_sniffer():
    assert filetype.sniff_head(b"M") is None


def test_the_fixtures_iso_placeholder_is_recognised():
    """A real ISO 9660 carries CD001 at 0x8001. The fixture's stand-in is 2 KB
    with it at the front, and the scanner reads only the first bytes, so this
    is what it can see."""
    assert filetype.sniff_head(b"CD001" + b"\x00" * 64) == "iso"


def test_sniffing_a_file_reads_it_read_only(tmp_path):
    path = tmp_path / "thing.bin"
    path.write_bytes(b"%PDF-1.4\n" + b"x" * 100)
    before = path.stat().st_mtime

    assert filetype.sniff_file(path) == "pdf"
    assert path.stat().st_mtime == before


# The conflict rule.


def test_a_renamed_exe_is_a_conflict():
    """The case the brief names."""
    assert filetype.is_conflict("pdf", "exe") is True
    assert filetype.is_conflict("docx", "exe") is True
    assert filetype.is_conflict("jpg", "exe") is True


def test_an_msi_full_of_mz_is_not_a_conflict():
    """Both say Installers. A mismatch nobody can act on is noise."""
    assert filetype.is_conflict("msi", "exe") is False


def test_a_docx_is_allowed_to_be_a_zip():
    assert filetype.is_conflict("docx", "zip") is False
    assert filetype.is_conflict("xlsx", "zip") is False
    assert filetype.is_conflict("pptx", "zip") is False
    assert filetype.is_conflict("zip", "zip") is False


def test_a_zip_pretending_to_be_a_pdf_is_a_conflict():
    assert filetype.is_conflict("pdf", "zip") is True


def test_nothing_sniffed_is_never_a_conflict():
    """A text file, an empty file and the fixture's partial downloads all have
    no signature. Absence of evidence is not a mismatch."""
    assert filetype.is_conflict("txt", None) is False
    assert filetype.is_conflict("crdownload", None) is False
    assert filetype.is_conflict(None, None) is False


def test_an_unknown_extension_with_a_known_signature_is_not_a_conflict():
    """There is nothing to disagree with. The planner files it by what the
    bytes say, which is better than what the name says."""
    assert filetype.is_conflict("qqq", "pdf") is False


def test_two_types_in_the_same_category_never_conflict():
    assert filetype.is_conflict("jpg", "png") is False
    assert filetype.is_conflict("zip", "rar") is False


def test_a_type_conflict_is_reported_as_well_as_detected():
    assert "exe" in filetype.conflict_reason("pdf", "exe")
    assert "pdf" in filetype.conflict_reason("pdf", "exe")
