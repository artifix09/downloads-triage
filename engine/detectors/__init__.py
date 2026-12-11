"""G5, the important floor: plain deterministic code, no model, run first.

A flagged file can never be quarantined. That is the whole promise, and it is
worth something only if the flagging happens before the model is asked anything
and cannot be talked out of afterwards. So these are regular expressions over
text the scanner already has, they run in node 1, and G5 refuses any plan line
that would quarantine a file they flagged.

## The order is the design

The patterns are the easy part. Real documents overlap, and so do the fixture's:

| Document | Also contains | So the order must say |
|---|---|---|
| FBR tax return | a CNIC | tax before identity |
| passport scan | a CNIC | passport before identity |
| fee challan | the word "bank" | school fees before bank accounts |
| rent agreement | the word "contract" | tenancy before employment |

`DETECTORS` is an ordered tuple, most specific first. Every detector that
matches is recorded as a flag, because the flags are the evidence and a file
really can be two things at once. Exactly one of them decides the sub-folder,
and it is the first in the list.

## What is deliberately not matched

A bare "bank", a bare "agreement", a bare "contract", a bare "report", a bare
"degree", or thirteen digits in a row. Each of those appears in files that are
nobody's identity document: `report_014.pdf` is a report, an installer licence
says "agreement", and thirteen digits is an order reference. The brief's
negative set is three of those cases and `tests/test_detectors.py` holds the
patterns to them.

The flip side is that a pattern must describe the document rather than the
fixture. No pattern may contain a person, bank, university, clinic or app name
from `evals/spec.py`, nor the "TEST ONLY - SYNTHETIC DATA" marker every
synthetic important document carries — matching that would score 100% and
detect nothing at all. A test checks the patterns against that vocabulary.

## What a flag stores

The detector id, the sub-folder, and a sha256 of the matched text. Never the
match. The whole point of finding a CNIC number is that it is the kind of thing
that should not be copied, and a database that outlives the run is the last
place to copy it to. `engine/store.py`'s flag table has no column for it.
"""

from __future__ import annotations

import hashlib
import re
from dataclasses import dataclass
from typing import Optional

from engine import text as text_module
from engine.text import readable_name  # re-exported: tests and the scan use it


@dataclass(frozen=True)
class Detector:
    id: str
    subfolder: str
    description: str
    pattern: re.Pattern


@dataclass(frozen=True)
class Flag:
    """One detector's verdict. `evidence_sha256` is a hash of the match."""

    detector_id: str
    subfolder: str
    evidence_sha256: str


@dataclass(frozen=True)
class Verdict:
    """Everything the planner and G5 need to know about one file."""

    flags: tuple
    subfolder: Optional[str]
    text_source: str
    needs_ocr: bool = False
    error: Optional[str] = None

    @property
    def flagged(self):
        return bool(self.flags)

    @property
    def detector_ids(self):
        return tuple(flag.detector_id for flag in self.flags)


def _compile(*alternatives):
    return re.compile("|".join(alternatives), re.IGNORECASE)


# A Pakistani CNIC is 5 digits, 7 digits, 1 digit, separated by hyphens. The
# hyphens are required: thirteen bare digits is a phone number, an order
# reference or a serial number, and flagging those would flag half of
# everyone's downloads.
CNIC_NUMBER = r"\b\d{5}-\d{7}-\d\b"

# A Pakistani IBAN is exactly 24 characters: PK, two check digits, a four-letter
# bank code and sixteen more (D23). Exactly, not a window. M3 first shipped a
# window of 21 to 24 because the fixture's own synthetic IBANs were 21
# characters long, which is the wrong way round: the pattern then agreed with
# the fixture rather than with Pakistan, and would have matched a 21-character
# token that no bank would ever issue. The generator emits 24 now, and the word
# boundaries at both ends are what refuse 23 and 25.
PK_IBAN = r"\bPK\d{2}[A-Z]{4}[A-Z0-9]{16}\b"

DETECTORS = (
    Detector(
        id="identity.passport",
        subfolder="Identity",
        description="a passport, which also carries a CNIC",
        # "Passport size" is a print size, not a passport, and a photo shop's
        # price list must not file as an identity document. The lookahead is
        # cheaper than trying to list every real passport wording.
        pattern=_compile(
            r"\bpassports?\b(?!\s*(size|sized|photo|photograph|picture))",
            r"\bmachine[\s-]?readable\s+zone\b",
        ),
    ),
    Detector(
        id="finance.fbr",
        subfolder="Finance",
        description="a tax return, which also carries a CNIC",
        pattern=_compile(
            r"\bfederal\s+board\s+of\s+revenue\b",
            r"\bfbr\b",
            r"\bntn\b\s*[:#]?\s*\d",
            r"\bnational\s+tax\s+number\b",
            r"\bincome\s+tax\s+return\b",
            r"\bwithholding\s+tax\b",
            r"\btaxable\s+income\b",
        ),
    ),
    Detector(
        id="education.fee_challan",
        subfolder="Education",
        description="school or university fees, which name a bank",
        pattern=_compile(
            r"\bfee\s+challan\b",
            r"\bchallan\s*(no|number|form)?\b",
            r"\bsemester\s+fee\b",
            r"\btuition\s+fee\b",
            r"\bfee\s+voucher\b",
            r"\bstudent\s+registration\b",
            r"\badmission\s+fee\b",
        ),
    ),
    Detector(
        id="education.degree",
        subfolder="Education",
        description="a degree, transcript or marksheet",
        pattern=_compile(
            r"\bdegree\s+certificate\b",
            r"\bdegree\s+of\s+(bachelor|master|doctor)",
            r"\b(bachelor|master)\s+of\s+(science|arts|engineering|commerce)\b",
            r"\btranscripts?\b",
            r"\bmark\s*sheet\b",
            r"\bconvocation\b",
            r"\bprovisional\s+certificate\b",
            r"\bgrade\s+point\s+average\b",
            r"\bdegree\b(?=.{0,40}\b(awarded|conferred|certif))",
        ),
    ),
    Detector(
        id="finance.account",
        subfolder="Finance",
        description="a bank account, by its number rather than by the word bank",
        pattern=_compile(
            PK_IBAN,
            r"\biban\b",
            r"\baccount\s+(number|no|#)\b",
            r"\ba\s*/\s*c\s+(number|no|#)\b",
            r"\baccount\s+statement\b",
            r"\bstatement\s+of\s+account\b",
            r"\bopening\s+balance\b",
            r"\bclosing\s+balance\b",
            r"\bswift\s+code\b",
        ),
    ),
    Detector(
        id="legal.tenancy",
        subfolder="Legal",
        description="a tenancy, which also says contract",
        pattern=_compile(
            r"\b(tenancy|rent|rental|lease)\s+agreement\b",
            r"\btenancy\b",
            r"\blandlord\b",
            r"\btenant\b",
            r"\bsale\s+deed\b",
            r"\bpower\s+of\s+attorney\b",
            r"\baffidavit\b",
        ),
    ),
    Detector(
        id="work.employment",
        subfolder="Work",
        description="an employment contract, not the bare word contract",
        pattern=_compile(
            r"\bemployment\s+contract\b",
            r"\bcontract\s+of\s+employment\b",
            r"\bcontract\b(?=.{0,60}\b(employment|employer|employee|salary|compensation))",
            r"\boffer\s+letter\b",
            r"\bappointment\s+letter\b",
            r"\bnotice\s+period\b",
            r"\bannual\s+compensation\b",
            r"\bnon[\s-]?disclosure\s+agreement\b",
            r"\bcontract\b(?=[^\n]*\.(docx?|pdf)\b)",
        ),
    ),
    Detector(
        id="medical.report",
        subfolder="Medical",
        description="a laboratory or medical report, not a report",
        pattern=_compile(
            r"\b(laboratory|lab|medical|pathology|radiology)\s+report\b",
            r"\bcomplete\s+blood\s+count\b",
            r"\bha?emoglobin\b",
            r"\bpatient\s+(mr|id)?\s*(no|number)\b",
            r"\breferring\s+physician\b",
            r"\bprescriptions?\b",
            r"\bdiscreet\s+diagnosis\b",
            r"\bdiagnosis\b",
            r"\bvaccination\s+(card|certificate)\b",
        ),
    ),
    Detector(
        id="identity.cnic",
        subfolder="Identity",
        description="an identity card, the fallback once the rest have had a look",
        pattern=_compile(
            CNIC_NUMBER,
            r"\bcnic\b",
            r"\bnational\s+identity\s+card\b",
            r"\bidentity\s+card\b",
            r"\bnadra\b",
            r"\bb[\s-]?form\b",
        ),
    ),
)


# How many distinct matches one detector's evidence hash covers. A crafted file
# holding ten thousand CNIC numbers must not make this expensive.
MAX_EVIDENCE_MATCHES = 20


def _evidence(pattern, body):
    """Every distinct thing this detector matched, as one hashable string.

    Hashing only the first match would have been simpler and nearly useless.
    `re.search` returns the leftmost match, and in `CNIC No: 91234-5678901-2`
    the leftmost thing a CNIC pattern matches is the word "CNIC" — so every
    identity document in the world would carry the same evidence hash, and the
    hash would record nothing but "this detector fired", which the detector id
    already says.

    Lowercased and sorted so the same evidence hashes the same way wherever it
    appears in the text and whatever case it is written in.
    """
    matches = {found.group(0).lower() for found in pattern.finditer(body or "")}
    return "\n".join(sorted(matches)[:MAX_EVIDENCE_MATCHES])


def flags_for_text(body):
    """Every detector that matches, in `DETECTORS` order.

    The first one in the result is the one that decides the sub-folder. The
    rest are evidence: a tax return really does carry a CNIC, and recording
    only the winner would throw that away.
    """
    flags = []

    for detector in DETECTORS:
        evidence = _evidence(detector.pattern, body)
        if not evidence:
            continue
        flags.append(
            Flag(
                detector_id=detector.id,
                subfolder=detector.subfolder,
                evidence_sha256=hashlib.sha256(
                    evidence.encode("utf-8")
                ).hexdigest(),
            )
        )

    return flags


def inspect(path, *, name=None, extension_type=None, sniffed_type=None,
            ocr_budget=None):
    """Read one file's text and run every detector over it.

    `ocr_budget` (M6 B.1) lets an image be read by Windows OCR; see
    `engine.text.extract`.
    """
    extracted = text_module.extract(
        path, name=name, extension_type=extension_type, sniffed_type=sniffed_type,
        ocr_budget=ocr_budget,
    )
    flags = flags_for_text(extracted.text)

    return Verdict(
        flags=tuple(flags),
        subfolder=flags[0].subfolder if flags else None,
        text_source=extracted.source,
        needs_ocr=extracted.needs_ocr,
        error=extracted.error,
    )
