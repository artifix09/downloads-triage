"""Which classifier a run gets, from the mode in settings (M7, D54).

- "rules": rule-only mode; nothing is started and no model is asked.
- "cloud" (M10, D75): the person's chosen cloud provider, with their key,
  once they accepted the warning. Anything missing means rule-only mode with
  the reason. The run's policy turns the cloud on for that provider only
  (D77) and masks the previews (D76).
- "local" and "small": the pinned model on a local Ollama, started fresh for
  the run if none answers. The model's digest is checked before the run; a
  model that is missing, or whose digest is not the pinned one, means
  rule-only mode with the reason, journaled as `model_not_used`. A run never
  pulls a model; the person can, from the first-run check (D70, engine/setup.py).

The run manager calls `release` when the run is done with the model, which
stops a server the engine started (a fresh server per run, the owner's answer
to D54) and leaves anyone else's alone.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Callable

from engine import graph, ollama_process, ollama_transport, policy as policy_module

# mode: (Ollama tag, pinned digest). The 4B digest is the one M5's model check
# recorded and every M6 run checked. D59: a mode is offered only after its
# model passes the docs/06 gates on both seeds, with the digest from that run;
# the 2B model has not been evaluated, so "small" is rule-only until it is.
MODELS = {
    "local": ("qwen3.5:4b", "d8b0f5e9760cd1682034f292d7ef72ec46f432149be0df7574bf2d6e92e38c04"),
    "small": ("qwen3.5:2b", None),
}


def _nothing():
    return None


@dataclass
class Prepared:
    deps: graph.Deps
    release: Callable[[], None] = field(default=_nothing)


def _rules(reason):
    return Prepared(graph.Deps(classifier=graph.RulesClassifier(reason=reason)))


def _cloud(settings):
    if settings is None:
        return _rules("the cloud model is not available here; rule-only mode")
    model, reason = settings.prepared()
    if model is None:
        return _rules(reason)
    # D79: the policy carries a marker, never the key.
    policy_ = policy_module.changed(
        policy_module.DEFAULT, cloud_model_enabled=True, cloud_api_key="stored",
        cloud_provider=model.provider, mask_previews=True,
    )
    classifier = graph.BatchClassifier(model, name=f"{model.provider}:{model.model}",
                                       digest=None, endpoint=model.endpoint)
    return Prepared(graph.Deps(classifier=classifier, policy=policy_))


def factory(command, *, host=ollama_process.DEFAULT_HOST, cloud=None):
    """The launcher's deps factory. `command` is the installed `ollama`, or None;
    `cloud` is the engine's `engine.cloud.CloudSettings`, or None."""

    def make(mode):
        if mode == "rules":
            return _rules("rule-only mode, chosen in settings")
        if mode == "cloud":
            return _cloud(cloud)
        name, pinned = MODELS[mode]
        if pinned is None:
            return _rules(f"{name} has not passed the evaluation yet (D59); rule-only mode")
        server = ollama_process.ensure(command, host=host)
        if server is None:
            return _rules("Ollama is not installed, or did not start; rule-only mode")
        try:
            actual = ollama_transport.model_digest(name, endpoint=server.endpoint)
        except (OSError, ValueError):
            actual = None
        if actual is None:
            server.release()
            return _rules(f"the model {name} is not installed; it can be downloaded in"
                          " Settings (D70); rule-only mode until then")
        if actual != pinned:
            server.release()
            return _rules(f"the model {name} has digest {actual[:12]}..., not the pinned"
                          f" {pinned[:12]}...; rule-only mode")
        model = ollama_transport.OllamaModel(name, endpoint=server.endpoint)
        classifier = graph.BatchClassifier(model, name=name, digest=actual,
                                           endpoint=server.endpoint)
        return Prepared(graph.Deps(classifier=classifier), server.release)

    return make
