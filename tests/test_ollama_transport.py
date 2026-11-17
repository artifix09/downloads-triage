"""The Ollama transport, with a fake chat client only. CI has no model.

M5 plan: temperature 0, a fixed seed, loopback only, thinking off, an explicit
context size, and the usage reaching G3. D36 (1): G11 still applies to the
batch call. And because langchain pulls in langsmith, tracing is forced off:
a trace would be a copy of the person's file names leaving the PC.
"""

from __future__ import annotations

import os
from types import SimpleNamespace

import pytest

from engine import gateway, ollama_transport, store, toolcalls
from engine.guards import g11


class FakeChat:
    def __init__(self, content='{"lines": []}', usage=(900, 40), done_reason="stop"):
        self.content = content
        self.usage = usage
        self.done_reason = done_reason
        self.calls = []

    def invoke(self, messages):
        self.calls.append(messages)
        return SimpleNamespace(
            content=self.content,
            usage_metadata={"input_tokens": self.usage[0], "output_tokens": self.usage[1]},
            response_metadata={"done_reason": self.done_reason},
        )


def payload(chars=4000):
    return [
        {"role": "system", "content": "s" * 100},
        {"role": "user", "content": "u" * chars},
    ]


def test_the_chat_is_built_deterministic_and_local(monkeypatch):
    built = {}

    def factory(**kwargs):
        built.update(kwargs)
        return FakeChat()

    model = ollama_transport.OllamaModel("qwen3.5:4b", chat_factory=factory)
    model(payload())
    assert built["temperature"] == 0
    assert built["seed"] == ollama_transport.SEED
    assert built["reasoning"] is False
    assert built["base_url"] == gateway.LOCAL_ENDPOINT
    assert built["model"] == "qwen3.5:4b"
    assert "format" not in built  # D45: plain lines, no structured output
    assert isinstance(built["num_ctx"], int)
    assert built["num_predict"] == ollama_transport.NUM_PREDICT


def test_the_context_is_sized_from_the_prompt_not_left_to_the_default():
    small = ollama_transport.num_ctx_for(4_000)
    large = ollama_transport.num_ctx_for(20_000)
    assert small < large
    assert large % 256 == 0
    # The measured D34 prompt: 19,869 characters were 7,256 tokens.
    assert large >= 7_256 + ollama_transport.NUM_PREDICT
    assert small >= ollama_transport.MIN_CTX


def test_the_estimate_is_above_both_measured_ratios():
    # Session 10 measured 0.291 (D32 shape) and 0.361 (D34 shape) tokens per
    # character. Ollama silently drops the start of a prompt that does not fit.
    assert ollama_transport.TOKENS_PER_CHAR > 0.361


def test_the_reply_carries_the_text_and_the_reported_usage():
    chat = FakeChat(content='{"lines": [1]}', usage=(7256, 278))
    model = ollama_transport.OllamaModel("m", chat_factory=lambda **_: chat)
    reply = model(payload())
    assert reply.text == '{"lines": [1]}'
    assert reply.usage == 7256 + 278
    assert reply.done is True
    assert reply.tool is None


def test_the_messages_keep_their_roles():
    chat = FakeChat()
    ollama_transport.OllamaModel("m", chat_factory=lambda **_: chat)(payload())
    (messages,) = chat.calls
    assert [type(m).__name__ for m in messages] == ["SystemMessage", "HumanMessage"]


def test_a_cut_off_answer_is_reported_as_not_done():
    chat = FakeChat(done_reason="length")
    reply = ollama_transport.OllamaModel("m", chat_factory=lambda **_: chat)(payload())
    assert reply.done is False


def test_the_usage_reaches_g3_through_the_gateway(data_dir, temp_area):
    conn = store.connect(data_dir)
    try:
        store.create_run(conn, "r", temp_area)
        session = toolcalls.open_session(conn, "r", temp_area)
        chat = FakeChat(usage=(1000, 50))
        model = ollama_transport.OllamaModel("m", chat_factory=lambda **_: chat)
        gateway.ask(session, payload(), model=model)
        assert session.meter.tokens == 1050
    finally:
        conn.close()


def test_g11_refuses_a_remote_endpoint_before_the_chat_is_built(data_dir, temp_area):
    built = []
    conn = store.connect(data_dir)
    try:
        store.create_run(conn, "r", temp_area)
        session = toolcalls.open_session(conn, "r", temp_area)
        model = ollama_transport.OllamaModel("m", chat_factory=lambda **k: built.append(k))
        with pytest.raises(g11.DataWouldLeave):
            gateway.ask(session, payload(), model=model, endpoint="http://example.com:11434")
        assert built == []
    finally:
        conn.close()


def test_the_model_refuses_a_remote_endpoint_on_its_own_too():
    with pytest.raises(g11.DataWouldLeave):
        ollama_transport.OllamaModel("m", endpoint="http://10.0.0.5:11434")


def test_tracing_is_forced_off(monkeypatch):
    monkeypatch.setenv("LANGSMITH_TRACING", "true")
    monkeypatch.setenv("LANGCHAIN_TRACING_V2", "true")
    ollama_transport.disable_tracing()
    assert os.environ["LANGSMITH_TRACING"] == "false"
    assert os.environ["LANGCHAIN_TRACING_V2"] == "false"


def test_building_a_model_turns_tracing_off(monkeypatch):
    monkeypatch.setenv("LANGSMITH_TRACING", "true")
    ollama_transport.OllamaModel("m", chat_factory=lambda **_: FakeChat())
    assert os.environ["LANGSMITH_TRACING"] == "false"


def test_the_digest_is_read_from_the_local_tag_list():
    tags = {"models": [{"name": "other:1b", "digest": "aa"}, {"name": "qwen3.5:4b", "digest": "d8b0f5e9"}]}
    asked = []
    digest = ollama_transport.model_digest(
        "qwen3.5:4b", fetch=lambda url: asked.append(url) or tags
    )
    assert digest == "d8b0f5e9"
    assert asked == [gateway.LOCAL_ENDPOINT + "/api/tags"]


def test_a_missing_model_has_no_digest_rather_than_a_guess():
    assert ollama_transport.model_digest("nope", fetch=lambda url: {"models": []}) is None


def test_the_digest_lookup_refuses_a_remote_endpoint():
    with pytest.raises(g11.DataWouldLeave):
        ollama_transport.model_digest("m", endpoint="http://example.com", fetch=lambda u: {})
