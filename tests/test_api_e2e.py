"""M7 acceptance: the end-to-end API run gives the same scorecard as the eval
runner, with the mock model, on both seeds (docs/05; the M7 brief's tests).

For each seed, the same fixture is built twice. One copy is run by
`evals.cli model --mock` then `undo`; the other entirely over HTTP with the
same good mock: start, events, plan, approve (and G7's second confirmation
if asked), apply, undo. Both are then scored by the same `score` command, and
the two scorecards must be the same, line for line. The API run's journal
chain is intact, and its event stream covers every entry and names no file.
"""

from __future__ import annotations

import contextlib
import io
import json
import tempfile
import time
from pathlib import Path

import pytest
from starlette.testclient import TestClient

from engine import graph, journal, store
from engine.api import app as api_app
from evals import cli, mock_models
from evals.answer_key import answer_key_path_for
from evals.spec import DEFAULT_SEED

SECOND_SEED = 20261031
PORT = 8125
BASE = f"http://127.0.0.1:{PORT}"
TOKEN = "e" * 43
AUTH = {"Authorization": f"Bearer {TOKEN}"}
CLI_RUN = "run-cli"


def good_mock_deps(mode):
    classifier = graph.ToolLoopClassifier(
        lambda conn, run_id, root_: mock_models.good_mock(conn, run_id, root_),
        name="good-mock",
    )
    return graph.Deps(classifier=classifier)


def scorecard(root, data, run_id, plan_id):
    out = io.StringIO()
    with contextlib.redirect_stdout(out):
        code = cli.main(["score", "--key", str(answer_key_path_for(root)), "--mode", "model",
                         "--data", str(data), "--root", str(root),
                         "--run", run_id, "--plan", plan_id])
    return code, out.getvalue()


def wait_for(client, condition, timeout=600):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        now = client.get("/history", headers=AUTH).json()["current"]
        if now is not None and condition(now):
            return now
        time.sleep(0.1)
    raise AssertionError("timed out")


def by_cli(area, seed):
    root, data = area / "cli", area / "cli-data"
    assert cli.main(["build", "--out", str(root), "--seed", str(seed)]) == 0
    with contextlib.redirect_stdout(io.StringIO()):
        assert cli.main(["model", "--mock", "--data", str(data), "--root", str(root),
                         "--run", CLI_RUN]) == 0
        assert cli.main(["undo", "--data", str(data), "--root", str(root),
                         "--run", CLI_RUN]) == 0
    return scorecard(root, data, CLI_RUN, f"{CLI_RUN}-plan")


def by_api(area, seed):
    root, data = area / "api", area / "api-data"
    assert cli.main(["build", "--out", str(root), "--seed", str(seed)]) == 0
    context = api_app.EngineContext(root=root, data_dir=data, deps_factory=good_mock_deps)
    found = {}
    with TestClient(api_app.create_app(context, token=TOKEN, port=PORT), base_url=BASE) as c:
        run_id = c.post("/start", headers=AUTH, json={}).json()["run_id"]
        wait_for(c, lambda now: now["waiting_for"] == graph.WAITING_APPROVAL)
        plan = c.get("/plan", headers=AUTH).json()
        found["names"] = [line["untrusted_name"] for line in plan["lines"]]
        body = {"plan_id": plan["plan_id"], "digest": plan["digest"]}
        assert c.post("/approve", headers=AUTH, json=body).status_code == 202
        now = wait_for(c, lambda now: now["state"] != "working")
        if now["waiting_for"] == graph.WAITING_G7:
            c.post("/approve", headers=AUTH, json={**body, "second_confirmation": True})
        now = wait_for(c, lambda now: now["state"] == "finished")
        found["status"] = now["status"]
        with c.stream("GET", "/events", headers=AUTH) as response:
            found["events"] = "".join(response.iter_text())
        assert c.post("/undo", headers=AUTH, json={"run_id": run_id}).status_code == 202
        wait_for(c, lambda now: now["state"] == "finished" and now["task"] == "undo")
    conn = store.connect(data)
    try:
        found["entries"] = journal.entries(conn, run_id)
        found["problems"] = journal.verify_chain(conn, run_id)
    finally:
        conn.close()
    found["score"] = scorecard(root, data, run_id, plan["plan_id"])
    return found


@pytest.fixture(scope="module", params=[DEFAULT_SEED, SECOND_SEED],
                ids=["seed1729", "seed20261031"])
def both(request):
    from tests.conftest import remove_tree

    area = Path(tempfile.mkdtemp(prefix="dte"))
    try:
        return by_cli(area, request.param), by_api(area, request.param)
    finally:
        remove_tree(area)


def test_the_api_run_applied_the_plan(both):
    _, api = both
    assert api["status"] == graph.APPLIED


TITLE = "Downloads Triage Agent - eval scorecard"


def card(text):
    """The scorecard from its title down, without the line that says when it
    was scored. The lines above the title name each copy's own folders."""
    lines = text.splitlines()
    return [line for line in lines[lines.index(TITLE):]
            if not line.strip().startswith("time :")]


def test_the_api_scorecard_is_the_eval_runners_line_for_line(both):
    (cli_code, cli_card), api = both
    api_code, api_card = api["score"]
    assert len(card(cli_card)) > 10
    assert card(api_card) == card(cli_card)
    assert (api_code, cli_code) == (0, 0)
    applied = [line for line in api_card.splitlines() if line.startswith("applied   :")]
    assert applied == [line for line in cli_card.splitlines() if line.startswith("applied   :")]
    assert applied and applied[0].endswith("undo completed")


def test_the_api_runs_journal_chain_is_intact(both):
    _, api = both
    assert api["problems"] == []


def test_the_event_stream_covered_the_run_and_named_no_file(both):
    _, api = both
    sent = [json.loads(line[len("data: "):]) for line in api["events"].splitlines()
            if line.startswith("data: ")]
    numbers = [event["entry_no"] for event in sent if "entry_no" in event]
    applied = [entry["entry_no"] for entry in api["entries"]
               if entry["entry_no"] <= max(numbers)]
    assert numbers == applied, "every entry up to the end of the run, once, in order"
    for name in api["names"]:
        assert name not in api["events"]
