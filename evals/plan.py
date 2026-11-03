"""The plan-line shape the eval runner builds, as plain data.

The file id is the one `scan_folder` hands out (`scan-0001` and so on). The M1
interim, where the id was the file name, was retired at M3; the eval runner
reads the stored scan to map an id back to a name.

**The validation that used to live here is gone (D14).** From M1 to M3 this
file carried its own `validate_line`, a second copy of what G4 would later
enforce in the engine. M4 made G4 real, so the copy was deleted in the same
pull request and this module re-exports the engine's vocabulary instead. The
eval side may depend on the engine, never the other way round.

To check a line, call the guard:

    from engine.guards import g4

    g4.problems(line)                      # one line, as a tuple of problems
    g4.check(lines, known_file_ids=ids)     # a whole proposal, numbered
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Optional

from engine.guards.g4 import (  # noqa: F401 - re-exported for the eval side
    ACTIONS,
    CATEGORIES,
    RENAME_DISABLED_REASON,
    RENAMING_ACTIONS,
)


@dataclass(frozen=True)
class PlanLine:
    file_id: str
    action: str
    category: str
    reason: str
    rule_id: str
    confidence: float
    new_name: Optional[str] = None
