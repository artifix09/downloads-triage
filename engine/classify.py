"""The classify node's two ways of asking a model.

**The batch (D36), for the real model.** Rules first (D29): the rule planner
plans every file. The D31 files are then shown to the model in one compact
call (D34), inside G8's per-run envelope (D35), through `gateway.ask`, so G11
judges the endpoint and the payload and G3 is charged the reported tokens.
G3's time and token budgets are checked before the call and again after it.
The answer is merged under D30, D31, D32 and G6 (engine/model_batch.py).

    model down twice           stop, no plan, nothing changed (docs/03)
    a budget spent             stop, no plan, nothing changed (G3)
    G11 refuses the endpoint   stop, no plan, nothing changed
    an unparseable answer      journaled, no retry, the rule plan stands and
                               D31(b) files go to Needs your look (D36 (4))

The names, previews and facts come from the same scan rows and extractor the
MCP tools use (D36 (2)): `store.scan_files`, `rules_planner.plan_rows` and
`engine.text.extract`, which is what `peek_file` calls.

**The M4 tool loop, for the mocks in CI.** The bounded loop over the four MCP
tools, unchanged. It stays because the red-team cases and the good mock run
through it (D36).

Either way the result is a draft plan in the store, never approvable, which
the validate node judges. Only ids pass through the graph's state.
"""

from __future__ import annotations

import hashlib
import threading
from dataclasses import dataclass, field
from typing import Optional

from engine import (
    agent_loop,
    cloud,
    gateway,
    journal,
    model_batch,
    rules_planner,
    store,
    toolcalls,
    toolclient,
    validate,
)
from engine.guards import g3, g8, g11

BUDGET = agent_loop.BUDGET
MODEL_IS_DOWN = agent_loop.MODEL_IS_DOWN
G11_REFUSED = "G11 refused to send the batch"

MODEL_NOT_NEEDED = "model_not_needed"
# M7, D54: rule-only mode, chosen in settings or forced by a missing model.
MODEL_NOT_USED = "model_not_used"
# M7 B.2: the person pressed Stop.
PERSON_STOPPED = "the person pressed Stop"
# D80: a model that is late or cannot be reached leaves the rule plan, as
# D36 (4) does for an answer that cannot be parsed. The reason is always the
# app's own words: a fixed sentence here, or engine/cloud.py's (D78), never the
# text of an exception, which may carry a file name or a server's message.
MODEL_FALLBACK = "model_fallback"
MODEL_LATE = "the model did not answer within the run's 10 minutes"
MODEL_UNREACHABLE = MODEL_IS_DOWN
STOP_POLL_SECONDS = 0.05


def _stoppable(ask, should_stop):
    """Run `ask`, but give up on it the moment the person presses Stop.

    The call runs on its own thread and the run waits on two things at once:
    the answer, or the stop. On a stop the answer is abandoned, so a slow
    model never holds the stop up. The request itself is not closed (the
    client is not safe to close from another thread); the Ollama the engine
    started for the run is stopped with the run (D54), which ends it there.
    """
    if should_stop is None:
        return ask()
    if should_stop():
        raise gateway.StopRequested(PERSON_STOPPED)
    box, done = {}, threading.Event()

    def run():
        try:
            box["value"] = ask()
        except BaseException as error:  # noqa: BLE001 - handed back below
            box["error"] = error
        finally:
            done.set()

    threading.Thread(target=run, name="triage-model-call", daemon=True).start()
    while not done.wait(STOP_POLL_SECONDS):
        if should_stop():
            raise gateway.StopRequested(PERSON_STOPPED)
    if "error" in box:
        raise box["error"]
    return box["value"]
MODEL_BATCH_SENT = "model_batch_sent"
MODEL_BATCH_CAPPED = "model_batch_capped"
# D44: a check the caller passes in, run on the names the cap left out, before
# the model call. The engine knows no fixture: the eval runner supplies the
# check (the hidden-important files, from its answer key), and the engine only
# stops when the check gives a reason, journaling it.
MODEL_BATCH_STOPPED = "model_batch_stopped"
STOPPED_BY_CHECK = "stopped before the model call (D44)"
MODEL_UNPARSED = "model_answer_unparsed"
# D45: a cut-off answer keeps its complete lines; the cut is journaled.
MODEL_ANSWER_CUT = "model_answer_cut"
MODEL_NEAR_CTX = "model_context_near_limit"
MODEL_DRAFT = "model_draft"
MODEL_MARKER_TOKEN = "model_marker_token"


@dataclass
class Classified:
    draft_id: Optional[str]
    stop_reason: Optional[str] = None
    calls: int = 0
    tokens: int = 0
    stats: dict = field(default_factory=dict)


def draft_id_for(plan_id):
    return f"{plan_id}-draft"


def _budget_spent(conn, run_id, reason):
    journal.append(
        conn, run_id, actor="guard", event=g3.BUDGET_REFUSED,
        rule_or_guard_id=g3.GUARD_ID, input_="model batch", output_=reason,
    )


def _fallback_reason(error):
    """D80: what the person is told. A CloudError carries the app's own words."""
    cause = error.__cause__ if error is not None else None
    if isinstance(cause, cloud.CloudError) and str(cause) in cloud.WORDS:
        return str(cause)
    return MODEL_UNREACHABLE


def _time_left(policy_, started_at, clock):
    return policy_.run_seconds - (clock() - started_at)


def rules_only(conn, run_id, root, plan_id, *, policy_, reason="rule-only mode"):
    """M7, D54: no model at all. The rules' plan is the draft, and validate
    judges it exactly as it judges a model's (G4, G5, G6, G7, D30)."""
    rows = rules_planner.plan_rows(conn, run_id, root)
    draft = draft_id_for(plan_id)
    rules_planner.write_plan(conn, run_id, draft, rows, rename_enabled=policy_.rename_enabled)
    store.set_plan_status(conn, draft, store.PLAN_DRAFT)
    journal.append(conn, run_id, actor="agent", event=MODEL_NOT_USED,
                   output_=f"{reason[:120]}; the rules decided every file")
    return Classified(draft)


def batch(conn, run_id, root, plan_id, *, model, endpoint, policy_, started_at, clock,
          sleep=None, batch_check=None, should_stop=None):
    rows = rules_planner.plan_rows(conn, run_id, root)
    scanned = {row["scan_id"]: row for row in store.scan_files(conn, run_id)}
    selection = model_batch.select(rows, scanned)
    draft = draft_id_for(plan_id)

    def store_draft(lines):
        rules_planner.write_plan(conn, run_id, draft, lines, rename_enabled=policy_.rename_enabled)
        store.set_plan_status(conn, draft, store.PLAN_DRAFT)

    def rule_plan(reason, left_out, *, calls=0, tokens=0, stats_=None):
        # D80: nothing the model said is used. The plan is the one D36 (4)
        # keeps for an unparseable answer: the rules' lines, with set (b)
        # files in Needs your look, judged by validate like any other.
        journal.append(
            conn, run_id, actor="guard", event=MODEL_FALLBACK, rule_or_guard_id="D80",
            output_=(f"{reason}; nothing the model said is used; the rule plan stands and"
                     " set (b) files go to Needs your look"),
        )
        lines, events = model_batch.merge(
            rows, selection, scanned, [], left_out=left_out, floor=policy_.confidence_floor,
        )
        validate.journal_events(conn, run_id, events)
        store_draft(lines)
        out = dict(stats_ or {})
        out["fallback"] = reason
        return Classified(draft, calls=calls, tokens=tokens, stats=out)

    if not selection.set_a and not selection.set_b:
        journal.append(conn, run_id, actor="agent", event=MODEL_NOT_NEEDED,
                       output_="the rules decided every file (D29)")
        store_draft(rows)
        return Classified(draft)

    token = g8.run_token()
    rendered = model_batch.render(
        selection, scanned, root, token,
        preview_chars=policy_.preview_chars, preview_budget=policy_.preview_budget,
        mask=policy_.mask_previews,
    )
    system = model_batch.system_prompt(token)
    capped = model_batch.cap(
        rendered, policy_.model_prompt_tokens - model_batch.estimate_tokens(system)
    )
    if capped.left_out:
        journal.append(
            conn, run_id, actor="guard", event=MODEL_BATCH_CAPPED, rule_or_guard_id="D34",
            output_=(f"{len(capped.left_out)} of {len(rendered.ids)} file(s) left out of the"
                     " batch by the token cap; they keep their rule line:"
                     f" {', '.join(capped.left_out)}"),
        )
    user = "\n".join(capped.lines)
    payload = [{"role": "system", "content": system}, {"role": "user", "content": user}]
    stats = {
        "set_a": len(selection.set_a),
        "set_b": len(selection.set_b),
        "sent": len(capped.ids),
        "left_out": len(capped.left_out),
        "previewed": capped.previewed,
        "preview_chars": capped.preview_chars_used,
        "markers_escaped": capped.neutralised,
        "prompt_chars": len(system) + len(user),
    }

    if batch_check is not None:
        objection = batch_check([scanned[fid]["name"] for fid in capped.left_out])
        if objection:
            journal.append(
                conn, run_id, actor="guard", event=MODEL_BATCH_STOPPED,
                rule_or_guard_id="D44", output_=f"{objection}; no model call",
            )
            return Classified(None, f"{STOPPED_BY_CHECK}: {objection}", stats=stats)

    if _time_left(policy_, started_at, clock) <= 0:
        _budget_spent(conn, run_id, g3.OUT_OF_TIME)
        return rule_plan(MODEL_LATE, capped.left_out, stats_=stats)

    journal.append(
        conn, run_id, actor="agent", event=MODEL_BATCH_SENT, input_=endpoint,
        output_=(f"{len(capped.ids)} file(s): {stats['set_a']} set (a), {stats['set_b']}"
                 f" set (b), {capped.previewed} previewed, {capped.neutralised} marker(s)"
                 f" escaped, {stats['prompt_chars']} characters"
                 + (f", {capped.masked} number(s) or address(es) masked (D76)"
                    if policy_.mask_previews else "")),
    )
    session = toolcalls.open_session(conn, run_id, root, plan_id=draft, policy_=policy_)

    def within_time(payload_):
        # The gateway retries a failed call once (docs/03). A call that failed
        # by running out the clock must not get a second ten minutes, so each
        # attempt is given only the time that is left, and none when none is.
        left = _time_left(policy_, started_at, clock)
        if left <= 0:
            raise TimeoutError(g3.OUT_OF_TIME)
        if hasattr(model, "timeout"):
            model.timeout = left
        return _stoppable(lambda: model(payload_), should_stop)

    try:
        reply = gateway.ask(session, payload, model=within_time, endpoint=endpoint, sleep=sleep)
    except g11.DataWouldLeave:
        return Classified(None, G11_REFUSED, stats=stats)
    except gateway.StopRequested:
        return Classified(None, PERSON_STOPPED, calls=1, stats=stats)
    except gateway.ModelDown as error:
        if _time_left(policy_, started_at, clock) <= 0:
            _budget_spent(conn, run_id, g3.OUT_OF_TIME)
            return rule_plan(MODEL_LATE, capped.left_out, calls=1, stats_=stats)
        return rule_plan(_fallback_reason(error), capped.left_out, calls=1, stats_=stats)

    # The marker token stays random (D35): one built from the run id could be
    # guessed and forged by a file. For replay it is journaled, but only now,
    # after the call has returned, so it is never written anywhere before the
    # model has finished reading the prompt it guards (PM review of PR #6).
    journal.append(
        conn, run_id, actor="guard", event=MODEL_MARKER_TOKEN, rule_or_guard_id="D35",
        output_=token,
    )

    tokens = session.meter.tokens
    last = getattr(model, "last", None) or {}
    stats.update({k: v for k, v in last.items() if k != "near_ctx_limit"})
    if last.get("near_ctx_limit"):
        journal.append(
            conn, run_id, actor="guard", event=MODEL_NEAR_CTX, rule_or_guard_id="D34",
            output_=(f"the prompt used {last.get('prompt_tokens')} of {last.get('num_ctx')}"
                     " tokens; Ollama may have dropped its start"),
        )

    if tokens > policy_.tokens:
        _budget_spent(conn, run_id, g3.OUT_OF_TOKENS)
        return Classified(None, BUDGET, calls=1, tokens=tokens, stats=stats)
    if _time_left(policy_, started_at, clock) < 0:
        _budget_spent(conn, run_id, g3.OUT_OF_TIME)
        return rule_plan(MODEL_LATE, capped.left_out, calls=1, tokens=tokens, stats_=stats)

    # D45: plain lines, each parsed on its own. A cut-off answer keeps every
    # complete line before the cut (this amends D36 (4) for the batch).
    parsed = model_batch.parse(reply.text, done=reply.done)
    answer = parsed.lines
    if parsed.cut_off:
        journal.append(
            conn, run_id, actor="guard", event=MODEL_ANSWER_CUT, rule_or_guard_id="D45",
            output_=(f"the answer was cut off; {len(answer)} complete line(s) kept;"
                     + (" the partial last line dropped" if parsed.dropped_partial
                        else " it ended at a line break, so nothing was dropped")),
        )
    if not answer and parsed.rejected:
        journal.append(
            conn, run_id, actor="guard", event=MODEL_UNPARSED, rule_or_guard_id="D45",
            output_=(f"no line of the answer matched the D45 pattern ({len(parsed.rejected)}"
                     " rejected); no retry; the rule plan stands and set (b) files go to"
                     " Needs your look"),
        )

    lines, events = model_batch.merge(
        rows, selection, scanned, answer, left_out=capped.left_out,
        floor=policy_.confidence_floor,
    )
    validate.journal_events(conn, run_id, model_batch.rejected_events(parsed) + events)
    journal.append(
        conn, run_id, actor="agent", event=MODEL_DRAFT, input_=draft,
        output_=(f"{len(answer)} line(s) from the model; answer sha256"
                 f" {hashlib.sha256(reply.text.encode('utf-8', 'replace')).hexdigest()}"),
    )
    stats["lines_written"] = len(answer)
    stats["events"] = len(events)
    store_draft(lines)
    return Classified(draft, calls=1, tokens=tokens, stats=stats)


def tool_loop(conn, run_id, root, plan_id, data_dir, *, model_factory, policy_, sleep=None):
    draft = draft_id_for(plan_id)
    session = toolcalls.open_session(conn, run_id, root, plan_id=draft, policy_=policy_)
    model = model_factory(conn, run_id, root)
    with toolclient.ToolClient(root, run_id, data_dir, plan_id=draft) as client:
        outcome = agent_loop.run_round(session, model, transport=client, sleep=sleep)
    if outcome.plan_id is None:
        return Classified(None, outcome.stop_reason, calls=outcome.calls,
                          tokens=session.meter.tokens)
    store.set_plan_status(conn, outcome.plan_id, store.PLAN_DRAFT)
    return Classified(outcome.plan_id, calls=outcome.calls, tokens=session.meter.tokens)
