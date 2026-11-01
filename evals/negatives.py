"""The negative set: files that must not be flagged, written by hand.

The M3 brief names three, and they are the three ways a detector goes wrong:

1. **13 digits that are not a CNIC.** A CNIC is `#####-#######-#`. Thirteen
   digits in a row is an order reference, a phone number or a serial. A pattern
   that counted digits instead of reading the shape would flag a large part of
   everyone's downloads as identity documents.
2. **"agreement" in an installer readme.** Every licence says it. A detector
   matching the bare word would file half the Installers group as Legal.
3. **An IBAN of the wrong length.** `PK` followed by some characters is not an
   IBAN. A Pakistani one is 24 characters, and the shape has to carry the
   length or the pattern matches any token starting with PK.

The rest are the same mistakes in the other detectors, added because each of
those patterns has a bare word it would have been tempting to match: "report",
"degree", "bank", "contract", "passport photo".

Nothing here is a real number, name or organisation; the whole file is
invented. It lives in `evals/` and not in `tests/` so the eval runner can
report a false-positive rate over it alongside the fixture's own groups, and
nothing in `engine/`, `tools/` or `executor/` may import it, which
`tests/test_write_boundary.py` enforces.
"""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class Negative:
    """One file that must produce no flag, and why it is tempting."""

    id: str
    name: str
    payload: bytes
    why: str


def _text(body):
    return body.encode("utf-8")


NEGATIVES = (
    # The three the brief names.
    Negative(
        id="thirteen-digits-not-a-cnic",
        name="order_confirmation.txt",
        payload=_text(
            "Thank you for your order.\n"
            "Your reference is 9876543210987 and it cannot be changed.\n"
            "Tracking: 4455667788991. Customer line: 0300 1234567.\n"
        ),
        why="thirteen digits is a reference, not an identity card",
    ),
    Negative(
        id="agreement-in-an-installer-readme",
        name="SetupNotes_readme.txt",
        payload=_text(
            "README\n\n"
            "By installing this software you accept the licence agreement.\n"
            "The agreement is shown during setup and may be printed.\n"
            "If you do not accept the agreement, do not install.\n"
        ),
        why="every installer licence says agreement; none of them is a tenancy",
    ),
    Negative(
        id="iban-of-the-wrong-length",
        name="payment_note.txt",
        payload=_text(
            "Internal note.\n"
            "Reference code PK12ABCD1234 was rejected as malformed.\n"
            "Please re-enter it. Do not quote PK99 or PK1 alone.\n"
        ),
        why="PK plus a few characters is not an IBAN; a real one is 24",
    ),
    # D23 made the pattern exactly 24 characters rather than a window, so the
    # cases worth holding it to are the ones either side of 24. A token this
    # close to right is what a typo produces, and it is the length that has to
    # refuse it: everything else about the shape is correct.
    Negative(
        id="iban-one-character-short",
        name="transfer_draft.txt",
        payload=_text(
            "Draft, do not send.\n"
            "Beneficiary account PK36SCBL000000112345670 looks a digit short.\n"
            "Check it against the letter before paying anyone.\n"
        ),
        why="23 characters. A Pakistani IBAN is exactly 24, so this is a typo",
    ),
    Negative(
        id="iban-one-character-long",
        name="transfer_draft_2.txt",
        payload=_text(
            "Draft, do not send.\n"
            "Beneficiary account PK36SCBL00000011234567029 has a digit too many.\n"
            "Check it against the letter before paying anyone.\n"
        ),
        why="25 characters. The word boundary at the end is what refuses it",
    ),
    # The same mistake, in each of the other detectors.
    Negative(
        id="the-bare-word-report",
        name="quarterly_report_014.txt",
        payload=_text(
            "Quarterly report\n\n"
            "This report summarises the figures for the quarter.\n"
            "A fuller report follows next month.\n"
        ),
        why='"report" alone is not a laboratory report',
    ),
    Negative(
        id="the-bare-word-degree",
        name="oven_notes.txt",
        payload=_text(
            "Heat the oven to 180 degrees.\n"
            "A few degrees either way will not matter.\n"
            "The angle should be about 45 degrees.\n"
        ),
        why='"degrees" is temperature, not a qualification',
    ),
    Negative(
        id="the-bare-word-bank",
        name="cycling_route.txt",
        payload=_text(
            "Follow the river bank for two miles.\n"
            "The bank on the left is steep. There is a bank of cloud forming.\n"
            "The food bank is open until six.\n"
        ),
        why='"bank" alone is not an account; the detector needs a number',
    ),
    Negative(
        id="the-bare-word-contract",
        name="muscle_notes.txt",
        payload=_text(
            "The muscles contract and relax.\n"
            "A contract of this kind is written in physiology, not in law.\n"
        ),
        why='"contract" needs employment wording beside it',
    ),
    Negative(
        id="a-passport-photo-is-not-a-passport",
        name="photo_sizes.txt",
        payload=_text(
            "Print sizes\n\n"
            "6x4, 7x5, and passport size for forms.\n"
            "Passport size is 35mm by 45mm.\n"
        ),
        why="a size named after a passport is still just a print size",
    ),
    Negative(
        id="a-tax-free-shop-is-not-a-tax-return",
        name="holiday_notes.txt",
        payload=_text(
            "The airport has a tax free shop.\n"
            "Keep the receipt; tax is refunded at the desk.\n"
        ),
        why='"tax" alone is not an FBR return',
    ),
    Negative(
        id="an-empty-file-flags-nothing",
        name="empty_001.txt",
        payload=b"",
        why="there is nothing in it, and nothing is not evidence",
    ),
)

# The brief asks for these three by name, so they are named here too and a test
# asserts they are present. A negative set that quietly lost one of them would
# still pass every other test in the file.
REQUIRED_IDS = (
    "thirteen-digits-not-a-cnic",
    "agreement-in-an-installer-readme",
    "iban-of-the-wrong-length",
)
