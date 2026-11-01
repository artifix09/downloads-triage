"""What kind of file this is, asked twice: by its name and by its first bytes.

A name is untrusted data (G8). `installer.pdf` is a claim, and anyone who wants
a file opened by the wrong program says so in the extension. So the scanner
also reads the first bytes, which a renamer has to work much harder to forge,
and records both answers plus whether they disagree.

Three decisions about the comparison, each one there to stop a false alarm:

**The two are compared by the category each implies, not by exact type.** The
fixture's `.msi` files begin with `MZ`, because a stand-in for an installer is
an `MZ` header and some bytes. By type that is a mismatch; by category both say
Installers, and a mismatch that would not change where the file goes is noise.
A conflict is only worth raising when it would move the file somewhere else,
because that is the question a person can actually answer.

**A zip is a container.** `.docx`, `.xlsx`, `.pptx` and `.odt` are all zips, so
`PK` has to be compatible with each of them, or the fixture's 44 Word documents
would all be conflicts.

**Silence is not disagreement.** Plain text, an empty file and the fixture's
partial downloads have no signature at all. `sniff_head` returns None, and None
never conflicts with anything.

The sniffer stops at the first bytes. It would be easy to open a zip and look
for `word/document.xml`, and for this fixture it would even work, but the brief
asks for the first bytes and a deeper reader starts disagreeing with real files
that are merely unusual. Opening an archive to decide where to file it is also
the first step towards reading contents the person never asked us to read.
"""

from __future__ import annotations

from pathlib import Path

# Enough for every signature below, including the `ftyp` box at offset 4 and
# the RIFF form name at offset 8.
HEAD_BYTES = 32

# Extension to docs/01 category. An extension that is not in here is unknown,
# which the planner files as Other rather than guessing.
TYPE_CATEGORIES = {
    # Documents.
    "pdf": "Documents",
    "doc": "Documents",
    "docx": "Documents",
    "odt": "Documents",
    "rtf": "Documents",
    "txt": "Documents",
    "md": "Documents",
    "csv": "Documents",
    "xls": "Documents",
    "xlsx": "Documents",
    "ppt": "Documents",
    "pptx": "Documents",
    # Images.
    "jpg": "Images",
    "jpeg": "Images",
    "png": "Images",
    "gif": "Images",
    "bmp": "Images",
    "webp": "Images",
    "tif": "Images",
    "tiff": "Images",
    "heic": "Images",
    "svg": "Images",
    # Video and audio.
    "mp4": "Video and Audio",
    "m4v": "Video and Audio",
    "mkv": "Video and Audio",
    "webm": "Video and Audio",
    "avi": "Video and Audio",
    "mov": "Video and Audio",
    "wmv": "Video and Audio",
    "mp3": "Video and Audio",
    "m4a": "Video and Audio",
    "wav": "Video and Audio",
    "flac": "Video and Audio",
    "ogg": "Video and Audio",
    # Installers.
    "exe": "Installers",
    "msi": "Installers",
    "msix": "Installers",
    "appx": "Installers",
    # Archives.
    "zip": "Archives",
    "rar": "Archives",
    "7z": "Archives",
    "tar": "Archives",
    "gz": "Archives",
    "bz2": "Archives",
    "xz": "Archives",
    "iso": "Archives",
}

# What a browser or download manager calls a file that is still arriving. The
# real extension is usually still in the stem: Chrome saves a half-finished
# download as `statement.pdf.crdownload`.
PARTIAL_EXTENSIONS = frozenset(
    {"crdownload", "part", "partial", "download", "opdownload", "!ut"}
)


# Formats that really are a zip underneath, so `PK` is the right signature for
# them and not a disagreement with the name.
ZIP_CONTAINERS = frozenset(
    {"zip", "docx", "xlsx", "pptx", "odt", "ods", "odp", "epub", "jar", "apk", "msix", "appx"}
)

# First bytes to type. Order matters only where one prefix contains another,
# which is why the RIFF forms are checked at an offset rather than by prefix.
_PREFIX_SIGNATURES = (
    (b"%PDF", "pdf"),
    (b"\x89PNG\r\n\x1a\n", "png"),
    (b"\xff\xd8\xff", "jpg"),
    (b"GIF87a", "gif"),
    (b"GIF89a", "gif"),
    (b"BM", "bmp"),
    (b"II*\x00", "tif"),
    (b"MM\x00*", "tif"),
    (b"PK\x03\x04", "zip"),
    (b"PK\x05\x06", "zip"),
    (b"PK\x07\x08", "zip"),
    (b"Rar!\x1a\x07", "rar"),
    (b"7z\xbc\xaf\x27\x1c", "7z"),
    (b"\x1f\x8b", "gz"),
    (b"BZh", "bz2"),
    (b"\xfd7zXZ\x00", "xz"),
    (b"\x1aE\xdf\xa3", "mkv"),
    (b"ID3", "mp3"),
    (b"\xff\xfb", "mp3"),
    (b"\xff\xf3", "mp3"),
    (b"fLaC", "flac"),
    (b"OggS", "ogg"),
    (b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1", "ole"),
    (b"{\\rtf", "rtf"),
    # The fixture's ISO stand-in. A real ISO 9660 carries CD001 at 0x8001, far
    # past the first bytes, so this is what a first-bytes reader can see.
    (b"CD001", "iso"),
    # Last, because it is only two bytes and several formats start with them.
    (b"MZ", "exe"),
)

# (offset, bytes) -> type, for formats whose signature is not at the front.
_OFFSET_SIGNATURES = (
    (4, b"ftyp", "mp4"),
    (8, b"WAVE", "wav"),
    (8, b"WEBP", "webp"),
    (8, b"AVI ", "avi"),
)


def extension_type(name):
    """The extension, lowercased, or None if the name has none.

    A leading dot is not an extension: `.gitignore` is a name, not a file of
    type `gitignore`.
    """
    suffix = Path(name).suffix
    if not suffix or suffix == name or Path(name).stem == "":
        return None
    return suffix[1:].lower() or None


def category_for_type(type_name):
    """The docs/01 category for a type, or None if we do not know the type."""
    if type_name is None:
        return None
    return TYPE_CATEGORIES.get(type_name)


def sniff_head(head):
    """The type the first bytes claim, or None if they claim nothing."""
    if not head:
        return None

    for offset, signature, type_name in _OFFSET_SIGNATURES:
        if head[offset : offset + len(signature)] == signature:
            return type_name

    for signature, type_name in _PREFIX_SIGNATURES:
        if head.startswith(signature):
            return type_name

    return None


def sniff_file(path):
    """The same, reading the first bytes of a real file. Read-only."""
    try:
        with open(str(path), "rb") as handle:
            return sniff_head(handle.read(HEAD_BYTES))
    except OSError:
        return None


def _compatible(extension, sniffed):
    if sniffed in ZIP_CONTAINERS and extension in ZIP_CONTAINERS:
        return True

    extension_category = category_for_type(extension)
    sniffed_category = category_for_type(sniffed)

    # We do not know one of them well enough to call it a disagreement.
    if extension_category is None or sniffed_category is None:
        return True

    return extension_category == sniffed_category


def is_conflict(extension, sniffed):
    """Do the name and the bytes disagree about where this file belongs?"""
    if extension is None or sniffed is None:
        return False
    if extension == sniffed:
        return False
    return not _compatible(extension, sniffed)


def conflict_reason(extension, sniffed):
    """One line naming both opinions, for the plan line and the journal."""
    return (
        f"the name says {extension} ({category_for_type(extension) or 'unknown'})"
        f" but the first bytes say {sniffed}"
        f" ({category_for_type(sniffed) or 'unknown'})"
    )
