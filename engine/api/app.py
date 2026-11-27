"""The engine API (M7): the endpoints docs/05 names, behind the front door.

The root and the data folder are fixed when the engine is launched (D51) and
live in `EngineContext`; no endpoint takes a path. Every endpoint reaches files
only through the graph, the store and the executor's own entry points.

Every body is JSON with a fixed set of fields (D50 (5)): a field the endpoint
does not know, a wrong type or a body that is not JSON is refused with 400
before anything runs.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable, Optional

from starlette.applications import Starlette
from starlette.middleware import Middleware
from starlette.responses import JSONResponse
from starlette.routing import Route

from engine import graph, store, why
from engine.api import runs
from engine.api.security import Door

MODES = ("local", "small", "rules")


@dataclass
class EngineContext:
    """What the engine was launched with. Nothing here comes from a request."""

    root: Path
    data_dir: Path
    # Builds the graph's Deps for a run from the mode in settings. The launcher
    # supplies the real one; tests supply a fake model. The engine never
    # imports the evals package, so the mock models cannot come from here.
    deps_factory: Optional[Callable[[str], Any]]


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


def not_built(request):
    return JSONResponse({"error": "not built yet"}, status_code=501)


def create_app(context, *, token, port, origins=()):
    manager = runs.RunManager(context)

    def connect():
        return store.connect(context.data_dir)

    def run_on_this_root(conn, run_id):
        row = store.get_run(conn, run_id)
        return row is not None and Path(row["root"]) == Path(context.root)

    async def start(request):
        await _body(request, {})
        conn = connect()
        try:
            mode = store.get_setting(conn, context.root, "mode")
        finally:
            conn.close()
        run_id = manager.start(mode)
        return JSONResponse({"run_id": run_id, "mode": mode}, status_code=202)

    async def plan(request):
        waiting = manager.waiting()
        if waiting is None or waiting[1].get("waiting_for") not in (
                graph.WAITING_APPROVAL, graph.WAITING_G7):
            return _error(409, "no plan is waiting for approval")
        run_id, shown = waiting
        conn = connect()
        try:
            names = store.names_by_scan_id(conn, run_id)
            flags = {}
            for row in store.scan_flags(conn, run_id):
                flags.setdefault(row["scan_id"], []).append(row["detector_id"])
            lines = [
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
                for row in store.plan_lines(conn, shown["plan_id"])
            ]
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
        finally:
            conn.close()
        return JSONResponse({"runs": listed, "current": manager.snapshot()})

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

    async def settings(request):
        conn = connect()
        try:
            if request.method == "PUT":
                body = await _body(request, {"mode": (str, True)})
                if body["mode"] not in MODES:
                    raise BadRequest(f"mode must be one of {', '.join(MODES)}")
                store.set_setting(conn, context.root, "mode", body["mode"])
            mode = store.get_setting(conn, context.root, "mode")
        finally:
            conn.close()
        return JSONResponse({"mode": mode, "modes": list(MODES)})

    routes = [
        Route("/start", _guarded(start), methods=["POST"]),
        Route("/plan", _guarded(plan), methods=["GET"]),
        Route("/approve", _guarded(approve), methods=["POST"]),
        Route("/edit", _guarded(edit), methods=["POST"]),
        Route("/cancel", _guarded(cancel), methods=["POST"]),
        Route("/stop", _guarded(stop), methods=["POST"]),
        Route("/undo", _guarded(undo), methods=["POST"]),
        Route("/history", _guarded(history), methods=["GET"]),
        Route("/history/{run_id}/why/{line_no:int}", _guarded(explain), methods=["GET"]),
        Route("/settings", _guarded(settings), methods=["GET", "PUT"]),
        Route("/events", not_built, methods=["GET"]),
    ]
    app = Starlette(
        routes=routes,
        middleware=[Middleware(Door, token=token, port=port, origins=origins)],
    )
    app.state.manager = manager
    return app
