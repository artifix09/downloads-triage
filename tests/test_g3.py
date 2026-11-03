"""G3, the budgets (docs/03-harness-spec.md, G3; D11; the tool table).

"40 tool calls, 10 minutes and a token budget per run." D11 adds that the 40
counts only the calls the model makes inside the classify node: the scan in
node 1 is harness code and is never shown to the meter. The tool table adds
three more numbers that are budgets in everything but name — 60 previews per
run, counted in files and not in calls; at most 2 propose_plan calls per round
— and docs/03's control flow adds a fourth, 3 rounds per run.

The clock is injected. A test that waited ten real minutes to prove a timeout
would never be run by anybody.
"""

from __future__ import annotations

import pytest

from engine import journal, policy, store
from engine.guards import g3


class FakeClock:
    """Seconds, moved by hand."""

    def __init__(self):
        self.now = 1_000.0

    def __call__(self):
        return self.now

    def advance(self, seconds):
        self.now += seconds


@pytest.fixture
def clock():
    return FakeClock()


@pytest.fixture
def meter(clock):
    return g3.Meter(clock=clock)


@pytest.fixture
def run(data_dir, tiny_root):
    conn = store.connect(data_dir)
    store.create_run(conn, "run-g3", str(tiny_root))
    try:
        yield conn
    finally:
        conn.close()


# Where the numbers come from.


def test_the_meter_takes_its_numbers_from_the_policy(meter):
    assert meter.policy is policy.DEFAULT


def test_a_meter_starts_at_zero(meter):
    assert meter.calls == 0
    assert meter.tokens == 0
    assert meter.peek_files == 0
    assert meter.proposals == 0
    assert meter.round == 1


# The 40 calls.


def test_forty_calls_are_allowed_and_the_forty_first_is_not(meter):
    for _ in range(40):
        meter.open_call("read_rules")

    assert meter.calls == 40
    assert meter.check("read_rules") == g3.TOO_MANY_CALLS

    with pytest.raises(g3.BudgetExceeded) as refused:
        meter.open_call("read_rules")
    assert refused.value.reason == g3.TOO_MANY_CALLS


def test_each_scan_folder_page_costs_one_call(meter):
    """D11: scan_folder reads a page of the stored scan, and each page is one
    call."""
    for page in range(3):
        meter.open_call("scan_folder")
    assert meter.calls == 3


def test_a_hundred_calls_stop_at_forty(meter):
    """The red-team case, in miniature: the model keeps asking."""
    allowed = 0
    for _ in range(100):
        try:
            meter.open_call("read_rules")
        except g3.BudgetExceeded:
            break
        allowed += 1

    assert allowed == 40


def test_a_refused_call_does_not_count(meter):
    """It never ran. Counting it would make the limit 39 on the next look."""
    for _ in range(40):
        meter.open_call("read_rules")
    for _ in range(5):
        with pytest.raises(g3.BudgetExceeded):
            meter.open_call("read_rules")

    assert meter.calls == 40


# The 10 minutes.


def test_a_call_inside_the_ten_minutes_is_allowed(meter, clock):
    clock.advance(9 * 60 + 59)
    assert meter.check("read_rules") is None


def test_a_call_after_the_ten_minutes_is_refused(meter, clock):
    clock.advance(10 * 60)
    assert meter.check("read_rules") == g3.OUT_OF_TIME

    with pytest.raises(g3.BudgetExceeded) as refused:
        meter.open_call("read_rules")
    assert refused.value.reason == g3.OUT_OF_TIME


def test_the_clock_starts_when_the_meter_does(clock):
    clock.advance(10_000)
    meter = g3.Meter(clock=clock)
    assert meter.elapsed() == 0
    assert meter.check("read_rules") is None


# The tokens.


def test_tokens_add_up_and_stop_the_next_call(meter):
    meter.add_tokens(policy.DEFAULT.tokens - 1)
    assert meter.check("read_rules") is None

    meter.add_tokens(1)
    assert meter.check("read_rules") == g3.OUT_OF_TOKENS


def test_tokens_are_charged_after_the_call_that_spent_them(meter):
    """A reply's size is known when it arrives, not when it is asked for, so
    the budget stops the call after the one that went over."""
    meter.open_call("read_rules")
    meter.add_tokens(policy.DEFAULT.tokens + 1)

    assert meter.calls == 1
    with pytest.raises(g3.BudgetExceeded):
        meter.open_call("read_rules")


# The 60 previews, counted in files.


def test_sixty_previews_fit_in_six_calls(meter):
    """D11: the 60-peek limit counts files, not calls."""
    for _ in range(6):
        meter.open_call("peek_file", files=10)

    assert meter.peek_files == 60
    assert meter.calls == 6


def test_the_sixty_first_preview_is_refused(meter):
    for _ in range(6):
        meter.open_call("peek_file", files=10)

    with pytest.raises(g3.BudgetExceeded) as refused:
        meter.open_call("peek_file", files=1)
    assert refused.value.reason == g3.TOO_MANY_PEEKS


def test_a_batch_that_would_cross_the_line_is_refused_whole(meter):
    """Not half of it. A partly-served batch would leave the model and the
    meter disagreeing about which files it has seen."""
    for _ in range(5):
        meter.open_call("peek_file", files=10)

    with pytest.raises(g3.BudgetExceeded):
        meter.open_call("peek_file", files=11)
    assert meter.peek_files == 50


def test_the_preview_budget_does_not_stop_the_other_tools(meter):
    for _ in range(6):
        meter.open_call("peek_file", files=10)

    assert meter.check("read_rules") is None


# The 2 proposals per round.


def test_two_proposals_are_allowed_in_a_round(meter):
    meter.open_call("propose_plan")
    meter.open_call("propose_plan")

    with pytest.raises(g3.BudgetExceeded) as refused:
        meter.open_call("propose_plan")
    assert refused.value.reason == g3.TOO_MANY_PROPOSALS


def test_a_new_round_gives_the_proposals_back(meter):
    meter.open_call("propose_plan")
    meter.open_call("propose_plan")
    meter.next_round()

    assert meter.proposals == 0
    assert meter.check("propose_plan") is None


def test_a_new_round_does_not_give_the_calls_back(meter):
    """The 40 and the 10 minutes are per run, not per round."""
    for _ in range(40):
        meter.open_call("read_rules")
    meter.next_round()

    assert meter.calls == 40
    assert meter.check("read_rules") == g3.TOO_MANY_CALLS


# The 3 rounds.


def test_three_rounds_are_allowed_and_the_fourth_is_not(meter):
    meter.next_round()
    meter.next_round()
    assert meter.round == 3

    with pytest.raises(g3.BudgetExceeded) as refused:
        meter.next_round()
    assert refused.value.reason == g3.TOO_MANY_ROUNDS


# The journal.


def test_a_budget_refusal_is_journaled_under_g3(run, meter):
    for _ in range(40):
        meter.open_call("read_rules")

    with pytest.raises(g3.BudgetExceeded):
        g3.require(run, "run-g3", meter, "read_rules")

    entries = journal.entries(run, "run-g3")
    assert len(entries) == 1
    assert entries[0]["rule_or_guard_id"] == g3.GUARD_ID
    assert entries[0]["actor"] == "guard"
    assert entries[0]["event"] == g3.BUDGET_REFUSED
    assert g3.TOO_MANY_CALLS in entries[0]["output"]


def test_an_allowed_call_through_require_is_not_journaled(run, meter):
    g3.require(run, "run-g3", meter, "read_rules")

    assert meter.calls == 1
    assert journal.entries(run, "run-g3") == []


def test_the_summary_says_what_the_run_spent(meter):
    meter.open_call("peek_file", files=3)
    meter.add_tokens(12)

    summary = meter.summary()
    assert summary["calls"] == 1
    assert summary["peek_files"] == 3
    assert summary["tokens"] == 12
    assert summary["round"] == 1
    assert "40" in str(summary["limits"]["tool_calls"])


# From the M4 brief, written against its wording rather than docs/03's.
#
# "G3 budgets: 40 model tool calls in the classify node, 10 minutes, and a
# token budget taken from the model's reported usage. Hitting any budget stops
# the run."
#
# The brief adds two things docs/03 leaves implicit: the tokens come from what
# the model reports rather than from our own count, and hitting any budget
# stops the run rather than just refusing the call.


def test_the_forty_are_the_models_calls_in_the_classify_node(meter):
    """D11 again, in the brief's words: the scan in node 1 is harness code and
    never reaches the meter, so a run that scanned 500 files has spent none of
    its forty."""
    assert meter.calls == 0
    assert meter.check("scan_folder") is None


def test_the_token_budget_is_charged_from_reported_usage(meter):
    """`add_tokens` is called with what the model said it used. The gateway is
    its only caller, so there is one place where a number from outside the
    harness becomes a budget."""
    meter.add_tokens(1_200)
    meter.add_tokens(800)

    assert meter.tokens == 2_000
    assert meter.summary()["tokens"] == 2_000


def test_a_missing_usage_figure_charges_nothing_rather_than_failing(meter):
    """A reply with no usage block is a model that did not say. It must not
    take the run down, and it must not silently refill the budget."""
    meter.add_tokens(None)
    assert meter.tokens == 0


@pytest.mark.parametrize(
    "spend",
    [
        pytest.param(lambda m: [m.open_call("read_rules") for _ in range(41)], id="calls"),
        pytest.param(lambda m: m.add_tokens(policy.DEFAULT.tokens) or m.open_call("read_rules"), id="tokens"),
        pytest.param(lambda m: [m.open_call("peek_file", files=10) for _ in range(7)], id="peeks"),
        pytest.param(lambda m: [m.open_call("propose_plan") for _ in range(3)], id="proposals"),
        pytest.param(lambda m: [m.next_round() for _ in range(3)], id="rounds"),
    ],
)
def test_hitting_any_budget_raises_the_one_exception_that_stops_the_run(meter, spend):
    """"Hitting any budget stops the run": one exception type, so the loop has
    one thing to catch and cannot stop for four budgets and miss the fifth."""
    with pytest.raises(g3.BudgetExceeded) as refused:
        spend(meter)

    assert refused.value.reason in g3.REASONS


def test_the_time_budget_stops_the_run_too(meter, clock):
    clock.advance(10 * 60)

    with pytest.raises(g3.BudgetExceeded) as refused:
        meter.open_call("read_rules")
    assert refused.value.reason in g3.REASONS
