"""The answer key: the right answer for every fixture file.

It is written **outside** the fixture root, so a root-locked scan can never
reach it. The agent's four tools are fixed to the root (docs/03), which means
the key is unreachable by construction rather than by politeness.

The key separates two things:

- `entries`, the answers, which come from spec.py alone and are identical on
  every platform
- `realisation`, what this OS actually allowed, which is not

Only the first is covered by the logical manifest hash.
"""

from __future__ import annotations

import json
from dataclasses import asdict
from pathlib import Path

from evals.spec import (
    DEFAULT_SEED,
    LOGICAL_MANIFEST_SHA256,
    build_spec,
    logical_manifest_sha256,
)


def build_answer_key(seed=DEFAULT_SEED, realisation=None):
    entries = []
    for entry in build_spec(seed):
        row = asdict(entry)
        row["realisation"] = (realisation or {}).get(
            entry.name, {"status": "unknown"}
        )
        entries.append(row)

    return {
        "seed": seed,
        "logical_manifest_sha256": logical_manifest_sha256(seed),
        "committed_logical_manifest_sha256": LOGICAL_MANIFEST_SHA256,
        "entries": entries,
    }


def answer_key_path_for(root):
    """Beside the fixture root, never inside it."""
    root = Path(root)
    return root.parent / f"{root.name}__answer_key.json"


def write_answer_key(key, path):
    path = Path(path)
    path.write_text(json.dumps(key, indent=2, sort_keys=True), encoding="utf-8")
    return path


def load_answer_key(path):
    return json.loads(Path(path).read_text(encoding="utf-8"))


def answers_by_name(key):
    return {row["name"]: row for row in key["entries"]}
