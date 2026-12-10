"""M10, D78: the cloud transport and the model list.

Every request goes to the provider's own URL with the key in the header only.
There is no proxy and no redirect. A provider's error text is never relayed,
and the key is never in an exception, a repr or the request's URL.
"""

from __future__ import annotations

import io
import json
import urllib.error
import urllib.request

import pytest

from engine import cloud, cloud_providers

KEY = "sk-test-0123456789abcdef"


class FakeResponse(io.BytesIO):
    def __init__(self, body, status=200):
        super().__init__(json.dumps(body).encode() if not isinstance(body, bytes) else body)
        self.status = status

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.close()


class FakeOpener:
    """Answers each request with the next canned reply, and keeps the requests."""

    def __init__(self, *replies):
        self.replies = list(replies)
        self.requests = []

    def open(self, request, timeout=None):
        self.requests.append((request, timeout))
        reply = self.replies.pop(0)
        if isinstance(reply, Exception):
            raise reply
        return FakeResponse(reply)


def answer(content, finish="stop", total=321):
    return {"choices": [{"message": {"role": "assistant", "content": content},
                         "finish_reason": finish}],
            "usage": {"prompt_tokens": 300, "completion_tokens": 21, "total_tokens": total}}


def http_error(code, body=b'{"error": "secret provider text sk-other"}'):
    return urllib.error.HTTPError("https://x", code, "msg", {}, io.BytesIO(body))


MESSAGES = [{"role": "system", "content": "sys"}, {"role": "user", "content": "0001|pdf|S|D|x"}]


def test_a_request_goes_to_the_providers_chat_url_with_the_key_in_the_header_only():
    opener = FakeOpener(answer("0001|I|Finance|90|bank letter"))
    model = cloud.CloudModel("groq", "llama-x", KEY, opener=opener)
    reply = model(MESSAGES)

    request, _ = opener.requests[0]
    assert request.full_url == cloud_providers.PROVIDERS["groq"].chat_url
    assert request.get_method() == "POST"
    assert request.get_header("Authorization") == f"Bearer {KEY}"
    assert KEY not in request.full_url
    body = json.loads(request.data)
    assert body == {"model": "llama-x", "messages": MESSAGES, "temperature": 0,
                    "max_tokens": cloud.MAX_TOKENS}
    assert reply.text == "0001|I|Finance|90|bank letter"
    assert reply.usage == 321
    assert reply.done is True


def test_an_answer_cut_at_the_cap_is_not_done():
    model = cloud.CloudModel("groq", "m", KEY, opener=FakeOpener(answer("0001|I|", "length")))
    assert model(MESSAGES).done is False


def test_the_model_reports_its_endpoint_and_hides_the_key():
    model = cloud.CloudModel("gemini", "m", KEY, opener=FakeOpener())
    assert model.endpoint == cloud_providers.PROVIDERS["gemini"].chat_url
    assert KEY not in repr(model)
    assert KEY not in str(vars(model).get("endpoint"))


@pytest.mark.parametrize("failure, words", [
    (http_error(401), "the key was refused"),
    (http_error(403), "the key was refused"),
    (http_error(429), "free limit"),
    (http_error(413), "free limit"),
    (http_error(500), "did not answer"),
    (urllib.error.URLError("dns"), "could not be reached"),
])
def test_failures_are_told_in_the_apps_own_words(failure, words):
    model = cloud.CloudModel("groq", "m", KEY, opener=FakeOpener(failure))
    with pytest.raises(cloud.CloudError) as raised:
        model(MESSAGES)
    message = str(raised.value)
    assert words in message
    assert KEY not in message
    assert "secret provider text" not in message
    assert raised.value.__cause__ is None or KEY not in str(raised.value.__cause__)


def test_an_unreadable_answer_is_an_error_not_a_crash():
    model = cloud.CloudModel("groq", "m", KEY, opener=FakeOpener(b"<html>nope</html>"))
    with pytest.raises(cloud.CloudError, match="could not be read"):
        model(MESSAGES)


def test_an_unknown_provider_or_a_bad_model_name_is_refused():
    with pytest.raises(ValueError):
        cloud.CloudModel("acme", "m", KEY)
    with pytest.raises(ValueError):
        cloud.CloudModel("groq", "bad name\n", KEY)


def test_the_real_opener_uses_no_proxy_and_follows_no_redirect(monkeypatch):
    monkeypatch.setenv("HTTPS_PROXY", "http://proxy.example:8080")
    opener = cloud.opener()
    # An empty ProxyHandler has no methods, so urllib leaves it out of the
    # list; what matters is that the default one, which reads HTTPS_PROXY,
    # is not there either.
    proxies = [h for h in opener.handlers if isinstance(h, urllib.request.ProxyHandler)]
    assert all(h.proxies == {} for h in proxies)
    assert not any(hasattr(h, "https_open") and isinstance(h, urllib.request.ProxyHandler)
                   for h in opener.handlers)
    redirects = [h for h in opener.handlers
                 if isinstance(h, urllib.request.HTTPRedirectHandler)]
    assert redirects
    with pytest.raises(urllib.error.HTTPError):
        redirects[0].redirect_request(
            urllib.request.Request("https://api.groq.com/x"), None, 302, "Found", {},
            "https://evil.example/x")


def test_the_model_list_is_fetched_from_the_providers_own_url():
    opener = FakeOpener({"data": [{"id": "b-model"}, {"id": "a-model"},
                                  {"id": "bad name\n"}, {"id": 7}, {}]})
    found = cloud.list_models("openrouter", KEY, opener=opener)
    request, _ = opener.requests[0]
    assert request.full_url == cloud_providers.PROVIDERS["openrouter"].models_url
    assert request.get_method() == "GET"
    assert request.get_header("Authorization") == f"Bearer {KEY}"
    assert found == ["a-model", "b-model"]


def test_the_model_list_is_capped():
    opener = FakeOpener({"data": [{"id": f"m{i:04d}"} for i in range(500)]})
    assert len(cloud.list_models("groq", KEY, opener=opener)) == cloud.MAX_MODELS


def test_a_refused_key_on_the_model_list_says_so():
    with pytest.raises(cloud.CloudError, match="the key was refused"):
        cloud.list_models("groq", KEY, opener=FakeOpener(http_error(401)))
