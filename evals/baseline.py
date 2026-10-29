"""The baseline planner: everything to Other.

It exists to prove the scorecard runs and does not flatter. It should score
badly — important recall 0%, marked FAIL — and the test asserts exactly that.
Every later planner has to beat this, and "beats the baseline" is the weakest
claim any of them can make.
"""

from __future__ import annotations

from evals.answer_key import answers_by_name
from evals.plan import PlanLine


def plan_everything_to_other(key):
    return [
        PlanLine(
            file_id=name,
            action="move",
            category="Other",
            reason="baseline: no judgement was applied",
            rule_id="baseline.everything-to-other",
            confidence=0.0,
        )
        for name in sorted(answers_by_name(key))
    ]
