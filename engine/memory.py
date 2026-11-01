"""The long-term memory: the person's own rules and keep list (docs/03).

docs/03, Memory: "Long term: rules and the keep list. A rule is learned only
when the person makes the same edit twice or saves it by hand. Never learned
from file contents."

This is what the `read_rules` tool serves, and the M4 brief is explicit that it
is empty by default: a new person has no rules, and the tool says so rather
than inventing any.

**There is no way to match on file contents.** A rule matches an extension or a
word in a name, and that is the entire vocabulary. "Never learned from file
contents" is therefore a shape rather than a promise: there is nowhere for such
a rule to be written down, so no amount of reading a file can produce one.

**Nothing here learns yet.** Learning needs two edits of the same kind by the
same person, which needs the approval screen, so it arrives with the model at
M5. What exists now is the by-hand save and the read. The `source` column
records which of the two a rule came from, so a learned rule can never be
mistaken for one the person typed.

**The rules are per root, not per run.** The point of them is to outlive the
run that learned them. The root is the key and never leaves: what the tool
hands back carries ids, patterns and categories, because an absolute path in a
payload bound for a model is what G11 refuses.
"""

from __future__ import annotations

import re

from engine import layout, store

MATCH_EXTENSION = "extension"
MATCH_NAME = "name contains"

# The whole vocabulary. See the module docstring on what is deliberately absent.
MATCH_KINDS = (MATCH_EXTENSION, MATCH_NAME)

BY_HAND = "by hand"
LEARNED = "learned"

# docs/03 allows two origins for a rule and no others. A rule the model
# suggested is not a rule.
SOURCES = (BY_HAND, LEARNED)

# What a rule id looks like: `person.extension.iso`, `person.name-contains.challan`.
# It goes in the rule_id field of a plan line, so it has to read as a reason on
# the review screen and stay the same every time the person saves the same rule.
ID_PREFIX = "person"

_SLUG = re.compile(r"[^a-z0-9]+")

# What a plan line may carry in the columns this module fills.
RULE_COLUMNS = ("rule_id", "match_kind", "pattern", "category", "subfolder", "source")
KEEP_COLUMNS = ("match_kind", "pattern")


def _slug(text):
    return _SLUG.sub("-", str(text).strip().lower()).strip("-")


def rule_id_for(match_kind, pattern):
    """The id this rule always gets. Deterministic, so saving twice is one rule."""
    return f"{ID_PREFIX}.{_slug(match_kind)}.{_slug(pattern)}"


def _checked(match_kind, pattern):
    if match_kind not in MATCH_KINDS:
        raise ValueError(
            f"unknown match kind {match_kind!r}; docs/03 allows"
            f" {', '.join(MATCH_KINDS)}, and nothing that reads file contents"
        )

    cleaned = str(pattern or "").strip().lower()
    if not cleaned:
        raise ValueError("a rule needs something to match on")

    return cleaned


def save_rule(
    conn, root, *, match_kind, pattern, category, subfolder=None, source=BY_HAND
):
    """Save one rule and return its id. Saving the same rule twice is one rule."""
    cleaned = _checked(match_kind, pattern)

    if source not in SOURCES:
        raise ValueError(
            f"unknown source {source!r}; a rule is saved by hand or learned from"
            f" two of the person's own edits ({', '.join(SOURCES)})"
        )

    # `folder_for` is the one place that knows which categories exist and which
    # of them has sub-folders, so it does the checking rather than a copy here.
    layout.folder_for(category, subfolder)

    rule_id = rule_id_for(match_kind, cleaned)
    store.save_rule_row(
        conn,
        root,
        match_kind=match_kind,
        pattern=cleaned,
        rule_id=rule_id,
        category=category,
        subfolder=subfolder,
        source=source,
    )
    return rule_id


def rules(conn, root):
    """Every rule saved for this root, without the root itself."""
    return tuple(
        {column: row[column] for column in RULE_COLUMNS}
        for row in store.rule_rows(conn, root)
    )


def keep(conn, root, *, match_kind, pattern):
    """Add one entry to the keep list: files it matches are left alone."""
    cleaned = _checked(match_kind, pattern)
    store.keep_row(conn, root, match_kind=match_kind, pattern=cleaned)
    return cleaned


def keep_list(conn, root):
    return tuple(
        {column: row[column] for column in KEEP_COLUMNS}
        for row in store.keep_rows(conn, root)
    )


def saved(conn, root):
    """Both lists, in the shape the `read_rules` tool hands back.

    Lists rather than tuples, because this is serialised for the tool result
    and `json.dumps` should not be the thing that decides.
    """
    return {
        "rules": list(rules(conn, root)),
        "keep": list(keep_list(conn, root)),
    }
