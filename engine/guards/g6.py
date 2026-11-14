"""G6, low confidence (docs/03): "a line under 0.7 goes to Needs your look,
not Quarantine."

One copy of the rule. The model batch's merge calls it on each model line, and
the validate node calls it again on every line of the plan, as a backstop: a
line that is already in Needs your look is left alone, so running it twice
changes nothing the first run did not.

A confidence that is missing, not a number, NaN or outside 0 to 1 counts as
zero. A model that will not say how sure it is has not said it is sure.

Rule lines carry 1.0 (rules_planner.CONFIDENCE), so they pass untouched.
"""

from __future__ import annotations

import math
from dataclasses import dataclass

from engine import layout, policy as policy_module

GUARD_ID = "G6"
NEEDS_YOUR_LOOK = "Needs your look"
REASON = "confidence under the floor, so a person should look (G6)"


@dataclass(frozen=True)
class Result:
    line: dict
    changed: bool
    confidence: float


def confidence_of(value):
    try:
        number = float(value)
    except (TypeError, ValueError):
        return 0.0
    if math.isnan(number) or not 0.0 <= number <= 1.0:
        return 0.0
    return number


def apply(line, *, floor=None):
    """The line G6 lets through: unchanged, or moved to Needs your look."""
    floor = policy_module.DEFAULT.confidence_floor if floor is None else floor
    confidence = confidence_of(line.get("confidence"))

    if line.get("action") == "keep" or line.get("category") == NEEDS_YOUR_LOOK:
        return Result(line, False, confidence)
    if confidence >= floor:
        return Result(line, False, confidence)

    return Result(to_needs_your_look(line, REASON), True, confidence)


def to_needs_your_look(line, why):
    """A copy of the line, moved to Needs your look, with why appended."""
    # A plan line's source is a name in the root: the scan is top level (D13).
    name = line["source_relpath"]
    out = dict(line)
    out["action"] = "move"
    out["category"] = NEEDS_YOUR_LOOK
    out["subfolder"] = None
    out["new_name"] = None
    out["target_relpath"] = layout.target_relpath(NEEDS_YOUR_LOOK, name)
    out["reason"] = f"{line.get('reason') or ''}; {why}".lstrip("; ")
    return out
