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


def test_the_token_budget_is_a_positive_number():
    """G3 asks for a token budget per run without naming it. See the module
    docstring in engine/policy.py for where this number comes from."""
    assert policy.DEFAULT.tokens > 0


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
