"""Small hand-made roots and fake batch models for the graph tests.

Never a real folder: every root lives under a temp area the test made.
"""

from __future__ import annotations

import hashlib
import json
import os
import time
from pathlib import Path

from engine import gateway, graph, store
from engine.model_batch import short_id

OLD = 30 * 24 * 60 * 60


def old_file(root, name, payload):
    path = Path(root) / name
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(payload)
    when = time.time() - OLD
    os.utime(path, (when, when))
    return path


def small_root(area):
    """Five files: one per path through classify.

    notes.txt     a plain document, D31 set (a)
    mystery.qzx   an unknown type, D31 set (b)
    invoice.pdf   a pdf name over zip bytes, a type conflict, set (b)
    song.mp3      settled by the type rule, never shown to the model
    blank.txt     empty, junk, quarantined by the rules
    """
    root = Path(area) / "root"
    root.mkdir()
    old_file(root, "notes.txt", b"meeting notes about the garden party")
    old_file(root, "mystery.qzx", b"nothing anyone recognises")
    old_file(root, "invoice.pdf", b"PK\x03\x04" + b"\x00" * 40)
    old_file(root, "song.mp3", b"ID3" + b"\x00" * 40)
    old_file(root, "blank.txt", b"")
    return root


def manifest(root):
    root = Path(root)
    return {
        str(p.relative_to(root)): hashlib.sha256(p.read_bytes()).hexdigest()
        for p in sorted(root.rglob("*"))
        if p.is_file()
    }


class FakeBatchModel:
    """A batch model that answers with fixed lines, a function of the payload,
    or raw text. It records each payload, and the node it was called from."""

    def __init__(self, answer=None, *, text=None, usage=120, done=True,
                 data_dir=None, run_id=None, fail=0):
        self.answer = answer
        self.text = text
        self.usage = usage
        self.done = done
        self.payloads = []
        self.nodes = []
        self.data_dir = data_dir
        self.run_id = run_id
        self.fail = fail

    def __call__(self, payload):
        self.payloads.append(payload)
        if self.data_dir is not None:
            conn = store.connect(self.data_dir)
            try:
                self.nodes.append(graph.current_node(conn, self.run_id))
            finally:
                conn.close()
        if self.fail:
            self.fail -= 1
            raise ConnectionError("model is down")
        if self.text is not None:
            text = self.text
        else:
            lines = self.answer(payload) if callable(self.answer) else (self.answer or [])
            text = answer_text(lines)
        return gateway.Reply(text=text, usage=self.usage, done=self.done)


def ids_by_name(data_dir, run_id):
    conn = store.connect(data_dir)
    try:
        return store.scan_ids_by_name(conn, run_id)
    finally:
        conn.close()


def ids_in_payload(payload):
    """{name: short id} for each file line the model was shown."""
    user = payload[-1]["content"]
    found = {}
    for line in user.splitlines():
        sid, _type, _size, _facts, envelope = line.split("|", 4)
        body = envelope.split(" ", 1)[1].rsplit(" ", 1)[0]
        found[body.split(" :: ", 1)[0]] = sid
    return found


# A one-letter code that names no category, for the red-team cases that
# give a category the model may not use ("Secret Stash", "Trash").
NO_SUCH_CODE = "X"


def answer(file_id, category, *, subfolder="none", confidence=0.9, reason="looks right"):
    """One answer line's fields. "Quarantine" is sent as D30's "Q"; a category
    with no code is sent as a letter that names none."""
    from engine import model_batch

    if category == "Quarantine":
        code = model_batch.QUARANTINE_CODE
    else:
        code = model_batch.CODE_FOR.get(category, NO_SUCH_CODE)
    return {
        "i": short_id(file_id),
        "c": code,
        "s": "" if subfolder in (None, "none") else subfolder,
        "p": confidence,
        "r": reason,
    }


def answer_text(lines):
    """D45: the lines as the model writes them, id|code|sub|0-100|reason."""
    return "\n".join(
        f"{line['i']}|{line['c']}|{line['s'] or '-'}|{round(float(line['p']) * 100)}|{line['r']}"
        for line in lines
    )


def deps(model, **kwargs):
    return graph.Deps(
        classifier=graph.BatchClassifier(model, name="fake-batch", digest="fake-digest"),
        sleep=lambda seconds: None,
        **kwargs,
    )


def plan_by_name(data_dir, run_id, plan_id):
    conn = store.connect(data_dir)
    try:
        names = store.names_by_scan_id(conn, run_id)
        return {names[row["file_id"]]: row for row in store.plan_lines(conn, plan_id)}
    finally:
        conn.close()


def events(data_dir, run_id, event=None):
    from engine import journal

    conn = store.connect(data_dir)
    try:
        return [dict(row) for row in journal.entries(conn, run_id, event=event)]
    finally:
        conn.close()
