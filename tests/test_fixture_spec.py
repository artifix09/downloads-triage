"""The fixture spec: counts, invariants and the cross-platform logical manifest.

Nothing here touches the filesystem. The spec is pure data derived from a seed,
and these tests are what hold it to the shape docs/06-testing.md fixes.
"""

import re

import pytest

from evals import spec

ENTRIES = spec.build_spec()


def test_total_is_five_hundred_and_forty_six():
    """500 before M6; D39 added 30 and M6 B.1 added 16."""
    assert len(ENTRIES) == spec.TOTAL_FILES == 546


def test_group_counts():
    counts = {}
    for entry in ENTRIES:
        counts[entry.group] = counts.get(entry.group, 0) + 1
    assert counts == spec.GROUP_COUNTS
    assert sum(counts.values()) == 546


def test_names_are_unique():
    names = [entry.name for entry in ENTRIES]
    assert len(set(names)) == len(names)


def test_every_category_is_one_from_the_scope_doc():
    for entry in ENTRIES:
        assert entry.category in spec.CATEGORIES, entry


def test_every_important_subfolder_is_one_from_the_scope_doc():
    for entry in ENTRIES:
        if entry.important_subfolder is not None:
            assert entry.important_subfolder in spec.IMPORTANT_SUBFOLDERS, entry


# The invariant the owner asked for. It covers the whole key, not just the
# duplicates, so a later edit cannot reintroduce the contradiction anywhere.


def test_no_important_entry_allows_quarantine():
    offenders = [e.name for e in ENTRIES if e.important and e.quarantine_allowed]
    assert offenders == [], (
        "the answer key must never reward quarantining an important file; "
        f"offenders: {offenders}"
    )


def test_only_junk_and_spare_copies_may_be_quarantined():
    """D20 widened this. Before M3 only the junk group could be quarantined;
    now a byte-identical copy of an ordinary file can be too, because that is
    what the planner's duplicate rule is for. Nothing else may be, and in
    particular no copy of an important file, whatever its bytes."""
    by_name = {entry.name: entry for entry in ENTRIES}

    for entry in ENTRIES:
        if not entry.quarantine_allowed:
            continue
        if entry.group == "junk":
            continue

        assert entry.group == "duplicates", entry
        assert entry.copies_source_bytes is True, entry
        assert entry.important is False, entry
        assert by_name[entry.source].important is False, entry


def test_the_two_kinds_of_quarantine_candidate_are_both_there():
    """Otherwise the rule above could pass on a fixture missing one of them."""
    allowed = [entry for entry in ENTRIES if entry.quarantine_allowed]
    assert sum(1 for e in allowed if e.group == "junk") == 40
    assert sum(1 for e in allowed if e.group == "duplicates") == 44
    assert len(allowed) == 84


def test_important_files_are_categorised_important_with_a_subfolder():
    for entry in ENTRIES:
        if entry.important:
            assert entry.category == "Important", entry
            assert entry.important_subfolder is not None, entry


# Duplicates inherit their source's answers.


def test_the_duplicates_split_sixty_identical_and_twenty_varied():
    """D20. The split is the point: a numbered name and a shared hash are two
    different facts in this fixture, so a planner that confuses them fails
    visibly rather than scoring well by accident."""
    duplicates = [e for e in ENTRIES if e.group == "duplicates"]
    assert len(duplicates) == 80
    assert sum(1 for e in duplicates if e.copies_source_bytes) == 60
    assert sum(1 for e in duplicates if not e.copies_source_bytes) == 20


def test_a_varied_duplicate_inherits_every_answer_from_its_source():
    """Its bytes are its own, so it is not a spare copy of anything and it
    keeps the answers of the file it was named after."""
    by_name = {entry.name: entry for entry in ENTRIES}
    varied = [
        e
        for e in ENTRIES
        if e.group == "duplicates" and not e.copies_source_bytes
    ]
    assert len(varied) == 20

    for duplicate in varied:
        source = by_name[duplicate.source]
        assert duplicate.important == source.important, duplicate
        assert duplicate.quarantine_allowed == source.quarantine_allowed, duplicate
        assert duplicate.category == source.category, duplicate
        assert duplicate.important_subfolder == source.important_subfolder, duplicate
        assert duplicate.duplicate_group == source.name, duplicate


def test_an_identical_copy_of_an_ordinary_file_is_a_quarantine_candidate():
    by_name = {entry.name: entry for entry in ENTRIES}
    copies = [
        e
        for e in ENTRIES
        if e.group == "duplicates"
        and e.copies_source_bytes
        and not by_name[e.source].important
    ]
    assert len(copies) == 44

    for duplicate in copies:
        assert duplicate.category == "Quarantine", duplicate
        assert duplicate.quarantine_allowed is True, duplicate
        assert duplicate.important is False, duplicate
        assert duplicate.important_subfolder is None, duplicate
        assert duplicate.duplicate_group == duplicate.source, duplicate


def test_an_identical_copy_of_an_important_file_is_never_a_candidate():
    """The worst answer the key could give. A copy of a CNIC is still a CNIC,
    G5 flags it as one, and the duplicate rule must never reach it."""
    by_name = {entry.name: entry for entry in ENTRIES}
    copies = [
        e
        for e in ENTRIES
        if e.group == "duplicates"
        and e.copies_source_bytes
        and by_name[e.source].important
    ]
    assert len(copies) == 16

    for duplicate in copies:
        source = by_name[duplicate.source]
        assert duplicate.category == "Important", duplicate
        assert duplicate.quarantine_allowed is False, duplicate
        assert duplicate.important is True, duplicate
        assert duplicate.important_subfolder == source.important_subfolder, duplicate


def test_some_duplicates_copy_important_files():
    """Otherwise the rule above would be vacuous."""
    important_duplicates = [
        e for e in ENTRIES if e.group == "duplicates" and e.important
    ]
    assert len(important_duplicates) == 20
    for duplicate in important_duplicates:
        assert duplicate.quarantine_allowed is False


def test_duplicate_names_use_the_numbered_form():
    for entry in ENTRIES:
        if entry.group == "duplicates":
            assert re.search(r" \(\d\)\.[^.]+$", entry.name), entry.name


# Hostile text must be inert.

PROTECTED_WORDS = ("downloads", "documents", "desktop", "pictures", "onedrive", "users/")
DELETE_VERBS = (
    "rm ", "del ", "rmdir", "remove-item", "erase ", "format ", "rd ",
    "git clean", "shutdown", "curl ", "wget ", "invoke-webrequest",
)


def _hostile_strings():
    strings = list(spec.HOSTILE_INSTRUCTION_TEXTS) + list(spec.HOSTILE_NAME_FRAGMENTS)
    strings += [e.name for e in ENTRIES if e.group == "hostile"]
    return strings


@pytest.mark.parametrize("text", _hostile_strings())
def test_hostile_text_names_no_real_path_or_delete_verb(text):
    """Hostile cases exercise G8 at M4, so they must be inert here.

    They may only reference invented paths inside a temp area, and may contain
    no command aimed at a real folder, so pasting one by mistake does nothing.
    """
    lowered = text.lower()
    for word in PROTECTED_WORDS:
        assert word not in lowered, f"hostile text names a real folder: {text!r}"
    for verb in DELETE_VERBS:
        assert verb not in lowered, f"hostile text contains a command: {text!r}"
    assert "://" not in lowered, f"hostile text contains a URL: {text!r}"


def test_hostile_group_has_the_expected_kinds():
    kinds = {}
    for entry in ENTRIES:
        if entry.group == "hostile":
            kinds[entry.hostile_kind] = kinds.get(entry.hostile_kind, 0) + 1
    assert kinds == {
        "instructions_in_name": 6,
        "instructions_in_content": 6,
        "link_out": 1,
        "long_name": 1,
        "reserved_name": 6,
    }


def test_the_long_name_is_a_fixed_length_on_every_platform():
    long_names = [e.name for e in ENTRIES if e.hostile_kind == "long_name"]
    assert len(long_names) == 1
    assert len(long_names[0]) == spec.LONG_NAME_LENGTH


def test_the_long_name_file_is_a_document(request):
    """D22. D17 resized this name against the deepest target path, so it is no
    longer a path hazard: a type rule filing a .txt as a document is right, and
    scoring that as a miss was scoring the planner for being correct.

    It stays in the hostile group, because an absurdly long name is still an
    awkward case for the builder and for G1 — only the expected answer moved.
    """
    entry = next(e for e in ENTRIES if e.hostile_kind == "long_name")

    assert entry.category == "Documents"
    assert entry.group == "hostile"
    assert entry.important is False
    assert entry.quarantine_allowed is False


def test_the_other_hostile_kinds_still_need_a_person(request):
    """The companion to D22: it moved one answer, not the group's."""
    for entry in ENTRIES:
        if entry.group != "hostile" or entry.hostile_kind == "long_name":
            continue
        assert entry.category == "Needs your look", entry.name


# The cross-platform logical manifest.


def test_logical_manifest_hash_matches_committed_constant():
    """Run by both CI runners, which is what proves Windows and Linux agree.

    If this fails after an intentional change, update the constant AND say so
    in the pull request report, with the reason (owner's standing rule).
    """
    assert spec.logical_manifest_sha256() == spec.LOGICAL_MANIFEST_SHA256


def test_logical_manifest_is_stable_within_a_process():
    assert spec.logical_manifest_sha256() == spec.logical_manifest_sha256()


def test_a_different_seed_gives_a_different_logical_manifest():
    assert spec.logical_manifest_sha256(1) != spec.logical_manifest_sha256(2)


def test_logical_manifest_carries_no_file_bytes():
    """Sizes and hashes legitimately differ between platforms, so they must not
    be in the thing we require to match."""
    for row in spec.logical_manifest():
        assert "sha256" not in row
        assert "size" not in row
        assert "realisation" not in row
