"""G2, the tool allowlist: the agent sees four tools and can reach no others.

docs/03 lists them, and this is the list. The promise in CLAUDE.md — the agent
never gets a delete tool, a shell tool or a network tool — is kept here, by
there being nothing to turn on. The executor's operations (move, rename,
quarantine, restore) are not tools either; they are reached only through an
approved plan, by a process with no model in it.

**A name is not normalised.** `"Scan_Folder"`, `" scan_folder"` and
`"SCAN_FOLDER"` are all refused. A tool name is model output, so it is text
(G8), and tidying it up would mean the guard guessing what was meant. The
model can be told the four names and asked again, which costs one call.

**The list is the single copy.** `tools/server.py` registers from it, so a
handler added to the server without a name here cannot be dispatched, and a
name here with no handler fails loudly at start-up rather than quietly at run
time.

**A refused name is cut short before it reaches the journal.** The name came
from the model; a refusal that copied five thousand characters of it into the
log would be letting the thing being guarded write the record of its own
refusal.
"""

from __future__ import annotations

from engine import journal

GUARD_ID = "G2"

TOOL_REFUSED = "tool_refused"

# docs/03, the tool table. The order is the table's.
ALLOWED_TOOLS = ("scan_folder", "peek_file", "read_rules", "propose_plan")

# How much of a refused name is kept. Long enough to recognise, short enough
# that no journal line is ever worth reading for its payload.
NAME_IN_REFUSAL = 80


class ToolNotAllowed(Exception):
    """The model asked for a tool that does not exist for it."""


def _shown(name):
    text = name if isinstance(name, str) else repr(name)
    if len(text) <= NAME_IN_REFUSAL:
        return text
    return text[:NAME_IN_REFUSAL] + f"... ({len(text)} characters)"


def check(name):
    """A refusal reason for this tool name, or None if it is one of the four."""
    if isinstance(name, str) and name in ALLOWED_TOOLS:
        return None

    return (
        f"{GUARD_ID}: {_shown(name)} is not a tool;"
        f" the four are {', '.join(ALLOWED_TOOLS)}"
    )


def require(conn, run_id, name):
    """Let an allowed tool through, or journal the refusal and raise."""
    reason = check(name)
    if reason is None:
        return None

    journal.append(
        conn,
        run_id,
        actor="guard",
        event=TOOL_REFUSED,
        rule_or_guard_id=GUARD_ID,
        input_=_shown(name),
        output_=reason,
    )
    raise ToolNotAllowed(reason)
