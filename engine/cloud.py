"""The cloud model (M10, D75 to D79): the transport, the model list, the key
store and the person's choice.

**The transport** (D78) speaks the OpenAI-compatible chat completions protocol
that every provider on the fixed list offers, through the standard library's
urllib, so M10 adds no dependency. A `CloudModel` is a model callable for
`engine.gateway.ask`, exactly as `OllamaModel` is, so G11 and G3 stand in front
of and behind every call. It goes only to the provider's own URL. It uses no
proxy, follows no redirect and verifies TLS (urllib's default). It never
relays a provider's error text: that is untrusted, and it can echo the key. The
person sees the app's own words.

**The key** (D79) is stored encrypted with Windows DPAPI, for the current user,
in one file beside the store, bound to its provider. It is never in SQLite, the
settings, the journal, a response or an exception. Where DPAPI does not exist,
no key is stored and the cloud stays off.

**The choice** (D75) is three settings: the provider, the model and the
consent, which names the provider the person accepted the warning for.
Choosing another provider removes the key and the consent, so one company's
key is never sent to another, and the warning is accepted again for the new
company.
"""

from __future__ import annotations

import ctypes
import json
import re
import sys
import urllib.error
import urllib.request
from pathlib import Path

from engine import cloud_providers, gateway, paths, store

MAX_TOKENS = 1024
MAX_MODELS = 200
TIMEOUT_SECONDS = 120
LIST_TIMEOUT_SECONDS = 20
KEY_FILE = "cloud-key.bin"

MODEL_NAME = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._:/@+-]{0,99}$")
API_KEY = re.compile(r"^[\x21-\x7e]{12,300}$")

REFUSED = "the key was refused; check it, or make a new one on the provider's site"
LIMIT = "the provider's free limit was reached; try again later, or use the local model"
NO_ANSWER = "the provider did not answer properly; try again later"
UNREACHABLE = "the provider could not be reached; check the internet connection"
UNREADABLE = "the provider's answer could not be read"
# Every sentence a CloudError may carry; D80 shows only these to the person.
WORDS = frozenset({REFUSED, LIMIT, NO_ANSWER, UNREACHABLE, UNREADABLE})


class CloudError(Exception):
    """A cloud call failed. The message is the app's own words, nothing else."""


class KeyUnavailable(Exception):
    """Keys cannot be stored safely on this platform (D79)."""


def _provider(provider_id):
    provider = cloud_providers.PROVIDERS.get(provider_id)
    if provider is None:
        raise ValueError("not a provider on the list")
    return provider


def valid_model_name(name):
    return isinstance(name, str) and bool(MODEL_NAME.match(name))


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        raise urllib.error.HTTPError(req.full_url, code, "redirect refused", headers, fp)


def opener():
    """No proxy, whatever the environment says, and no redirect (D78)."""
    return urllib.request.build_opener(urllib.request.ProxyHandler({}), _NoRedirect())


def _words_for(error):
    if isinstance(error, urllib.error.HTTPError):
        if error.code in (401, 403):
            return REFUSED
        if error.code in (402, 413, 429):
            return LIMIT
        return NO_ANSWER
    return UNREACHABLE


def _send(the_opener, request, timeout):
    """The parsed JSON answer, or a CloudError in the app's own words."""
    try:
        with the_opener.open(request, timeout=timeout) as response:
            raw = response.read()
    except (urllib.error.URLError, OSError, ValueError) as error:
        # `from None`: the provider's text and anything it echoed stay out.
        raise CloudError(_words_for(error)) from None
    try:
        return json.loads(raw)
    except (ValueError, UnicodeDecodeError):
        raise CloudError(UNREADABLE) from None


def _request(url, key, body=None):
    data = None if body is None else json.dumps(body).encode("utf-8")
    request = urllib.request.Request(url, data=data, method="GET" if body is None else "POST")
    request.add_header("Authorization", f"Bearer {key}")
    request.add_header("Accept", "application/json")
    if body is not None:
        request.add_header("Content-Type", "application/json")
    return request


class CloudModel:
    """A model callable for the gateway, backed by one cloud provider."""

    def __init__(self, provider_id, model, key, *, opener=None, timeout=None,
                 max_tokens=MAX_TOKENS):
        provider = _provider(provider_id)
        if not valid_model_name(model):
            raise ValueError("not a model name")
        self.provider = provider.id
        self.model = model
        self.endpoint = provider.chat_url
        self.timeout = timeout
        self.max_tokens = max_tokens
        self._key = key
        self._opener = opener

    def __repr__(self):
        return f"CloudModel({self.provider!r}, {self.model!r})"

    def __call__(self, messages):
        body = {"model": self.model, "messages": messages, "temperature": 0,
                "max_tokens": self.max_tokens}
        answer = _send(self._opener or opener(), _request(self.endpoint, self._key, body),
                       self.timeout or TIMEOUT_SECONDS)
        try:
            choice = answer["choices"][0]
            text = choice["message"].get("content") or ""
            finish = choice.get("finish_reason")
        except (KeyError, IndexError, TypeError, AttributeError):
            raise CloudError(UNREADABLE) from None
        if not isinstance(text, str):
            raise CloudError(UNREADABLE)
        usage = answer.get("usage") if isinstance(answer, dict) else None
        total = usage.get("total_tokens", 0) if isinstance(usage, dict) else 0
        total = total if isinstance(total, int) and not isinstance(total, bool) else 0
        return gateway.Reply(text=text, usage=total, done=finish != "length")


def list_models(provider_id, key, *, opener=None):
    """The provider's own model ids, checked, sorted and capped. Nothing about
    the person's files is sent for this."""
    provider = _provider(provider_id)
    answer = _send(opener or globals()["opener"](), _request(provider.models_url, key),
                   LIST_TIMEOUT_SECONDS)
    items = answer.get("data") if isinstance(answer, dict) else None
    if not isinstance(items, list):
        raise CloudError(UNREADABLE)
    ids = {item.get("id") for item in items if isinstance(item, dict)}
    return sorted(i for i in ids if valid_model_name(i))[:MAX_MODELS]


# D79: the key store.


class _Blob(ctypes.Structure):
    _fields_ = [("cbData", ctypes.c_uint32), ("pbData", ctypes.POINTER(ctypes.c_char))]


class DpapiProtector:
    """Windows DPAPI for the current user: only this Windows account can read it."""

    ENTROPY = b"Downloads Triage cloud key"
    UI_FORBIDDEN = 0x1

    def _call(self, function, data):
        from ctypes import wintypes

        crypt32 = ctypes.WinDLL("crypt32", use_last_error=True)
        kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
        kernel32.LocalFree.argtypes = [ctypes.c_void_p]
        kernel32.LocalFree.restype = ctypes.c_void_p
        def blob(raw):
            buffer = ctypes.create_string_buffer(raw, len(raw))
            return _Blob(len(raw), ctypes.cast(buffer, ctypes.POINTER(ctypes.c_char))), buffer
        source, keep1 = blob(data)
        entropy, keep2 = blob(self.ENTROPY)
        out = _Blob()
        fn = getattr(crypt32, function)
        if function == "CryptProtectData":
            fn.argtypes = [ctypes.POINTER(_Blob), wintypes.LPCWSTR, ctypes.POINTER(_Blob),
                           ctypes.c_void_p, ctypes.c_void_p, wintypes.DWORD,
                           ctypes.POINTER(_Blob)]
            ok = fn(ctypes.byref(source), "Downloads Triage", ctypes.byref(entropy), None, None,
                    self.UI_FORBIDDEN, ctypes.byref(out))
        else:
            fn.argtypes = [ctypes.POINTER(_Blob), ctypes.c_void_p, ctypes.POINTER(_Blob),
                           ctypes.c_void_p, ctypes.c_void_p, wintypes.DWORD,
                           ctypes.POINTER(_Blob)]
            ok = fn(ctypes.byref(source), None, ctypes.byref(entropy), None, None,
                    self.UI_FORBIDDEN, ctypes.byref(out))
        del keep1, keep2
        if not ok:
            raise OSError(ctypes.get_last_error(), f"{function} failed")
        try:
            return ctypes.string_at(out.pbData, out.cbData)
        finally:
            kernel32.LocalFree(ctypes.cast(out.pbData, ctypes.c_void_p))

    def protect(self, data):
        return self._call("CryptProtectData", data)

    def unprotect(self, blob):
        return self._call("CryptUnprotectData", blob)


def default_protector():
    return DpapiProtector() if sys.platform == "win32" else None


_DEFAULT = object()


class KeyStore:
    """One key, bound to one provider, protected at rest."""

    def __init__(self, data_dir, *, protector=_DEFAULT):
        self.path = Path(data_dir) / KEY_FILE
        self.protector = default_protector() if protector is _DEFAULT else protector

    @property
    def available(self):
        return self.protector is not None

    def save(self, provider_id, key):
        _provider(provider_id)
        if not isinstance(key, str) or not API_KEY.match(key):
            raise ValueError("a key is 12 to 300 printable characters, with no spaces")
        if self.protector is None:
            raise KeyUnavailable("keys are stored only where Windows can protect them")
        blob = self.protector.protect(f"{provider_id}\n{key}".encode("utf-8"))
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.path.write_bytes(blob)

    def load(self, provider_id):
        if self.protector is None or not self.path.is_file():
            return None
        blob = self.path.read_bytes()
        if not blob:
            return None
        try:
            plain = self.protector.unprotect(blob).decode("utf-8")
        except (OSError, ValueError):
            return None
        owner, _, key = plain.partition("\n")
        return key if owner == provider_id and API_KEY.match(key) else None

    def delete(self):
        """Forget the key. The file is blanked, never deleted: nothing in the
        product deletes a file (tests/test_write_boundary.py)."""
        if self.path.is_file():
            self.path.write_bytes(b"")


# D75: the person's choice.


class NeedsKey(Exception):
    """A key was asked for before there is a provider, or none is set."""


class CloudSettings:
    """The provider, the model, the consent and the key for one Downloads folder."""

    def __init__(self, data_dir, root, *, keys=None, opener=None):
        self.data_dir = Path(data_dir)
        # Keyed like every other setting: on the root's real location.
        self.root = paths.resolve_real(Path(root))
        self.keys = keys if keys is not None else KeyStore(data_dir)
        self.opener = opener

    def _read(self, conn):
        provider = store.get_setting(conn, self.root, "cloud_provider")
        model = store.get_setting(conn, self.root, "cloud_model")
        consent = store.get_setting(conn, self.root, "cloud_consent")
        return provider, model, bool(provider) and consent == provider

    def get(self, conn):
        provider, model, consent = self._read(conn)
        return {
            "provider": provider,
            "model": model,
            "consent": consent,
            "key_set": bool(provider) and self.keys.load(provider) is not None,
            "key_storage": self.keys.available,
            "providers": [{"id": p.id, "name": p.name, "company": p.company}
                          for p in cloud_providers.PROVIDERS.values()],
        }

    def choose(self, conn, provider_id, model="", consent=False):
        _provider(provider_id)
        if model and not valid_model_name(model):
            raise ValueError("not a model name")
        before, _, _ = self._read(conn)
        if before != provider_id:
            self.keys.delete()
        store.set_setting(conn, self.root, "cloud_provider", provider_id)
        store.set_setting(conn, self.root, "cloud_model", model)
        store.set_setting(conn, self.root, "cloud_consent", provider_id if consent else "")

    def set_key(self, conn, key):
        provider, _, _ = self._read(conn)
        if not provider:
            raise NeedsKey("choose a provider first")
        self.keys.save(provider, key)

    def remove_key(self):
        self.keys.delete()

    def models(self, conn):
        """A call that fetches the provider's model list. The settings are read
        now, on the caller's connection; the call itself touches no store, so
        it can run on another thread."""
        provider, _, _ = self._read(conn)
        key = self.keys.load(provider) if provider else None
        if key is None:
            raise NeedsKey("enter a key first")
        return lambda: list_models(provider, key, opener=self.opener)

    def prepared(self):
        """(CloudModel, None) when everything is in place, else (None, reason)."""
        conn = store.connect(self.data_dir)
        try:
            provider, model, consent = self._read(conn)
        finally:
            conn.close()
        if not provider:
            return None, "no cloud provider is chosen in Settings; rule-only mode"
        name = cloud_providers.PROVIDERS[provider].name
        key = self.keys.load(provider)
        if key is None:
            return None, f"no key is set for {name}; rule-only mode"
        if not model:
            return None, f"no {name} model is chosen in Settings; rule-only mode"
        if not consent:
            return None, (f"the warning about sending previews to {name} has not been"
                          " accepted; rule-only mode")
        return CloudModel(provider, model, key, opener=self.opener), None
