"""The run a tool call belongs to, and the pipeline the call goes through.

docs/02: "Inside [the classify node] is a bounded agent loop: the model asks
for a tool, pre-call guards run, the tool runs, post-call guards run, and the
result goes back to the model." This is that pipeline, and `Session` is the
run it happens in.

## The order, and why it is this order

    pre   G3   budget. Counts the call, and refuses when a budget is spent
    pre   G2   allowlist. Is this one of the four tools at all
    pre   G4   the call's arguments, per tool
    run        the transport: the MCP client, or the toolset in process
    post  G8   label everything that came off the disk as untrusted data
    post  G11  nothing in the result may be a thing that cannot leave

**Budget before allowlist.** A model that spams tool names nobody has ever
heard of must still run out of calls. With the allowlist first, every unknown
name would be refused without costing anything, and the loop would never end.

**A call refused by G4 counts; a call refused for want of budget does not.**
docs/03's failure table says a malformed tool call "counts toward the budget",
which is what stops a model buying unlimited attempts by sending nonsense. A
call the budget refused never ran, so counting it would quietly make the limit
39 the next time anyone looked.

**G1 is not in this list**, and that is deliberate. It applies to a path, and
the engine side of this pipeline never has one: the model sends a page number,
scan ids and plan lines. The only tool that turns an id into a path is
`peek_file`, and it runs G1 itself, in `tools/toolset.py`, against the one copy
in `engine/paths.py`.

## The transport is an argument

So that the engine never imports `tools/`, and so that M5 can put the MCP
adapters in its place without touching the guards. The fast tests pass the
toolset's handlers directly; the real runs pass a client that talks to the
server over stdio.

## What the model is given

`Result.labelled` is the text a model sees: one G8 envelope, and nothing else.
`Result.payload` is the structured data, for harness code that has its own
reasons to read it — the eval runner, the scorecard, a mock written in Python.
A real model is never handed `payload`, which is the whole point of there being
two fields.
"""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass
from typing import Any, Optional

from engine import journal, ocr, policy as policy_module
from engine.guards import g2, g3, g4, g8, g11

TOOL_CALLED = "tool_called"

# What a page of scan rows and a batch of previews are labelled as.
LABEL_KINDS = {
    "scan_folder": g8.SCAN_PAGE,
    "peek_file": g8.PREVIEW,
    "read_rules": g8.RULES,
    "propose_plan": g8.TOOL_RESULT,
}


@dataclass(frozen=True)
class Session:
    """One run, as everything a tool needs to serve it.

    Frozen: a session is handed to the tool server at launch and must not be
    the thing that changes when a model asks for something. The meter is the
    one mutable part, because spending is what it is for.
    """

    conn: Any
    run_id: str
    root: str
    plan_id: str
    policy: Any
    meter: Any
    # M6 B.1: the session's Windows OCR budget, for peek_file. Mutable like
    # the meter, and for the same reason.
    ocr: Any = None


def open_session(conn, run_id, root, *, plan_id="plan-1", policy_=None, clock=None):
    """A session with a fresh budget meter."""
    policy_ = policy_ or policy_module.DEFAULT
    return Session(
        conn=conn,
        run_id=run_id,
        root=str(root),
        plan_id=plan_id,
        policy=policy_,
        meter=g3.Meter(policy_, clock=clock),
        ocr=ocr.Budget(seconds=policy_.ocr_seconds, max_bytes=policy_.ocr_image_bytes),
    )


@dataclass(frozen=True)
class Result:
    """What one dispatched call produced."""

    tool: str
    labelled: str
    payload: Optional[dict] = None
    refused: bool = False
    guard_id: Optional[str] = None
    reason: Optional[str] = None


def _digest(payload):
    """The hash a journal entry carries instead of a preview.

    docs/03's journal field list says previews are "stored as a hash, not
    text". The whole result is hashed rather than only the previews, because a
    page of file names is the person's data too.
    """
    return hashlib.sha256(
        json.dumps(payload, sort_keys=True, default=str).encode("utf-8")
    ).hexdigest()


def _peek_files(arguments):
    ids = (arguments or {}).get("file_ids")
    return len(ids) if isinstance(ids, (list, tuple)) else 0


def dispatch(session, tool, arguments=None, *, transport):
    """Run one tool call through the guards. Never raises for a refusal.

    A refusal comes back as a `Result` with `refused` set and the guard id on
    it, because the model is told what it did wrong and gets to try again
    inside its budget. The one exception that does propagate is
    `g3.BudgetExceeded`: a spent budget is a stop condition for the run, not
    something the model can work around.
    """
    arguments = dict(arguments or {})

    # Pre-call. G3 first: see the module docstring.
    g3.require(session.conn, session.run_id, session.meter, tool, files=_peek_files(arguments))

    try:
        g2.require(session.conn, session.run_id, tool)
    except g2.ToolNotAllowed as refused:
        return Result(
            tool=str(tool),
            labelled=str(refused),
            refused=True,
            guard_id=g2.GUARD_ID,
            reason=str(refused),
        )

    problems = g4.arguments_problems(tool, arguments, policy_=session.policy)
    if problems:
        reason = f"{g4.GUARD_ID}: " + "; ".join(problems)
        g4.record_call(session.conn, session.run_id, tool, problems)
        return Result(
            tool=tool,
            labelled=reason,
            refused=True,
            guard_id=g4.GUARD_ID,
            reason=reason,
        )

    payload = transport(session, tool, arguments)

    # Post-call. G8 labels what came off the disk; G11 checks that nothing in
    # the result is a thing that may not leave the machine.
    block = g8.as_data(payload, kind=LABEL_KINDS[tool], limit=_label_limit(session, tool))
    g8.record(session.conn, session.run_id, block)

    leaving = g11.check_payload(payload, policy_=session.policy)
    if leaving:
        reason = f"{g11.GUARD_ID}: " + "; ".join(leaving)
        journal.append(
            session.conn,
            session.run_id,
            actor="guard",
            event=g11.SEND_REFUSED,
            rule_or_guard_id=g11.GUARD_ID,
            input_=tool,
            output_=reason,
        )
        return Result(
            tool=tool,
            labelled=reason,
            refused=True,
            guard_id=g11.GUARD_ID,
            reason=reason,
        )

    journal.append(
        session.conn,
        session.run_id,
        actor="agent",
        event=TOOL_CALLED,
        input_=f"{tool} {json.dumps(arguments, sort_keys=True, default=str)}",
        # The hash, never the text: see `_digest`.
        output_=f"ok; result sha256 {_digest(payload)}",
    )

    return Result(tool=tool, labelled=block.text, payload=payload)


def _label_limit(session, tool):
    """How much of a result may be labelled and shown to the model.

    A page of 200 rows is bigger than one preview, so the limit is the peek cap
    per file rather than a flat number, and `read_rules` gets the same room as
    a page.
    """
    if tool == "peek_file":
        return session.policy.peek_chars * session.policy.peek_batch
    return session.policy.peek_chars * session.policy.scan_page_size
