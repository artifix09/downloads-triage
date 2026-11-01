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

**The token budget is the one number docs/03 does not give.** G3 asks for "a
token budget per run" and names no figure. 100,000 is the working default and
the reasoning is this: a run is capped at 10 minutes, the local 4B model reads
a scan summary of at most 5,000 rows and at most 60 previews of 2,000
characters each, which is about 30,000 tokens of input, and ten minutes of its
output on the machines docs/02 targets is about 36,000 more. 100,000 leaves
room for three rounds of that and still stops a runaway loop. It is recorded as
an open question in docs/07 and needs the owner's number.
"""

from __future__ import annotations

from dataclasses import dataclass

from engine import scan

# Bumped when a default below changes, so a journal line naming a version
# means something a year later.
VERSION = "policy-1"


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
    cloud_model_enabled: bool = False

    # G3.
    tool_calls: int = 40
    run_seconds: int = 10 * 60
    tokens: int = 100_000

    # The tool table's own limits. They are budgets too, and G3 is the guard
    # that refuses a call for exceeding one.
    peek_files: int = 60
    peek_batch: int = 10
    peek_chars: int = 2_000
    propose_calls: int = 2

    # docs/03, control flow: the edit and replan loop runs at most 3 rounds.
    rounds: int = 3

    # Not ours: see the module docstring.
    scan_page_size: int = scan.SCAN_PAGE_SIZE
    scan_cap: int = scan.SCAN_CAP


DEFAULT = Policy()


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
