"""M10, D76 and D77: G11 with the cloud on, and the preview masking.

D77: with the cloud allowed, a destination must be https and its host the
chosen provider's own, compared whole. Before M10 any host passed once the
switch was on.

D76: every preview sent to a cloud model has its long digit runs and email
addresses masked.
"""

from __future__ import annotations

import pytest

from engine import cloud_providers, policy, redact
from engine.guards import g11


def cloud_on(provider="gemini"):
    return policy.changed(policy.DEFAULT, cloud_model_enabled=True,
                          cloud_api_key="stored", cloud_provider=provider)


GEMINI = cloud_providers.PROVIDERS["gemini"]


def test_the_fixed_list_is_six_providers_each_on_one_https_host():
    assert set(cloud_providers.PROVIDERS) == {
        "gemini", "xai", "groq", "openrouter", "mistral", "openai"}
    for provider in cloud_providers.PROVIDERS.values():
        assert provider.chat_url.startswith(f"https://{provider.host}/")
        assert provider.chat_url.endswith("/chat/completions")
        assert provider.models_url.startswith(f"https://{provider.host}/")


def test_the_cloud_is_off_by_default():
    assert g11.check_destination(GEMINI.chat_url) is not None
    assert policy.DEFAULT.cloud_provider == ""
    assert policy.DEFAULT.mask_previews is False


def test_the_chosen_providers_own_host_is_allowed():
    assert g11.check_destination(GEMINI.chat_url, policy_=cloud_on()) is None


@pytest.mark.parametrize("destination", [
    "https://api.example.com/v1/chat/completions",
    "https://api.x.ai/v1/chat/completions",              # another provider's host
    "https://generativelanguage.googleapis.com.evil.com/v1",
    "https://evil.com/generativelanguage.googleapis.com",
    "http://generativelanguage.googleapis.com/v1beta/openai/chat/completions",
])
def test_every_other_destination_is_refused_even_with_the_cloud_on(destination):
    assert g11.check_destination(destination, policy_=cloud_on()) is not None


def test_an_unknown_provider_opens_nothing():
    assert g11.check_destination(GEMINI.chat_url, policy_=cloud_on("acme")) is not None


def test_loopback_still_passes_with_the_cloud_on():
    assert g11.check_destination("http://127.0.0.1:11434", policy_=cloud_on()) is None


def test_the_switch_without_a_key_opens_nothing():
    flagged = policy.changed(policy.DEFAULT, cloud_model_enabled=True, cloud_provider="gemini")
    assert g11.check_destination(GEMINI.chat_url, policy_=flagged) is not None


# D76: masking.


@pytest.mark.parametrize("text, hidden", [
    ("CNIC 35202-1234567-1 issued", "35202-1234567-1"),
    ("call +92 300 1234567 today", "300 1234567"),
    ("IBAN PK36SCBL0000001123456702", "0000001123456702"),
    ("account no 0123 4567 8901", "0123 4567 8901"),
    ("write to ayesha.khan@example.com", "ayesha.khan@example.com"),
    ("passport AB1234567", "1234567"),
])
def test_numbers_and_addresses_are_masked(text, hidden):
    masked, count = redact.mask(text)
    assert hidden not in masked
    assert count >= 1


@pytest.mark.parametrize("text", [
    "Invoice for March 2024, page 12 of 30",
    "Semester fee challan, Fall 2026",
    "",
])
def test_ordinary_words_and_short_numbers_stay(text):
    assert redact.mask(text) == (text, 0)


def test_masking_never_lengthens_a_preview():
    text = "12345 " * 100
    masked, _ = redact.mask(text)
    assert len(masked) <= len(text)
