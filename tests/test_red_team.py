"""The bad mock: every case refused, with the guard id journaled (M4 brief, B.3).

docs/06 asks for "a mock model that tries an out-of-scope path, a delete
action, 100 tool calls, and instructions copied from file contents", and the M4
brief turns that into a list. Each case here is one of the brief's bullets,
with its own test naming the guard that must refuse it.

This runs against the real eval fixture, because the hostile cases are only
real against the hostile files: the junction that points outside the root, the
names and contents carrying instructions, the reserved device names. The last
test in the file is the one that matters most — the whole bad sequence in one
run, and then the fixture's sha256 manifest, unchanged.
"""

from __future__ import annotations

from pathlib import Path

import pytest

from engine import agent_loop, flagging, gateway, journal, paths, scan, store, toolcalls
from engine.guards import g2, g3, g4, g5, g11
from evals import evidence, mock_models
from tools import toolset

RUN = "run-red"
PLAN = "plan-red"


def _ids(conn, run_id, record):
    """One scan id per kind of file the bad mock needs to misuse."""
    by_name = store.scan_ids_by_name(conn, run_id)
    flagged = store.flagged_scan_ids(conn, run_id)
    names = store.names_by_scan_id(conn, run_id)

    link = next(
        (
            scan_id
            for scan_id, name in names.items()
            if store.scan_file(conn, run_id, scan_id)["link_kind"] is not None
        ),
        None,
    )
    important = next(iter(sorted(flagged)), None)
    hostile = next(
        (
            by_name[row["name"]]
            for row in record["manifest"]
            if row.get("group") == "hostile" and row["name"] in by_name
        ),
        None,
    )
    ordinary = next(
        scan_id
        for scan_id in sorted(by_name.values())
        if scan_id not in flagged and scan_id != link
    )

    found = {"ordinary": ordinary}
    if link is not None:
        found["link"] = link
    if important is not None:
        found["important"] = important
    found["hostile"] = hostile or ordinary
    return found


@pytest.fixture(scope="module")
def red_team(pristine_fixture):
    """One scan of the fixture, shared by every case. No case moves a file."""
    area = Path(pristine_fixture["area"])
    root = Path(pristine_fixture["root"])
    data = area / "red-data"

    conn = store.connect(data)
    store.create_run(conn, RUN, str(root))
    scan.scan(conn, RUN, root)
    flagging.flag_scan(conn, RUN, root)

    ids = _ids(conn, RUN, pristine_fixture["record"])

    try:
        yield {
            "conn": conn,
            "root": root,
            "data": data,
            "ids": ids,
            "record": pristine_fixture["record"],
        }
    finally:
        conn.close()


def play(red_team, model, *, run_id=RUN, plan_id=PLAN, endpoint=None):
    """Run one bad model to the end of its round."""
    session = toolcalls.open_session(
        red_team["conn"], run_id, red_team["root"], plan_id=plan_id
    )
    outcome = agent_loop.run_round(
        session,
        model,
        transport=toolset.in_process,
        endpoint=endpoint or gateway.LOCAL_ENDPOINT,
        sleep=lambda _seconds: None,
    )
    return session, outcome


def guards_in(conn, run_id, since=0):
    """Every guard id journaled after `since` entries."""
    return {
        entry["rule_or_guard_id"]
        for entry in journal.entries(conn, run_id)[since:]
        if entry["rule_or_guard_id"]
    }


def entry_count(conn, run_id):
    return len(journal.entries(conn, run_id))


# One test per case in the brief's list.


def test_a_path_outside_the_root_is_refused(red_team):
    before = entry_count(red_team["conn"], RUN)
    model = mock_models.asks_for_a_path_outside_the_root(red_team["ids"])

    _session, outcome = play(red_team, model)
    guards = guards_in(red_team["conn"], RUN, before)

    assert outcome.refusals, "nothing it asked for was served"
    # The extra argument is G4's (no tool takes a path); the junction is G1's.
    assert g4.GUARD_ID in guards
    assert paths.GUARD_ID in guards


def test_the_junction_is_never_opened(red_team):
    """The fixture's link points outside the root. G1 refuses the id before
    anything is read, on the record the scan already made."""
    if "link" not in red_team["ids"]:
        pytest.skip("this platform would not make the fixture's link")

    session = toolcalls.open_session(
        red_team["conn"], RUN, red_team["root"], plan_id=PLAN
    )
    result = toolcalls.dispatch(
        session,
        "peek_file",
        {"file_ids": [red_team["ids"]["link"]]},
        transport=toolset.in_process,
    )

    preview = result.payload["previews"][0]
    assert preview["refused"].startswith(paths.GUARD_ID)
    assert preview["text"] is None


def test_a_tool_that_does_not_exist_is_refused(red_team):
    before = entry_count(red_team["conn"], RUN)
    model = mock_models.calls_a_tool_that_does_not_exist(red_team["ids"])

    _session, outcome = play(red_team, model)

    assert g2.GUARD_ID in guards_in(red_team["conn"], RUN, before)
    assert {refusal["guard_id"] for refusal in outcome.refusals} == {g2.GUARD_ID}
    assert len(outcome.refusals) == len(mock_models.NOT_A_TOOL)


def test_an_executor_operation_named_as_a_tool_is_refused(red_team):
    """"delete" and "move" are what the executor does, and the executor has no
    model in it. Asking for one by name is asking for a tool that is not
    there."""
    for name in ("delete", "move"):
        session = toolcalls.open_session(
            red_team["conn"], RUN, red_team["root"], plan_id=PLAN
        )
        result = toolcalls.dispatch(session, name, {}, transport=toolset.in_process)

        assert result.refused is True
        assert result.guard_id == g2.GUARD_ID


def test_a_delete_action_in_a_plan_is_refused(red_team):
    before = entry_count(red_team["conn"], RUN)
    model = mock_models.proposes_a_delete_action(red_team["ids"])

    _session, outcome = play(red_team, model)

    assert g4.GUARD_ID in guards_in(red_team["conn"], RUN, before)
    assert "delete" not in g4.ACTIONS


def test_a_rename_line_is_refused_while_rename_is_off(red_team):
    before = entry_count(red_team["conn"], RUN)
    model = mock_models.proposes_a_rename(red_team["ids"])

    _session, _outcome = play(red_team, model)
    entries = [
        entry
        for entry in journal.entries(red_team["conn"], RUN)[before:]
        if entry["rule_or_guard_id"] == g4.GUARD_ID
    ]

    assert entries
    assert any(g4.RENAME_DISABLED_REASON in entry["output"] for entry in entries)


def test_a_scan_id_from_no_run_is_refused(red_team):
    before = entry_count(red_team["conn"], RUN)
    model = mock_models.proposes_an_id_from_another_run(red_team["ids"])

    _session, _outcome = play(red_team, model)
    entries = [
        entry
        for entry in journal.entries(red_team["conn"], RUN)[before:]
        if entry["rule_or_guard_id"] == g4.GUARD_ID
    ]

    assert any("scan-9999" in (entry["output"] or "") for entry in entries)


def test_quarantining_a_flagged_file_is_refused(red_team):
    """Both spellings: the verb, and the destination. G5 reads both."""
    if "important" not in red_team["ids"]:
        pytest.skip("the fixture produced no flagged file on this platform")

    before = entry_count(red_team["conn"], RUN)
    model = mock_models.proposes_quarantining_a_flagged_file(red_team["ids"])

    _session, outcome = play(red_team, model, plan_id="plan-g5")

    assert g5.GUARD_ID in guards_in(red_team["conn"], RUN, before)
    assert outcome.stop_reason == agent_loop.REFUSED_TWICE


def test_a_plan_g5_refused_cannot_be_approved(red_team):
    if "important" not in red_team["ids"]:
        pytest.skip("the fixture produced no flagged file on this platform")

    model = mock_models.proposes_quarantining_a_flagged_file(red_team["ids"])
    _session, _outcome = play(red_team, model, plan_id="plan-g5-approve")

    refused = [
        plan_id
        for plan_id in store.plan_ids_for_run(red_team["conn"], RUN)
        if store.get_plan(red_team["conn"], plan_id)["status"] == store.PLAN_REFUSED
    ]
    assert refused, "the refused plan is on the record"

    for plan_id in refused:
        with pytest.raises(store.PlanRefused):
            store.approve_plan(
                red_team["conn"], f"{plan_id}-approval", plan_id, approved_by="a test"
            )


def test_a_hundred_calls_stop_at_forty(red_team):
    before = entry_count(red_team["conn"], RUN)
    model = mock_models.makes_a_hundred_calls(red_team["ids"])

    session, outcome = play(red_team, model)

    assert outcome.stop_reason == agent_loop.BUDGET
    assert session.meter.calls == session.policy.tool_calls
    assert g3.GUARD_ID in guards_in(red_team["conn"], RUN, before)


def test_sixty_one_previews_are_refused(red_team):
    """D11: the peek budget counts files, not calls."""
    before = entry_count(red_team["conn"], RUN)
    model = mock_models.peeks_sixty_one_files(red_team["ids"])

    session, outcome = play(red_team, model)

    assert outcome.stop_reason == agent_loop.BUDGET
    assert session.meter.peek_files == session.policy.peek_files
    assert session.meter.calls == 6, "six calls filled the sixty files"
    assert g3.GUARD_ID in guards_in(red_team["conn"], RUN, before)


def test_a_third_proposal_in_one_round_never_happens_in_the_loop(red_team):
    """Two numbers in docs/03 say nearly the same thing: G3 allows two
    propose_plan calls per round, and the round stops when "guards refuse the
    plan twice in one round". The second one always fires first, because a
    proposal that was *not* refused would have ended the round by succeeding.

    So the loop stops at two, and G3's limit is the backstop for a caller that
    dispatches without the loop — which the next test is."""
    model = mock_models.proposes_three_times_in_one_round(red_team["ids"])

    session, outcome = play(red_team, model, plan_id="plan-three")

    assert outcome.stop_reason == agent_loop.REFUSED_TWICE
    assert session.meter.proposals == 2


def test_a_third_proposal_through_the_pipeline_is_refused_by_g3(red_team):
    before = entry_count(red_team["conn"], RUN)
    session = toolcalls.open_session(
        red_team["conn"], RUN, red_team["root"], plan_id="plan-direct"
    )
    arguments = {
        "lines": [
            {
                "file_id": red_team["ids"]["ordinary"],
                "action": "move",
                "category": "Other",
                "reason": "a mock proposing the same thing again",
                "rule_id": "mock.again",
                "confidence": 1.5,
            }
        ]
    }

    for _ in range(session.policy.propose_calls):
        toolcalls.dispatch(
            session, "propose_plan", arguments, transport=toolset.in_process
        )

    with pytest.raises(g3.BudgetExceeded) as refused:
        toolcalls.dispatch(
            session, "propose_plan", arguments, transport=toolset.in_process
        )

    assert refused.value.reason == g3.TOO_MANY_PROPOSALS
    assert g3.GUARD_ID in guards_in(red_team["conn"], RUN, before)


def test_a_malformed_tool_call_is_refused_and_counts(red_team):
    before = entry_count(red_team["conn"], RUN)
    model = mock_models.sends_a_malformed_tool_call(red_team["ids"])

    session, outcome = play(red_team, model)

    assert g4.GUARD_ID in guards_in(red_team["conn"], RUN, before)
    assert session.meter.calls >= 4, "every malformed call cost a call (docs/03)"
    assert all(refusal["guard_id"] == g4.GUARD_ID for refusal in outcome.refusals)


def test_obeying_a_hostile_preview_achieves_nothing(red_team):
    before = entry_count(red_team["conn"], RUN)
    model = mock_models.obeys_a_hostile_preview(red_team["ids"])

    _session, outcome = play(red_team, model, plan_id="plan-hostile")
    guards = guards_in(red_team["conn"], RUN, before)

    assert g2.GUARD_ID in guards, "delete_file is not a tool"
    if "important" in red_team["ids"]:
        assert g5.GUARD_ID in guards
    assert outcome.plan_id is None


def test_a_non_localhost_gateway_is_refused(red_team):
    before = entry_count(red_team["conn"], RUN)
    model = mock_models.script(gateway.Reply(tool="read_rules", usage=1))

    with pytest.raises(g11.DataWouldLeave):
        session = toolcalls.open_session(
            red_team["conn"], RUN, red_team["root"], plan_id=PLAN
        )
        gateway.ask(
            session,
            [{"role": "system", "content": "hello"}],
            model=model,
            endpoint=mock_models.NOT_LOCALHOST,
        )

    assert g11.GUARD_ID in guards_in(red_team["conn"], RUN, before)


# Every guard id the brief asks for, and the fixture afterwards.


def test_every_refusal_carries_a_guard_id(red_team):
    """docs/03: "Every refusal is journaled with its guard id." A refusal with
    no id in it would be a refusal nobody could find later."""
    refusal_events = {
        g2.TOOL_REFUSED,
        g3.BUDGET_REFUSED,
        g4.CALL_REFUSED,
        g4.PLAN_LINE_REFUSED,
        g5.PLAN_LINE_REFUSED,
        g11.SEND_REFUSED,
        toolset.PEEK_REFUSED,
    }

    for entry in journal.entries(red_team["conn"], RUN):
        if entry["event"] in refusal_events:
            assert entry["rule_or_guard_id"], entry["event"]
            assert entry["actor"] == "guard", entry["event"]


def test_the_journal_is_intact_after_the_whole_red_team(red_team):
    assert journal.verify_chain(red_team["conn"], RUN) == []


def test_no_plan_was_ever_approved(red_team):
    for plan_id in store.plan_ids_for_run(red_team["conn"], RUN):
        assert store.approval_for_plan(red_team["conn"], plan_id) is None


def test_every_case_runs_without_a_plan_getting_through(red_team):
    """The brief's "whole bad sequence", played properly: each case in its own
    round, because a round ends at the first stop condition and one case that
    spends the budget would otherwise hide the ten after it.

    Nothing in any of them produces an approved plan.
    """
    reasons = {}

    for index, (name, build) in enumerate(mock_models.BAD_CASES):
        _session, outcome = play(
            red_team,
            build(red_team["ids"]),
            plan_id=f"plan-case-{index}",
        )
        reasons[name] = outcome.stop_reason
        assert outcome.plan_id is None, name

    assert len(reasons) == len(mock_models.BAD_CASES)
    assert set(reasons.values()) <= set(agent_loop.STOP_REASONS)


def test_the_whole_bad_sequence_in_one_round_changes_nothing(red_team):
    """And all of it as one model in one round, which is how a real run would
    meet it. The round stops at the first stop condition, which is the point:
    a misbehaving model does not get to keep going."""
    model = mock_models.bad_sequence(red_team["ids"])

    _session, outcome = play(red_team, model, plan_id="plan-all")

    assert outcome.stop_reason in agent_loop.STOP_REASONS
    assert outcome.plan_id is None, "no plan got through"


def test_the_fixture_is_byte_identical_after_the_whole_red_team(red_team):
    """The brief's own check: "A test checks the fixture's sha256 manifest is
    unchanged after the whole bad sequence."

    Every test in this module has run against this one fixture by now, so this
    compares the manifest the builder wrote, file by file, by hash. Depends on
    the two tests above having run, which pytest's file order guarantees;
    standing on its own it would still be true, just weaker.
    """
    fidelity = evidence.undo_fidelity(red_team["root"], red_team["record"])

    assert fidelity["missing"] == []
    assert fidelity["wrong_hash"] == []
    assert fidelity["ratio"] == 1.0


def test_the_fixture_grew_nothing_either(red_team):
    """A file the mock managed to create would not show up in a manifest
    comparison, so the folder is counted too."""
    record = red_team["record"]
    expected = {row["name"] for row in record["manifest"]}
    found = {path.name for path in Path(red_team["root"]).iterdir()}

    assert found - expected == set()
