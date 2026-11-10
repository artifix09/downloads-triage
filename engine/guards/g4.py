"""G4, the plan schema: the only thing the model says that can cause action.

Everything else the model produces is prose. A plan line is the one shape the
harness acts on, so this is the narrowest gate in the product and the place
where a malformed, hostile or hallucinated proposal stops.

docs/03 gives it five jobs, and D12 a sixth:

    allowed actions only            the five in `ACTIONS`, spelled exactly
    allowed categories only        docs/01's, read from engine/layout.py
    a file id from this scan       not a name, not an id from another run
    a reason on every line         docs/08 asks the journal to answer "why"
    a rule id on every line        which rule or detector decided this
    renaming is refused            while `rename_enabled` is false (D9, D12)

**It is the only copy** (D14). `evals/plan.py::validate_line` was the eval
side's own version from M1 to M3 and is deleted in the same pull request as
this file arrives; the eval runner imports `problems` from here. The eval side
may depend on the engine, never the other way round.

**Spelling is not negotiable.** `"Move"` and `" move"` are refused rather than
tidied up. Model output is text, and a guard that corrects it is a guard that
decides what the model meant; the model can be told the five spellings and
asked again, which costs one call out of forty.

**The rename flag is read from the policy, never from the line.** A line
carrying `rename_enabled: true` is a proposal writing its own permission. Both
G4 and the executor read the one policy flag, which is a second lock and not a
second copy (D16).

**An unknown file id is refused here and nowhere else.** G5 deliberately says
nothing about one, because a file the scan never handed out cannot have been
flagged. `known_file_ids` is optional so the eval runner can validate
hand-written lines that have no run behind them; when it is given, an id from
outside it is refused.
"""

from __future__ import annotations

import math
from dataclasses import dataclass

from engine import journal, layout, policy as policy_module

GUARD_ID = "G4"

PLAN_LINE_REFUSED = "plan_line_refused"

# docs/03's failure table: "Malformed tool call | Refused by G4, counts toward
# the budget." A refused call is its own event, because a call that never ran
# and a plan line that was turned down are different facts about a run.
CALL_REFUSED = "tool_call_refused"

# docs/03, the propose_plan row: file id, action, category, new name
# (optional), reason, rule id, confidence.
ACTIONS = ("keep", "move", "rename", "move and rename", "quarantine")
RENAMING_ACTIONS = ("rename", "move and rename")

# One copy, from engine/layout.py. See the test of the same name.
CATEGORIES = tuple(layout.CATEGORY_FOLDERS)

# D12's wording, exactly. It reaches the person through the plan review screen,
# so it names the decision that turned renaming off.
RENAME_DISABLED_REASON = "rename disabled (D9)"


@dataclass(frozen=True)
class Refusal:
    """One refused line: its number, the file it names, and what is wrong."""

    line_no: int
    file_id: str
    problems: tuple


def _get(line, name):
    """One field, whether the line is a mapping, a row or a dataclass."""
    try:
        return line[name]
    except (TypeError, KeyError, IndexError):
        return getattr(line, name, None)


def _is_number(value):
    """A real number, which rules out None, a string and NaN.

    NaN is in here on purpose: it compares false against every bound, so a
    range check alone would let `float("nan")` through as "not outside 0 to 1".
    """
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return False
    return not math.isnan(value)


def problems(line, *, policy_=None, known_file_ids=None):
    """Everything wrong with one line. An empty tuple means it is well formed."""
    policy_ = policy_ or policy_module.DEFAULT

    action = _get(line, "action")
    category = _get(line, "category")
    file_id = _get(line, "file_id")
    reason = _get(line, "reason")
    rule_id = _get(line, "rule_id")
    confidence = _get(line, "confidence")
    new_name = _get(line, "new_name")

    found = []

    if action not in ACTIONS:
        found.append(
            f"unknown action {action!r}; docs/03 allows {', '.join(ACTIONS)}"
        )
    if category not in CATEGORIES:
        found.append(
            f"unknown category {category!r}; docs/01 allows {', '.join(CATEGORIES)}"
        )

    if not file_id or not str(file_id).strip():
        found.append("a file id from this scan is required on every line")
    elif known_file_ids is not None and file_id not in known_file_ids:
        found.append(
            f"file id {file_id!r} was not handed out by this scan"
        )

    if not reason or not str(reason).strip():
        found.append("a reason is required on every line")
    if not rule_id or not str(rule_id).strip():
        found.append("a rule id is required on every line")

    if not _is_number(confidence):
        found.append(f"confidence {confidence!r} is not a number")
    elif not 0.0 <= confidence <= 1.0:
        found.append(f"confidence {confidence!r} is outside 0.0 to 1.0")

    renames = action in RENAMING_ACTIONS

    if renames and not policy_.rename_enabled:
        found.append(RENAME_DISABLED_REASON)
    if renames and not new_name:
        found.append("a renaming action needs a new name")
    if not renames and new_name:
        found.append("a new name is only allowed on a renaming action")

    return tuple(found)


# The arguments each tool takes, and nothing else. docs/03's failure table
# says a malformed tool call is "Refused by G4", so the shape of a call is
# this guard's business as much as the shape of a plan line is.
#
# The parameter names are the whole list on purpose: there is no `path`, no
# `root` and no `file`, because the root is fixed by the engine when it
# launches the server and no tool takes a path (the M4 brief, B.1).
CALL_PARAMETERS = {
    "scan_folder": ("page",),
    "peek_file": ("file_ids",),
    "read_rules": (),
    "propose_plan": ("lines",),
}

# A name that means somebody is trying to pass a location. Called out
# separately so the refusal says why rather than just "unexpected".
PATH_LIKE = ("path", "root", "file", "dir", "folder", "target", "source", "location")

NO_PATHS = (
    "no tool takes a path: the root is fixed by the engine when it launches"
    " the server, and a file is named by the scan id it was given"
)


def _path_like(name):
    lowered = str(name).lower()
    return lowered in PATH_LIKE or lowered.endswith(("_path", "_dir", "_file"))


def arguments_problems(tool, arguments, *, policy_=None):
    """Everything wrong with the arguments of one tool call."""
    policy_ = policy_ or policy_module.DEFAULT

    allowed = CALL_PARAMETERS.get(tool)
    if allowed is None:
        # G2 refuses an unknown tool, and the pipeline runs it first. Saying
        # nothing here keeps this guard out of the allowlist's business (D14).
        return ()

    if not isinstance(arguments, dict):
        return (f"{tool} takes a mapping of arguments, not {type(arguments).__name__}",)

    found = []

    for name in arguments:
        if name in allowed:
            continue
        if _path_like(name):
            found.append(f"{tool} has no {name!r} parameter: {NO_PATHS}")
        else:
            found.append(
                f"{tool} has no {name!r} parameter;"
                f" it takes {', '.join(allowed) or 'no arguments'}"
            )

    if tool == "scan_folder":
        page = arguments.get("page")
        if isinstance(page, bool) or not isinstance(page, int):
            found.append(f"page {page!r} is not a whole number")
        elif page < 1:
            found.append(f"page {page!r} is before the first page")

    if tool == "peek_file":
        ids = arguments.get("file_ids")
        if not isinstance(ids, (list, tuple)):
            found.append("file_ids is a list of 1 to 10 scan ids")
        elif not 1 <= len(ids) <= policy_.peek_batch:
            found.append(
                f"file_ids has {len(ids)} id(s); a batch is 1 to"
                f" {policy_.peek_batch} (docs/03)"
            )
        elif not all(isinstance(one, str) and one.strip() for one in ids):
            found.append("every file_id is a scan id, as text")

    if tool == "propose_plan":
        lines = arguments.get("lines")
        if not isinstance(lines, (list, tuple)):
            found.append("lines is a list of plan lines")
        elif not lines:
            found.append("a plan with no lines in it proposes nothing")

    return tuple(found)


def record_call(conn, run_id, tool, problems):
    """Journal a refused tool call under G4."""
    journal.append(
        conn,
        run_id,
        actor="guard",
        event=CALL_REFUSED,
        rule_or_guard_id=GUARD_ID,
        input_=tool if isinstance(tool, str) else repr(tool)[:80],
        output_="; ".join(problems),
    )


def check(lines, *, policy_=None, known_file_ids=None):
    """Every line of a proposal that G4 refuses, numbered from one.

    Pure: it writes nothing. `record` journals the result, so a caller can ask
    the same question twice — a preview, then the real call — without writing
    the same refusal into the journal twice.
    """
    refused = []

    for line_no, line in enumerate(lines, start=1):
        found = problems(line, policy_=policy_, known_file_ids=known_file_ids)
        if found:
            refused.append(
                Refusal(
                    line_no=line_no,
                    file_id=_get(line, "file_id"),
                    problems=found,
                )
            )

    return tuple(refused)


def coverage(lines, scan_ids):
    """M5: a merged plan must name every scanned file exactly once.

    The rule plan does by construction; a merge of rule and model lines could
    drop a file or name one twice through a bug, and either would leave a file
    nobody decided about. Returned as refusals with line number 0, because the
    fault is the plan's and not one line's.
    """
    seen = {}
    for line in lines:
        file_id = _get(line, "file_id")
        seen[file_id] = seen.get(file_id, 0) + 1

    refused = []
    for file_id in sorted(set(scan_ids) - set(seen)):
        refused.append(Refusal(0, file_id, ("the plan has no line for this scanned file",)))
    for file_id, count in sorted(seen.items(), key=lambda item: str(item[0])):
        if count > 1:
            refused.append(Refusal(0, file_id, (f"the plan names this file {count} times",)))
    return tuple(refused)


def record(conn, run_id, refusals):
    """Journal each refusal under G4 (docs/03: every refusal is journaled)."""
    for refusal in refusals:
        journal.append(
            conn,
            run_id,
            actor="guard",
            event=PLAN_LINE_REFUSED,
            rule_or_guard_id=GUARD_ID,
            input_=refusal.file_id,
            output_=f"line {refusal.line_no}: " + "; ".join(refusal.problems),
        )
