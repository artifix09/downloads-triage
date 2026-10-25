"""The fixture spec: counts, invariants and the cross-platform logical manifest.

Nothing here touches the filesystem. The spec is pure data derived from a seed,
and these tests are what hold it to the shape docs/06-testing.md fixes.
"""

import re

import pytest

from evals import spec

ENTRIES = spec.build_spec()


def test_total_is_five_hundred():
    assert len(ENTRIES) == spec.TOTAL_FILES == 500


def test_group_counts():
    counts = {}
    for entry in ENTRIES:
        counts[entry.group] = counts.get(entry.group, 0) + 1
    assert counts == spec.GROUP_COUNTS
    assert sum(counts.values()) == 500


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


def test_only_junk_may_be_quarantined():
    for entry in ENTRIES:
        if entry.quarantine_allowed:
            assert entry.group == "junk", entry


def test_important_files_are_categorised_important_with_a_subfolder():
    for entry in ENTRIES:
        if entry.important:
            assert entry.category == "Important", entry
            assert entry.important_subfolder is not None, entry


# Duplicates inherit their source's answers.


def test_duplicates_inherit_every_answer_from_their_source():
    by_name = {entry.name: entry for entry in ENTRIES}
    duplicates = [e for e in ENTRIES if e.group == "duplicates"]
    assert duplicates, "there must be duplicates"

    for duplicate in duplicates:
        source = by_name[duplicate.source]
        assert duplicate.important == source.important, duplicate
        assert duplicate.quarantine_allowed == source.quarantine_allowed, duplicate
        assert duplicate.category == source.category, duplicate
        assert duplicate.important_subfolder == source.important_subfolder, duplicate
        assert duplicate.duplicate_group == source.name, duplicate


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
