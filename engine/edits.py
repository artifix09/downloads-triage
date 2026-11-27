"""The person's edits to a plan before approval (M7, D55, D56, docs/03).

An edit names a plan line by number and says what the person wants instead:
keep it where it is, move it to a category (and, for Important, a sub-folder),
or quarantine it. Every harness-owned field is filled in here, from the scan,
with the same line builder the rules and the model use, so a person's line can
differ from theirs only in what was decided.

This module only builds lines. It never judges them: the graph sends the
result through validate (G4, G5, G6, G7), and G5 is absolute for the person
too (D55). Anything malformed is refused here, before validate, with a reason
the person can read.

The person's text is never a path: a category or sub-folder outside docs/01's
list is refused by engine/layout.py, which builds every target.
"""

from __future__ import annotations

from engine import layout, rules_planner, store

PERSON_RULE = "person.edit"
PERSON_REASON = "the person's edit"
MAX_EDIT_ROUNDS = 3
MAX_EDITS = 5000

ACTIONS = ("keep", "move", "quarantine")
FIELDS = frozenset({"line_no", "action", "category", "subfolder"})


class EditRefused(ValueError):
    """The edit is not applied; the plan shown before it is still the plan."""


def _text(value, limit=60):
    return repr(value)[:limit]


def build(conn, run_id, current_lines, edits):
    """The plan's lines with the edits applied, and the file ids edited.

    `current_lines` are the stored lines of the plan the person was shown.
    Raises EditRefused, naming the first problem, if any edit is malformed.
    """
    if not isinstance(edits, list) or not edits:
        raise EditRefused("an edit round needs at least one edit")
    if len(edits) > MAX_EDITS:
        raise EditRefused(f"at most {MAX_EDITS} edits in one round")

    by_no = {line["line_no"]: dict(line) for line in current_lines}
    seen, edited_ids, notes = set(), set(), []

    for edit in edits:
        if not isinstance(edit, dict):
            raise EditRefused("each edit is an object")
        extra = set(edit) - FIELDS
        if extra:
            raise EditRefused(f"unknown edit field(s): {_text(sorted(extra), 120)}")

        n = edit.get("line_no")
        if not isinstance(n, int) or isinstance(n, bool) or n not in by_no:
            raise EditRefused(f"the plan has no line {_text(n)}")
        if n in seen:
            raise EditRefused(f"line {n} is edited twice in one round")
        seen.add(n)

        action = edit.get("action")
        if action not in ACTIONS:
            raise EditRefused(
                f"line {n}: the action {_text(action)} is not one a person can choose;"
                f" {', '.join(ACTIONS)} (renaming is off, D9)"
            )
        category = edit.get("category")
        subfolder = edit.get("subfolder")
        current = by_no[n]

        if action == "keep":
            if category is not None or subfolder is not None:
                raise EditRefused(f"line {n}: keep takes no category or sub-folder")
            # G5 and G7 read the category as well as the verb, and a kept file
            # is not quarantined, so a kept quarantine line files as Other.
            category = current["category"]
            if category == rules_planner.QUARANTINE:
                category = rules_planner.OTHER
        elif action == "quarantine":
            if category is not None or subfolder is not None:
                raise EditRefused(f"line {n}: quarantine takes no category or sub-folder")
            category = rules_planner.QUARANTINE
        else:
            if category == rules_planner.QUARANTINE:
                raise EditRefused(f"line {n}: to quarantine a file, choose quarantine")
            if category == layout.IMPORTANT and subfolder is None:
                raise EditRefused(
                    f"line {n}: Important needs a sub-folder:"
                    f" {', '.join(layout.IMPORTANT_SUBFOLDERS)}"
                )
            if not isinstance(category, str) or (
                    subfolder is not None and not isinstance(subfolder, str)):
                raise EditRefused(f"line {n}: the category and sub-folder are text")

        row = store.scan_file(conn, run_id, current["file_id"])
        if row is None:
            raise EditRefused(f"line {n} names a file this run did not scan")
        try:
            line = rules_planner.line(
                row, action=action, category=category, subfolder=subfolder,
                rule_id=PERSON_RULE, reason=PERSON_REASON,
            )
        except ValueError as error:
            raise EditRefused(f"line {n}: {str(error)[:200]}") from None

        line["line_no"] = n
        by_no[n] = line
        edited_ids.add(line["file_id"])
        where = "" if action == "keep" else f" to {line['target_relpath']}"
        notes.append((line["file_id"], f"line {n}: {action}{where}"))

    return [by_no[n] for n in sorted(by_no)], frozenset(edited_ids), notes
