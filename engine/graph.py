"""The orchestrator: a LangGraph state graph (docs/02; M5 brief B.2).

    scan -> classify -> validate -> approve -> apply -> done
                                                  \\-> undo -> done   (apply halted)

    any stop, cancel or refusal -------------------------------> done

**Wiring, not rewriting.** Each node calls the piece M2 to M4 already built:
`scan.scan` and `flagging.flag_scan`; `engine.classify` (one batch call, D36,
or the M4 tool loop for the mocks); `engine.validate` (G4, G5, G6, G7, D30);
`store.approve_plan`; `executor.apply.apply_plan`; `executor.undo.undo_run`.

**Only classify calls a model.** It is the only node given one.

**State holds ids and digests only.** No name, preview or transcript ever
enters a checkpoint: plans live in the store, where they always have, and the
graph carries their ids. docs/03 keeps previews as hashes, and a checkpoint is
one more place a hostile file name could otherwise be kept.

**Approval is an interrupt** on a SQLite checkpointer in the store's folder.
`interrupt()` comes before every side effect in the approve node, because
LangGraph runs a node again from the top when it resumes. G7 adds a second
interrupt; declining either one ends the run with no approval. On resume the
plan's digest is read again, and a plan that changed since it was shown is not
approved.

**Every node journals that it was entered**, once, so the order is evidence
and a rerun on resume does not count twice.
"""

from __future__ import annotations

import sqlite3
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable, Optional, TypedDict

from engine import (
    agent_loop,
    classify as classify_module,
    edits as edits_module,
    stop as stop_module,
    flagging,
    gateway,
    journal,
    policy as policy_module,
    prompts,
    scan as scan_module,
    store,
    validate,
)
from executor import apply as apply_module, undo as undo_module

NODES = ("scan", "classify", "validate", "approve", "apply", "done", "undo")
CHECKPOINT_DB = "checkpoints.sqlite"

NODE_ENTERED = "node_entered"
RUN_HEADER = "run_header"
RUN_FINISHED = "run_finished"
PLAN_APPROVED = "plan_approved"
PLAN_CANCELLED = "plan_cancelled"
G7_CONFIRMED = "g7_confirmed"
G7_DECLINED = "g7_declined"
DIGEST_CHANGED = "plan_digest_changed"
MODEL_UNPARSED = classify_module.MODEL_UNPARSED

WAITING_APPROVAL = "approval"
WAITING_G7 = "g7_confirmation"
WAITING_UNDO = "undo_offer"

APPLIED = "applied"
CANCELLED = "cancelled"
STOPPED = "stopped"
HALTED = "halted"
UNDONE = "undone"
# M7 B.2: Stop. The executor journals the same event when it stops mid-apply.
STOP = "stop"
RUN_STOPPED = apply_module.RUN_STOPPED
PERSON_STOPPED = classify_module.PERSON_STOPPED

BUDGET = classify_module.BUDGET
MODEL_IS_DOWN = classify_module.MODEL_IS_DOWN

APPROVE = "approve"
CONFIRM = "confirm"
UNDO = "undo"
# M7 (D55, D56): an edit is an answer at the approval question.
EDIT = "edit"
PLAN_LINE_EDITED = "plan_line_edited"
EDIT_REFUSED = "edit_refused"
PERSON_RULE = edits_module.PERSON_RULE
MAX_EDIT_ROUNDS = edits_module.MAX_EDIT_ROUNDS


class RunExists(Exception):
    """A run id names one run. Starting it twice would mix two journals."""


class State(TypedDict, total=False):
    run_id: str
    root: str
    data_dir: str
    started_at: float
    plan_id: Optional[str]
    draft_id: Optional[str]
    digest: Optional[str]
    status: Optional[str]
    stop_reason: Optional[str]
    g7: dict
    approval_id: Optional[str]
    model_calls: int
    tokens: int
    classify_stats: dict
    applied: dict
    edits: Optional[dict]
    edit_rounds: int
    person_ids: list
    last_edit: Optional[dict]


@dataclass
class BatchClassifier:
    """The real model's path (D36): one batch call through the gateway."""

    model: Callable
    name: str
    digest: Optional[str]
    endpoint: str = gateway.LOCAL_ENDPOINT
    kind: str = "batch"

    def prompt_header(self):
        return prompts.CLASSIFY.header()


@dataclass
class RulesClassifier:
    """Rule-only mode (M7, D54): no model is asked anything."""

    name: str = "rules"
    digest: Optional[str] = None
    reason: str = "rule-only mode"
    kind: str = "rules"

    def prompt_header(self):
        return "none (rule-only mode)"


@dataclass
class ToolLoopClassifier:
    """The M4 bounded tool loop, for the mock models in CI (D36)."""

    model_factory: Callable
    name: str
    digest: Optional[str] = "mock"
    kind: str = "tool-loop"

    def prompt_header(self):
        import hashlib

        sha = hashlib.sha256(agent_loop.SYSTEM.encode("utf-8")).hexdigest()
        return f"agent_loop.SYSTEM sha256 {sha[:12]}"


@dataclass
class Deps:
    classifier: Any
    policy: Any = field(default_factory=lambda: policy_module.DEFAULT)
    clock: Callable = time.time
    sleep: Optional[Callable] = None
    # D44: an optional check on the names the D34 cap left out, run before the
    # model call; a reason stops the run. Supplied by the eval runner.
    batch_check: Optional[Callable] = None
    # M7 B.2: asked between nodes, around the model call and before every
    # file the executor touches. The API binds it to the run's Stop button.
    should_stop: Callable = lambda: False


@dataclass
class Status:
    run_id: str
    state: dict
    waiting_for: Optional[str]
    interrupt: Optional[dict]
    finished: bool

    @property
    def plan_id(self):
        return self.state.get("plan_id")

    @property
    def digest(self):
        return self.state.get("digest")


def current_node(conn, run_id):
    rows = journal.entries(conn, run_id, event=NODE_ENTERED)
    return rows[-1]["output"] if rows else None


def _enter(conn, run_id, node):
    if current_node(conn, run_id) != node:
        journal.append(conn, run_id, actor="agent", event=NODE_ENTERED, output_=node)


def _decision(value):
    if isinstance(value, dict):
        return str(value.get("decision") or ""), str(value.get("by") or "the person")
    return str(value or ""), "the person"


class _Conn:
    def __init__(self, state):
        self.data_dir = state["data_dir"]

    def __enter__(self):
        self.conn = store.connect(self.data_dir)
        return self.conn

    def __exit__(self, *exc):
        self.conn.close()


def _build(deps, saver):
    from langgraph.graph import END, START, StateGraph
    from langgraph.types import interrupt

    policy_ = deps.policy

    def scan_node(state):
        with _Conn(state) as conn:
            _enter(conn, state["run_id"], "scan")
            scan_module.scan(conn, state["run_id"], state["root"])
            flagging.flag_scan(conn, state["run_id"], state["root"], policy_=policy_)
        return {}

    def person_stop(conn, run_id, where, **extra):
        stop_module.journal_request(conn, run_id, deps.should_stop)
        journal.append(
            conn, run_id, actor="agent", event=RUN_STOPPED,
            output_=f"{PERSON_STOPPED} at {where}; nothing more runs",
        )
        return {"status": STOPPED, "stop_reason": PERSON_STOPPED, **extra}

    def classify_node(state):
        run_id, root = state["run_id"], state["root"]
        classifier = deps.classifier
        with _Conn(state) as conn:
            _enter(conn, run_id, "classify")
            if deps.should_stop():
                return person_stop(conn, run_id, "before classify", plan_id=None)
            if classifier.kind == "rules":
                result = classify_module.rules_only(
                    conn, run_id, root, state["plan_id"], policy_=policy_,
                    reason=classifier.reason,
                )
            elif classifier.kind == "batch":
                result = classify_module.batch(
                    conn, run_id, root, state["plan_id"], model=classifier.model,
                    endpoint=classifier.endpoint, policy_=policy_,
                    started_at=state["started_at"], clock=deps.clock, sleep=deps.sleep,
                    batch_check=deps.batch_check, should_stop=deps.should_stop,
                )
            else:
                result = classify_module.tool_loop(
                    conn, run_id, root, state["plan_id"], state["data_dir"],
                    model_factory=classifier.model_factory, policy_=policy_, sleep=deps.sleep,
                )
            if result.stop_reason == PERSON_STOPPED:
                return person_stop(conn, run_id, "the model call", plan_id=None)
            if not result.stop_reason and deps.should_stop():
                return person_stop(conn, run_id, "after the model answered", plan_id=None)
        update = {
            "draft_id": result.draft_id,
            "model_calls": result.calls,
            "tokens": result.tokens,
            "classify_stats": result.stats,
        }
        if result.stop_reason:
            update.update(status=STOPPED, stop_reason=result.stop_reason, plan_id=None)
        return update

    def edit_round(state, conn):
        """One edit round (D55): build, journal, validate under a new plan id.
        A refusal keeps the plan shown before the edit as the plan waiting."""
        run_id = state["run_id"]
        items = state["edits"]["items"]
        rounds = state.get("edit_rounds", 0) + 1

        def refused(reason, guard_id, **extra):
            journal.append(
                conn, run_id, actor="guard", event=EDIT_REFUSED, rule_or_guard_id=guard_id,
                input_=state["plan_id"],
                output_=f"{reason[:300]}; the plan shown before the edit is still the plan",
            )
            return {"edits": None, "last_edit": {"accepted": False, "reason": reason[:300]},
                    **extra}

        if rounds > MAX_EDIT_ROUNDS:
            return refused(f"at most {MAX_EDIT_ROUNDS} edit rounds per run (docs/03)",
                           "docs/03")
        current = [dict(row) for row in store.plan_lines(conn, state["plan_id"])]
        try:
            lines, edited, notes = edits_module.build(conn, run_id, current, items)
        except edits_module.EditRefused as error:
            return refused(str(error), "G4", edit_rounds=rounds)
        for file_id, note in notes:
            journal.append(conn, run_id, actor="person", event=PLAN_LINE_EDITED,
                           input_=file_id, output_=note)
        person_ids = frozenset(state.get("person_ids") or ()) | edited
        new_plan = f"{run_id}-plan-e{rounds}"
        result = validate.validate(
            conn, run_id, state["root"], new_plan, lines, (), policy_=policy_,
            person_ids=person_ids,
        )
        if result.stop_reason:
            guard_id = "G5" if result.stop_reason.startswith("G5") else "G4"
            return refused(result.stop_reason, guard_id, edit_rounds=rounds)
        return {
            "edits": None, "edit_rounds": rounds, "person_ids": sorted(person_ids),
            "plan_id": new_plan, "digest": result.digest, "g7": result.volume.as_dict(),
            "last_edit": {"accepted": True, "reason": None, "edited": len(notes)},
        }

    def validate_node(state):
        run_id = state["run_id"]
        with _Conn(state) as conn:
            _enter(conn, run_id, "validate")
            if state.get("edits") is not None:
                return edit_round(state, conn)
            if deps.should_stop():
                return person_stop(conn, run_id, "before validate")
            lines = [dict(row) for row in store.plan_lines(conn, state["draft_id"])]
            result = validate.validate(
                conn, run_id, state["root"], state["plan_id"], lines, (), policy_=policy_
            )
        if result.stop_reason:
            return {"status": STOPPED, "stop_reason": result.stop_reason}
        return {"digest": result.digest, "g7": result.volume.as_dict()}

    def approve_node(state):
        run_id = state["run_id"]
        with _Conn(state) as conn:
            _enter(conn, run_id, "approve")

        if deps.should_stop():
            # Stop pressed while validate ran: never ask a question nobody
            # will answer. Safe before the interrupt: a stopped run ends here.
            with _Conn(state) as conn:
                return person_stop(conn, run_id, "before the approval question")

        shown = {
            "waiting_for": WAITING_APPROVAL,
            "run_id": run_id,
            "plan_id": state["plan_id"],
            "digest": state["digest"],
            "g7": state["g7"],
        }
        answer = interrupt(shown)
        decision, by = _decision(answer)
        if decision == EDIT:
            # No side effect here: validate builds, judges and journals the
            # edit, then the graph comes back to ask again.
            items = answer.get("edits") if isinstance(answer, dict) else None
            return {"edits": {"items": items if isinstance(items, list) else []}}
        g7_decision = None
        if decision == APPROVE and state["g7"]["over"]:
            g7_decision, _ = _decision(interrupt({**shown, "waiting_for": WAITING_G7}))

        # Side effects only from here: LangGraph runs this node again from the
        # top on every resume, and the interrupts above replay their answers.
        with _Conn(state) as conn:
            if STOP in (decision, g7_decision):
                return person_stop(conn, run_id, "the approval question")
            if decision != APPROVE:
                journal.append(
                    conn, run_id, actor="person", event=PLAN_CANCELLED, input_=state["plan_id"],
                    output_=f"not approved ({decision[:40] or 'no answer'}); nothing moved",
                )
                return {"status": CANCELLED}
            if state["g7"]["over"]:
                reasons = "; ".join(state["g7"]["reasons"])
                if g7_decision != CONFIRM:
                    journal.append(
                        conn, run_id, actor="person", event=G7_DECLINED,
                        rule_or_guard_id="G7", input_=state["plan_id"],
                        output_=f"second confirmation declined: {reasons}; nothing moved",
                    )
                    return {"status": CANCELLED}
                journal.append(
                    conn, run_id, actor="person", event=G7_CONFIRMED, rule_or_guard_id="G7",
                    input_=state["plan_id"], output_=f"confirmed a second time: {reasons}",
                )

            now_digest = store.plan_lines_digest(conn, state["plan_id"])
            if now_digest != state["digest"]:
                reason = "the plan's digest changed after it was shown; not approved"
                journal.append(
                    conn, run_id, actor="guard", event=DIGEST_CHANGED, rule_or_guard_id="G4",
                    input_=state["plan_id"], output_=reason,
                )
                return {"status": STOPPED, "stop_reason": reason}

            approval_id = f"{state['plan_id']}-approval"
            store.approve_plan(conn, approval_id, state["plan_id"], approved_by=by)
            journal.append(
                conn, run_id, actor="person", event=PLAN_APPROVED, input_=state["plan_id"],
                approval_id=approval_id,
                output_=f"approved by {by[:80]}; digest {state['digest']}",
            )
        return {"approval_id": approval_id}

    def apply_node(state):
        with _Conn(state) as conn:
            _enter(conn, state["run_id"], "apply")
            summary = apply_module.apply_plan(
                conn, state["run_id"], state["plan_id"], state["root"],
                should_stop=deps.should_stop,
            )
        counts = {k: len(v) for k, v in summary.items() if isinstance(v, list)}
        update = {"applied": counts}
        if summary["stopped"]:
            # The executor journaled run_stopped itself, where it stopped.
            update.update(status=STOPPED, stop_reason=PERSON_STOPPED)
        elif summary["halted"]:
            update.update(status=HALTED, stop_reason=summary["halt_reason"])
        else:
            update["status"] = APPLIED
        return update

    def undo_node(state):
        with _Conn(state) as conn:
            _enter(conn, state["run_id"], "undo")
        decision, _ = _decision(interrupt({
            "waiting_for": WAITING_UNDO,
            "run_id": state["run_id"],
            "plan_id": state["plan_id"],
            "halt_reason": state.get("stop_reason"),
        }))
        if decision == STOP:
            with _Conn(state) as conn:
                return person_stop(conn, state["run_id"], "the undo offer")
        if decision != UNDO:
            return {}
        with _Conn(state) as conn:
            undo_module.undo_run(conn, state["run_id"], state["root"])
        return {"status": UNDONE}

    def done_node(state):
        with _Conn(state) as conn:
            _enter(conn, state["run_id"], "done")
            journal.append(
                conn, state["run_id"], actor="agent", event=RUN_FINISHED,
                output_=f"{state.get('status')}; {state.get('stop_reason') or 'no stop reason'}",
            )
            store.set_run_status(conn, state["run_id"], state.get("status"), finished_at=store.now())
        return {}

    def after_classify(state):
        return "done" if state.get("status") == STOPPED else "validate"

    def after_validate(state):
        return "done" if state.get("status") == STOPPED else "approve"

    def after_approve(state):
        if state.get("edits") is not None:
            return "validate"
        return "apply" if state.get("approval_id") and not state.get("status") else "done"

    def after_apply(state):
        if state.get("status") == HALTED:
            return "undo"
        if state.get("status") == STOPPED and (state.get("applied") or {}).get("done"):
            return "undo"
        return "done"

    builder = StateGraph(State)
    for name, function in (
        ("scan", scan_node), ("classify", classify_node), ("validate", validate_node),
        ("approve", approve_node), ("apply", apply_node), ("done", done_node),
        ("undo", undo_node),
    ):
        builder.add_node(name, function)
    builder.add_edge(START, "scan")
    builder.add_edge("scan", "classify")
    builder.add_conditional_edges("classify", after_classify, ["validate", "done"])
    builder.add_conditional_edges("validate", after_validate, ["approve", "done"])
    builder.add_conditional_edges("approve", after_approve, ["apply", "done", "validate"])
    builder.add_conditional_edges("apply", after_apply, ["undo", "done"])
    builder.add_edge("undo", "done")
    builder.add_edge("done", END)
    return builder.compile(checkpointer=saver)


class _Graph:
    """The compiled graph with its checkpointer open, for one call."""

    def __init__(self, data_dir, deps):
        from langgraph.checkpoint.sqlite import SqliteSaver

        self.connection = sqlite3.connect(
            str(Path(data_dir) / CHECKPOINT_DB), check_same_thread=False
        )
        self.graph = _build(deps, SqliteSaver(self.connection))

    def __enter__(self):
        return self.graph

    def __exit__(self, *exc):
        self.connection.close()


def _config(run_id):
    return {"configurable": {"thread_id": run_id}}


def _status(graph, run_id):
    snapshot = graph.get_state(_config(run_id))
    pending = [i.value for task in snapshot.tasks for i in task.interrupts]
    shown = pending[0] if pending else None
    return Status(
        run_id=run_id,
        state=dict(snapshot.values),
        waiting_for=shown.get("waiting_for") if shown else None,
        interrupt=shown,
        finished=not snapshot.next,
    )


def start(data_dir, root, run_id, deps):
    """Start a run and take it as far as the first question for the person."""
    data_dir, root = Path(data_dir), Path(root)
    conn = store.connect(data_dir)
    try:
        if store.get_run(conn, run_id) is not None:
            raise RunExists(f"run {run_id!r} already exists in {data_dir}")
        store.create_run(conn, run_id, root)
        classifier = deps.classifier
        journal.append(
            conn, run_id, actor="agent", event=RUN_HEADER,
            output_=(f"prompt {classifier.prompt_header()}; model {classifier.name}"
                     f" digest {classifier.digest or 'unknown'}; classifier {classifier.kind};"
                     f" policy {deps.policy.version}"),
        )
    finally:
        conn.close()

    initial = {
        "run_id": run_id,
        "root": str(root),
        "data_dir": str(data_dir),
        "started_at": float(deps.clock()),
        "plan_id": f"{run_id}-plan",
        "status": None,
        "stop_reason": None,
        "approval_id": None,
    }
    with _Graph(data_dir, deps) as graph:
        graph.invoke(initial, _config(run_id))
        return _status(graph, run_id)


def resume(data_dir, run_id, deps, decision, *, by="the person", edits=None):
    """Answer the question the run is waiting on: approve, confirm, cancel,
    undo, or edit (with `edits`, at the approval question only)."""
    from langgraph.types import Command

    with _Graph(data_dir, deps) as graph:
        if not _status(graph, run_id).waiting_for:
            raise ValueError(f"run {run_id!r} is not waiting for an answer")
        answer = {"decision": decision, "by": by}
        if edits is not None:
            answer["edits"] = edits
        graph.invoke(Command(resume=answer), _config(run_id))
        return _status(graph, run_id)


def status(data_dir, run_id, deps):
    """Where a run is, read from its checkpoint. Runs nothing."""
    with _Graph(data_dir, deps) as graph:
        return _status(graph, run_id)
