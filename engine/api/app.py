"""The engine API (M7): the endpoints docs/05 names, behind the front door.

The root and the data folder are fixed when the engine is launched (D51) and
live in `EngineContext`; no endpoint takes a path. Every endpoint reaches files
only through the graph, the store and the executor's own entry points.

Every body is JSON with a fixed set of fields (D50 (5)): a field the endpoint
does not know, a wrong type or a body that is not JSON is refused with 400
before anything runs.
"""

from __future__ import annotations

import asyncio
import json
import threading
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable, Optional

from starlette.applications import Starlette
from starlette.middleware import Middleware
from starlette.concurrency import run_in_threadpool
from starlette.responses import JSONResponse, StreamingResponse
from starlette.routing import Route

from engine import cloud, edits as edits_module, graph, journal, memory, paths, store, why
from engine.api import runs
from executor import recovery
from executor import undo as undo_module
from engine.api.security import Door

MODES = ("local", "small", "rules", "cloud")

# D52: what one event says about one journal entry. Never `input` or `output`:
# they are free text and can hold file names, which reach the app only
# through GET /plan, labelled untrusted (G8).
EVENT_FIELDS = ("entry_no", "time", "actor", "event", "rule_or_guard_id")
EVENT_POLL_SECONDS = 0.2
KEEPALIVE_SECONDS = 15.0


@dataclass
class EngineContext:
    """What the engine was launched with. Nothing here comes from a request."""

    root: Path
    data_dir: Path
    # Builds the graph's Deps for a run from the mode in settings. The launcher
    # supplies the real one; tests supply a fake model. The engine never
    # imports the evals package, so the mock models cannot come from here.
    deps_factory: Optional[Callable[[str], Any]]
    # Set when the engine is shutting down (D62: the app's pipe closed). Open
    # event streams end at their next poll, so the shutdown never has to
    # cancel one in the middle of a read.
    stopping: threading.Event = field(default_factory=threading.Event)
    # D70: the first-run check (engine/setup.py). The launcher supplies it;
    # without one, the setup routes answer 503.
    setup: Optional[Any] = None
    # M10 (D75): the cloud choice and the key store (engine/cloud.py). The
    # launcher supplies it; without one, the cloud routes answer 503.
    cloud: Optional[Any] = None

    def __post_init__(self):
        # The store keys runs and settings on the root, so it is resolved to
        # its real location once, here (CLAUDE.md): one folder, one spelling.
        self.root = paths.resolve_real(self.root)


class BadRequest(Exception):
    pass


async def _body(request, fields):
    """The JSON body, checked against {name: (type, required)}."""
    raw = await request.body()
    if not raw:
        data = {}
    else:
        try:
            data = json.loads(raw)
        except (ValueError, UnicodeDecodeError):
            raise BadRequest("the body is not JSON") from None
    if not isinstance(data, dict):
        raise BadRequest("the body must be a JSON object")
    unknown = sorted(set(data) - set(fields))
    if unknown:
        raise BadRequest(f"unknown field(s): {', '.join(unknown)[:200]}")
    for name, (kind, required) in fields.items():
        if name not in data:
            if required:
                raise BadRequest(f"missing field: {name}")
            continue
        value = data[name]
        if kind is list:
            if not isinstance(value, list) or not all(isinstance(v, str) for v in value):
                raise BadRequest(f"{name} must be a list of strings")
        elif kind is dict:
            # A non-empty list of objects; what is in each one is the graph's
            # to judge (engine/edits.py), so a refusal there is journaled.
            if not isinstance(value, list) or not value or not all(
                    isinstance(v, dict) for v in value):
                raise BadRequest(f"{name} must be a non-empty list of objects")
        elif not isinstance(value, kind) or (kind is int and isinstance(value, bool)):
            raise BadRequest(f"{name} has the wrong type")
    return data


def _error(status, message):
    return JSONResponse({"error": message}, status_code=status)


def _guarded(handler):
    async def endpoint(request):
        try:
            return await handler(request)
        except BadRequest as bad:
            return _error(400, str(bad))
        except runs.Busy as busy:
            return _error(409, str(busy))
        except runs.NotWaiting as not_waiting:
            return _error(409, str(not_waiting))
    return endpoint


def _plan_for_why(conn, run_id):
    """The plan a line number refers to: the approved one, or else the last
    plan the person was shown. Drafts and refused edits were never shown."""
    shown = [plan_id for plan_id in store.plan_ids_for_run(conn, run_id)
             if store.get_plan(conn, plan_id)["status"] not in
             (store.PLAN_DRAFT, store.PLAN_REFUSED)]
    approved = [plan_id for plan_id in shown if store.approval_for_plan(conn, plan_id)]
    return (approved or shown or [None])[-1]


def _outcomes(conn, run_id):
    """file id -> kept, moved or undone, from the executor's own entries.

    A file is moved when one of this run's apply operations finished on it
    (the executor's own list, `undo.APPLY_EVENTS`), and undone when undo has
    reverted that entry (`undo.undone_entry_nos`). Anything else in the plan
    was not moved.
    """
    undone = undo_module.undone_entry_nos(conn, run_id)
    outcome = {}
    for entry in journal.entries(conn, run_id):
        if entry["actor"] != "executor" or not entry["input"]:
            continue
        if entry["event"] == "kept":
            outcome[entry["input"]] = "kept"
        elif entry["event"] in undo_module.APPLY_EVENTS:
            outcome[entry["input"]] = "undone" if entry["entry_no"] in undone else "moved"
    return outcome


def _resume_point(header, run_id):
    """The entry number a `Last-Event-ID` of "<run>:<entry>" resumes after;
    0 for another run or anything malformed."""
    run, _, number = (header or "").rpartition(":")
    return int(number) if run == run_id and number.isdigit() else 0


def _sse(kind, data, event_id=None):
    head = f"id: {event_id}\n" if event_id else ""
    return f"{head}event: {kind}\ndata: {json.dumps(data, sort_keys=True)}\n\n"


def not_built(request):
    return JSONResponse({"error": "not built yet"}, status_code=501)


def create_app(context, *, token, port, origins=()):
    manager = runs.RunManager(context)

    def connect():
        return store.connect(context.data_dir)

    def run_on_this_root(conn, run_id):
        row = store.get_run(conn, run_id)
        return row is not None and Path(row["root"]) == Path(context.root)

    def interrupted(conn):
        """Runs on this root the engine died in the middle of applying."""
        active = manager.active_run_id()
        return [row["run_id"] for row in store.list_runs(conn, context.root)
                if row["run_id"] != active and recovery.unfinished_apply(conn, row["run_id"])]

    async def start(request):
        await _body(request, {})
        conn = connect()
        try:
            mode = store.get_setting(conn, context.root, "mode")
            if interrupted(conn):
                return _error(409, "a run on this folder stopped in the middle of applying;"
                                   " finish or undo it first")
        finally:
            conn.close()
        run_id = manager.start(mode)
        return JSONResponse({"run_id": run_id, "mode": mode}, status_code=202)

    def shown_lines(conn, run_id, plan_id):
        names = store.names_by_scan_id(conn, run_id)
        flags = {}
        for row in store.scan_flags(conn, run_id):
            flags.setdefault(row["scan_id"], []).append(row["detector_id"])
        return [
            {
                "line_no": row["line_no"],
                "file_id": row["file_id"],
                # G8: a file name is data, never an instruction.
                "untrusted_name": names.get(row["file_id"]),
                "action": row["action"],
                "category": row["category"],
                "target": row["target_relpath"],
                "confidence": row["confidence"],
                "rule_id": row["rule_id"],
                "reason": row["reason"],
                "detectors": sorted(set(flags.get(row["file_id"], []))),
            }
            for row in store.plan_lines(conn, plan_id)
        ]

    async def plan(request):
        waiting = manager.waiting()
        if waiting is None or waiting[1].get("waiting_for") not in (
                graph.WAITING_APPROVAL, graph.WAITING_G7):
            return _error(409, "no plan is waiting for approval")
        run_id, shown = waiting
        conn = connect()
        try:
            lines = shown_lines(conn, run_id, shown["plan_id"])
        finally:
            conn.close()
        return JSONResponse({
            "run_id": run_id,
            "plan_id": shown["plan_id"],
            "digest": shown["digest"],
            "waiting_for": shown["waiting_for"],
            "g7": shown["g7"],
            "lines": lines,
        })

    async def approve(request):
        body = await _body(request, {"plan_id": (str, True), "digest": (str, True),
                                     "second_confirmation": (bool, False)})
        waiting = manager.waiting()
        if waiting is None:
            raise runs.NotWaiting("no plan is waiting for approval")
        _, shown = waiting
        if body["plan_id"] != shown["plan_id"] or body["digest"] != shown["digest"]:
            return _error(409, "that is not the plan that is waiting; read it again")
        if shown["waiting_for"] == graph.WAITING_APPROVAL:
            if "second_confirmation" in body:
                raise BadRequest("no second confirmation has been asked for")
            run_id = manager.answer(graph.APPROVE, expect=(graph.WAITING_APPROVAL,),
                                    task="approve")
        else:
            if "second_confirmation" not in body:
                raise BadRequest("G7 asks for second_confirmation, true or false")
            decision = graph.CONFIRM if body["second_confirmation"] else "decline"
            run_id = manager.answer(decision, expect=(graph.WAITING_G7,), task="approve")
        return JSONResponse({"run_id": run_id}, status_code=202)

    async def edit(request):
        body = await _body(request, {"plan_id": (str, True), "digest": (str, True),
                                     "edits": (dict, True)})
        waiting = manager.waiting()
        if waiting is None or waiting[1].get("waiting_for") != graph.WAITING_APPROVAL:
            raise runs.NotWaiting("no plan is waiting for approval")
        _, shown = waiting
        if body["plan_id"] != shown["plan_id"] or body["digest"] != shown["digest"]:
            return _error(409, "that is not the plan that is waiting; read it again")
        if manager.edit_rounds() >= graph.MAX_EDIT_ROUNDS:
            return _error(409, f"at most {graph.MAX_EDIT_ROUNDS} edit rounds per run")
        run_id = manager.answer(graph.EDIT, expect=(graph.WAITING_APPROVAL,), task="edit",
                                edits=body["edits"])
        return JSONResponse({"run_id": run_id}, status_code=202)

    async def recover(request):
        body = await _body(request, {"run_id": (str, True), "choice": (str, True)})
        if body["choice"] not in ("finish", "undo"):
            raise BadRequest("choice is finish or undo")
        conn = connect()
        try:
            if not run_on_this_root(conn, body["run_id"]):
                return _error(404, "no such run on this folder")
            if body["run_id"] not in interrupted(conn):
                return _error(409, "that run has nothing to recover")
            plan_id = _plan_for_why(conn, body["run_id"])
        finally:
            conn.close()
        run_id = manager.recover(body["run_id"], body["choice"], plan_id)
        return JSONResponse({"run_id": run_id}, status_code=202)

    async def stop(request):
        await _body(request, {})
        run_id = manager.stop()
        return JSONResponse({"run_id": run_id}, status_code=202)

    async def cancel(request):
        # At approval or G7: nothing moves. At the undo offer after a halt: the
        # person keeps things as they are, and the run ends as halted. Either
        # way the run ends, so a halted run never leaves the engine busy.
        await _body(request, {})
        run_id = manager.answer(
            "cancel", expect=(graph.WAITING_APPROVAL, graph.WAITING_G7, graph.WAITING_UNDO),
            task="cancel")
        return JSONResponse({"run_id": run_id}, status_code=202)

    async def undo(request):
        body = await _body(request, {"run_id": (str, True), "file_ids": (list, False)})
        run_id = body["run_id"]
        conn = connect()
        try:
            known = run_on_this_root(conn, run_id)
        finally:
            conn.close()
        if not known:
            return _error(404, "no such run on this folder")
        waiting = manager.waiting()
        if waiting is not None and waiting[0] == run_id:
            if waiting[1].get("waiting_for") != graph.WAITING_UNDO:
                return _error(409, "the run is still open; cancel it instead")
            manager.answer(graph.UNDO, expect=(graph.WAITING_UNDO,), task="undo")
        else:
            manager.undo(run_id, body.get("file_ids"))
        return JSONResponse({"run_id": run_id}, status_code=202)

    async def history(request):
        conn = connect()
        try:
            listed = [dict(row) for row in store.list_runs(conn, context.root)]
            needing = set(interrupted(conn))
        finally:
            conn.close()
        for run in listed:
            run["recovery"] = "finish or undo" if run["run_id"] in needing else None
        return JSONResponse({"runs": listed, "current": manager.snapshot()})

    async def run_lines(request):
        """D64: a past run's lines, and what became of each (read-only)."""
        run_id = request.path_params["run_id"]
        conn = connect()
        try:
            if not run_on_this_root(conn, run_id):
                return _error(404, "no such run on this folder")
            run = dict(store.get_run(conn, run_id))
            plan_id = _plan_for_why(conn, run_id)
            lines = [] if plan_id is None else shown_lines(conn, run_id, plan_id)
            approved = plan_id is not None and store.approval_for_plan(conn, plan_id) is not None
            outcome = _outcomes(conn, run_id)
            recovering = run_id in interrupted(conn)
        finally:
            conn.close()
        for line in lines:
            line["outcome"] = outcome.get(line["file_id"], "not moved")
        return JSONResponse({
            "run_id": run_id,
            "started_at": run["started_at"],
            "finished_at": run["finished_at"],
            "status": run["status"],
            "recovery": "finish or undo" if recovering else None,
            "plan_id": plan_id,
            "lines": lines,
            # D72: the share of the approved plan's lines approved as first
            # proposed. A changed line carries person.edit (D55).
            "acceptance": {
                "lines": len(lines),
                "as_proposed": sum(1 for line in lines
                                   if line["rule_id"] != edits_module.PERSON_RULE),
            } if approved else None,
        })

    async def explain(request):
        run_id = request.path_params["run_id"]
        line_no = request.path_params["line_no"]
        conn = connect()
        try:
            if not run_on_this_root(conn, run_id):
                return _error(404, "no such run on this folder")
            plan_id = _plan_for_why(conn, run_id)
            line = None if plan_id is None else next((row for row in store.plan_lines(conn, plan_id)
                         if row["line_no"] == line_no), None)
            if line is None:
                return _error(404, "no such line")
            text = why.explain(conn, run_id, plan_id, line["file_id"])
        finally:
            conn.close()
        return JSONResponse({"run_id": run_id, "line_no": line_no, "why": text})

    def entries_after(run_id, after):
        conn = connect()
        try:
            return [entry for entry in journal.entries(conn, run_id)
                    if entry["entry_no"] > after]
        finally:
            conn.close()

    async def events(request):
        first = manager.snapshot()
        if first is None:
            return _error(409, "no run to follow; start one first")
        run_id = first["run_id"]
        after = _resume_point(request.headers.get("last-event-id"), run_id)

        async def stream():
            last, last_state, closing, quiet = after, None, False, 0.0
            while True:
                if context.stopping.is_set() or await request.is_disconnected():
                    return
                for entry in await run_in_threadpool(entries_after, run_id, last):
                    last = entry["entry_no"]
                    data = {name: entry[name] for name in EVENT_FIELDS}
                    data["run_id"] = run_id
                    yield _sse("journal", data, f"{run_id}:{last}")
                    quiet = 0.0
                if closing:
                    return
                now = manager.snapshot()
                if now is None or now["run_id"] != run_id:
                    return
                if now != last_state:
                    last_state = now
                    yield _sse("status", now)
                if now["state"] in (runs.FINISHED, runs.FAILED):
                    # One more read: entries written between the read above
                    # and this snapshot are sent before the stream ends.
                    closing = True
                    continue
                await asyncio.sleep(EVENT_POLL_SECONDS)
                quiet += EVENT_POLL_SECONDS
                if quiet >= KEEPALIVE_SECONDS:
                    quiet = 0.0
                    yield ": keepalive\n\n"

        return StreamingResponse(stream(), media_type="text/event-stream",
                                 headers={"Cache-Control": "no-cache"})

    async def setup_check(request):
        """D70: Ollama, the pinned model and memory. May borrow Ollama for a
        moment, so the page asks once, and polls /setup/pull during a pull."""
        if context.setup is None:
            return _error(503, "the first-run check is not available")
        return JSONResponse(await run_in_threadpool(context.setup.status))

    async def setup_pull(request):
        if context.setup is None:
            return _error(503, "the first-run check is not available")
        if request.method == "GET":
            return JSONResponse(context.setup.pull_status())
        # Nothing in the body: the model is the pinned one, never the page's.
        await _body(request, {})
        if not context.setup.start_pull():
            return _error(409, "a download is already running")
        return JSONResponse(context.setup.pull_status(), status_code=202)

    async def settings(request):
        conn = connect()
        try:
            if request.method == "PUT":
                body = await _body(request, {"mode": (str, True)})
                if body["mode"] not in MODES:
                    raise BadRequest(f"mode must be one of {', '.join(MODES)}")
                store.set_setting(conn, context.root, "mode", body["mode"])
            mode = store.get_setting(conn, context.root, "mode")
            saved = memory.saved(conn, context.root)
        finally:
            conn.close()
        # The keep list and saved rules are shown, not edited (the owner,
        # 2026-11-28): today only the tool-loop path reads them, so an edit
        # here would promise an effect a real run does not have.
        return JSONResponse({"mode": mode, "modes": list(MODES), "editable": ["mode"],
                             "keep": saved["keep"], "rules": saved["rules"]})

    async def cloud_settings(request):
        """D75: the choice. The key is never in any answer (D79)."""
        if context.cloud is None:
            return _error(503, "the cloud model is not available")
        conn = connect()
        try:
            if request.method == "PUT":
                body = await _body(request, {"provider": (str, True), "model": (str, False),
                                             "consent": (bool, False)})
                try:
                    context.cloud.choose(conn, body["provider"], body.get("model", ""),
                                         consent=body.get("consent", False))
                except ValueError as bad:
                    raise BadRequest(str(bad)) from None
            return JSONResponse(context.cloud.get(conn))
        finally:
            conn.close()

    async def cloud_key(request):
        if context.cloud is None:
            return _error(503, "the cloud model is not available")
        if request.method == "DELETE":
            await _body(request, {})
            context.cloud.remove_key()
            return JSONResponse({"key_set": False})
        body = await _body(request, {"key": (str, True)})
        conn = connect()
        try:
            context.cloud.set_key(conn, body["key"])
        except cloud.NeedsKey as missing:
            return _error(409, str(missing))
        except cloud.KeyUnavailable as unavailable:
            return _error(409, str(unavailable))
        except ValueError as bad:
            raise BadRequest(str(bad)) from None
        finally:
            conn.close()
        return JSONResponse({"key_set": True})

    async def cloud_models(request):
        if context.cloud is None:
            return _error(503, "the cloud model is not available")
        await _body(request, {})
        conn = connect()
        try:
            fetch = context.cloud.models(conn)
        except cloud.NeedsKey as missing:
            return _error(409, str(missing))
        finally:
            conn.close()
        try:
            found = await run_in_threadpool(fetch)
        except cloud.CloudError as failed:
            return _error(502, str(failed))
        return JSONResponse({"models": found})

    routes = [
        Route("/start", _guarded(start), methods=["POST"]),
        Route("/plan", _guarded(plan), methods=["GET"]),
        Route("/approve", _guarded(approve), methods=["POST"]),
        Route("/edit", _guarded(edit), methods=["POST"]),
        Route("/cancel", _guarded(cancel), methods=["POST"]),
        Route("/stop", _guarded(stop), methods=["POST"]),
        Route("/undo", _guarded(undo), methods=["POST"]),
        Route("/history", _guarded(history), methods=["GET"]),
        Route("/recover", _guarded(recover), methods=["POST"]),
        Route("/history/{run_id}", _guarded(run_lines), methods=["GET"]),
        Route("/history/{run_id}/why/{line_no:int}", _guarded(explain), methods=["GET"]),
        Route("/settings", _guarded(settings), methods=["GET", "PUT"]),
        Route("/setup", _guarded(setup_check), methods=["GET"]),
        Route("/setup/pull", _guarded(setup_pull), methods=["GET", "POST"]),
        Route("/events", _guarded(events), methods=["GET"]),
        Route("/cloud", _guarded(cloud_settings), methods=["GET", "PUT"]),
        Route("/cloud/key", _guarded(cloud_key), methods=["PUT", "DELETE"]),
        Route("/cloud/models", _guarded(cloud_models), methods=["POST"]),
    ]
    app = Starlette(
        routes=routes,
        middleware=[Middleware(Door, token=token, port=port, origins=origins)],
    )
    app.state.manager = manager
    return app
