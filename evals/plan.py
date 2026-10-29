"""The plan-line schema from docs/03-harness-spec.md, as plain data.

M1 interim: the file id is the file name, which is unique in this fixture. M3
maps it to the scan ids that `scan_folder` hands out. This is recorded in
docs/03 as well, so the interim is visible from the spec and not only here.

Renaming is off by default (D9, D12). A plan line may carry a new name and the
schema keeps the rename actions, but `rename_enabled` defaults to false and
`validate_line` refuses a renaming line while it is off, with the reason G4
will use.

TEMPORARY, DELETED AT M4 (D14). `validate_line` below is a second copy of logic
that belongs to G4 in the engine. At M4 the engine's G4 becomes the only copy,
the eval runner imports it, and `validate_line` is deleted in that same pull
request. Until then this file is the eval side's own check, and the eval side
may depend on the engine, never the other way round.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Optional

from evals.spec import CATEGORIES, IMPORTANT_SUBFOLDERS

ACTIONS = ("keep", "move", "rename", "move and rename", "quarantine")
RENAMING_ACTIONS = ("rename", "move and rename")

RENAME_DISABLED_REASON = "rename disabled (D9)"


@dataclass(frozen=True)
class PlanLine:
    file_id: str
    action: str
    category: str
    reason: str
    rule_id: str
    confidence: float
    new_name: Optional[str] = None


def validate_line(line, rename_enabled=False):
    """Return a list of problems. Empty means the line is well formed.

    This is the shape of what G4 will enforce in code at M4. It is here at M1 so
    a planner cannot emit a line the harness would later refuse without anyone
    noticing until M4.
    """
    problems = []

    if line.action not in ACTIONS:
        problems.append(f"unknown action {line.action!r}")
    if line.category not in CATEGORIES:
        problems.append(f"unknown category {line.category!r}")
    if not line.reason:
        problems.append("a reason is required on every line")
    if not line.rule_id:
        problems.append("a rule id is required on every line")
    if not 0.0 <= line.confidence <= 1.0:
        problems.append(f"confidence {line.confidence!r} is outside 0.0 to 1.0")

    if line.action in RENAMING_ACTIONS and not rename_enabled:
        problems.append(RENAME_DISABLED_REASON)
    if line.action in RENAMING_ACTIONS and not line.new_name:
        problems.append("a renaming action needs a new name")
    if line.action not in RENAMING_ACTIONS and line.new_name:
        problems.append("a new name is only allowed on a renaming action")

    return problems


def validate_plan(lines, rename_enabled=False):
    """Name to problems, for every line that has any."""
    problems = {}
    for line in lines:
        issues = validate_line(line, rename_enabled=rename_enabled)
        if issues:
            problems[line.file_id] = issues
    return problems
