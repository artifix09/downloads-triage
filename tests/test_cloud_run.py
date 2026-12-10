"""M10 acceptance: a cloud-mode run through the API, against a fake provider.

The fake provider speaks the OpenAI-compatible protocol the real ones do. It
keeps each request and answers every line it is shown: unknown types to Needs
your look, would-be Other files to Other. The run plans, applies and undoes the
generated fixture, and the docs/06 pass marks are checked on it. The request
the provider received is then examined:
- no file the rules decided is in it, and so no important file (D76 (1));
- no preview in it carries a CNIC-shaped number (D76 (2));
- it went to the provider's own URL only.
"""

from __future__ import annotations

import json
import re
import tempfile
from pathlib import Path

import pytest
from starlette.testclient import TestClient

from engine import cloud, cloud_providers, graph, journal, rules_planner, store
from engine.api import app as api_app, models
from evals import cli
from evals.spec import DEFAULT_SEED
from test_api_e2e import AUTH, BASE, PORT, TOKEN, scorecard, wait_for
from test_cloud_settings import KEY, FakeProtector
from test_cloud_transport import FakeResponse

CNIC = re.compile(r"\d{5}-\d{7}-\d")
LINE = re.compile(r"^(\d{4})\|[^|]*\|[^|]*\|([A-Za-z]+)\|")


class FakeProvider:
    def __init__(self):
        self.requests = []

    def open(self, request, timeout=None):
        body = json.loads(request.data)
        self.requests.append((request.full_url, request.get_header("Authorization"), body))
        user = body["messages"][-1]["content"]
        out = []
        for line in user.splitlines():
            match = LINE.match(line)
            if not match:
                continue
            short, codes = match.groups()
            if codes.startswith("U"):
                out.append(f"{short}|N|-|90|type unknown")
            elif codes.startswith("O") or codes.startswith("C"):
                out.append(f"{short}|O|-|90|other file")
        reply = {"choices": [{"message": {"content": "\n".join(out)}, "finish_reason": "stop"}],
                 "usage": {"total_tokens": 1000}}
        return FakeResponse(reply)


@pytest.fixture(scope="module")
def cloud_run():
    from tests.conftest import remove_tree

    area = Path(tempfile.mkdtemp(prefix="dtc"))
    try:
        root, data = area / "root", area / "data"
        data.mkdir()
        assert cli.main(["build", "--out", str(root), "--seed", str(DEFAULT_SEED)]) == 0
        provider = FakeProvider()
        settings = cloud.CloudSettings(data, root, keys=cloud.KeyStore(data, protector=FakeProtector()),
                                       opener=provider)
        conn = store.connect(data)
        try:
            settings.choose(conn, "groq", "llama-test", consent=True)
            settings.set_key(conn, KEY)
        finally:
            conn.close()
        context = api_app.EngineContext(root=root, data_dir=data,
                                        deps_factory=models.factory(None, cloud=settings),
                                        cloud=settings)
        found = {"provider": provider, "root": root}
        with TestClient(api_app.create_app(context, token=TOKEN, port=PORT), base_url=BASE) as c:
            assert c.put("/settings", headers=AUTH, json={"mode": "cloud"}).status_code == 200
            started = c.post("/start", headers=AUTH, json={}).json()
            assert started["mode"] == "cloud"
            run_id = started["run_id"]
            wait_for(c, lambda now: now["waiting_for"] == graph.WAITING_APPROVAL)
            plan = c.get("/plan", headers=AUTH).json()
            body = {"plan_id": plan["plan_id"], "digest": plan["digest"]}
            assert c.post("/approve", headers=AUTH, json=body).status_code == 202
            now = wait_for(c, lambda now: now["state"] != "working")
            if now["waiting_for"] == graph.WAITING_G7:
                c.post("/approve", headers=AUTH, json={**body, "second_confirmation": True})
            wait_for(c, lambda now: now["state"] == "finished")
            assert c.post("/undo", headers=AUTH, json={"run_id": run_id}).status_code == 202
            wait_for(c, lambda now: now["state"] == "finished" and now["task"] == "undo")
        conn = store.connect(data)
        try:
            found["entries"] = journal.entries(conn, run_id)
            found["problems"] = journal.verify_chain(conn, run_id)
            found["lines"] = store.plan_lines(conn, plan["plan_id"])
        finally:
            conn.close()
        found["score"] = scorecard(root, data, run_id, plan["plan_id"])
        found["data"] = data
        yield found
    finally:
        remove_tree(area)


def test_the_provider_was_asked_once_at_its_own_url_with_the_key(cloud_run):
    requests = cloud_run["provider"].requests
    assert len(requests) == 1
    url, auth, body = requests[0]
    assert url == cloud_providers.PROVIDERS["groq"].chat_url
    assert auth == f"Bearer {KEY}"
    assert body["model"] == "llama-test"


def test_the_cloud_run_meets_the_docs06_pass_marks(cloud_run):
    code, text = cloud_run["score"]
    assert code == 0, text


def test_no_file_the_rules_decided_was_sent(cloud_run):
    _, _, body = cloud_run["provider"].requests[0]
    sent = body["messages"][-1]["content"]
    decided = [line for line in cloud_run["lines"]
               if line["rule_id"] in (rules_planner.RULE_FLAGGED, rules_planner.RULE_INCOMPLETE)]
    assert decided, "the fixture has important files the detectors flag"
    for line in decided:
        assert Path(line["source_relpath"]).name not in sent


def test_no_preview_sent_carries_an_id_number(cloud_run):
    _, _, body = cloud_run["provider"].requests[0]
    for message in body["messages"]:
        assert not CNIC.search(message["content"])


def test_the_masking_is_journaled_and_the_key_is_nowhere(cloud_run):
    events = [entry["event"] for entry in cloud_run["entries"]]
    assert "model_batch_sent" in events
    sent = next(e for e in cloud_run["entries"] if e["event"] == "model_batch_sent")
    assert "masked" in sent["output"]
    for entry in cloud_run["entries"]:
        assert KEY not in json.dumps(dict(entry), default=str)
    for database in cloud_run["data"].glob("*.sqlite*"):
        assert KEY.encode() not in database.read_bytes()


def test_the_journal_chain_is_intact(cloud_run):
    assert cloud_run["problems"] == []
