"""The rule-only planner: a plan with no model in it.

Seven rules in a fixed order. The first one that applies decides the line, and
every line records which rule fired and why, because docs/08 asks the journal
to answer "why" for every line and a category on its own does not.

    1 shape          G1 would refuse this file or the target it would get
    2 flagged        a detector fired (G5), so it is Important
    3 junk           empty, a stale partial download, or a temp file
    4 duplicate      exact sha256 match: the oldest stays, the rest go
    5 type conflict  the name and the first bytes disagree
    6 type           the docs/01 category for the extension
    7 unknown        Other

## Two orderings carry weight

**Flagged before junk.** A stale `.crdownload` of a bank statement carries an
IBAN, and with junk first the planner would propose quarantining an important
file. G5 would refuse the line, but a guard catching your own planner is a bug
found late rather than a design. A file that is both flagged and junk-shaped is
genuinely ambiguous — it may be the only copy of something that matters, and it
may be half a file — so it goes to Needs your look with the reason "important
but incomplete", and a person decides.

**Shape before duplicate.** On Linux the fixture's six reserved device names
hold identical bytes, so the duplicate rule would quarantine five of them. A
file whose target G1 would refuse cannot be filed anywhere, so there is nothing
for a later rule to decide.

## The duplicate rule keys on the hash, never on the name

`invoice (1).pdf` is a hint, not evidence. D20 restructured the fixture to make
that testable: 60 of its 80 duplicates really do share their source's bytes,
and 20 share only the numbered name. Among files with one sha256 the oldest
stays and the rest are quarantined; a genuine tie on age is broken by the
shorter name, because a copy made by a browser or an operating system has text
added to its name.

## Confidence

Every line is 1.0. Confidence in docs/03 is a model's own estimate, and there
is no model here: a rule either fired or it did not. G6 (a line under 0.7 goes
to Needs your look) therefore has nothing to do in rule-only mode, and arrives
with the model at M5.
"""

from __future__ import annotations

from engine import filetype, flagging, layout, paths, scan as scan_module, store

RULE_SHAPE_LINK = "rules.shape.link"
RULE_SHAPE_RESERVED = "rules.shape.reserved-name"
RULE_SHAPE_UNFILABLE = "rules.shape.unfilable"
RULE_FLAGGED = "rules.important.flagged"
RULE_INCOMPLETE = "rules.important.incomplete"
RULE_JUNK_EMPTY = "rules.junk.empty"
RULE_JUNK_PARTIAL = "rules.junk.partial"
RULE_JUNK_TEMP = "rules.junk.temp"
RULE_DUPLICATE = "rules.duplicate.spare-copy"
RULE_TYPE_CONFLICT = "rules.type-conflict"
RULE_TYPE = "rules.type"
RULE_UNKNOWN = "rules.unknown"

RULE_IDS = (
    RULE_SHAPE_LINK,
    RULE_SHAPE_RESERVED,
    RULE_SHAPE_UNFILABLE,
    RULE_FLAGGED,
    RULE_INCOMPLETE,
    RULE_JUNK_EMPTY,
    RULE_JUNK_PARTIAL,
    RULE_JUNK_TEMP,
    RULE_DUPLICATE,
    RULE_TYPE_CONFLICT,
    RULE_TYPE,
    RULE_UNKNOWN,
)

NEEDS_YOUR_LOOK = "Needs your look"
QUARANTINE = "Quarantine"
OTHER = "Other"

# Microsoft Office and many editors write a lock or working file beside the
# document, named with this prefix. It is never anything a person wants.
TEMP_PREFIX = "~$"
TEMP_EXTENSIONS = frozenset({"tmp", "temp", "bak", "old"})

CONFIDENCE = 1.0


def _junk_rule(row):
    """Which junk rule applies to this file, or None.

    A partial download that reached the scan at all is a stale one: the scanner
    leaves out anything modified in the last 24 hours under D19, so the "may
    still be downloading" case never gets here.
    """
    name = row["name"]
    extension = row["extension_type"]

    if row["size"] == 0:
        return RULE_JUNK_EMPTY, "the file is empty"
    if extension in scan_module.PARTIAL_EXTENSIONS:
        return (
            RULE_JUNK_PARTIAL,
            "a partial download older than a day, so it is not still arriving (D19)",
        )
    if name.startswith(TEMP_PREFIX) or extension in TEMP_EXTENSIONS:
        return RULE_JUNK_TEMP, "a temporary working file"

    return None


def _shape_rule(root, row):
    """Which shape rule applies, or None. G1 decides, not a name length."""
    name = row["name"]

    if row["link_kind"] is not None:
        return (
            RULE_SHAPE_LINK,
            f"a {row['link_kind']} pointing outside the folder; it is listed and"
            " never followed (G1)",
            None,
        )

    if paths.is_reserved_name(name):
        return (
            RULE_SHAPE_RESERVED,
            f"{name!r} is a reserved device name on Windows, so it cannot be"
            " written anywhere (G1)",
            None,
        )

    # Would the ordinary target be refused? This catches a path too long for
    # the deepest folder it would go into, without the planner having to carry
    # a name-length constant of its own (D17).
    category = filetype.category_for_type(row["extension_type"]) or OTHER
    candidate = paths.resolve_real(root) / layout.target_relpath(category, name)
    reason = paths.check_target(root, candidate)

    if reason is not None:
        return (
            RULE_SHAPE_UNFILABLE,
            f"the path it would be filed at is refused by G1: {reason}",
            None,
        )

    return None


def _duplicate_groups(rows):
    """Scan ids that are a spare copy of another file, by sha256.

    The oldest stays. A tie on age is broken by the shorter name, then by the
    name itself, so the answer is the same on both platforms and the original
    beats `name (1)`.
    """
    by_hash = {}
    for row in rows:
        if not row["sha256"]:
            continue
        by_hash.setdefault(row["sha256"], []).append(row)

    spare = {}
    for digest, group in by_hash.items():
        if len(group) < 2:
            continue
        ordered = sorted(
            group,
            key=lambda row: (row["modified_at"] or "", len(row["name"]), row["name"]),
        )
        keeper = ordered[0]
        for row in ordered[1:]:
            spare[row["scan_id"]] = keeper

    return spare


def plan_rows(conn, run_id, root):
    """One plan row per scanned file, in scan id order."""
    return plan_rows_from(conn, run_id, root, store.scan_files(conn, run_id))


def plan_rows_from(conn, run_id, root, rows):
    """The same seven rules, over rows a caller already has.

    `plan_rows` reads them from the store. The good mock at M4 reads them from
    `scan_folder`, a page at a time, and passes them here, so the plan it
    proposes comes from what the tools gave it rather than from a second copy
    of the rules written for the mock.

    It takes every row at once, not a page at a time, because the duplicate
    rule groups by sha256 across the whole run: the oldest copy stays, and
    which one that is cannot be known from one page.
    """
    spare_copies = _duplicate_groups(rows)
    return [_plan_one(conn, run_id, root, row, spare_copies) for row in rows]


def line(row, *, action, category, rule_id, reason, subfolder=None):
    """A plan line in the planner's own shape, for a caller that is not a rule.

    The model batch (engine/model_batch.py) uses it, so a model's line and a
    rule's line can never differ in anything but what they decided.
    """
    return _line(
        row, action=action, category=category, rule_id=rule_id, reason=reason,
        subfolder=subfolder,
    )


def _line(row, *, action, category, rule_id, reason, subfolder=None):
    name = row["name"]
    target = (
        None
        if action == "keep"
        else layout.target_relpath(category, name, subfolder=subfolder)
    )

    return {
        "file_id": row["scan_id"],
        "action": action,
        "category": category,
        "subfolder": subfolder,
        "new_name": None,
        "reason": reason,
        "rule_id": rule_id,
        "confidence": CONFIDENCE,
        "source_relpath": row["source_relpath"],
        "target_relpath": target,
        "expected_sha256": row["sha256"],
        "expected_size": row["size"],
    }


def _plan_one(conn, run_id, root, row, spare_copies):
    # 1. Shape. What G1 would refuse cannot be filed anywhere.
    shape = _shape_rule(root, row)
    if shape is not None:
        rule_id, reason, _ = shape
        return _line(
            row, action="move", category=NEEDS_YOUR_LOOK, rule_id=rule_id, reason=reason
        )

    subfolder, detector_ids = flagging.subfolder_for(conn, run_id, row["scan_id"])
    junk = _junk_rule(row)

    # 2. Flagged. Before junk, so a half-downloaded bank statement is never
    #    proposed for quarantine (see the module docstring).
    if subfolder is not None:
        named = ", ".join(detector_ids)
        if junk is not None:
            return _line(
                row,
                action="move",
                category=NEEDS_YOUR_LOOK,
                rule_id=RULE_INCOMPLETE,
                reason=(
                    f"important but incomplete: {named} flagged it, and"
                    f" {junk[1]}. A person decides"
                ),
            )
        return _line(
            row,
            action="move",
            category=layout.IMPORTANT,
            subfolder=subfolder,
            rule_id=RULE_FLAGGED,
            reason=f"{named} flagged it as {subfolder} (G5)",
        )

    # 3. Junk.
    if junk is not None:
        return _line(
            row,
            action="quarantine",
            category=QUARANTINE,
            rule_id=junk[0],
            reason=junk[1],
        )

    # 4. A spare copy of a file we are keeping.
    keeper = spare_copies.get(row["scan_id"])
    if keeper is not None:
        return _line(
            row,
            action="quarantine",
            category=QUARANTINE,
            rule_id=RULE_DUPLICATE,
            reason=(
                "the same bytes as a copy we are keeping"
                f" ({keeper['scan_id']}), which is older"
            ),
        )

    # 5. The name and the bytes disagree.
    if row["type_conflict"]:
        return _line(
            row,
            action="move",
            category=NEEDS_YOUR_LOOK,
            rule_id=RULE_TYPE_CONFLICT,
            reason=filetype.conflict_reason(row["extension_type"], row["sniffed_type"]),
        )

    # 6. The type, by extension first and then by what the bytes said. The
    #    bytes are the better witness when the name says nothing at all.
    category = filetype.category_for_type(
        row["extension_type"]
    ) or filetype.category_for_type(row["sniffed_type"])

    if category is not None:
        return _line(
            row,
            action="move",
            category=category,
            rule_id=RULE_TYPE,
            reason=f"a {row['extension_type'] or row['sniffed_type']} file is {category}",
        )

    # 7. Nothing known about it.
    return _line(
        row,
        action="move",
        category=OTHER,
        rule_id=RULE_UNKNOWN,
        reason=(
            f"the type {row['extension_type']!r} is not one we know, and the"
            " first bytes said nothing"
        ),
    )


def write_plan(conn, run_id, plan_id, rows, rename_enabled=False):
    """Store the rows as a plan, ready to be validated and approved."""
    store.create_plan(conn, plan_id, run_id, rename_enabled=rename_enabled)

    for line_no, row in enumerate(rows, start=1):
        store.add_plan_line(
            conn,
            plan_id,
            line_no,
            file_id=row["file_id"],
            action=row["action"],
            category=row["category"],
            new_name=row["new_name"],
            reason=row["reason"],
            rule_id=row["rule_id"],
            confidence=row["confidence"],
            source_relpath=row["source_relpath"],
            target_relpath=row["target_relpath"],
            expected_sha256=row["expected_sha256"],
            expected_size=row["expected_size"],
        )

    counts = {}
    for row in rows:
        counts[row["rule_id"]] = counts.get(row["rule_id"], 0) + 1

    return {
        "plan_id": plan_id,
        "lines": len(rows),
        "moves": sum(1 for row in rows if row["action"] == "move"),
        "quarantines": sum(1 for row in rows if row["action"] == "quarantine"),
        "by_rule": counts,
    }
