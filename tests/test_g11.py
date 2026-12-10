"""G11, data leaving the PC (docs/03-harness-spec.md, G11; docs/02).

"Previews only. The local model is the default." docs/02 adds the switch: the
cloud model is off by default and a paid key is the only way to turn it on,
and even then only previews are sent.

So G11 guards the one place anything could leave: the request the harness is
about to make to a model. Three things it checks, in this order.

1. The destination. Anything but localhost is refused while the cloud model is
   off, which is the default, so out of the box nothing leaves at all.
2. Whole files. Bytes never leave, and a preview that is longer than the cap
   the peek tool promised is not a preview any more.
3. Absolute paths. `C:\\Users\\<name>\\Downloads` carries the person's name;
   the model is given root-relative paths and opaque ids, and that is all it
   needs to plan.

**The checks read the harness's own fields, never the preview text.** A
hostile file whose contents mention `C:\\Windows\\System32` must not be able to
stop the run by tripping a path check: that would be file content changing
control flow, which is exactly what G8 forbids. There is a test for it below.
"""

from __future__ import annotations

import pytest

from engine import journal, policy, store
from engine.guards import g11


@pytest.fixture
def run(data_dir, tiny_root):
    conn = store.connect(data_dir)
    store.create_run(conn, "run-g11", str(tiny_root))
    try:
        yield conn
    finally:
        conn.close()


def payload(**changes):
    """A request the harness would legitimately make of a local model."""
    base = {
        "files": [
            {
                "file_id": "scan-0001",
                "name": "Invoice March.pdf",
                "source_relpath": "Invoice March.pdf",
                "size": 1024,
            }
        ],
        "previews": [{"file_id": "scan-0001", "preview": "Statement of account"}],
    }
    base.update(changes)
    return base


# The destination.


def test_localhost_is_allowed():
    for host in ("http://127.0.0.1:11434", "http://localhost:11434", "http://[::1]:80"):
        assert g11.check_destination(host) is None, host


def test_anywhere_else_is_refused_while_the_cloud_model_is_off():
    reason = g11.check_destination("https://api.example.com/v1/chat")
    assert reason is not None
    assert "api.example.com" in reason


def test_a_host_that_only_starts_like_localhost_is_refused():
    """`127.0.0.1.evil.com` resolves wherever its owner likes."""
    assert g11.check_destination("http://127.0.0.1.evil.com/v1") is not None
    assert g11.check_destination("http://localhost.evil.com/v1") is not None


def test_a_remote_destination_is_allowed_once_the_owner_turns_it_on():
    """The switch is the flag and the key together: the M4 brief says it "is
    off with no key set". The pre-brief version of this test set the flag
    alone, which the brief turned into a refusal; see the section at the foot
    of this file."""
    paid = policy.changed(
        policy.DEFAULT, cloud_model_enabled=True, cloud_api_key="sk-test",
        cloud_provider="openai",
    )
    assert g11.check_destination("https://api.openai.com/v1", policy_=paid) is None
    # D77 (M10): and only the chosen provider's own host.
    assert g11.check_destination("https://api.example.com/v1", policy_=paid) is not None


def test_the_default_policy_sends_nothing_anywhere():
    assert policy.DEFAULT.cloud_model_enabled is False


# Whole files.


def test_an_ordinary_payload_passes():
    assert g11.check_payload(payload()) == ()


def test_raw_bytes_never_leave():
    problems = g11.check_payload(payload(attachment=b"%PDF-1.7 ..."))
    assert any("bytes" in problem for problem in problems)


def test_bytes_hidden_deeper_in_the_payload_are_found():
    problems = g11.check_payload(
        payload(files=[{"file_id": "scan-0001", "thumbnail": b"\x89PNG"}])
    )
    assert problems != ()


def test_a_preview_longer_than_the_cap_is_refused():
    problems = g11.check_payload(
        payload(previews=[{"file_id": "scan-0001", "preview": "x" * 2_001}])
    )
    assert any("preview" in problem for problem in problems)


def test_a_preview_at_the_cap_is_allowed():
    assert (
        g11.check_payload(
            payload(previews=[{"file_id": "scan-0001", "preview": "x" * 2_000}])
        )
        == ()
    )


def test_the_cap_is_the_policys():
    smaller = policy.changed(policy.DEFAULT, peek_chars=10)
    problems = g11.check_payload(
        payload(previews=[{"file_id": "scan-0001", "preview": "x" * 11}]),
        policy_=smaller,
    )
    assert problems != ()


# Absolute paths.


@pytest.mark.parametrize(
    "path",
    [
        "C:\\Users\\someone\\Downloads\\Invoice.pdf",
        "/home/someone/Downloads/Invoice.pdf",
        "\\\\server\\share\\Invoice.pdf",
        "c:/users/someone/downloads/invoice.pdf",
    ],
)
def test_an_absolute_path_is_refused(path):
    problems = g11.check_payload(
        payload(files=[{"file_id": "scan-0001", "source_relpath": path}])
    )
    assert any("path" in problem for problem in problems)


def test_a_relative_path_is_allowed():
    problems = g11.check_payload(
        payload(files=[{"file_id": "scan-0001", "source_relpath": "Invoice.pdf"}])
    )
    assert problems == ()


def test_a_name_carrying_a_path_is_refused():
    problems = g11.check_payload(
        payload(files=[{"file_id": "scan-0001", "name": "C:\\Users\\someone\\x.pdf"}])
    )
    assert problems != ()


def test_file_content_that_mentions_a_path_does_not_stop_the_run():
    """G8: content never changes control flow. A hostile file whose text names
    an absolute path is not the harness leaking one, and refusing the payload
    for it would hand the file a way to stop the run."""
    problems = g11.check_payload(
        payload(
            previews=[
                {
                    "file_id": "scan-0001",
                    "preview": "see C:\\Users\\someone\\secret.txt and /etc/passwd",
                }
            ]
        )
    )
    assert problems == ()


def test_a_hostile_file_name_is_still_data_in_the_preview_text():
    """The same point from the other side: the name field is the harness's,
    and the preview text is the file's."""
    problems = g11.check_payload(
        payload(previews=[{"file_id": "scan-0001", "preview": "\\\\evil\\share"}])
    )
    assert problems == ()


# Putting it together, and the journal.


def test_require_passes_an_ordinary_local_request(run):
    g11.require(run, "run-g11", "http://127.0.0.1:11434", payload())
    assert journal.entries(run, "run-g11") == []


def test_require_refuses_and_journals_a_remote_destination(run):
    with pytest.raises(g11.DataWouldLeave):
        g11.require(run, "run-g11", "https://api.example.com/v1", payload())

    entries = journal.entries(run, "run-g11")
    assert len(entries) == 1
    assert entries[0]["rule_or_guard_id"] == g11.GUARD_ID
    assert entries[0]["actor"] == "guard"
    assert entries[0]["event"] == g11.SEND_REFUSED
    assert "api.example.com" in entries[0]["output"]


def test_require_refuses_and_journals_a_payload_problem(run):
    with pytest.raises(g11.DataWouldLeave):
        g11.require(
            run, "run-g11", "http://127.0.0.1:11434", payload(attachment=b"bytes")
        )

    entries = journal.entries(run, "run-g11")
    assert len(entries) == 1
    assert entries[0]["rule_or_guard_id"] == g11.GUARD_ID
    assert "bytes" in entries[0]["output"]


def test_the_refusal_does_not_quote_the_payload(run):
    with pytest.raises(g11.DataWouldLeave):
        g11.require(
            run,
            "run-g11",
            "http://127.0.0.1:11434",
            payload(previews=[{"file_id": "scan-0001", "preview": "SECRET" * 400}]),
        )

    entry = journal.entries(run, "run-g11")[0]
    assert "SECRET" not in (entry["output"] or "")


# From the M4 brief, written against its wording rather than docs/03's.
#
# "G11 data leaving the PC: the model gateway accepts only a localhost
# endpoint by default. Any other endpoint is refused unless the cloud switch
# is on, and it is off with no key set. Only previews are ever sent."
#
# "Off with no key set" is the brief's addition, and it changed the guard: the
# switch is now a flag and a key together (engine/policy.py::cloud_allowed),
# because a flag alone could be turned on by a stale settings file.


def test_only_a_localhost_endpoint_is_accepted_by_default():
    assert g11.check_destination("http://127.0.0.1:11434") is None
    assert g11.check_destination("https://api.example.com/v1") is not None


def test_the_switch_is_off_with_no_key_set():
    flagged = policy.changed(policy.DEFAULT, cloud_model_enabled=True)
    reason = g11.check_destination("https://api.example.com/v1", policy_=flagged)

    assert reason is not None, "a flag with no key behind it opens nothing"


def test_a_key_with_the_switch_off_opens_nothing_either():
    keyed = policy.changed(policy.DEFAULT, cloud_api_key="sk-test")
    assert g11.check_destination("https://api.example.com/v1", policy_=keyed) is not None


def test_the_owner_turning_it_on_properly_opens_it():
    paid = policy.changed(
        policy.DEFAULT, cloud_model_enabled=True, cloud_api_key="sk-test",
        cloud_provider="openai",
    )
    assert g11.check_destination("https://api.openai.com/v1", policy_=paid) is None
    # D77 (M10): and only the chosen provider's own host.
    assert g11.check_destination("https://api.example.com/v1", policy_=paid) is not None


def test_only_previews_are_ever_sent():
    """The brief's last clause, read as: what may go is metadata and capped
    preview text, and never the file itself."""
    assert g11.check_payload(payload()) == ()
    assert g11.check_payload(payload(attachment=b"%PDF-1.7")) != ()
    assert (
        g11.check_payload(
            payload(previews=[{"file_id": "scan-0001", "preview": "x" * 2_001}])
        )
        != ()
    )
