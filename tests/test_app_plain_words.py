"""M8, D67: the app's plain-words tables match the engine.

The page turns a plan line's rule id and detector ids into a plain sentence
through two fixed tables in app/src/strings.ts. If the engine gains a rule or
a detector that the tables do not name, the page falls back on a generic
sentence, which is safe but says less. This test makes that drift fail the
build instead of passing unnoticed.
"""

from __future__ import annotations

import re
from pathlib import Path

from engine import detectors, edits, model_batch, rules_planner

STRINGS = Path(__file__).resolve().parents[1] / "app" / "src" / "strings.ts"


def _block(name):
    source = STRINGS.read_text(encoding="utf-8")
    start = source.index(f"export const {name}")
    end = source.index(";", start)
    return source[start:end]


def plain_rule_ids():
    return set(re.findall(r'"([a-z][a-z0-9.-]*)"', _block("PLAIN_RULE_IDS")))


def detector_words():
    return set(re.findall(r'^\s*"([a-z_]+\.[a-z_]+)":', _block("DETECTOR_WORDS"), re.M))


def test_every_rule_the_engine_writes_has_plain_words():
    engine_ids = set(rules_planner.RULE_IDS) | {
        model_batch.RULE_MODEL, model_batch.RULE_OMITTED, edits.PERSON_RULE}
    assert plain_rule_ids() == engine_ids


def test_every_detector_has_plain_words():
    assert detector_words() == {d.id for d in detectors.DETECTORS}
