"""One run at a time, on a worker thread (M7, D53).

The API answers at once; the graph does its work on one worker thread. A
"task" is a start, an answer to the run's question (approve, confirm, cancel,
undo at a halt) or an undo of a finished run. While a task runs, or while a run
waits for the person, no other task may start: that is the one-run rule.

A run left waiting for approval when the engine stopped is found again at the
next launch from the store and its LangGraph checkpoint (M5), so the person
can still approve or cancel it.
"""

from __future__ import annotations

import logging
import threading
import time
from dataclasses import dataclass, field
from typing import Optional

from engine import graph, store
from engine.stop import StopFlag
from engine import journal
from executor import recovery
from executor import undo as undo_module

log = logging.getLogger("triage.api")

WORKING = "working"
WAITING = "waiting"
FINISHED = "finished"
FAILED = "failed"


class Busy(Exception):
    """Another task is running, or a run is waiting for the person."""


class NotWaiting(Exception):
    """The answer does not fit the question the run is waiting on."""


@dataclass
class _Current:
    run_id: str
    task: str
    deps: object
    thread: Optional[threading.Thread] = None
    status: Optional[graph.Status] = None
    error: Optional[str] = None
    undo: Optional[dict] = field(default=None)
    flag: StopFlag = field(default_factory=StopFlag)
    stop_answered: bool = False


def _new_run_id(conn):
    stamp = time.strftime("%Y%m%d-%H%M%S")
    run_id, n = f"run-{stamp}", 1
    while store.get_run(conn, run_id) is not None:
        n += 1
        run_id = f"run-{stamp}-{n}"
    return run_id


class RunManager:
    def __init__(self, context):
        self.context = context
        self._lock = threading.Lock()
        self._current: Optional[_Current] = None
        self._adopt_waiting_run()

    # What the run is doing now.

    def snapshot(self):
        with self._lock:
            self._settle()
            return self._describe(self._current)

    def _settle(self):
        """A run that reached a question after Stop was pressed is answered
        "stop" here, so a press can never be lost between the worker's last
        check and its question."""
        # Never at the undo offer: a stop during apply ends there on purpose,
        # so that the person can still choose Undo.
        current = self._current
        if (current is not None and current.flag() and not current.stop_answered
                and self._state(current) == WAITING
                and current.status.waiting_for in (graph.WAITING_APPROVAL, graph.WAITING_G7)):
            self._answer_stop(current)

    def _answer_stop(self, current):
        current.stop_answered = True
        current.task = "stop"
        current.error = None
        self._spawn(current, lambda: graph.resume(
            self.context.data_dir, current.run_id, current.deps, graph.STOP,
            by="the person"))

    def stop(self):
        """The person pressed Stop (M7 B.2). Returns the run id."""
        with self._lock:
            current = self._current
            state = None if current is None else self._state(current)
            if state not in (WORKING, WAITING):
                raise NotWaiting("nothing is running")
            if current.task == "undo" and state == WORKING:
                raise Busy("Undo is putting files back; it cannot be stopped and"
                           " finishes on its own")
            current.flag.press()
            if state == WAITING and not current.stop_answered:
                self._answer_stop(current)
            return current.run_id

    def _state(self, current):
        if current.thread is not None and current.thread.is_alive():
            return WORKING
        if current.error:
            return FAILED
        if current.status is not None and current.status.waiting_for:
            return WAITING
        return FINISHED

    def _describe(self, current):
        if current is None:
            return None
        state = self._state(current)
        status = current.status
        values = status.state if status is not None else {}
        return {
            "run_id": current.run_id,
            "task": current.task,
            "state": state,
            "waiting_for": status.waiting_for if status is not None and state == WAITING else None,
            "status": values.get("status"),
            "stop_reason": values.get("stop_reason"),
            "error": current.error,
            "undo": current.undo,
            # What classified this run, and, for rule-only, why (D54).
            "classifier": None if current.deps is None else current.deps.classifier.name,
            "rule_only_reason": (current.deps.classifier.reason
                                 if current.deps is not None
                                 and current.deps.classifier.kind == "rules" else None),
            # D80: the model was late or failed, so the plan is the rules' own;
            # the reason is the app's own words (engine/classify.py).
            "model_fallback": (values.get("classify_stats") or {}).get("fallback"),
            "edit_rounds": values.get("edit_rounds", 0),
            "last_edit": values.get("last_edit"),
        }

    def _busy(self):
        return self._current is not None and self._state(self._current) in (WORKING, WAITING)

    def waiting(self):
        """(run id, the interrupt shown) if a run is waiting for the person."""
        with self._lock:
            self._settle()
            current = self._current
            if current is None or self._state(current) != WAITING:
                return None
            return current.run_id, dict(current.status.interrupt)

    # Tasks.

    def _spawn(self, current, work):
        def body():
            try:
                result = work()
                if isinstance(result, graph.Status):
                    current.status = result
            except Exception as error:  # noqa: BLE001 - reported, never swallowed silently
                current.error = f"{type(error).__name__}: {error}"[:300]
                log.exception("task %s on %s failed", current.task, current.run_id)

        current.thread = threading.Thread(target=body, name=f"triage-{current.task}", daemon=True)
        current.thread.start()

    def start(self, mode):
        with self._lock:
            if self._busy():
                raise Busy("a run is already open")
            conn = store.connect(self.context.data_dir)
            try:
                run_id = _new_run_id(conn)
            finally:
                conn.close()
            current = _Current(run_id=run_id, task="run", deps=None)
            self._current = current

            def work():
                # On the worker: starting Ollama and checking the digest take
                # seconds, and the request that pressed Start must not wait.
                prepared = self.context.deps_factory(mode)
                deps = getattr(prepared, "deps", prepared)
                release = getattr(prepared, "release", None)
                current.deps = _bound(deps, current.flag)
                try:
                    return graph.start(self.context.data_dir, self.context.root, run_id,
                                       current.deps)
                finally:
                    # Nothing after classify asks the model, so a server the
                    # engine started for this run stops here (D54, fresh per run).
                    if release is not None:
                        release()

            self._spawn(current, work)
            return run_id

    def edit_rounds(self):
        with self._lock:
            current = self._current
            if current is None or current.status is None:
                return 0
            return current.status.state.get("edit_rounds", 0)

    def answer(self, decision, *, expect, task, edits=None):
        """Answer the run's question. `expect` is the question it must be."""
        with self._lock:
            self._settle()
            current = self._current
            if current is None or self._state(current) != WAITING:
                raise NotWaiting("no run is waiting for an answer")
            if current.status.waiting_for not in expect:
                raise NotWaiting(f"the run is waiting for {current.status.waiting_for}")
            current.task = task
            current.error = None
            self._spawn(current, lambda: graph.resume(
                self.context.data_dir, current.run_id, current.deps, decision,
                by="the person", edits=edits))
            return current.run_id

    def undo(self, run_id, file_ids=None):
        """Undo a finished run (or some of its files) with the executor's undo."""
        with self._lock:
            if self._busy():
                raise Busy("a run is open")
            deps = self._current.deps if self._current is not None else _status_deps()
            current = _Current(run_id=run_id, task="undo", deps=deps)
            self._current = current
            root = self.context.root

            def work():
                conn = store.connect(self.context.data_dir)
                try:
                    if file_ids:
                        summary = undo_module.undo_file_ids(conn, run_id, root, file_ids)
                    else:
                        summary = undo_module.undo_run(conn, run_id, root)
                        store.set_run_status(conn, run_id, graph.UNDONE,
                                             finished_at=store.now())
                finally:
                    conn.close()
                current.undo = {k: len(v) for k, v in summary.items() if isinstance(v, list)}

            self._spawn(current, work)
            return run_id

    def recover(self, run_id, choice, plan_id):
        """Finish or Undo a run the engine died in the middle of applying
        (docs/03), with the executor's existing recovery."""
        with self._lock:
            if self._busy():
                raise Busy("a run is open")
            current = _Current(run_id=run_id, task="recover", deps=None)
            self._current = current
            root = self.context.root

            def work():
                conn = store.connect(self.context.data_dir)
                try:
                    journal.append(conn, run_id, actor="person", event="recovery_chosen",
                                   output_=f"{choice}, after the engine stopped mid-apply")
                    if choice == "finish":
                        summary = recovery.finish(conn, run_id, plan_id, root)
                        status = graph.HALTED if summary["halted"] else graph.APPLIED
                    else:
                        summary = recovery.undo(conn, run_id, root)
                        status = graph.UNDONE
                    store.set_run_status(conn, run_id, status, finished_at=store.now())
                finally:
                    conn.close()
                current.undo = {k: len(v) for k, v in summary.items() if isinstance(v, list)}

            self._spawn(current, work)
            return run_id

    def active_run_id(self):
        """The run a task is working on or waiting in, if any."""
        with self._lock:
            return self._current.run_id if self._busy() else None

    # After a restart.

    def _adopt_waiting_run(self):
        conn = store.connect(self.context.data_dir)
        try:
            open_runs = [row["run_id"] for row in store.list_runs(conn, self.context.root)
                         if row["status"] == "started"]
        finally:
            conn.close()
        if not open_runs:
            return
        deps = _status_deps()
        status = graph.status(self.context.data_dir, open_runs[0], deps)
        if status.waiting_for:
            current = _Current(run_id=open_runs[0], task="run", deps=deps, status=status)
            current.deps = _bound(deps, current.flag)
            self._current = current


def _bound(deps, flag):
    """The run's Deps with its Stop flag in place of the default."""
    return graph.Deps(**{**deps.__dict__, "should_stop": flag})


def _status_deps():
    """Deps for a run picked up after a restart: approve, apply and undo never
    ask a classifier anything, so rule-only is enough to drive them."""
    return graph.Deps(classifier=graph.RulesClassifier())
