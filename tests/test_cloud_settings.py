"""M10, D75 and D79: the key store, the cloud settings and the API routes.

The key is DPAPI-encrypted on Windows and is never readable back through any
route, the store or the journal. Choosing another provider removes the key and
the consent, so one company's key is never sent to another.
"""

from __future__ import annotations

import sys
import time
from pathlib import Path

import pytest
from starlette.testclient import TestClient

from engine import cloud, graph, store
from engine.api import app as api_app, models
from test_api_runs import AUTH, BASE, PORT, TOKEN
from test_cloud_transport import FakeOpener, answer, http_error

KEY = "AIza-test-key-0123456789"


class FakeProtector:
    """Reversible and visibly not plaintext, for platforms without DPAPI."""

    def protect(self, data):
        return b"FAKE" + bytes(b ^ 0x5A for b in data)

    def unprotect(self, blob):
        assert blob.startswith(b"FAKE")
        return bytes(b ^ 0x5A for b in blob[4:])


@pytest.fixture
def keys(data_dir):
    return cloud.KeyStore(data_dir, protector=FakeProtector())


# The key store.


def test_a_saved_key_comes_back_and_is_not_stored_as_plaintext(keys, data_dir):
    keys.save("gemini", KEY)
    assert keys.load("gemini") == KEY
    assert KEY.encode() not in (data_dir / cloud.KEY_FILE).read_bytes()


def test_a_key_is_bound_to_its_provider(keys):
    keys.save("gemini", KEY)
    assert keys.load("groq") is None


def test_a_removed_key_is_gone(keys, data_dir):
    keys.save("gemini", KEY)
    keys.delete()
    assert keys.load("gemini") is None
    # Blanked, not deleted: nothing in the product deletes a file.
    assert (data_dir / cloud.KEY_FILE).read_bytes() == b""


def test_without_dpapi_no_key_is_stored(data_dir):
    keys = cloud.KeyStore(data_dir, protector=None)
    with pytest.raises(cloud.KeyUnavailable):
        keys.save("gemini", KEY)
    assert keys.load("gemini") is None
    assert list(data_dir.iterdir()) == []


@pytest.mark.parametrize("bad", ["", "short", "has space inside-1234", "x" * 301, "tab\tkey-12345"])
def test_a_malformed_key_is_refused(keys, bad):
    with pytest.raises(ValueError):
        keys.save("gemini", bad)


@pytest.mark.skipif(sys.platform != "win32", reason="DPAPI exists only on Windows")
def test_dpapi_round_trip_on_windows(data_dir):
    keys = cloud.KeyStore(data_dir)
    keys.save("gemini", KEY)
    assert keys.load("gemini") == KEY
    assert KEY.encode() not in (data_dir / cloud.KEY_FILE).read_bytes()


# The API.


def client_for(temp_area, data_dir, keys, opener):
    root = temp_area / "root"
    root.mkdir(exist_ok=True)
    settings = cloud.CloudSettings(data_dir, root, keys=keys, opener=opener)
    context = api_app.EngineContext(root=Path(root), data_dir=Path(data_dir),
                                    deps_factory=models.factory(None, cloud=settings),
                                    cloud=settings)
    return TestClient(api_app.create_app(context, token=TOKEN, port=PORT), base_url=BASE)


@pytest.fixture
def opener():
    return FakeOpener()


@pytest.fixture
def client(temp_area, data_dir, keys, opener):
    with client_for(temp_area, data_dir, keys, opener) as c:
        yield c


def choose(client, provider="gemini", model="gemini-flash", consent=True):
    return client.put("/cloud", headers=AUTH,
                      json={"provider": provider, "model": model, "consent": consent})


def test_every_cloud_route_needs_the_token(client):
    assert client.get("/cloud").status_code == 401
    assert client.put("/cloud", json={"provider": "gemini"}).status_code == 401
    assert client.put("/cloud/key", json={"key": KEY}).status_code == 401
    assert client.delete("/cloud/key").status_code == 401
    assert client.post("/cloud/models", json={}).status_code == 401


def test_the_cloud_is_off_by_default_and_lists_the_providers(client):
    now = client.get("/cloud", headers=AUTH).json()
    assert now["provider"] == "" and now["model"] == ""
    assert now["consent"] is False and now["key_set"] is False
    assert now["key_storage"] is True
    assert [p["id"] for p in now["providers"]] == [
        "gemini", "xai", "groq", "openrouter", "mistral", "openai"]
    assert set(now["providers"][0]) == {"id", "name", "company"}
    assert "cloud" in client.get("/settings", headers=AUTH).json()["modes"]


def test_a_key_can_be_set_and_removed_but_never_read(client, data_dir):
    assert choose(client).status_code == 200
    put = client.put("/cloud/key", headers=AUTH, json={"key": KEY})
    assert put.status_code == 200
    assert KEY not in put.text
    now = client.get("/cloud", headers=AUTH)
    assert now.json()["key_set"] is True
    assert KEY not in now.text
    assert KEY not in client.get("/settings", headers=AUTH).text
    for database in data_dir.glob("*.sqlite*"):
        assert KEY.encode() not in database.read_bytes()
    assert client.delete("/cloud/key", headers=AUTH).json()["key_set"] is False


def test_a_key_needs_a_provider_first(client):
    assert client.put("/cloud/key", headers=AUTH, json={"key": KEY}).status_code == 409


def test_choosing_another_provider_removes_the_key_and_the_consent(client):
    choose(client)
    client.put("/cloud/key", headers=AUTH, json={"key": KEY})
    choose(client, provider="groq", model="llama", consent=False)
    now = client.get("/cloud", headers=AUTH).json()
    assert now["provider"] == "groq"
    assert now["key_set"] is False and now["consent"] is False


@pytest.mark.parametrize("body", [
    {"provider": "acme"},
    {"provider": "gemini", "model": "bad name\n"},
    {"provider": "gemini", "consent": "yes"},
    {"provider": "gemini", "endpoint": "https://evil.example"},
])
def test_bad_choices_are_refused(client, body):
    assert client.put("/cloud", headers=AUTH, json=body).status_code == 400


def test_the_model_list_comes_from_the_provider(client, opener):
    choose(client)
    client.put("/cloud/key", headers=AUTH, json={"key": KEY})
    opener.replies.append({"data": [{"id": "gemini-flash"}, {"id": "gemini-pro"}]})
    got = client.post("/cloud/models", headers=AUTH, json={})
    assert got.status_code == 200
    assert got.json() == {"models": ["gemini-flash", "gemini-pro"]}


def test_a_refused_key_is_reported_in_the_apps_words(client, opener):
    choose(client)
    client.put("/cloud/key", headers=AUTH, json={"key": KEY})
    opener.replies.append(http_error(401))
    got = client.post("/cloud/models", headers=AUTH, json={})
    assert got.status_code == 502
    assert "the key was refused" in got.json()["error"]
    assert "secret provider text" not in got.text


def test_the_model_list_needs_a_key(client):
    choose(client)
    assert client.post("/cloud/models", headers=AUTH, json={}).status_code == 409


# The cloud mode.


@pytest.mark.parametrize("step, reason", [
    ("nothing", "no cloud provider is chosen"),
    ("provider", "no key"),
    ("key", "warning"),
])
def test_a_cloud_run_without_everything_in_place_is_rule_only(temp_area, data_dir, keys, step,
                                                              reason):
    settings = cloud.CloudSettings(data_dir, temp_area, keys=keys, opener=FakeOpener())
    conn = store.connect(data_dir)
    try:
        if step in ("provider", "key"):
            settings.choose(conn, "gemini", "gemini-flash", consent=False)
        if step == "key":
            settings.set_key(conn, KEY)
    finally:
        conn.close()
    prepared = models.factory(None, cloud=settings)("cloud")
    assert isinstance(prepared.deps.classifier, graph.RulesClassifier)
    assert reason in prepared.deps.classifier.reason


def test_a_cloud_run_with_everything_in_place_asks_that_provider(temp_area, data_dir, keys):
    settings = cloud.CloudSettings(data_dir, temp_area, keys=keys, opener=FakeOpener())
    conn = store.connect(data_dir)
    try:
        settings.choose(conn, "gemini", "gemini-flash", consent=True)
        settings.set_key(conn, KEY)
    finally:
        conn.close()
    prepared = models.factory(None, cloud=settings)("cloud")
    classifier = prepared.deps.classifier
    assert isinstance(classifier, graph.BatchClassifier)
    assert classifier.endpoint == cloud.cloud_providers.PROVIDERS["gemini"].chat_url
    assert classifier.name == "gemini:gemini-flash"
    policy_ = prepared.deps.policy
    assert policy_.cloud_provider == "gemini"
    assert policy_.mask_previews is True
    assert KEY not in repr(policy_)
