"""One sha256 of a file, read in blocks.

It was in `executor/operations.py`, which was the only place that needed it.
M3's scanner needs the same number, and the engine reaching into the executor
would be backwards: the executor is a child process the engine starts, not a
library it imports. So the function moves down here and the executor imports
it.

`evals/evidence.py` keeps its own copy, and that is not an oversight. It is the
independent measurement behind the undo fidelity row, and a measurement that
shared code with the thing it measures would agree with it for the wrong
reason. docs/08 is explicit that the executor's own summary is a claim rather
than proof; the same applies to its hash function.

Read-only, always. This module opens files with mode `"rb"` and nothing else,
which is what keeps it clear of `tests/test_write_boundary.py`.
"""

from __future__ import annotations

import hashlib

# A megabyte at a time. Large enough that a 2 GB installer is not read in
# thousands of calls, small enough that nothing here holds a whole file.
READ_CHUNK = 1024 * 1024


def sha256_of_file(path):
    digest = hashlib.sha256()
    with open(str(path), "rb") as handle:
        for block in iter(lambda: handle.read(READ_CHUNK), b""):
            digest.update(block)
    return digest.hexdigest()
