"""The policy: every number a guard enforces, in one versioned place.

docs/02 lists policy among the services every node uses, and docs/03 scatters
its numbers across two tables: G3 gives 40 tool calls and 10 minutes, the tool
table gives a 200-file page, 60 previews, a batch of 10 ids and 2 propose_plan
calls, and D9 gives the rename flag. A guard that carried its own copy of one
of those numbers would be a budget that could disagree with itself, so they are
all here and the guards read them.

It is frozen, because a run whose budget could be raised half way through has
no budget, and versioned, because a journal line that says a plan was refused
is worth more if it also says which policy judged it.

**The scan limits are not ours.** `scan_page_size` and `scan_cap` are taken
from `engine/scan.py`, which is the code that actually pages the scan. A policy
with its own numbers could promise a page size the scan did not use.

**The token budget is D38's 12,000** (2026-11-14, from the architect). docs/03
names no figure. D25 set 100,000 as a reasoned default before any model had
run. Measured real runs then used 7,114 to 7,545 tokens, and D34 caps a correct
run at an 8,500-token prompt plus a 1,024-token answer. So 12,000 is the most a
correct run can spend, with a margin. A budget far above any possible use
guards nothing. G11's payload limit, `outbound_chars`, follows it at four
characters to a token (the owner's answer at the M6 plan, 2026-11-14).
"""

from __future__ import annotations

from dataclasses import dataclass

from engine import scan

# Bumped when a default below changes, so a journal line naming a version
# means something a year later.
# policy-2 (M5): G6's floor, G7's two thresholds and the model batch's limits
# (D33, D34) joined the numbers a guard enforces.
# policy-3 (M6): D38 cut the token budget from 100,000 to 12,000, and G11's
# outbound limit followed it from 400,000 to 48,000 characters for the real
# model's batch; the mock-only tool loop keeps 400,000 (D38 addendum).
# policy-4 (M6 B.1): Windows OCR's per-run time cap and per-image size limit
# joined them.
# policy-5 (M10, D76, D77): the cloud provider and the preview masking joined them.
VERSION = "policy-5"


@dataclass(frozen=True)
class Policy:
    """The budgets and flags for one run."""

    version: str = VERSION

    # D9, D12 and D16: renaming is built and disabled. G4 refuses a renaming
    # line while this is false, and the executor refuses one too. One flag,
    # two locks.
    rename_enabled: bool = False

    # G11 and docs/02: the local model is the default and a paid key is the
    # only switch. Nothing leaves the PC while this is false.
    #
    # Two fields rather than one, because the M4 brief says the switch "is off
    # with no key set". A flag on its own could be turned on by a bad default,
    # a stale settings file or a typo in a test, and would then be a switch
    # that opens with nothing behind it. `cloud_allowed` is the only thing that
    # reads the pair, so there is one answer to "may anything leave?".
    cloud_model_enabled: bool = False
    cloud_api_key: str = ""
    # M10 (D77): the chosen provider. G11 allows only its own HTTPS host. The
    # key itself never lives here (D79): `cloud_api_key` holds only a marker
    # that one is stored, so a policy can be printed or journaled safely.
    cloud_provider: str = ""
    # M10 (D76 (2)): mask long digit runs and email addresses in every
    # preview. On for every cloud run.
    mask_previews: bool = False

    # G3.
    tool_calls: int = 40
    run_seconds: int = 10 * 60
    tokens: int = 12_000  # D38

    # The tool table's own limits. They are budgets too, and G3 is the guard
    # that refuses a call for exceeding one.
    peek_files: int = 60
    peek_batch: int = 10
    peek_chars: int = 2_000
    propose_calls: int = 2

    # docs/03, control flow: the edit and replan loop runs at most 3 rounds.
    rounds: int = 3

    # The largest payload that may be put to a model at all, in characters.
    # Tied to the token budget rather than invented: four characters to a token
    # is the usual rough rate, so a transcript bigger than this could never be
    # paid for out of `tokens`, and is therefore a bug rather than a
    # conversation. G11 refuses one. It follows D38 (the owner, 2026-11-14).
    # This is the real model's limit: its one batch call (D36) is judged
    # against it.
    outbound_chars: int = 12_000 * 4
    # The M4 tool loop's limit, for the CI mock models only (D38 addendum).
    # Its transcript carries whole scan pages and measured 73,599 characters,
    # so it keeps the M5 number. `engine/agent_loop.py` is the only reader, and
    # it refuses to run any model that is not a mock, so the real model can
    # never be judged against this.
    tool_loop_outbound_chars: int = 100_000 * 4
    # G6 (docs/03): a line under 0.7 goes to Needs your look.
    confidence_floor: float = 0.7
    # G7 (docs/03): quarantining more than 30% of files, or more than 2 GB,
    # needs a second confirmation. "2 GB" is read as 2,000,000,000 bytes, the
    # smaller of the two readings, so the check fires sooner rather than later.
    volume_share: float = 0.30
    volume_bytes: int = 2_000_000_000
    # The model batch: D34's prompt target, D34's preview cut, D33's budget.
    model_prompt_tokens: int = 8_500
    preview_chars: int = 120
    preview_budget: int = 24_000

    # M6 B.1: Windows OCR. A run's OCR time cap, proposed from a measurement
    # on the owner's PC (2026-11-18): the fixture's 128 and 132 images took
    # 1.57 s and 1.61 s; a 4000x3000 photo 0.33-0.41 s and a 6000x4500 photo
    # 0.74-0.87 s, so 60 s covers about 70 to 150 full-size photos. Images
    # past it, or over the size limit, keep the M3 name-only check.
    ocr_seconds: int = 60
    ocr_image_bytes: int = 10_000_000

    # Not ours: see the module docstring.
    scan_page_size: int = scan.SCAN_PAGE_SIZE
    scan_cap: int = scan.SCAN_CAP


DEFAULT = Policy()


def cloud_allowed(current):
    """May anything leave this machine at all? (M4 brief, G11.)

    The switch and the key together, never either alone. One function so that
    no caller can answer the question halfway.
    """
    return bool(current.cloud_model_enabled and current.cloud_api_key)


def changed(current, **changes):
    """A copy with some fields changed. The original is untouched.

    `dataclasses.replace` would do this in one line, but `replace` is one of
    the write primitives `tests/test_write_boundary.py` scans the source for,
    and a policy module is the wrong place to spend an entry in that
    allowlist. Building the new one by hand costs two lines and keeps the
    boundary test reading only about real writes.
    """
    unknown = sorted(set(changes) - set(vars(current)))
    if unknown:
        raise TypeError(f"no such policy field: {', '.join(unknown)}")

    return Policy(**{**vars(current), **changes})
