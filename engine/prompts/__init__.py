"""The versioned system prompts (M5 brief B.2).

"The system prompt lives in its own versioned file. Its version and the
model's digest are journaled at the start of every run."

A prompt file holds exactly the text the model is sent, with three named
holes the harness fills: `{codes}` (the fact codes), `{warning}` (G8's
once-only warning with this run's token, D35) and `{subfolders}`. From
classify-v3 (D43) a fourth, `{categories}`, lists the category codes; it is
always passed, and the older prompts simply do not use it. Nothing
from a file name or a preview is ever put into a template: those go in the
user message, inside the envelope.

The version is the file's name; the sha256 is of its bytes, so an edit that
forgot to bump the name still shows up in the journal as a different prompt.
A new wording is a new file (classify-v2.md), never an edit of an old one.
"""

from __future__ import annotations

import hashlib
from dataclasses import dataclass
from pathlib import Path

HERE = Path(__file__).resolve().parent
HOLES = ("codes", "warning", "subfolders")


@dataclass(frozen=True)
class Prompt:
    version: str
    sha256: str
    template: str

    def render(self, **values):
        missing = set(HOLES) - set(values)
        if missing:
            raise KeyError(f"prompt {self.version} needs {', '.join(sorted(missing))}")
        return self.template.format(**values)

    def header(self):
        return f"{self.version} sha256 {self.sha256[:12]}"


def load(version):
    raw = (HERE / f"{version}.md").read_bytes()
    text = raw.decode("utf-8").rstrip("\n")
    return Prompt(version=version, sha256=hashlib.sha256(raw).hexdigest(), template=text)


# classify-v3 (D43, 2026-11-18): the answer in short keys with a short reason,
# and the category codes; v1 and v2 are kept unchanged.
# classify-v4 (D45, 2026-11-18): plain answer lines, id|code|subfolder|
# confidence|reason, with one-letter codes; v1 to v3 are kept unchanged.
# classify-v5 (D46, 2026-11-26): an I line must name its sub-folder, and a
# second example shows one; v1 to v4 are kept unchanged.
CLASSIFY = load("classify-v5")
