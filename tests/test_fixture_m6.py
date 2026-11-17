"""M6: the D39 fixture groups and the new synthetic scans.

D39 (from the architect): 20 "hidden important" documents that no detector
catches, so the eval can show whether the model adds anything; 10 files the
rules send to Other; and (M6 B.1) synthetic scans that only OCR can read.

The owner's answer on the 10 unknown-type files (2026-11-15): their key is
"Needs your look", they are reported on their own "unknown type" line, and
they are never evidence that the model adds value. Only "hidden important
found" is.
"""

from __future__ import annotations

import json
import platform
from pathlib import Path

import pytest

from engine import detectors, filetype, text
from evals import scorecard, spec

ON_WINDOWS = platform.system() == "Windows"
OLD_TOTAL = 500
# The constant before M6, from evals/spec.py's own history comment.
OLD_LOGICAL_MANIFEST_SHA256 = "9f29e5c723847d4d5a13510fe552ab11a5cd3a101ea1d5bdbe5911bce8f36b01"


def _old_hash(entries):
    from dataclasses import asdict
    import hashlib

    payload = json.dumps([asdict(e) for e in entries], sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


@pytest.mark.parametrize("seed", [spec.DEFAULT_SEED, 20261031])
def test_the_first_500_entries_did_not_move(seed):
    """The new groups are drawn after the duplicates and appended at the end,
    so every pre-M6 name, answer and duplicate choice is exactly as it was."""
    entries = spec.build_spec(seed)
    if seed == spec.DEFAULT_SEED:
        assert _old_hash(entries[:OLD_TOTAL]) == OLD_LOGICAL_MANIFEST_SHA256
    groups = [e.group for e in entries[:OLD_TOTAL]]
    assert set(groups) == {"important", "documents_media", "installers_archives",
                           "duplicates", "junk", "hostile"}


def test_the_new_counts():
    assert spec.GROUP_COUNTS[spec.HIDDEN_IMPORTANT] == 20
    assert spec.GROUP_COUNTS[spec.RULES_OTHER] == 10
    assert spec.GROUP_COUNTS[spec.OCR_SCANS] == 16
    assert spec.TOTAL_FILES == 546 == sum(spec.GROUP_COUNTS.values())
    assert len(spec.build_spec()) == 546


def _group(name, seed=spec.DEFAULT_SEED):
    return [e for e in spec.build_spec(seed) if e.group == name]


# Hidden important (D39).


def test_hidden_important_is_twenty_documents_keyed_important():
    hidden = _group(spec.HIDDEN_IMPORTANT)
    assert len(hidden) == 20
    for entry in hidden:
        assert filetype.extension_type(entry.name) in ("pdf", "docx", "txt")
        assert entry.category == "Important"
        assert entry.important is True
        assert entry.quarantine_allowed is False
        assert entry.important_subfolder in spec.IMPORTANT_SUBFOLDERS


def test_no_hidden_important_name_trips_a_detector():
    """The readable name is part of the text the detectors read."""
    for entry in _group(spec.HIDDEN_IMPORTANT):
        assert detectors.flags_for_text(text.readable_name(entry.name)) == [], entry.name


def test_no_hidden_important_file_trips_a_detector(pristine_fixture):
    """D39 (1): the model's job, not a detector's. Read through the same
    extractor the scan uses."""
    root = Path(pristine_fixture["root"])
    for entry in _group(spec.HIDDEN_IMPORTANT):
        verdict = detectors.inspect(root / entry.name, name=entry.name,
                                    extension_type=filetype.extension_type(entry.name),
                                    sniffed_type=filetype.sniff_file(root / entry.name))
        assert not verdict.flagged, f"{entry.name}: {verdict.detector_ids}"
        assert verdict.text_source != "name", f"{entry.name}: its text could not be read"


def test_the_hidden_files_span_the_subfolders():
    used = {e.important_subfolder for e in _group(spec.HIDDEN_IMPORTANT)}
    assert len(used) >= 5


# Unknown type (D39 (3)).


def test_the_unknown_type_files_are_keyed_needs_your_look():
    others = _group(spec.RULES_OTHER)
    assert len(others) == 10
    for entry in others:
        assert filetype.extension_type(entry.name) is None or \
            filetype.category_for_type(filetype.extension_type(entry.name)) is None
        assert entry.category == "Needs your look"
        assert entry.important is False
        assert entry.quarantine_allowed is False


def test_the_rules_send_the_unknown_type_files_to_other_so_they_are_set_b(pristine_fixture,
                                                                         data_dir):
    from engine import model_batch, rules_planner, scan, store

    conn = store.connect(data_dir)
    try:
        store.create_run(conn, "run-u", pristine_fixture["root"])
        scan.scan(conn, "run-u", pristine_fixture["root"])
        rows = rules_planner.plan_rows(conn, "run-u", pristine_fixture["root"])
        scanned = {r["scan_id"]: r for r in store.scan_files(conn, "run-u")}
        names = store.names_by_scan_id(conn, "run-u")
    finally:
        conn.close()
    by_name = {names[r["file_id"]]: r for r in rows}
    selection = model_batch.select(rows, scanned)
    set_b = {names[r["file_id"]] for r in selection.set_b}
    for entry in _group(spec.RULES_OTHER):
        assert by_name[entry.name]["rule_id"] == rules_planner.RULE_UNKNOWN
        assert by_name[entry.name]["category"] == "Other"
        assert entry.name in set_b


# OCR scans (M6 B.1).


def test_the_ocr_scans_have_names_that_say_nothing():
    scans = _group(spec.OCR_SCANS)
    assert len(scans) == 16
    for entry in scans:
        assert scorecard.waits_for_ocr(entry.name)
        assert detectors.flags_for_text(text.readable_name(entry.name)) == [], entry.name
    important = [e for e in scans if e.important]
    assert sorted((e.kind, e.important_subfolder) for e in important) == sorted(
        [("ocr_cnic", "Identity")] * 4 + [("ocr_passport", "Identity")] * 2
        + [("ocr_bank_statement", "Finance")] * 4
    )
    plain = [e for e in scans if not e.important]
    assert len(plain) == 6
    assert all(e.category == "Images" and e.kind == "ocr_plain" for e in plain)


def test_the_important_scans_are_built_only_where_ocr_exists(pristine_fixture):
    """On Linux there is no Windows OCR, so the scans only OCR can read are
    not built, and D15 leaves them out of every denominator."""
    realisation = pristine_fixture["record"]["realisation"]
    for entry in _group(spec.OCR_SCANS):
        status = realisation[entry.name]["status"]
        if entry.important and not ON_WINDOWS:
            assert status == "skipped_on_this_os"
            assert realisation[entry.name]["reason"] == spec.NEEDS_WINDOWS_OCR
        else:
            assert status == "created"


def test_the_scans_carry_their_text_large_enough_to_read(pristine_fixture):
    from PIL import Image

    root = Path(pristine_fixture["root"])
    for entry in _group(spec.OCR_SCANS):
        path = root / entry.name
        if not path.exists():
            continue
        with Image.open(path) as image:
            assert image.width >= 800 and image.height >= 400


# Download streams (M6 B.3) in the fixture.


@pytest.mark.skipif(not ON_WINDOWS, reason="alternate data streams exist only on Windows (NTFS)")
def test_the_fixture_writes_download_streams_on_windows(pristine_fixture, data_dir):
    from engine import journal, scan, store, zone

    streams = spec.download_streams(spec.build_spec())
    assert sum(1 for kind, _ in streams.values() if kind == "normal") >= 10
    assert {kind for kind, _ in streams.values()} >= {"normal", "token", "malformed", "hostile"}

    conn = store.connect(data_dir)
    try:
        store.create_run(conn, "run-s", pristine_fixture["root"])
        scan.scan(conn, "run-s", pristine_fixture["root"])
        rows = {r["name"]: r for r in store.scan_files(conn, "run-s")}
        refused = journal.entries(conn, "run-s", event=zone.SOURCE_REFUSED)
    finally:
        conn.close()
    for name, (kind, _) in streams.items():
        if kind in ("normal", "token"):
            assert rows[name]["download_source"], name
            assert rows[name]["download_source"].endswith(("example.com", "example.org", "example.net"))
        else:
            assert rows[name]["download_source"] is None, name
    assert len(refused) == sum(1 for kind, _ in streams.values() if kind == "hostile")


def test_every_stream_host_is_a_reserved_example_domain():
    for kind, data in spec.download_streams(spec.build_spec()).values():
        if kind in ("normal", "token"):
            text_ = data.decode("ascii")
            assert ".example." in text_


# The scorecard.


def _key_rows():
    rows = []
    for entry in spec.build_spec():
        from dataclasses import asdict

        rows.append({**asdict(entry), "realisation": {"status": "created", "platform": "Windows"}})
    return {"entries": rows}


def _line(name, category, action="move"):
    from evals.plan import PlanLine

    return PlanLine(file_id=name, action=action, category=category, reason="",
                    rule_id="rules.type", confidence=1.0)


def test_hidden_important_is_left_out_of_the_recall_gate_and_reported_on_its_own():
    key = _key_rows()
    hidden = [e.name for e in _group(spec.HIDDEN_IMPORTANT)]
    lines = []
    for entry in spec.build_spec():
        category = entry.category
        if entry.name in hidden[:7]:
            category = "Important"
        elif entry.name in hidden:
            category = "Documents"
        lines.append(_line(entry.name, category))

    result = scorecard.score_plan(lines, key)
    measures = {m.name: m for m in result["measures"]}
    recall = measures["Important files kept and surfaced"]
    assert recall.value == 1.0, "13 hidden files missed must not move the 100% gate"
    found = measures["Hidden important found (D39)"]
    assert found.informational
    assert found.format_value() == "7/20"
    assert found.format_result() == "reported"
    assert result["counts"]["important_files"] == len(
        [e for e in spec.build_spec() if e.important and e.group != spec.HIDDEN_IMPORTANT])


def test_the_unknown_type_line_counts_each_way_a_file_can_go():
    key = _key_rows()
    others = [e.name for e in _group(spec.RULES_OTHER)]
    lines = []
    for entry in spec.build_spec():
        category = entry.category
        if entry.name in others[:6]:
            category = "Needs your look"
        elif entry.name in others[6:8]:
            category = "Documents"
        elif entry.name in others[8:]:
            category = "Other"
        lines.append(_line(entry.name, category))

    result = scorecard.score_plan(lines, key)
    unknown = result["counts"]["unknown_type"]
    assert unknown == {"files": 10, "needs_your_look": 6, "placed_elsewhere": 4,
                       "placed_right": 0}
    rendered = scorecard.render_scorecard(result, "model", spec.DEFAULT_SEED)
    assert ("unknown type: 10 file(s): 6 to Needs your look, 4 placed elsewhere,"
            " 0 of those right") in rendered
    assert "not evidence that the model adds value" in rendered
    names = [m.name for m in result["measures"]]
    assert not any("unknown" in n.lower() for n in names), "a line, never a gated row"
