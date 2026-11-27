"""The engine API (M7): the endpoints docs/05 names, behind the front door.

The root and the data folder are fixed when the engine is launched (D51) and
live in `EngineContext`; no endpoint takes a path. Every endpoint reaches files
only through the graph, the store and the executor's own entry points.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable, Optional

from starlette.applications import Starlette
from starlette.middleware import Middleware
from starlette.responses import JSONResponse
from starlette.routing import Route

from engine import store
from engine.api.security import Door


@dataclass
class EngineContext:
    """What the engine was launched with. Nothing here comes from a request."""

    root: Path
    data_dir: Path
    # Builds the graph's Deps for a run (the classifier and the policy). The
    # launcher supplies the real one; tests supply a mock. The engine never
    # imports the evals package, so the mock models cannot come from here.
    deps_factory: Optional[Callable[..., Any]]


def not_built(request):
    return JSONResponse({"error": "not built yet"}, status_code=501)


def create_app(context, *, token, port, origins=()):
    def history(request):
        conn = store.connect(context.data_dir)
        try:
            runs = [dict(row) for row in store.list_runs(conn, context.root)]
        finally:
            conn.close()
        return JSONResponse({"runs": runs})

    routes = [
        Route("/start", not_built, methods=["POST"]),
        Route("/plan", not_built, methods=["GET"]),
        Route("/approve", not_built, methods=["POST"]),
        Route("/edit", not_built, methods=["POST"]),
        Route("/cancel", not_built, methods=["POST"]),
        Route("/stop", not_built, methods=["POST"]),
        Route("/undo", not_built, methods=["POST"]),
        Route("/history", history, methods=["GET"]),
        Route("/history/{run_id}/why/{line_no:int}", not_built, methods=["GET"]),
        Route("/settings", not_built, methods=["GET", "PUT"]),
        Route("/events", not_built, methods=["GET"]),
    ]
    return Starlette(
        routes=routes,
        middleware=[Middleware(Door, token=token, port=port, origins=origins)],
    )
