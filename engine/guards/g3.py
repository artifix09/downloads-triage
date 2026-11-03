"""G3, the budgets: the meter that makes a runaway loop finite.

docs/03 gives three numbers — 40 tool calls, 10 minutes and a token budget per
run — and the tool table gives three more that are budgets in everything but
name: 60 previews per run, counted in files rather than in calls (D11), and at
most 2 propose_plan calls per round. docs/03's control flow adds the last one,
3 rounds per run. They are all here, read from `engine/policy.py`, because a
limit enforced in two places is a limit that will one day disagree with
itself.

**The scan is not metered** (D11). Node 1 is harness code: it runs before the
model is asked anything, and `scan_folder` later hands the model pages of what
it stored rather than touching the disk again. Only calls the model makes
inside the classify node reach this meter, and each page it asks for costs one
of the forty.

**A call refused for want of budget does not count.** It never ran, and
counting it would quietly make the limit 39 the next time anyone looked. A
call refused by a later guard does count, because it was dispatched: docs/03's
failure table says a malformed tool call "counts toward the budget", which is
what stops a model from buying unlimited attempts with malformed arguments.

**A batch is refused whole.** Serving 4 of 10 previews because that is all the
budget left would leave the model and the meter disagreeing about which files
it has seen, and the model would ask again for the ones it did not get.

**The clock is injected.** `time.monotonic` by default, because a wall clock
can go backwards and a budget that can be extended by a clock change is not a
budget. Tests pass their own.

The meter lives for one run and is held by the agent loop. Nothing resets it:
`next_round` gives back the proposals, which are per round, and gives back
nothing else.
"""

from __future__ import annotations

import time

from engine import journal, policy as policy_module

GUARD_ID = "G3"

BUDGET_REFUSED = "budget_refused"

TOO_MANY_CALLS = "the run's 40 tool calls are spent"
OUT_OF_TIME = "the run's 10 minutes are up"
OUT_OF_TOKENS = "the run's token budget is spent"
TOO_MANY_PEEKS = "the run's 60 previews are spent"
TOO_MANY_PROPOSALS = "this round's 2 propose_plan calls are spent"
TOO_MANY_ROUNDS = "the run's 3 rounds are used up"

REASONS = (
    TOO_MANY_CALLS,
    OUT_OF_TIME,
    OUT_OF_TOKENS,
    TOO_MANY_PEEKS,
    TOO_MANY_PROPOSALS,
    TOO_MANY_ROUNDS,
)

PEEK_TOOL = "peek_file"
PROPOSE_TOOL = "propose_plan"


class BudgetExceeded(Exception):
    """A budget is spent. The run stops; nothing has changed on disk."""

    def __init__(self, reason):
        super().__init__(f"{GUARD_ID}: {reason}")
        self.reason = reason


class Meter:
    """What one run has spent, and whether it may spend more."""

    def __init__(self, policy_=None, *, clock=None):
        self.policy = policy_ or policy_module.DEFAULT
        self._clock = clock or time.monotonic
        self._started_at = self._clock()

        self.calls = 0
        self.tokens = 0
        self.peek_files = 0
        self.proposals = 0
        self.round = 1

    # What has been spent.

    def elapsed(self):
        return self._clock() - self._started_at

    def summary(self):
        """One dict for the journal at the end of a run."""
        return {
            "calls": self.calls,
            "tokens": self.tokens,
            "peek_files": self.peek_files,
            "proposals": self.proposals,
            "round": self.round,
            "seconds": round(self.elapsed(), 3),
            "limits": {
                "tool_calls": self.policy.tool_calls,
                "run_seconds": self.policy.run_seconds,
                "tokens": self.policy.tokens,
                "peek_files": self.policy.peek_files,
                "propose_calls": self.policy.propose_calls,
                "rounds": self.policy.rounds,
            },
        }

    # Whether more may be spent.

    def check(self, tool, *, files=0):
        """The reason this call cannot be made, or None.

        The order is the order a person would read the budgets in: the run's
        own limits first, then the per-tool ones.
        """
        if self.calls >= self.policy.tool_calls:
            return TOO_MANY_CALLS
        if self.elapsed() >= self.policy.run_seconds:
            return OUT_OF_TIME
        if self.tokens >= self.policy.tokens:
            return OUT_OF_TOKENS

        if tool == PEEK_TOOL and self.peek_files + files > self.policy.peek_files:
            return TOO_MANY_PEEKS
        if tool == PROPOSE_TOOL and self.proposals >= self.policy.propose_calls:
            return TOO_MANY_PROPOSALS

        return None

    def open_call(self, tool, *, files=0):
        """Count one call, or raise. Called before the tool is dispatched."""
        reason = self.check(tool, files=files)
        if reason is not None:
            raise BudgetExceeded(reason)

        self.calls += 1
        if tool == PEEK_TOOL:
            self.peek_files += files
        if tool == PROPOSE_TOOL:
            self.proposals += 1

        return None

    def add_tokens(self, count):
        """Charge the tokens a reply cost, after it has arrived."""
        self.tokens += int(count or 0)

    def next_round(self):
        """Start the next edit-and-replan round, or raise (docs/03: at most 3)."""
        if self.round >= self.policy.rounds:
            raise BudgetExceeded(TOO_MANY_ROUNDS)

        self.round += 1
        self.proposals = 0
        return self.round


def require(conn, run_id, meter, tool, *, files=0):
    """Count one call, or journal the refusal and raise."""
    try:
        return meter.open_call(tool, files=files)
    except BudgetExceeded as refused:
        journal.append(
            conn,
            run_id,
            actor="guard",
            event=BUDGET_REFUSED,
            rule_or_guard_id=GUARD_ID,
            input_=tool if isinstance(tool, str) else repr(tool)[:80],
            output_=f"{refused.reason}; spent {meter.summary()['calls']} call(s)",
        )
        raise
