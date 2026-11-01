"""The engine's side of the stdio pipe: launch the tool server, call its tools.

docs/02 puts the tool server in its own process, a child of the engine, and the
M4 brief says the engine fixes the root and the run id when it launches it.
This is that launch, and the sync facade the rest of the engine uses.

## Why a thread

The MCP SDK is async and the engine is not. Running a loop per call would
close the session between calls, which would restart the server each time and
lose the scan it had open. So one background thread owns an asyncio loop, the
`Client` stays alive inside it, and every call is handed over with
`run_coroutine_threadsafe` and waited for with a timeout. When M5 brings
LangGraph and the MCP adapters, this is the file that goes.

## Why the argv is built here, in one place

    [python, "-m", "tools.server", "--root", <root>, "--run", <run>, ...]

No shell, and no string that came from a model. The engine never imports
`subprocess` — the SDK starts the child — and `tests/test_mcp_server.py`
asserts the shape of this list, so a path or a flag that arrived from
somewhere else would fail a test rather than reach a command line.

## What a call gives back

The payload the tool returned, as structured content. A server-side error
raises: by the time a call is sent, G2 has agreed the tool exists and G4 has
agreed the arguments are well formed, so a failure here is a real one and not
something the model should be invited to retry.

`ToolClient` is itself a transport for `engine.toolcalls.dispatch`: it is
callable with the same `(session, tool, arguments)` signature as the in-process
one, which is what keeps the guard pipeline ignorant of how the tools are
reached.
"""

from __future__ import annotations

import asyncio
import os
import sys
import threading
from pathlib import Path

from mcp import Client, StdioServerParameters

# The repository root, which is where `-m tools.server` resolves from.
REPO_ROOT = Path(__file__).resolve().parent.parent

MODULE = "tools.server"

# Long enough for a cold start on a loaded Windows CI runner, short enough
# that a hung server fails a test rather than a build.
START_TIMEOUT = 60.0
CALL_TIMEOUT = 60.0


class ToolServerFailed(Exception):
    """The tool server could not be reached, or refused a call outright."""


def server_argv(root, run_id, data_dir, plan_id="plan-1", python=None):
    """The command line, in one place so a test can read it."""
    return [
        python or sys.executable,
        "-m",
        MODULE,
        "--root",
        str(root),
        "--run",
        str(run_id),
        "--data",
        str(data_dir),
        "--plan",
        str(plan_id),
    ]


def server_parameters(root, run_id, data_dir, plan_id="plan-1", python=None):
    argv = server_argv(root, run_id, data_dir, plan_id=plan_id, python=python)
    environment = dict(os.environ)
    # So the child can import the packages from the repository root whatever
    # the working directory is. `uv run` sets this up for the parent; the
    # child gets it explicitly.
    environment["PYTHONPATH"] = str(REPO_ROOT)

    return StdioServerParameters(
        command=argv[0],
        args=argv[1:],
        env=environment,
        cwd=str(REPO_ROOT),
    )


class ToolClient:
    """A live tool server, and a sync way to call it."""

    def __init__(self, root, run_id, data_dir, *, plan_id="plan-1", python=None):
        self.parameters = server_parameters(
            root, run_id, data_dir, plan_id=plan_id, python=python
        )
        self._loop = asyncio.new_event_loop()
        self._ready = threading.Event()
        self._closing = None
        self._client = None
        self._failure = None
        self._thread = threading.Thread(
            target=self._own_the_loop, name="tool-server", daemon=True
        )
        self._thread.start()
        self._ready.wait(START_TIMEOUT)

        if self._failure is not None:
            raise ToolServerFailed(str(self._failure)) from self._failure
        if self._client is None:
            raise ToolServerFailed("the tool server did not start in time")

    # The thread.

    def _own_the_loop(self):
        asyncio.set_event_loop(self._loop)
        self._loop.run_until_complete(self._stay_open())

    async def _stay_open(self):
        self._closing = asyncio.Event()
        try:
            async with Client(self.parameters, raise_exceptions=True) as client:
                self._client = client
                self._ready.set()
                await self._closing.wait()
        except Exception as error:  # noqa: BLE001 - reported to the caller
            self._failure = error
            self._ready.set()

    def _wait_for(self, coroutine):
        future = asyncio.run_coroutine_threadsafe(coroutine, self._loop)
        return future.result(CALL_TIMEOUT)

    # What the engine uses.

    def tool_schemas(self):
        """Every tool the server published, as {name: input schema}."""
        listed = self._wait_for(self._client.list_tools())
        return {tool.name: tool.input_schema for tool in listed.tools}

    def call_tool(self, tool, arguments=None):
        """One tool call. Returns the payload the tool produced.

        Named for the MCP method it sends rather than being called `call`,
        because `call` is one of the shell primitives
        tests/test_write_boundary.py scans the source for and a method of our
        own should not have to earn an entry in that allowlist.
        """
        result = self._wait_for(self._client.call_tool(tool, arguments or {}))

        if result.is_error:
            said = result.content[0].text if result.content else "no reason given"
            raise ToolServerFailed(f"{tool}: {said}")

        return result.structured_content

    def __call__(self, session, tool, arguments):
        """The transport signature `engine.toolcalls.dispatch` expects."""
        return self.call_tool(tool, arguments)

    def close(self):
        if self._closing is not None:
            self._loop.call_soon_threadsafe(self._closing.set)
        self._thread.join(CALL_TIMEOUT)
        if not self._loop.is_closed():
            self._loop.close()

    def __enter__(self):
        return self

    def __exit__(self, *_):
        self.close()
        return False
