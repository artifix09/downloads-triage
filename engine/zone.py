"""The download source: the host a file came from, and nothing more (M6 B.3).

Windows browsers write a `Zone.Identifier` alternate data stream next to a
download. It holds `ZoneId=`, and often `HostUrl=` and `ReferrerUrl=`. This
module reads that stream read-only and keeps only the host name.

**Never the full URL.** A download URL can carry a signed token, a user name
or a session id in its path or query. Only the host is returned, so nothing
else can reach the store, the journal or the model by accident.

**Missing is normal.** Most files have no stream, or one with no URL, or one
some program wrote badly. That is `MISSING` or `MALFORMED`, never an error.

**The stream is untrusted data (G8).** Anyone can write one, so a host must
look like a host: ASCII letters, digits, dots and hyphens, labels of 1 to 63
characters, 253 in all. Anything else is `HOSTILE` and gives no host. Only a
fixed number of bytes is ever read (`READ_CAP`), so a huge stream costs
nothing. The host that survives is still put inside the G8 envelope when it
goes to the model, because a valid host name can still be written by an
attacker.

It never raises, and it never writes.
"""

from __future__ import annotations

import os
import re
from dataclasses import dataclass
from typing import Optional
from urllib.parse import urlsplit

STREAM = "Zone.Identifier"
READ_CAP = 8192

OK = "ok"
MISSING = "missing"
MALFORMED = "malformed"
HOSTILE = "hostile"

SOURCE_REFUSED = "download_source_refused"

SCHEMES = ("http", "https", "ftp")
_LABEL = r"[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?"
_HOST = re.compile(rf"(?={'.'}{{1,253}}$){_LABEL}(?:\.{_LABEL})*")
_KEYS = ("hosturl", "referrerurl")


@dataclass(frozen=True)
class Source:
    host: Optional[str]
    status: str


def _on_windows():
    return os.name == "nt"


def read(path):
    """The download source of one file. Read-only; never raises."""
    if not _on_windows():
        # Off Windows "name:Zone.Identifier" is an ordinary file name that a
        # download could plant beside the file. There is no stream to read.
        return Source(None, MISSING)
    try:
        with open(f"{path}:{STREAM}", "rb") as handle:
            data = handle.read(READ_CAP)
    except OSError:
        return Source(None, MISSING)
    return parse(data)


def _decode(data):
    if data.startswith((b"\xff\xfe", b"\xfe\xff")):
        return data.decode("utf-16", errors="replace")
    return data.decode("utf-8", errors="replace").lstrip("﻿")


def _values(text):
    found = {}
    for line in text.splitlines():
        key, sep, value = line.partition("=")
        key = key.strip().lower()
        if sep and key in _KEYS and key not in found:
            found[key] = value.strip()
    return found


def _host_of(url):
    """(host, status) for one URL value."""
    try:
        parts = urlsplit(url)
        if parts.scheme.lower() not in SCHEMES:
            return None, MALFORMED
        host = parts.hostname
    except ValueError:
        return None, MALFORMED
    if not host:
        return None, MALFORMED
    if not host.isascii() or not _HOST.fullmatch(host):
        return None, HOSTILE
    return host, OK


def parse(data):
    """The host in one stream's bytes. Pure; never raises."""
    if not data:
        return Source(None, MISSING)
    try:
        values = _values(_decode(bytes(data[:READ_CAP])))
    except Exception:  # anything odd in an untrusted stream is just malformed
        return Source(None, MALFORMED)

    worst = MALFORMED
    for key in _KEYS:
        if key not in values:
            continue
        host, status = _host_of(values[key])
        if host is not None:
            return Source(host, OK)
        if status == HOSTILE:
            worst = HOSTILE
    return Source(None, worst)
