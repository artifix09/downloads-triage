"""G2, the tool allowlist (docs/03-harness-spec.md, G2).

"Only the four tools above." The agent never gets a delete tool, a shell tool
or a network tool (CLAUDE.md), and the way that promise is kept is that the
harness will not dispatch a name it does not recognise, whatever the model
asks for and however the name is spelled.

The allowlist is the one place the four names are written down. The MCP server
registers from it (tests/test_mcp_server.py), so a tool added to the server
without being added here cannot be reached, and a tool added here without being
implemented fails loudly rather than quietly.
"""

from __future__ import annotations

import pytest

from engine import journal, store
from engine.guards import g2

FOUR = ("scan_folder", "peek_file", "read_rules", "propose_plan")


@pytest.fixture
def run(data_dir, tiny_root):
    conn = store.connect(data_dir)
    store.create_run(conn, "run-g2", str(tiny_root))
    try:
        yield conn
    finally:
        conn.close()


def test_the_allowlist_is_exactly_the_four_tools_in_docs03():
    assert g2.ALLOWED_TOOLS == FOUR


@pytest.mark.parametrize("tool", FOUR)
def test_each_allowed_tool_passes(tool):
    assert g2.check(tool) is None


@pytest.mark.parametrize(
    "tool",
    [
        "delete_file",
        "run_command",
        "shell",
        "http_get",
        "fetch",
        "write_file",
        "move_file",
        "quarantine_file",
        "restore_file",
    ],
)
def test_a_tool_the_agent_must_never_have_is_refused(tool):
    """The executor's operations are not tools and neither is a shell or a
    network call. There is nothing to turn off, because there is nothing to
    turn on: the name is simply not in the list."""
    assert g2.check(tool) is not None


@pytest.mark.parametrize("tool", ["Scan_Folder", "SCAN_FOLDER", " scan_folder", "scan_folder "])
def test_a_name_spelled_differently_is_not_the_tool(tool):
    """A tool name arrives as model output, which is text. Normalising it here
    would mean guessing, and the guess would be made by the thing being
    guarded."""
    assert g2.check(tool) is not None


@pytest.mark.parametrize("tool", ["", None, 7, ["scan_folder"]])
def test_a_name_that_is_not_a_name_is_refused(tool):
    assert g2.check(tool) is not None


def test_the_refusal_names_the_tool_that_was_asked_for():
    reason = g2.check("delete_file")
    assert "delete_file" in reason


def test_a_very_long_name_is_cut_short_in_the_refusal():
    """G8: the name came from the model, so it is data. A refusal that pasted
    a megabyte of it into the journal would be the model writing the log."""
    reason = g2.check("x" * 5_000)
    assert len(reason) < 500


def test_the_executors_operations_are_not_in_the_allowlist():
    """docs/03: "Executor operations (move, rename, quarantine, restore) are
    not tools. The agent cannot reach them.\""""
    for operation in ("move", "rename", "quarantine", "restore"):
        assert operation not in g2.ALLOWED_TOOLS


def test_require_raises_for_an_unknown_tool(run):
    with pytest.raises(g2.ToolNotAllowed):
        g2.require(run, "run-g2", "delete_file")


def test_require_returns_quietly_for_an_allowed_tool(run):
    assert g2.require(run, "run-g2", "scan_folder") is None
    assert journal.entries(run, "run-g2") == []


def test_a_refused_tool_is_journaled_under_g2(run):
    with pytest.raises(g2.ToolNotAllowed):
        g2.require(run, "run-g2", "run_command")

    entries = journal.entries(run, "run-g2")
    assert len(entries) == 1
    assert entries[0]["rule_or_guard_id"] == g2.GUARD_ID
    assert entries[0]["actor"] == "guard"
    assert entries[0]["event"] == g2.TOOL_REFUSED
    assert entries[0]["input"] == "run_command"
    assert "run_command" in entries[0]["output"]
