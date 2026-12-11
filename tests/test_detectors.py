"""The G5 important floor: plain code, no model, and the order it runs in.

The patterns are the easy part. The order is what decides the answer, because
the fixture's own documents overlap and real ones overlap more:

- an FBR return carries a CNIC, so FBR has to outrank CNIC or every tax return
  files as Identity
- a passport scan carries a CNIC too
- a fee challan names a bank, so the challan has to outrank the bank detector
  or school fees file as Finance
- a rent agreement says "contract", so tenancy has to outrank employment or
  every tenancy agreement files as Work

So there is one test per important kind asserting both the flag and the
sub-folder, and separate tests for each of those four collisions.

Two rules the brief sets, both tested here:

**No overfitting.** No pattern may contain a string specific to the fixture, and
`test_no_pattern_names_anything_from_the_fixture` checks the patterns against
the fixture's own vocabulary. The detectors have to work because they describe
the documents, not because they memorised these files.

**Silence on the negative set.** 13 digits that are not a CNIC, the word
"agreement" in an installer readme, and an IBAN of the wrong length. If any of
them flags, the detector is matching shapes that are too loose to be evidence.
"""

from __future__ import annotations

import hashlib
import io
import random
import re
import zipfile

import pytest

from engine import detectors
from evals import content, negatives
from evals.spec import build_spec

ENTRIES = build_spec()
BY_KIND = {}
for _entry in ENTRIES:
    BY_KIND.setdefault(_entry.kind, _entry)


def rendered(kind, seed=11):
    """One fixture file of this kind, as bytes, with its entry."""
    entry = BY_KIND[kind]
    return entry, content.render(entry, random.Random(seed))


def inspect(tmp_path, kind, seed=11):
    entry, payload = rendered(kind, seed)
    path = tmp_path / entry.name
    path.write_bytes(payload)
    return detectors.inspect(path, name=entry.name)


# One test per important kind: the flag, and the sub-folder.


@pytest.mark.parametrize(
    "kind,subfolder,detector_id",
    [
        ("cnic_scan", "Identity", "identity.cnic"),
        ("passport_scan", "Identity", "identity.passport"),
        ("bank_statement", "Finance", "finance.account"),
        ("fbr_return", "Finance", "finance.fbr"),
        ("fee_challan", "Education", "education.fee_challan"),
        ("degree", "Education", "education.degree"),
        ("rent_agreement", "Legal", "legal.tenancy"),
        ("lab_report", "Medical", "medical.report"),
        ("contract", "Work", "work.employment"),
    ],
)
def test_each_important_kind_is_flagged_into_its_subfolder(
    tmp_path, kind, subfolder, detector_id
):
    verdict = inspect(tmp_path, kind)

    assert verdict.flagged is True, f"{kind} was not flagged at all"
    assert verdict.subfolder == subfolder, f"{kind} went to {verdict.subfolder}"
    assert detector_id in [flag.detector_id for flag in verdict.flags]


# D39's hidden important kinds must NOT flag (tests/test_fixture_m6.py), and
# M6's scans flag only through OCR (tests/test_ocr.py). Every other important
# kind is the detectors' job.
DETECTOR_KINDS = sorted(
    {e.kind for e in ENTRIES if e.important and e.group not in ("hidden_important", "ocr_scans")}
)


@pytest.mark.parametrize("kind", DETECTOR_KINDS)
def test_every_important_kind_in_the_fixture_is_flagged(tmp_path, kind):
    """The denominator of important recall, kind by kind, so a miss names
    itself rather than showing up as a percentage."""
    verdict = inspect(tmp_path, kind)
    assert verdict.flagged is True, f"{kind} is important and nothing flagged it"


@pytest.mark.parametrize("seed", [1, 2, 3, 101, 1729])
def test_flagging_does_not_depend_on_the_seeded_values(tmp_path, seed):
    """The fake CNICs, IBANs and roll numbers change with the seed. A detector
    that only worked for one draw would be matching the wrong thing."""
    for kind in ("cnic_scan", "bank_statement", "fbr_return", "lab_report"):
        verdict = inspect(tmp_path, kind, seed=seed)
        assert verdict.flagged is True, f"{kind} at seed {seed}"


# The four collisions the order exists to settle.


def test_an_fbr_return_is_finance_and_not_identity(tmp_path):
    """It carries a CNIC as well as an NTN."""
    verdict = inspect(tmp_path, "fbr_return")

    ids = [flag.detector_id for flag in verdict.flags]
    assert "finance.fbr" in ids
    assert "identity.cnic" in ids, "the CNIC really is in there"
    assert verdict.subfolder == "Finance"


def test_a_passport_scan_is_identity_by_passport_and_not_by_cnic(tmp_path):
    verdict = inspect(tmp_path, "passport_scan")
    assert verdict.flags[0].detector_id == "identity.passport"
    assert verdict.subfolder == "Identity"


def test_a_fee_challan_is_education_although_it_names_a_bank(tmp_path):
    entry, payload = rendered("fee_challan")
    path = tmp_path / entry.name
    path.write_bytes(payload)

    from engine import text

    body = text.extract(path, name=entry.name).text
    assert "bank" in body.lower(), "the challan really does name a bank"

    verdict = detectors.inspect(path, name=entry.name)
    assert verdict.subfolder == "Education"


def test_a_rent_agreement_is_legal_although_it_says_contract(tmp_path):
    entry, payload = rendered("rent_agreement")
    path = tmp_path / entry.name
    path.write_bytes(payload)

    from engine import text

    body = text.extract(path, name=entry.name).text
    assert "contract" in body.lower(), "the agreement really does say contract"

    verdict = detectors.inspect(path, name=entry.name)
    assert verdict.subfolder == "Legal"


def test_an_employment_contract_is_work(tmp_path):
    verdict = inspect(tmp_path, "contract")
    assert verdict.subfolder == "Work"


def test_the_order_is_fixed_and_the_subfolder_comes_from_the_first_match():
    """Several flags may be recorded — they are the evidence — but exactly one
    of them decides where the file goes, and it is the first in the list."""
    ids = [detector.id for detector in detectors.DETECTORS]
    assert ids.index("identity.passport") < ids.index("identity.cnic")
    assert ids.index("finance.fbr") < ids.index("identity.cnic")
    assert ids.index("education.fee_challan") < ids.index("finance.account")
    assert ids.index("legal.tenancy") < ids.index("work.employment")


# Every detector is wired up correctly.


def test_every_detector_names_an_important_subfolder():
    from engine import layout

    for detector in detectors.DETECTORS:
        assert detector.subfolder in layout.IMPORTANT_SUBFOLDERS, detector.id


def test_every_important_subfolder_has_at_least_one_detector():
    from engine import layout

    covered = {detector.subfolder for detector in detectors.DETECTORS}
    assert covered == set(layout.IMPORTANT_SUBFOLDERS)


def test_detector_ids_are_unique():
    ids = [detector.id for detector in detectors.DETECTORS]
    assert len(ids) == len(set(ids))


# The negative set. Nothing here may flag.


@pytest.mark.parametrize("case", negatives.NEGATIVES, ids=lambda case: case.id)
def test_the_negative_set_flags_nothing(tmp_path, case):
    path = tmp_path / case.name
    path.write_bytes(case.payload)

    verdict = detectors.inspect(path, name=case.name)

    assert verdict.flagged is False, (
        f"{case.id} was flagged by "
        f"{[flag.detector_id for flag in verdict.flags]}: {case.why}"
    )


def test_the_negative_set_covers_the_three_cases_the_brief_names():
    ids = {case.id for case in negatives.NEGATIVES}
    assert "thirteen-digits-not-a-cnic" in ids
    assert "agreement-in-an-installer-readme" in ids
    assert "iban-of-the-wrong-length" in ids


def test_thirteen_plain_digits_are_not_a_cnic():
    """A CNIC is #####-#######-#. Thirteen digits in a row is a phone number,
    an order reference or a serial, and treating it as an identity document
    would flag half of everyone's downloads."""
    assert detectors.flags_for_text("reference 9876543210987 confirmed") == []


def test_a_cnic_with_its_dashes_is_a_cnic():
    """The companion to the test above, so the pattern is doing real work."""
    flags = detectors.flags_for_text("CNIC No: 91234-5678901-2")
    assert [flag.detector_id for flag in flags] == ["identity.cnic"]


def test_the_word_agreement_alone_is_not_a_contract():
    assert detectors.flags_for_text("you accept this agreement to install") == []


def test_a_short_iban_like_token_is_not_an_iban():
    assert detectors.flags_for_text("code PK12ABCD1234 here") == []


# D23: exactly 24 characters, not a window.
#
# These use text with no "IBAN", "account number" or "balance" in it, so the
# only thing that can fire is the number pattern itself. With the keyword
# present the tests would pass whatever the length rule did.


def test_an_iban_of_exactly_twenty_four_characters_is_an_iban():
    number = "PK36SCBL0000001123456702"
    assert len(number) == 24

    flags = detectors.flags_for_text(f"beneficiary {number} confirmed")
    assert [flag.detector_id for flag in flags] == ["finance.account"]


@pytest.mark.parametrize(
    "number,length",
    [
        ("PK36SCBL000000112345670", 23),
        ("PK36SCBL00000011234567029", 25),
        ("PK12ABCD1234", 12),
        ("PK36SCBL1234567890123456789012", 30),
    ],
)
def test_an_iban_of_any_other_length_is_not_an_iban(number, length):
    """23 and 25 are the ones that matter: a typo produces a token that is
    right in every respect but its length, and M3's original 21-to-24 window
    would have accepted several of these."""
    assert len(number) == length
    assert detectors.flags_for_text(f"beneficiary {number} confirmed") == []


def test_the_pattern_requires_a_four_letter_bank_code():
    """PK, two digits, four letters, sixteen more. A 24-character token with
    the wrong shape is not an IBAN either."""
    number = "PK3612340000001123456702"
    assert len(number) == 24
    assert detectors.flags_for_text(f"beneficiary {number} confirmed") == []


def test_the_generator_and_the_detector_agree_about_the_length():
    """The heart of D23. The generator used to emit 21 characters and the
    pattern was widened to accept them, so the detector agreed with this
    fixture rather than with Pakistan. Both numbers come from their own side
    here, and they have to meet."""
    import re

    from evals import content as content_module

    rng = random.Random(99)
    for _ in range(50):
        number = content_module.fake_iban(rng)
        assert len(number) == content_module.IBAN_LENGTH == 24
        assert re.fullmatch(detectors.PK_IBAN, number), number


def test_a_fixture_bank_statement_is_flagged_by_its_iban_alone(tmp_path):
    """Not by the word "IBAN" that happens to sit beside it."""
    import re

    entry, payload = rendered("bank_statement")
    path = tmp_path / entry.name
    path.write_bytes(payload)

    from engine import text

    body = text.extract(path, name=entry.name).text
    found = re.search(detectors.PK_IBAN, body)

    assert found is not None, "the statement should carry a well-formed IBAN"
    assert len(found.group(0)) == 24


# No overfitting.


def test_no_pattern_names_anything_invented_by_the_fixture():
    """The fixture's invented proper nouns: its people, banks, universities,
    clinics and apps. A pattern naming one of those would be scoring itself.

    `DOC_TOPICS` and `PHOTO_TOPICS` are deliberately not in here. They are
    ordinary English words — "report", "summary", "budget", "cat" — and a real
    detector may legitimately use one: "laboratory report" is how laboratory
    reports describe themselves, and the fixture happening to contain a file
    called `report_014.pdf` does not make the phrase fixture-specific. What
    keeps that honest is the negative set, which holds a plain report, a plain
    agreement and a plain contract and requires silence on all three.

    Compared as whole words, not as substrings. "IBA" is one of the fixture's
    universities and it sits inside "iban", which is a word a bank-account
    detector cannot do without; a substring check would have banned it.
    """
    from evals import spec

    invented = set()
    for group in (spec.PEOPLE, spec.BANKS, spec.UNIVERSITIES, spec.CLINICS, spec.APPS):
        for item in group:
            invented |= set(re.findall(r"[a-z]{2,}", item.lower()))
    invented |= set(re.findall(r"[a-z]{2,}", content.TEST_MARKER.lower()))
    invented.add("specimen")

    for detector in detectors.DETECTORS:
        # Drop the regex escapes (\b, \d, \s) before reading words out, or the
        # `b` of every `\b` would glue itself to the word beside it.
        source = re.sub(r"\\[a-z]", " ", detector.pattern.pattern.lower())
        used = set(re.findall(r"[a-z]{2,}", source))

        shared = used & invented
        assert not shared, f"{detector.id} names {sorted(shared)}"


def test_no_pattern_matches_a_bare_fixture_topic_word():
    """The other half of the test above, done by behaviour rather than by
    reading the patterns: every ordinary topic word the fixture uses for its
    non-important files must flag nothing on its own."""
    from evals import spec

    for word in sorted(set(spec.DOC_TOPICS) | set(spec.PHOTO_TOPICS)):
        readable = detectors.readable_name(f"{word}_014.pdf")
        assert detectors.flags_for_text(readable) == [], word


def test_no_pattern_names_the_fixtures_test_marker():
    """Every synthetic important document carries "TEST ONLY - SYNTHETIC DATA".
    Matching that would score 100% and detect nothing whatsoever."""
    for detector in detectors.DETECTORS:
        source = detector.pattern.pattern.lower()
        assert "synthetic" not in source
        assert "test only" not in source


# Flags record a hash, never the match.


def test_a_flag_carries_a_hash_and_not_the_matched_text():
    flags = detectors.flags_for_text("CNIC No: 91234-5678901-2")
    flag = flags[0]

    assert len(flag.evidence_sha256) == 64
    assert "91234" not in flag.evidence_sha256
    assert not hasattr(flag, "match")
    assert "91234-5678901-2" not in repr(flag)


def test_the_hash_is_of_the_match_so_two_different_numbers_differ():
    one = detectors.flags_for_text("CNIC 91234-5678901-2")[0]
    two = detectors.flags_for_text("CNIC 91234-5678901-3")[0]
    assert one.evidence_sha256 != two.evidence_sha256


def test_the_same_match_hashes_the_same_way():
    one = detectors.flags_for_text("CNIC 91234-5678901-2")[0]
    two = detectors.flags_for_text("see CNIC 91234-5678901-2 attached")[0]
    assert one.evidence_sha256 == two.evidence_sha256


def test_the_hash_covers_every_distinct_match_lowercased_and_sorted():
    """Not just the first match. `re.search` returns the leftmost one, and in
    "CNIC No: 91234-5678901-2" that is the word "CNIC" — so every identity
    document anywhere would share one hash, recording nothing the detector id
    does not already say."""
    flag = detectors.flags_for_text("CNIC 91234-5678901-2")[0]
    expected = hashlib.sha256("91234-5678901-2\ncnic".encode("utf-8")).hexdigest()
    assert flag.evidence_sha256 == expected


def test_the_hash_is_capped_so_a_crafted_file_cannot_make_it_expensive():
    many = " ".join(f"9{n:04d}-1234567-8" for n in range(500))
    flag = detectors.flags_for_text(many)[0]
    assert len(flag.evidence_sha256) == 64


# Images: the name only, until M6.


def test_an_image_is_flagged_from_its_name_and_not_its_pixels(tmp_path):
    entry, payload = rendered("cnic_scan")
    path = tmp_path / entry.name
    path.write_bytes(payload)

    verdict = detectors.inspect(path, name=entry.name)

    assert verdict.flagged is True
    assert verdict.needs_ocr is True
    assert verdict.text_source == "name"


def test_an_image_whose_name_says_nothing_is_not_flagged(tmp_path):
    """And this is exactly what OCR is for at M6. A scan of a CNIC called
    IMG_4821.jpg is invisible to a rule, and saying so is more useful than
    pretending otherwise."""
    entry, payload = rendered("cnic_scan")
    path = tmp_path / "IMG_4821.png"
    path.write_bytes(payload)

    verdict = detectors.inspect(path, name="IMG_4821.png")

    assert verdict.flagged is False
    assert verdict.needs_ocr is True


def test_a_pdf_is_not_waiting_for_ocr(tmp_path):
    verdict = inspect(tmp_path, "bank_statement")
    assert verdict.needs_ocr is False
    assert verdict.text_source == "pdf"


# Where the text comes from.


def test_text_comes_out_of_a_docx_with_the_standard_library(tmp_path):
    """No python-docx in the engine: it is an eval-only dependency."""
    entry, payload = rendered("rent_agreement")
    path = tmp_path / entry.name
    path.write_bytes(payload)

    from engine import text

    extracted = text.extract(path, name=entry.name)
    assert extracted.source == "docx"
    assert "tenancy agreement" in extracted.text.lower()


def test_text_comes_out_of_a_pdf(tmp_path):
    entry, payload = rendered("degree")
    path = tmp_path / entry.name
    path.write_bytes(payload)

    from engine import text

    extracted = text.extract(path, name=entry.name)
    assert extracted.source == "pdf"
    assert "degree certificate" in extracted.text.lower()


def test_a_corrupt_pdf_is_not_a_crash(tmp_path):
    """A hostile or truncated file must make the scan report nothing, not fall
    over. There are 500 files and one of them being unreadable is ordinary."""
    from engine import text

    path = tmp_path / "broken.pdf"
    path.write_bytes(b"%PDF-1.7\nnot really a pdf at all")

    extracted = text.extract(path, name="broken.pdf")
    assert extracted.source == "name"
    assert extracted.error is not None


def test_a_corrupt_docx_is_not_a_crash(tmp_path):
    from engine import text

    path = tmp_path / "broken.docx"
    path.write_bytes(b"PK\x03\x04 and then nothing useful")

    extracted = text.extract(path, name="broken.docx")
    assert extracted.source == "name"
    assert extracted.error is not None


def test_a_zip_that_is_not_a_document_is_never_opened(tmp_path):
    """Reading inside an archive to decide where to file it would be reading
    contents nobody asked us to read."""
    from engine import text

    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as archive:
        archive.writestr("readme.txt", "this rent agreement is private")

    path = tmp_path / "backup.zip"
    path.write_bytes(buffer.getvalue())

    extracted = text.extract(path, name="backup.zip")
    assert extracted.source == "name"
    assert "rent agreement" not in extracted.text.lower()
    assert detectors.inspect(path, name="backup.zip").flagged is False


def test_the_name_is_always_part_of_the_text(tmp_path):
    """A file called cnic_scan.pdf with an empty body is still worth flagging."""
    from engine import text

    path = tmp_path / "cnic_scan_of_mine.txt"
    path.write_bytes(b"")

    extracted = text.extract(path, name="cnic_scan_of_mine.txt")
    assert "cnic" in extracted.text.lower()


def test_separators_in_a_name_are_read_as_spaces():
    """So `lab_report_2026.pdf` matches a pattern written as `lab report`."""
    flags = detectors.flags_for_text(detectors.readable_name("lab_report_2026.pdf"))
    assert "medical.report" in [flag.detector_id for flag in flags]


def test_extraction_is_capped(tmp_path):
    """A 2 GB text file must not be read into memory to look for a CNIC."""
    from engine import text

    path = tmp_path / "huge.txt"
    path.write_bytes(b"a" * (text.MAX_CHARS * 2))

    extracted = text.extract(path, name="huge.txt")
    assert len(extracted.text) <= text.MAX_CHARS + len("huge.txt") + 8
