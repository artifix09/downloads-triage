"""D38 addendum: G11's two limits, and the tool loop for mocks only.

The owner's answer (2026-11-14), after the 48,000-character limit refused the
M4 mock tool loop's 73,599-character transcript:

- the real model's batch call is judged against 48,000 characters;
- the tool loop, which only the CI mock models use (D36), keeps 400,000;
- the tool loop refuses to run with a real model, so the real model can never
  be judged against the 400,000 limit.

Both halves are tested here: the batch path against 48,000, and a real-model
classifier on the tool-loop path refused before it is ever called.
"""

from __future__ import annotations

from pathlib import Path

from engine import agent_loop, gateway, graph, journal, ollama_transport, policy, store
from graphkit import FakeBatchModel, deps, manifest, old_file

RUN = "run-limit"


def test_the_two_limits_are_the_owners_numbers():
    assert policy.DEFAULT.outbound_chars == 48_000
    assert policy.DEFAULT.tool_loop_outbound_chars == 400_000


def test_only_the_tool_loop_ever_asks_for_the_tool_loop_limit():
    """The 400,000 number is read in one place, the tool loop, after its
    mock-only check. Nothing else in the engine may name it."""
    engine = Path(__file__).resolve().parent.parent / "engine"
    users = sorted(
        str(path.relative_to(engine)).replace("\\", "/")
        for path in engine.rglob("*.py")
        if "tool_loop_outbound_chars" in path.read_text(encoding="utf-8")
    )
    assert users == ["agent_loop.py", "policy.py"]


# The batch path: 48,000.


def _long_root(area, files=40, chars=2_000):
    root = Path(area) / "root"
    root.mkdir()
    for i in range(files):
        words = " ".join(f"word{i}x{j}" for j in range(chars // 9))
        old_file(root, f"letter_{i:02d}.txt", words.encode("ascii"))
    return root


def test_the_batch_call_is_judged_against_48000_characters(data_dir, temp_area):
    """With D34's own limits opened up so the batch grows past 48,000
    characters, G11 refuses it, even though the tool loop's limit is 400,000.
    The model is never called and nothing moves."""
    root = _long_root(temp_area)
    before = manifest(root)
    roomy = policy.changed(
        policy.DEFAULT, preview_chars=2_000, preview_budget=1_000_000,
        model_prompt_tokens=100_000,
    )
    model = FakeBatchModel()

    status = graph.start(data_dir, root, RUN, deps(model, policy=roomy))

    assert status.state["status"] == graph.STOPPED
    assert "G11" in status.state["stop_reason"]
    assert model.payloads == []
    conn = store.connect(data_dir)
    try:
        (refused,) = journal.entries(conn, RUN, event="send_refused")
    finally:
        conn.close()
    assert "48000" in refused["output"]
    assert "400000" not in refused["output"]
    assert manifest(root) == before


def test_a_batch_under_48000_characters_is_sent(data_dir, temp_area):
    root = _long_root(temp_area, files=10, chars=500)
    model = FakeBatchModel()
    status = graph.start(data_dir, root, RUN, deps(model))
    assert status.waiting_for == graph.WAITING_APPROVAL
    assert len(model.payloads) == 1


# The tool loop: mocks only.


class _NeverCalledChat:
    """Stands in for Ollama's chat client. Any use of it is a failure."""

    calls = 0

    def __init__(self, **kwargs):
        type(self).calls += 1
        raise AssertionError("the real model was reached through the tool loop")


def _real_model():
    return ollama_transport.OllamaModel("qwen3.5:4b", chat_factory=_NeverCalledChat)


def _refused_run(data_dir, temp_area, model):
    from graphkit import small_root

    root = small_root(temp_area)
    before = manifest(root)
    classifier = graph.ToolLoopClassifier(lambda conn, run_id, root_: model, name="tool-loop")
    status = graph.start(data_dir, root, RUN, graph.Deps(classifier=classifier,
                                                         sleep=lambda s: None))
    conn = store.connect(data_dir)
    try:
        refused = journal.entries(conn, RUN, event=agent_loop.NOT_A_MOCK)
        asked = journal.entries(conn, RUN, event=gateway.MODEL_ASKED)
    finally:
        conn.close()
    return status, refused, asked, manifest(root) == before


def test_a_real_model_classifier_on_the_tool_loop_path_is_refused(data_dir, temp_area):
    _NeverCalledChat.calls = 0
    status, refused, asked, unchanged = _refused_run(data_dir, temp_area, _real_model())

    assert status.state["status"] == graph.STOPPED
    assert status.state["stop_reason"] == agent_loop.NOT_A_MOCK_REASON
    assert status.plan_id is None
    assert _NeverCalledChat.calls == 0
    assert asked == [], "nothing was put to any model"
    (entry,) = refused
    assert entry["rule_or_guard_id"] == "D38"
    assert entry["actor"] == "guard"
    assert unchanged


def test_a_real_model_marked_as_a_mock_is_still_refused(data_dir, temp_area):
    """The tag is how a mock says what it is; it cannot make a real model one."""
    model = _real_model()
    model.is_mock = True
    status, refused, asked, unchanged = _refused_run(data_dir, temp_area, model)
    assert status.state["stop_reason"] == agent_loop.NOT_A_MOCK_REASON
    assert refused and asked == [] and unchanged


def test_an_unmarked_model_is_refused_too(data_dir, temp_area):
    """Only the mocks may use the tool loop: anything not declared a mock is
    refused, so a new real model added later is refused by default."""
    def anything(payload):
        return gateway.Reply(done=True)

    status, refused, asked, unchanged = _refused_run(data_dir, temp_area, anything)
    assert status.state["stop_reason"] == agent_loop.NOT_A_MOCK_REASON
    assert refused and asked == [] and unchanged


def test_the_mocks_are_marked():
    from evals import mock_models

    assert agent_loop.is_mock(mock_models.script())
    assert agent_loop.is_mock(mock_models.good_mock(None, RUN, "."))
    assert not agent_loop.is_mock(_real_model())


def test_a_mock_tool_loop_transcript_over_48000_characters_is_allowed(temp_area, data_dir):
    """The measured mock transcript is 73,599 characters. Under the tool loop's
    400,000 it goes; the same payload through the batch limit would not."""
    from engine import toolcalls
    from engine.guards import g11

    big = [{"role": "user", "content": "x" * 73_599}]
    assert g11.check_outbound(big), "48,000 refuses it"
    assert g11.check_outbound(big, limit=policy.DEFAULT.tool_loop_outbound_chars) == ()

    conn = store.connect(data_dir)
    try:
        store.create_run(conn, RUN, temp_area)
        session = toolcalls.open_session(conn, RUN, temp_area, plan_id="p")
        reply = gateway.ask(session, big, model=agent_loop.mock_model(lambda p: gateway.Reply(done=True)),
                            outbound_chars=policy.DEFAULT.tool_loop_outbound_chars)
    finally:
        conn.close()
    assert reply.done
