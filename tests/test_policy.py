"""The policy service: one place for every number a guard enforces.

docs/02 lists policy among the services every node uses. The numbers in it are
docs/03's: G3's 40 calls and 10 minutes, the tool table's 200-file page, its
60 previews and its 2 propose_plan calls, and D9's rename flag.

These tests exist because a budget that lives in two places is a budget that
will one day disagree with itself. Each one pins a number to the sentence in
the spec that gives it.
"""

from __future__ import annotations

import dataclasses

import pytest

from engine import policy, scan


def test_the_defaults_are_the_numbers_docs03_gives():
    current = policy.DEFAULT

    assert current.tool_calls == 40, "G3: 40 tool calls per run"
    assert current.run_seconds == 10 * 60, "G3: 10 minutes per run"
    assert current.peek_files == 60, "the tool table: 60 files per run"
    assert current.peek_batch == 10, "the tool table: a batch of 1 to 10 ids"
    assert current.peek_chars == 2_000, "the tool table: up to 2,000 characters"
    assert current.propose_calls == 2, "the tool table: at most 2 calls per round"
    assert current.rounds == 3, "docs/03: at most 3 rounds per run"


def test_renaming_is_off_by_default():
    """D9 and D12. The one flag both G4 and the executor read (D16)."""
    assert policy.DEFAULT.rename_enabled is False


def test_the_cloud_model_is_off_by_default():
    """G11 and docs/02: the local model is the default, a paid key the switch."""
    assert policy.DEFAULT.cloud_model_enabled is False


def test_the_token_budget_is_d38s_12000():
    """D38 (2026-11-14, from the architect): G3's token budget comes down from
    D25's 100,000 to 12,000 per run, because measured real runs used 7,114 to
    7,545 and D34 caps a correct run at 8,500 + 1,024."""
    assert policy.DEFAULT.tokens == 12_000


def test_the_token_budget_covers_the_largest_correct_run():
    """D38's reason, as arithmetic: D34's prompt cap plus the answer limit
    must fit, or a correct run could be stopped by G3."""
    from engine import ollama_transport

    largest = policy.DEFAULT.model_prompt_tokens + ollama_transport.NUM_PREDICT
    assert largest <= policy.DEFAULT.tokens


def test_g11s_outbound_limit_follows_d38():
    """The owner's answer at the M6 plan (2026-11-14): G11's payload limit stays
    tied to the token budget, four characters to a token, so 48,000."""
    assert policy.DEFAULT.outbound_chars == 12_000 * 4
    assert policy.DEFAULT.outbound_chars == policy.DEFAULT.tokens * 4


def test_the_largest_batch_d34_allows_still_passes_g11():
    """A batch at D34's cap, measured the way D34's cap measures it, is under
    G11's limit; one character over the limit is refused."""
    from engine import model_batch
    from engine.guards import g11

    chars_at_cap = int(policy.DEFAULT.model_prompt_tokens / model_batch.TOKENS_PER_CHAR)
    assert model_batch.estimate_tokens("x" * chars_at_cap) <= policy.DEFAULT.model_prompt_tokens

    at_cap = [{"role": "system", "content": "s"}, {"role": "user", "content": "x" * chars_at_cap}]
    assert g11.check_outbound(at_cap) == ()

    limit = policy.DEFAULT.outbound_chars
    # "system", "s", "user" and the content are all strings G11 counts.
    over = [{"role": "user", "content": "x" * (limit + 1 - len("user"))}]
    assert g11.check_outbound(over), "48,001 characters must be refused"
    under = [{"role": "user", "content": "x" * (limit - len("user"))}]
    assert g11.check_outbound(under) == ()


def test_the_scan_limits_are_not_a_second_copy():
    """The page size and the run cap belong to engine/scan.py, which hands
    them out. A policy with its own numbers could disagree with the scan that
    actually ran."""
    assert policy.DEFAULT.scan_page_size == scan.SCAN_PAGE_SIZE
    assert policy.DEFAULT.scan_cap == scan.SCAN_CAP


def test_a_policy_is_frozen():
    """Nothing may edit the budgets half way through a run."""
    with pytest.raises(dataclasses.FrozenInstanceError):
        policy.DEFAULT.tool_calls = 4_000


def test_a_policy_carries_a_version():
    """docs/02: the policy is versioned, so a journal line can say which one
    judged the run."""
    assert policy.DEFAULT.version
    assert policy.DEFAULT.version == policy.VERSION


def test_d38_bumped_the_policy_version():
    """policy.py's own rule: a changed default bumps the version. D38 made
    it policy-3; M6 B.1's OCR limits made it policy-4 (tests/test_ocr.py)."""
    assert int(policy.VERSION.removeprefix("policy-")) >= 3


def test_a_changed_policy_keeps_the_other_numbers():
    relaxed = policy.changed(policy.DEFAULT, rename_enabled=True)

    assert relaxed.rename_enabled is True
    assert relaxed.tool_calls == policy.DEFAULT.tool_calls
    assert policy.DEFAULT.rename_enabled is False, "the default is not mutated"


# From the M4 brief, G11: "the cloud switch ... is off with no key set".


def test_the_cloud_switch_needs_a_key_as_well_as_a_flag():
    assert policy.DEFAULT.cloud_api_key == ""
    assert policy.cloud_allowed(policy.DEFAULT) is False


def test_the_flag_alone_opens_nothing():
    """A flag on its own could be turned on by a stale settings file or a typo
    in a test. The brief says the switch is off with no key set."""
    flagged = policy.changed(policy.DEFAULT, cloud_model_enabled=True)
    assert policy.cloud_allowed(flagged) is False


def test_the_key_alone_opens_nothing_either():
    keyed = policy.changed(policy.DEFAULT, cloud_api_key="sk-test")
    assert policy.cloud_allowed(keyed) is False


def test_both_together_open_it():
    paid = policy.changed(
        policy.DEFAULT, cloud_model_enabled=True, cloud_api_key="sk-test"
    )
    assert policy.cloud_allowed(paid) is True
