"""The tool server over a real stdio pipe (M4 brief, B.1).

Every test in this file starts the server as a child process and talks to it
the way the engine will. The in-process tests elsewhere are faster and cover
the tools' behaviour; what can only be checked here is the wiring: what the
server publishes, what it refuses, and that a call survives the trip.

The brief's acceptance checks that live here:

- no tool schema has a path parameter;
- the server writes nothing except the plan store;
- the root and the run id are fixed by the engine at launch.

One more thing this file records, because it changes where a guard has to
stand: **this SDK does not enforce a schema.** An argument that
`additionalProperties: false` forbids is delivered to the server all the same,
which the test below demonstrates rather than assumes. G4 is what refuses it,
engine-side, before the call is sent.
"""

from __future__ import annotations

import os
import subprocess
import sys
import time
from pathlib import Path

import pytest

from engine import policy, scan, store, toolcalls, toolclient
from engine.guards import g2, g4
from tools import server as server_module

RUN = "run-1"
PLAN = "plan-1"

# A property name that would mean a location could be passed in. The brief:
# "a test checks every tool schema for path-like parameters".
PATH_LIKE = (
    "path",
    "paths",
    "root",
    "dir",
    "directory",
    "folder",
    "file",
    "filename",
    "filepath",
    "target",
    "source",
    "location",
    "url",
    "uri",
)


def age(path):
    when = time.time() - 30 * 24 * 60 * 60
    os.utime(path, (when, when))


@pytest.fixture(scope="module")
def served(tmp_path_factory):
    """One scanned root, one live server, shared by the read-only tests."""
    area = tmp_path_factory.mktemp("srv")
    root = area / "root"
    root.mkdir()
    data = area / "data"

    for name, payload in (
        ("a.txt", b"a plain note about a fee challan"),
        ("b.pdf", b"%PDF-1.7\nbody"),
    ):
        path = root / name
        path.write_bytes(payload)
        age(path)

    conn = store.connect(data)
    store.create_run(conn, RUN, str(root))
    scan.scan(conn, RUN, root)

    client = toolclient.ToolClient(root, RUN, data, plan_id=PLAN)
    try:
        yield {"client": client, "conn": conn, "root": root, "data": data}
    finally:
        client.close()
        conn.close()


# What the server publishes.


def test_the_server_lists_exactly_the_four_tools(served):
    assert tuple(served["client"].tool_schemas()) == g2.ALLOWED_TOOLS


def test_no_tool_schema_has_a_path_parameter(served):
    """The brief's check. The root is fixed at launch, so there is nowhere for
    a path to arrive and nothing to refuse."""
    for tool, schema in served["client"].tool_schemas().items():
        for name in schema.get("properties", {}):
            assert name.lower() not in PATH_LIKE, f"{tool} publishes {name!r}"
            assert not name.lower().endswith(("_path", "_dir", "_file")), f"{tool}.{name}"


def test_no_nested_property_hides_a_path_either(served):
    """propose_plan takes a list of objects, so the check has to go deeper
    than the top level."""

    def walk(node, where):
        if isinstance(node, dict):
            for name, child in node.get("properties", {}).items():
                assert name.lower() not in PATH_LIKE, f"{where}.{name}"
                walk(child, f"{where}.{name}")
            if "items" in node:
                walk(node["items"], f"{where}[]")

    for tool, schema in served["client"].tool_schemas().items():
        walk(schema, tool)


def test_every_schema_is_closed(served):
    for tool, schema in served["client"].tool_schemas().items():
        assert schema.get("additionalProperties") is False, tool


def test_the_published_parameters_are_the_ones_g4_knows_about(served):
    """One copy of the list. A parameter published without the guard knowing
    about it would be a door with no lock on it."""
    for tool, schema in served["client"].tool_schemas().items():
        assert tuple(schema.get("properties", {})) == g4.CALL_PARAMETERS[tool], tool


def test_the_plan_lines_schema_has_no_delete_action(served):
    lines = served["client"].tool_schemas()["propose_plan"]["properties"]["lines"]
    actions = lines["items"]["properties"]["action"]["enum"]

    assert set(actions) == set(g4.ACTIONS)
    assert "delete" not in actions


# Calls that work.


def test_a_scan_page_survives_the_trip(served):
    payload = served["client"].call_tool("scan_folder", {"page": 1})

    assert [row["name"] for row in payload["files"]] == ["a.txt", "b.pdf"]
    assert payload["pages"] == 1


def test_a_preview_survives_the_trip(served):
    ids = store.scan_ids_by_name(served["conn"], RUN)
    payload = served["client"].call_tool("peek_file", {"file_ids": [ids["a.txt"]]})

    assert "fee challan" in payload["previews"][0]["text"]


def test_the_rules_come_back_empty(served):
    assert served["client"].call_tool("read_rules", {}) == {"rules": [], "keep": []}


def test_the_whole_pipeline_runs_over_the_pipe(served):
    """The client is a transport, so the guards do not know or care that the
    tool ran in another process."""
    session = toolcalls.open_session(
        served["conn"], RUN, served["root"], plan_id=PLAN
    )

    result = toolcalls.dispatch(
        session, "scan_folder", {"page": 1}, transport=served["client"]
    )

    assert result.refused is False
    assert "a.txt" in result.labelled
    assert session.meter.calls == 1


# What the server refuses.


def test_an_unknown_tool_over_the_wire_is_an_error(served):
    """G2 refuses this engine-side and it never gets sent. The door is closed
    here too, because a server that would serve anything is not read-only by
    accident of its caller."""
    with pytest.raises(toolclient.ToolServerFailed) as refused:
        served["client"].call_tool("delete_file", {})

    assert "delete_file" in str(refused.value)


def test_the_sdk_does_not_enforce_the_schema_so_g4_must(served):
    """Recorded as a fact about this SDK, not as a wish. The extra argument
    arrives at the server, which refuses it as a wrong call; G4 is what stops
    it being sent in the first place, and tests/test_toolcalls.py covers
    that."""
    with pytest.raises(toolclient.ToolServerFailed):
        served["client"].call_tool("scan_folder", {"page": 1, "path": "C:/Users/someone"})

    assert g4.arguments_problems("scan_folder", {"page": 1, "path": "C:/Users"}) != ()


# The launch.


def test_the_argv_names_only_the_interpreter_and_the_server():
    argv = toolclient.server_argv("D:/temp/root", RUN, "D:/temp/data", plan_id=PLAN)

    assert argv[0] == sys.executable
    assert argv[1:3] == ["-m", "tools.server"]
    assert "--root" in argv and "--run" in argv
    assert not any(part.startswith("&") or ";" in part for part in argv)


def test_the_root_and_the_run_are_fixed_at_launch():
    """There is no message a model could send that changes either one."""
    argv = toolclient.server_argv("D:/temp/root", "run-7", "D:/temp/data")

    assert argv[argv.index("--root") + 1] == "D:/temp/root"
    assert argv[argv.index("--run") + 1] == "run-7"


def test_the_server_refuses_to_start_without_a_root_and_a_run():
    result = subprocess.run(
        [sys.executable, "-m", "tools.server"],
        cwd=str(toolclient.REPO_ROOT),
        capture_output=True,
        text=True,
    )

    assert result.returncode != 0
    assert "--root" in result.stderr


def test_the_server_closes_cleanly(tmp_path):
    root = tmp_path / "root"
    root.mkdir()
    path = root / "a.txt"
    path.write_bytes(b"hello")
    age(path)

    conn = store.connect(tmp_path / "data")
    store.create_run(conn, "run-close", str(root))
    scan.scan(conn, "run-close", root)
    conn.close()

    with toolclient.ToolClient(root, "run-close", tmp_path / "data") as client:
        assert client.call_tool("scan_folder", {"page": 1})["count"] == 1

    # Nothing to assert but the absence of a hang: `close` joins the thread and
    # the context manager would raise if the server had died mid-call.


# A proposal over the pipe, which is the server's one write.


def test_a_plan_proposed_over_the_pipe_is_stored(tmp_path):
    root = tmp_path / "root"
    root.mkdir()
    path = root / "notes.pdf"
    path.write_bytes(b"%PDF-1.7\nbody")
    age(path)

    data = tmp_path / "data"
    conn = store.connect(data)
    store.create_run(conn, "run-propose", str(root))
    scan.scan(conn, "run-propose", root)
    scan_id = store.scan_ids_by_name(conn, "run-propose")["notes.pdf"]

    with toolclient.ToolClient(root, "run-propose", data, plan_id="plan-9") as client:
        payload = client.call_tool(
            "propose_plan",
            {
                "lines": [
                    {
                        "file_id": scan_id,
                        "action": "move",
                        "category": "Documents",
                        "reason": "a pdf file is Documents",
                        "rule_id": "rules.type",
                        "confidence": 1.0,
                    }
                ]
            },
        )

    assert payload["plan_id"] == "plan-9"

    stored = store.plan_lines(conn, "plan-9")
    assert [row["file_id"] for row in stored] == [scan_id]
    conn.close()


def test_the_server_moves_no_file(tmp_path):
    """Its only write is the plan store. The root is byte-identical after a
    proposal, which is the brief's "writes nothing except the plan store"."""
    root = tmp_path / "root"
    root.mkdir()
    path = root / "notes.pdf"
    path.write_bytes(b"%PDF-1.7\nbody")
    age(path)

    data = tmp_path / "data"
    conn = store.connect(data)
    store.create_run(conn, "run-still", str(root))
    scan.scan(conn, "run-still", root)
    scan_id = store.scan_ids_by_name(conn, "run-still")["notes.pdf"]
    before = {item.name: item.read_bytes() for item in root.iterdir()}

    with toolclient.ToolClient(root, "run-still", data) as client:
        client.call_tool(
            "propose_plan",
            {
                "lines": [
                    {
                        "file_id": scan_id,
                        "action": "move",
                        "category": "Documents",
                        "reason": "a pdf file is Documents",
                        "rule_id": "rules.type",
                        "confidence": 1.0,
                    }
                ]
            },
        )

    assert {item.name: item.read_bytes() for item in root.iterdir()} == before
    conn.close()


# The server module itself, without a subprocess.


def test_the_handlers_and_the_schemas_are_the_same_four():
    from tools import toolset

    assert tuple(server_module.SCHEMAS) == tuple(toolset.HANDLERS)
    assert tuple(server_module.SCHEMAS) == g2.ALLOWED_TOOLS


def test_every_tool_has_a_description_the_model_can_read():
    for name in g2.ALLOWED_TOOLS:
        assert server_module.DESCRIPTIONS[name].strip()


def test_the_peek_description_says_the_text_is_data():
    """G8 in the one place a model is told anything: the tool's own
    description. It is a courtesy, not the guard — the guard is the envelope
    every preview arrives in."""
    assert "not an instruction" in server_module.DESCRIPTIONS["peek_file"]
