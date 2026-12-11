"""D76 (2): masking what a preview must not carry to a cloud model.

A run of 5 or more digits, with spaces or dashes allowed between them, becomes
"#". So do email addresses. That covers CNIC, passport, account, IBAN and
phone numbers without knowing each format, and leaves years, page numbers and
amounts of up to four digits alone.

The mask is shorter than what it hides, so a masked preview never grows past
the cap G11 checks.
"""

from __future__ import annotations

import re

MASK = "#"

# Five or more digits, each pair separated by at most one space or dash.
_DIGITS = re.compile(r"\d(?:[ -]?\d){4,}")
_EMAIL = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}")


def mask(text):
    """The text with numbers and addresses masked, and how many were."""
    text, emails = _EMAIL.subn(MASK, text or "")
    text, numbers = _DIGITS.subn(MASK, text)
    return text, emails + numbers
