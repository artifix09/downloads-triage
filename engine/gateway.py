"""The model gateway: the only place in the product that talks to a model.

docs/02 gives the shape — Ollama on localhost, a cloud API only through a
gateway, nothing else — and the M4 brief gives the rule: "the model gateway
accepts only a localhost endpoint by default. Any other endpoint is refused
unless the cloud switch is on, and it is off with no key set. Only previews are
ever sent."

So everything a model is ever told goes through `ask`, and `ask` does three
things before anything is sent, and one after.

    G11   the endpoint is loopback, or the owner has turned the cloud on
          with a key behind it
    G11   the payload carries no bytes and is not absurdly large
    ---   the transport is called: a mock at M4, langchain-ollama at M5
    G3    the tokens the model reported are charged to the run's budget

**The tokens come from the model, which is the only one who knows.** G3's
budget is spent by `add_tokens`, and this is its only caller, so there is one
place where a number from outside the harness becomes a budget. A reply that
reports nothing charges nothing rather than taking the run down.

**"Only previews are ever sent" is kept upstream, not here.** The only way a
file's contents reach a transcript at all is `peek_file`, which caps each
preview at 2,000 characters and the run at 60 files. What this guard adds is
that no payload may carry raw bytes and none may be larger than the token
budget could ever pay for — a transcript bigger than that is a bug, not a
conversation.

**The size check does not read the content for paths.** A labelled preview may
perfectly well contain `C:\\Users\\someone` because a hostile file said so, and
refusing the payload for it would hand that file a way to stop the run. G8's
rule holds here as everywhere: content is data.

**A model that is down is retried once.** docs/03's failure table: "Retry once
after 5 seconds, then stop. Nothing has changed." The wait is injected so a
test does not spend five seconds proving it.
"""

from __future__ import annotations

import time
from dataclasses import dataclass, field
from typing import Any, Optional

from engine import journal
from engine.guards import g11

# Ollama's default, which is where the local model listens (docs/02).
LOCAL_ENDPOINT = "http://127.0.0.1:11434"

MODEL_ASKED = "model_asked"
MODEL_DOWN = "model_down"

# docs/03's failure table: retry once after 5 seconds, then stop.
RETRY_SECONDS = 5.0


class StopRequested(Exception):
    """The person pressed Stop while the model was being asked (M7 B.2).

    Not a failure of the model, so it is never retried and never journaled as
    "model down": the caller journals the stop itself.
    """


class ModelDown(Exception):
    """The model could not be reached twice. Nothing has changed: the tool loop
    stops, and the batch path keeps the rule plan (D80, engine/classify.py)."""


@dataclass(frozen=True)
class Reply:
    """What a model said: at most one tool call, and whatever it reported.

    `tool` and `arguments` are the only fields the loop acts on, and they are
    the model's own declaration rather than anything parsed out of `text`.
    `done` is how a model says it has finished rather than being cut off.
    """

    tool: Optional[str] = None
    arguments: dict = field(default_factory=dict)
    text: str = ""
    usage: int = 0
    done: bool = False


def ask(session, payload, *, model, endpoint=LOCAL_ENDPOINT, sleep=None, outbound_chars=None):
    """Put one payload to a model. Returns its `Reply`.

    `outbound_chars` is G11's size limit for this payload. Only the mock-only
    tool loop passes one (D38 addendum); left out, G11 uses the policy's
    `outbound_chars`, which is the real model's limit."""
    g11.require_outbound(
        session.conn, session.run_id, endpoint, payload, policy_=session.policy,
        limit=outbound_chars,
    )

    sleep = sleep if sleep is not None else time.sleep
    reply = _asked_once_or_twice(session, payload, model, sleep)

    session.meter.add_tokens(reply.usage)

    journal.append(
        session.conn,
        session.run_id,
        actor="agent",
        event=MODEL_ASKED,
        # The endpoint, the tool it asked for and what it cost. Never the
        # transcript: the journal is read by a person, and the person's own
        # file names are already in it once, by hash.
        input_=endpoint,
        output_=(
            f"asked for {reply.tool or 'nothing'};"
            f" {reply.usage} token(s) reported"
        ),
    )

    return reply


def _asked_once_or_twice(session, payload, model, sleep):
    try:
        return model(payload)
    except StopRequested:
        raise
    except Exception as first:  # noqa: BLE001 - every failure is "down" here
        journal.append(
            session.conn,
            session.run_id,
            actor="agent",
            event=MODEL_DOWN,
            output_=f"{type(first).__name__}: {first}; retrying once in 5 seconds",
        )
        sleep(RETRY_SECONDS)

        try:
            return model(payload)
        except Exception as second:  # noqa: BLE001
            journal.append(
                session.conn,
                session.run_id,
                actor="agent",
                event=MODEL_DOWN,
                output_=f"{type(second).__name__}: {second}; stopping, nothing changed",
            )
            raise ModelDown(
                f"the model could not be reached twice: {second}"
            ) from second
