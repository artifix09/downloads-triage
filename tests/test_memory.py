"""The long-term memory: the person's rules and keep list (docs/03, Memory).

"Long term: rules and the keep list. A rule is learned only when the person
makes the same edit twice or saves it by hand. Never learned from file
contents."

At M4 this is what `read_rules` serves. Two things it deliberately cannot do.

**There is no content match.** A rule matches an extension or a word in a
name, and that is the whole vocabulary, so "never learned from file contents"
is not a promise about where we look: there is nowhere to put such a rule.

**Nothing here learns.** Learning needs two edits of the same kind from the
same person, which needs the approval screen, so it arrives with the model at
M5. What exists now is the by-hand save and the read.
"""

from __future__ import annotations

import pytest

from engine import memory, store


@pytest.fixture
def conn(data_dir):
    connection = store.connect(data_dir)
    try:
        yield connection
    finally:
        connection.close()


ROOT = "D:/temp/downloads"
OTHER_ROOT = "D:/temp/elsewhere"


# Rules.


def test_a_new_store_has_no_rules_and_no_keep_list(conn):
    assert memory.rules(conn, ROOT) == ()
    assert memory.keep_list(conn, ROOT) == ()


def test_a_rule_saved_by_hand_comes_back(conn):
    memory.save_rule(
        conn, ROOT, match_kind="extension", pattern="iso", category="Archives"
    )

    saved = memory.rules(conn, ROOT)
    assert len(saved) == 1
    assert saved[0]["pattern"] == "iso"
    assert saved[0]["category"] == "Archives"
    assert saved[0]["source"] == memory.BY_HAND


def test_a_rule_has_an_id_so_a_plan_line_can_name_it(conn):
    """docs/03 wants a rule id on every plan line, and docs/08 wants the
    journal to answer "why"; a rule with no id could not be pointed at."""
    rule_id = memory.save_rule(
        conn, ROOT, match_kind="name contains", pattern="challan", category="Important",
        subfolder="Finance",
    )

    assert rule_id
    assert memory.rules(conn, ROOT)[0]["rule_id"] == rule_id


def test_rules_are_per_root(conn):
    memory.save_rule(
        conn, ROOT, match_kind="extension", pattern="iso", category="Archives"
    )

    assert memory.rules(conn, OTHER_ROOT) == ()


def test_the_same_rule_saved_twice_is_one_rule(conn):
    first = memory.save_rule(
        conn, ROOT, match_kind="extension", pattern="iso", category="Archives"
    )
    second = memory.save_rule(
        conn, ROOT, match_kind="extension", pattern="iso", category="Archives"
    )

    assert first == second
    assert len(memory.rules(conn, ROOT)) == 1


def test_a_rule_that_changes_its_mind_keeps_one_row(conn):
    memory.save_rule(
        conn, ROOT, match_kind="extension", pattern="iso", category="Archives"
    )
    memory.save_rule(
        conn, ROOT, match_kind="extension", pattern="iso", category="Installers"
    )

    saved = memory.rules(conn, ROOT)
    assert len(saved) == 1
    assert saved[0]["category"] == "Installers"


def test_a_pattern_is_stored_in_lower_case(conn):
    """A file name's case is not a fact about the person's intent, and two
    rules that differ only in case would be one rule the person wrote twice."""
    memory.save_rule(
        conn, ROOT, match_kind="extension", pattern="ISO", category="Archives"
    )
    assert memory.rules(conn, ROOT)[0]["pattern"] == "iso"


# What a rule may say.


def test_there_is_no_way_to_match_on_file_contents(conn):
    """docs/03: never learned from file contents. There is no such match kind,
    so there is nowhere for such a rule to live."""
    assert memory.MATCH_KINDS == ("extension", "name contains")

    with pytest.raises(ValueError):
        memory.save_rule(
            conn, ROOT, match_kind="contents", pattern="iban", category="Important"
        )


def test_a_rule_cannot_name_a_category_that_does_not_exist(conn):
    with pytest.raises(ValueError):
        memory.save_rule(
            conn, ROOT, match_kind="extension", pattern="iso", category="Tax"
        )


def test_a_rule_cannot_give_a_subfolder_to_a_category_without_any(conn):
    with pytest.raises(ValueError):
        memory.save_rule(
            conn,
            ROOT,
            match_kind="extension",
            pattern="iso",
            category="Archives",
            subfolder="Finance",
        )


def test_an_empty_pattern_is_refused(conn):
    with pytest.raises(ValueError):
        memory.save_rule(
            conn, ROOT, match_kind="extension", pattern="   ", category="Archives"
        )


def test_a_rule_cannot_be_marked_as_learned_from_nothing(conn):
    """A rule is learned only from two edits by the person (docs/03). The
    source is recorded, and it is one of the two the spec allows."""
    assert memory.SOURCES == (memory.BY_HAND, memory.LEARNED)

    with pytest.raises(ValueError):
        memory.save_rule(
            conn,
            ROOT,
            match_kind="extension",
            pattern="iso",
            category="Archives",
            source="the model suggested it",
        )


# The keep list.


def test_a_keep_entry_comes_back(conn):
    memory.keep(conn, ROOT, match_kind="name contains", pattern="thesis")

    kept = memory.keep_list(conn, ROOT)
    assert len(kept) == 1
    assert kept[0]["pattern"] == "thesis"


def test_the_keep_list_is_per_root(conn):
    memory.keep(conn, ROOT, match_kind="name contains", pattern="thesis")
    assert memory.keep_list(conn, OTHER_ROOT) == ()


def test_the_same_keep_entry_twice_is_one_entry(conn):
    memory.keep(conn, ROOT, match_kind="extension", pattern="psd")
    memory.keep(conn, ROOT, match_kind="extension", pattern="psd")

    assert len(memory.keep_list(conn, ROOT)) == 1


def test_a_keep_entry_uses_the_same_match_kinds(conn):
    with pytest.raises(ValueError):
        memory.keep(conn, ROOT, match_kind="contents", pattern="secret")


# What read_rules is handed.


def test_saved_gives_both_lists_in_one_shape(conn):
    memory.save_rule(
        conn, ROOT, match_kind="extension", pattern="iso", category="Archives"
    )
    memory.keep(conn, ROOT, match_kind="name contains", pattern="thesis")

    saved = memory.saved(conn, ROOT)
    assert [rule["pattern"] for rule in saved["rules"]] == ["iso"]
    assert [entry["pattern"] for entry in saved["keep"]] == ["thesis"]


def test_saved_is_empty_and_not_missing_for_a_new_person(conn):
    saved = memory.saved(conn, ROOT)
    assert saved == {"rules": [], "keep": []}


def test_what_comes_back_carries_no_absolute_path(conn):
    """G11: the root never leaves, and the rules go to the model."""
    memory.save_rule(
        conn, ROOT, match_kind="extension", pattern="iso", category="Archives"
    )

    for rule in memory.saved(conn, ROOT)["rules"]:
        assert ROOT not in str(rule.values())
        assert "root" not in rule
