r"""G11, data leaving the PC: previews only, and by default nothing at all.

docs/03: "Data leaving the PC: previews only. The local model is the default."
docs/02 gives the switch: the cloud model is off, a paid key is the only way to
turn it on, and only previews are sent even then.

There is exactly one place in the product where anything could leave, which is
the request the harness makes of a model. This guard stands there and checks
three things.

**The destination.** Anything that is not loopback is refused unless the cloud
switch is on, and the M4 brief is explicit that the switch "is off with no key
set": `engine/policy.py::cloud_allowed` reads the flag and the key together, so
a flag turned on by a stale settings file or a typo opens nothing. Out of the
box nothing leaves the machine at all. The host is compared against a list,
never matched as a prefix: `127.0.0.1.evil.com` starts like loopback and
resolves wherever its owner likes.

**Whole files.** Bytes never leave: the model plans from metadata and
previews, and a payload carrying a thumbnail or a PDF is a bug worth stopping
even on a local run. A preview longer than the cap the peek tool promised is
not a preview any more, so the cap is enforced again here rather than trusted.

**Absolute paths.** `C:\Users\<name>\Downloads` carries the person's name. The
model is given opaque ids and root-relative paths, which is all it needs, so an
absolute path in a payload means something upstream is wrong.

**The checks read the harness's own fields and never the file's text.** A
hostile file whose contents mention `C:\Windows\System32` must not be able to
stop the run by tripping the path check: that would be file content changing
control flow, which is the one thing G8 exists to prevent. So the path rule
applies to the fields the harness fills in — ids, names, relative paths — and
the preview fields are checked for their length and nothing else.
"""

from __future__ import annotations

import re
from urllib.parse import urlsplit

from engine import cloud_providers, journal, policy as policy_module

GUARD_ID = "G11"

SEND_REFUSED = "send_refused"

# Loopback, spelled the three ways it is written. Compared whole.
LOCAL_HOSTS = ("127.0.0.1", "localhost", "::1", "[::1]")

# The fields the harness fills in, which must stay relative, and the fields
# the file fills in, which are data and are only ever length-checked.
PATH_FIELDS = ("name", "source_relpath", "target_relpath", "path", "relpath")
PREVIEW_FIELDS = ("preview", "text", "ocr_text", "caption")

# A drive letter, a UNC share or a leading slash.
ABSOLUTE = re.compile(r"^(?:[A-Za-z]:[\\/]|\\\\|//|/)")


class DataWouldLeave(Exception):
    """The request may not be sent. Nothing has left the machine."""


def _host_of(destination):
    parsed = urlsplit(str(destination))
    return (parsed.hostname or parsed.path or "").strip().lower()


def check_destination(destination, *, policy_=None):
    """A refusal reason for this destination, or None."""
    policy_ = policy_ or policy_module.DEFAULT

    host = _host_of(destination)
    if host in LOCAL_HOSTS:
        return None
    if policy_module.cloud_allowed(policy_):
        # D77: with the cloud on, only the chosen provider's own host, over
        # https, compared whole. Any other host stays refused.
        provider = cloud_providers.PROVIDERS.get(policy_.cloud_provider)
        scheme = urlsplit(str(destination)).scheme.lower()
        if provider is not None and scheme == "https" and host == provider.host:
            return None
        return (
            f"{GUARD_ID}: {host or destination!r} is not the chosen cloud provider's"
            " own https host; the cloud model may send only there (D77)"
        )

    return (
        f"{GUARD_ID}: {host or destination!r} is not this machine, and the cloud"
        " model is off; the local model is the default (docs/02), and the"
        " switch is off with no key set (M4 brief)"
    )


def _walk(payload, path=()):
    """Every (field name, value) pair in the payload, however deeply nested."""
    if isinstance(payload, dict):
        for key, value in payload.items():
            yield from _walk(value, path + (str(key),))
    elif isinstance(payload, (list, tuple)):
        for item in payload:
            yield from _walk(item, path)
    else:
        yield path, payload


def check_payload(payload, *, policy_=None):
    """Everything in this payload that may not leave. Empty means it may go."""
    policy_ = policy_ or policy_module.DEFAULT

    found = []

    for path, value in _walk(payload):
        field = path[-1] if path else ""

        if isinstance(value, (bytes, bytearray, memoryview)):
            found.append(
                f"{'.'.join(path)} carries raw bytes; whole files never leave"
                " the PC, previews only"
            )
            continue

        if not isinstance(value, str):
            continue

        if field in PREVIEW_FIELDS:
            if len(value) > policy_.peek_chars:
                found.append(
                    f"{'.'.join(path)} is a preview of {len(value)} characters,"
                    f" over the {policy_.peek_chars} the peek tool promised"
                )
            continue

        if field in PATH_FIELDS and ABSOLUTE.match(value):
            found.append(
                f"{'.'.join(path)} is an absolute path; the model is given"
                " root-relative paths and opaque ids"
            )

    return tuple(found)


def check_outbound(messages, *, policy_=None, limit=None):
    r"""Everything in a model payload that may not be sent.

    A transcript is not a tool result, so it is judged differently. Two rules:
    no raw bytes anywhere, and nothing larger than the token budget could ever
    pay for (`policy.outbound_chars`).

    It deliberately does not read the content for paths. A labelled preview may
    contain `C:\Users\someone` because a hostile file said so, and refusing the
    payload for that would let the file stop the run, which is what G8 exists
    to prevent. That a file's contents reach a transcript only through the
    capped preview path is kept by `peek_file` and G3, upstream of here.
    """
    policy_ = policy_ or policy_module.DEFAULT
    # `limit` is passed only by the mock-only tool loop (D38 addendum); every
    # other payload, the real model's batch among them, gets `outbound_chars`.
    limit = policy_.outbound_chars if limit is None else limit

    found = []
    size = 0

    for path, value in _walk(messages):
        if isinstance(value, (bytes, bytearray, memoryview)):
            found.append(
                f"{'.'.join(path) or 'the payload'} carries raw bytes; whole"
                " files never leave the PC, previews only"
            )
            continue
        if isinstance(value, str):
            size += len(value)

    if size > limit:
        found.append(
            f"the payload is {size} characters, over the"
            f" {limit} the token budget could pay for"
        )

    return tuple(found)


def require_outbound(conn, run_id, destination, messages, *, policy_=None, limit=None):
    """Let a model request go, or journal the refusal and raise."""
    reason = check_destination(destination, policy_=policy_)
    problems = () if reason else check_outbound(messages, policy_=policy_, limit=limit)

    if reason is None and not problems:
        return None

    output = reason or f"{GUARD_ID}: " + "; ".join(problems)

    journal.append(
        conn,
        run_id,
        actor="guard",
        event=SEND_REFUSED,
        rule_or_guard_id=GUARD_ID,
        input_=_host_of(destination),
        output_=output,
    )
    raise DataWouldLeave(output)


def require(conn, run_id, destination, payload, *, policy_=None):
    """Let a request go, or journal the refusal and raise.

    The journal line names the destination and the fields at fault, never a
    value: a refusal that quoted the payload would put the payload somewhere
    new, which is the opposite of the point.
    """
    reason = check_destination(destination, policy_=policy_)
    problems = () if reason else check_payload(payload, policy_=policy_)

    if reason is None and not problems:
        return None

    output = reason or f"{GUARD_ID}: " + "; ".join(problems)

    journal.append(
        conn,
        run_id,
        actor="guard",
        event=SEND_REFUSED,
        rule_or_guard_id=GUARD_ID,
        input_=_host_of(destination),
        output_=output,
    )
    raise DataWouldLeave(output)
