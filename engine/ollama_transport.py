"""The one place langchain-ollama is used (M5 plan, Step 3).

An `OllamaModel` is a model callable for `engine.gateway.ask`: it takes the
payload (a list of role/content messages) and returns a `gateway.Reply`. So
G11 and G3 still sit in front of and behind every call (D36 (1)), and nothing
here decides anything: it carries a prompt to Ollama on this PC and the answer
back.

What it pins, because each one changes the answer or where it goes:

- temperature 0 and a fixed seed, so a run can be repeated;
- reasoning off: Qwen3.5 would otherwise think out loud first, which costs
  minutes on a CPU and is never read;
- the context window sized from the prompt. Ollama's default is smaller than
  a batch, and Ollama drops the start of a prompt that does not fit without
  saying so. The estimate is deliberately above both measured ratios;
- no structured output: from D45 the batch answer is plain lines, and the
  harness's own per-line validation is the guard, not the format;
- a loopback endpoint. The gateway's G11 check refuses anything else, and so
  does this class, so a mistake in either is not enough on its own;
- tracing off. langchain brings langsmith with it, which would send a copy of
  each prompt, file names and previews included, to a server if its
  environment switch were ever set.
"""

from __future__ import annotations

import json
import math
import os
import urllib.request

from engine import gateway, model_batch
from engine.guards import g11

SEED = 1729
# D47 (2026-11-26): 512, down from D34's 1,024. A 1,024-token answer took 272 s
# to write on the owner's PC and pushed a run past G3's 600 s; D45 keeps the
# complete lines of an answer that is cut at the cap.
NUM_PREDICT = 512
MIN_CTX = 2048
TOKENS_PER_CHAR = model_batch.TOKENS_PER_CHAR
TRACING_SWITCHES = ("LANGSMITH_TRACING", "LANGCHAIN_TRACING_V2", "LANGCHAIN_TRACING")


def disable_tracing():
    for switch in TRACING_SWITCHES:
        os.environ[switch] = "false"


def _require_local(endpoint):
    reason = g11.check_destination(endpoint)
    if reason is not None:
        raise g11.DataWouldLeave(reason)


def num_ctx_for(chars, num_predict=NUM_PREDICT):
    """A context window that holds the prompt and the answer, in steps of 256."""
    needed = chars * TOKENS_PER_CHAR + num_predict
    return max(MIN_CTX, int(math.ceil(needed / 256) * 256))


def _default_chat(**kwargs):
    from langchain_ollama import ChatOllama

    return ChatOllama(**kwargs)


class OllamaModel:
    """A model callable for the gateway, backed by a local Ollama."""

    def __init__(self, model, *, endpoint=gateway.LOCAL_ENDPOINT, seed=SEED,
                 num_predict=NUM_PREDICT, timeout=None, chat_factory=None):
        disable_tracing()
        _require_local(endpoint)
        self.model = model
        self.endpoint = endpoint
        self.seed = seed
        self.num_predict = num_predict
        self.timeout = timeout
        self.chat_factory = chat_factory or _default_chat
        self.last = {}

    def __call__(self, payload):
        from langchain_core.messages import HumanMessage, SystemMessage

        _require_local(self.endpoint)
        chars = sum(len(str(m.get("content", ""))) for m in payload)
        num_ctx = num_ctx_for(chars, self.num_predict)
        kwargs = dict(
            model=self.model,
            base_url=self.endpoint,
            temperature=0,
            seed=self.seed,
            reasoning=False,
            num_ctx=num_ctx,
            num_predict=self.num_predict,
            keep_alive="5m",
        )
        if self.timeout:
            kwargs["client_kwargs"] = {"timeout": self.timeout}
        chat = self.chat_factory(**kwargs)

        messages = [
            SystemMessage(content=m["content"]) if m["role"] == "system"
            else HumanMessage(content=m["content"])
            for m in payload
        ]
        response = chat.invoke(messages)

        usage = getattr(response, "usage_metadata", None) or {}
        meta = getattr(response, "response_metadata", None) or {}
        prompt_tokens = int(usage.get("input_tokens") or 0)
        output_tokens = int(usage.get("output_tokens") or 0)
        done_reason = meta.get("done_reason")
        self.last = {
            "num_ctx": num_ctx,
            "prompt_tokens": prompt_tokens,
            "output_tokens": output_tokens,
            "done_reason": done_reason,
            # Ollama truncates silently; a prompt that nearly fills the window
            # is the only sign there is, so the caller journals it.
            "near_ctx_limit": prompt_tokens >= num_ctx - self.num_predict,
            "load_s": _seconds(meta.get("load_duration")),
            "read_s": _seconds(meta.get("prompt_eval_duration")),
            "write_s": _seconds(meta.get("eval_duration")),
        }
        return gateway.Reply(
            text=str(response.content or ""),
            usage=prompt_tokens + output_tokens,
            done=done_reason in (None, "stop"),
        )


def _seconds(nanoseconds):
    return None if nanoseconds is None else round(nanoseconds / 1e9, 1)


def _fetch_json(url):
    with urllib.request.urlopen(url, timeout=10) as response:
        return json.load(response)


def model_digest(model, *, endpoint=gateway.LOCAL_ENDPOINT, fetch=None):
    """The local model's digest, for the run header, or None if it is not pulled."""
    _require_local(endpoint)
    tags = (fetch or _fetch_json)(endpoint + "/api/tags")
    for entry in tags.get("models", []):
        if entry.get("name") in (model, f"{model}:latest"):
            return entry.get("digest")
    return None
