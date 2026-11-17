"""D43 and D44 (2026-11-18, from the architect).

D43: the batch answer uses short keys and a short reason, each line
{"i": short id, "c": category code, "s": sub-folder or "", "p": confidence,
"r": reason of 8 words or fewer}, under classify-v3. The harness maps the
codes back to full categories and stores "r" as the model's claim.

D44: D34's fixed order puts D31(b) files first, then D31(a) documents. A (b)
line has no preview. The cap keeps cutting from the end of the (a) list, and
the report still says how many were left out. If any hidden-important file is
cut, the run stops before the model call and asks the architect.
"""

from __future__ import annotations

import json
import os
import time
from pathlib import Path

import pytest

from engine import classify, flagging, graph, journal, model_batch, prompts, rules_planner, scan, store
from engine.guards import g8
from graphkit import FakeBatchModel, deps, events, ids_in_payload, plan_by_name, small_root

RUN = "run-d43"
OLD = 30 * 24 * 60 * 60


@pytest.fixture
def conn(data_dir):
    connection = store.connect(data_dir)
    try:
        yield connection
    finally:
        connection.close()


@pytest.fixture
def root(temp_area):
    path = temp_area / "root"
    path.mkdir()
    return path


def write(root, name, payload):
    path = Path(root) / name
    path.write_bytes(payload)
    when = time.time() - OLD
    os.utime(path, (when, when))
    return path


def planned(conn, root):
    store.create_run(conn, RUN, root)
    scan.scan(conn, RUN, root)
    flagging.flag_scan(conn, RUN, root)
    rows = rules_planner.plan_rows(conn, RUN, root)
    scanned = {row["scan_id"]: row for row in store.scan_files(conn, RUN)}
    return rows, scanned


@pytest.fixture
def mixed(conn, root):
    write(root, "mystery.qzx", b"nothing anyone recognises")          # (b) unknown type
    write(root, "invoice.pdf", b"PK\x03\x04" + b"\x00" * 40)            # (b) type conflict
    write(root, "notes.txt", b"meeting notes about the garden party")  # (a)
    rows, scanned = planned(conn, root)
    by_name = {scanned[r["file_id"]]["name"]: r["file_id"] for r in rows}
    return rows, scanned, by_name


def short(fid):
    return model_batch.short_id(fid)


# D43: the answer's shape.


def test_the_schema_is_d43s_five_short_keys():
    item = model_batch.SCHEMA["properties"]["lines"]["items"]
    assert set(item["properties"]) == {"i", "c", "s", "p", "r"}
    assert set(item["required"]) == {"i", "c", "s", "p", "r"}
    assert item["properties"]["c"]["enum"] == list(model_batch.CATEGORY_CODES)
    assert item["properties"]["s"]["enum"] == list(model_batch.SUBFOLDERS) + [""]


def test_every_category_the_model_may_give_has_exactly_one_code():
    assert sorted(model_batch.CATEGORY_CODES.values()) == sorted(model_batch.B_CATEGORIES)
    assert len(set(model_batch.CATEGORY_CODES.values())) == len(model_batch.CATEGORY_CODES)


def test_a_short_line_is_mapped_back_to_the_full_category(mixed):
    rows, scanned, ids = mixed
    sel = model_batch.select(rows, scanned)
    code = model_batch.CODE_FOR["Archives"]
    answer = [{"i": short(ids["mystery.qzx"]), "c": code, "s": "", "p": 0.9,
               "r": "an archive by its look"}]

    final, _ = model_batch.merge(rows, sel, scanned, answer)

    line = {l["file_id"]: l for l in final}[ids["mystery.qzx"]]
    assert line["category"] == "Archives"
    assert line["rule_id"] == model_batch.RULE_MODEL
    assert line["reason"] == "model claim: an archive by its look"


def test_an_important_short_line_keeps_its_subfolder(mixed):
    rows, scanned, ids = mixed
    sel = model_batch.select(rows, scanned)
    answer = [{"i": short(ids["notes.txt"]), "c": model_batch.CODE_FOR["Important"],
               "s": "Legal", "p": 0.9, "r": "a notice"}]

    final, _ = model_batch.merge(rows, sel, scanned, answer)

    line = {l["file_id"]: l for l in final}[ids["notes.txt"]]
    assert line["category"] == "Important"
    assert line["target_relpath"].startswith("Important/Legal")


def test_a_code_that_does_not_exist_places_nothing(mixed):
    rows, scanned, ids = mixed
    sel = model_batch.select(rows, scanned)
    answer = [{"i": short(ids["mystery.qzx"]), "c": "stash", "s": "", "p": 0.9, "r": "x"}]

    final, events_ = model_batch.merge(rows, sel, scanned, answer)

    line = {l["file_id"]: l for l in final}[ids["mystery.qzx"]]
    assert line["category"] == model_batch.NEEDS_YOUR_LOOK
    assert any(e["event"] == model_batch.EV_INVALID for e in events_)


def test_the_reason_is_cut_to_eight_words(mixed):
    rows, scanned, ids = mixed
    sel = model_batch.select(rows, scanned)
    answer = [{"i": short(ids["mystery.qzx"]), "c": model_batch.CODE_FOR["Archives"],
               "s": "", "p": 0.9, "r": "one two three four five six seven eight nine ten"}]

    final, _ = model_batch.merge(rows, sel, scanned, answer)

    line = {l["file_id"]: l for l in final}[ids["mystery.qzx"]]
    assert line["reason"] == "model claim: one two three four five six seven eight"


def test_a_line_in_the_old_long_shape_is_not_understood(mixed):
    """The schema Ollama is held to is D43's; a line without "i" names no file."""
    rows, scanned, ids = mixed
    sel = model_batch.select(rows, scanned)
    answer = [{"file_id": short(ids["mystery.qzx"]), "category": "Archives",
               "subfolder": "none", "reason": "x", "confidence": 0.9}]

    final, events_ = model_batch.merge(rows, sel, scanned, answer)

    assert {l["file_id"]: l for l in final}[ids["mystery.qzx"]]["category"] == (
        model_batch.NEEDS_YOUR_LOOK
    )
    assert any(e["event"] == model_batch.EV_UNKNOWN_ID for e in events_)


def test_a_short_line_is_well_under_half_the_old_lines_length():
    old = json.dumps({"file_id": "0397", "category": "Important", "subfolder": "Legal",
                      "reason": "a notice to leave the house soon", "confidence": 0.9})
    new = json.dumps({"i": "0397", "c": model_batch.CODE_FOR["Important"], "s": "Legal",
                      "p": 0.9, "r": "a notice to leave"})
    assert len(new) < 0.6 * len(old)


def test_the_prompt_is_classify_v3_and_names_the_keys_and_codes():
    assert prompts.CLASSIFY.version == "classify-v3"
    text = model_batch.system_prompt(g8.run_token())
    for key in ('"i"', '"c"', '"s"', '"p"', '"r"'):
        assert key in text
    for code, category in model_batch.CATEGORY_CODES.items():
        assert f"{code} = {category}" in text
    assert "8 words" in text


def test_the_older_prompts_are_kept_unchanged():
    for version in ("classify-v1", "classify-v2"):
        assert (Path(prompts.HERE) / f"{version}.md").is_file()


# D44: the order, the (b) lines, the cap and the stop.


def test_set_b_comes_first_then_set_a(mixed, root):
    rows, scanned, _ = mixed
    sel = model_batch.select(rows, scanned)
    batch = model_batch.render(sel, scanned, root, g8.run_token())
    assert batch.ids == [r["file_id"] for r in sel.set_b + sel.set_a]


def test_a_set_b_line_has_no_preview(mixed, root):
    rows, scanned, ids = mixed
    sel = model_batch.select(rows, scanned)
    token = g8.run_token()
    batch = model_batch.render(sel, scanned, root, token)
    by_id = dict(zip(batch.ids, batch.lines))
    b_line = by_id[ids["mystery.qzx"]]
    body = b_line.split(g8.batch_open(token), 1)[1].rsplit(g8.batch_close(token), 1)[0]
    assert body.strip() == "mystery.qzx"
    a_line = by_id[ids["notes.txt"]]
    assert "garden party" in a_line


def test_the_cap_cuts_from_the_end_of_set_a_and_keeps_every_b_file(conn, root):
    for index in range(8):
        write(root, f"doc{index}.txt", (f"plain words number {index} " * 20).encode())
    for index in range(3):
        write(root, f"thing{index}.qzx", b"unknown bytes")
    rows, scanned = planned(conn, root)
    sel = model_batch.select(rows, scanned)
    batch = model_batch.render(sel, scanned, root, g8.run_token())
    b_ids = [r["file_id"] for r in sel.set_b]
    a_ids = [r["file_id"] for r in sel.set_a]
    room = sum(model_batch.estimate_tokens(line) for line in batch.lines[: len(b_ids) + 3])

    capped = model_batch.cap(batch, max_tokens=room)

    assert set(b_ids) <= set(capped.ids)
    assert capped.left_out == a_ids[3:]


def _stop_if(names):
    """An eval-side check: stop when any of these names was cut."""
    def check(left_out_names):
        cut = sorted(set(left_out_names) & set(names))
        return f"{len(cut)} watched file(s) cut" if cut else None
    return check


def _crowded_root(area):
    root = small_root(area)
    for index in range(40):
        (root / f"doc{index:02}.txt").write_bytes((f"plain words {index} " * 30).encode())
        when = time.time() - OLD
        os.utime(root / f"doc{index:02}.txt", (when, when))
    return root


def test_a_batch_check_that_objects_stops_the_run_before_the_model_call(data_dir, temp_area):
    from engine import policy

    root = _crowded_root(temp_area)
    model = FakeBatchModel([])
    tight = policy.Policy(model_prompt_tokens=900)

    status = graph.start(
        data_dir, root, RUN,
        deps(model, policy=tight, batch_check=_stop_if({"doc39.txt"})),
    )

    assert model.payloads == []
    assert status.state["status"] == graph.STOPPED
    assert status.state["stop_reason"].startswith(classify.STOPPED_BY_CHECK)
    (stopped,) = events(data_dir, RUN, classify.MODEL_BATCH_STOPPED)
    assert stopped["rule_or_guard_id"] == "D44"
    assert "1 watched file(s) cut" in stopped["output"]


def test_a_batch_check_that_is_content_lets_the_call_go(data_dir, temp_area):
    from engine import policy

    root = _crowded_root(temp_area)
    model = FakeBatchModel([])
    tight = policy.Policy(model_prompt_tokens=900)

    graph.start(
        data_dir, root, RUN,
        deps(model, policy=tight, batch_check=_stop_if({"mystery.qzx"})),
    )

    assert len(model.payloads) == 1
    assert "mystery.qzx" in ids_in_payload(model.payloads[0])


def test_the_capped_entry_names_the_scan_ids_left_out(data_dir, temp_area):
    from engine import policy

    root = _crowded_root(temp_area)
    graph.start(data_dir, root, RUN,
                deps(FakeBatchModel([]), policy=policy.Policy(model_prompt_tokens=900)))

    (capped,) = events(data_dir, RUN, classify.MODEL_BATCH_CAPPED)
    conn = store.connect(data_dir)
    try:
        ids = store.scan_ids_by_name(conn, RUN)
    finally:
        conn.close()
    assert ids["doc39.txt"] in capped["output"]


# The eval side of D44: the hidden-important check, from the answer key.


def test_the_eval_check_names_the_hidden_files_that_were_cut():
    from evals import cli

    key = {"entries": [
        {"name": "a.pdf", "group": "hidden_important"},
        {"name": "b.pdf", "group": "hidden_important"},
        {"name": "c.pdf", "group": "documents"},
    ]}
    check = cli.hidden_cut_check(key)

    assert check(["c.pdf"]) is None
    reason = check(["b.pdf", "c.pdf"])
    assert "1 hidden important file(s)" in reason
    assert "ask the architect" in reason
