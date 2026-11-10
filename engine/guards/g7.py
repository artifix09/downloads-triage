"""G7, volume check (docs/03): "quarantining more than 30% of files, or more
than 2 GB, needs a second confirmation."

This computes the volume of a final, validated plan. The approve node asks for
the second confirmation when `over` is true; declining it ends the run with no
approval and nothing moved. Both thresholds are the policy's, and "more than"
is strict: exactly 30%, or exactly 2 GB, asks once.
"""

from __future__ import annotations

from dataclasses import dataclass, field

from engine import policy as policy_module

GUARD_ID = "G7"


@dataclass(frozen=True)
class Volume:
    total: int
    quarantined: int
    quarantined_bytes: int
    share: float
    over: bool
    reasons: tuple = field(default_factory=tuple)

    def as_dict(self):
        return {
            "total": self.total,
            "quarantined": self.quarantined,
            "quarantined_bytes": self.quarantined_bytes,
            "share": round(self.share, 4),
            "over": self.over,
            "reasons": list(self.reasons),
        }


def _quarantines(line):
    return line.get("action") == "quarantine" or line.get("category") == "Quarantine"


def check(lines, *, policy_=None):
    policy_ = policy_ or policy_module.DEFAULT
    lines = list(lines)
    total = len(lines)
    chosen = [line for line in lines if _quarantines(line)]
    size = sum(int(line.get("expected_size") or 0) for line in chosen)
    share = (len(chosen) / total) if total else 0.0

    reasons = []
    if share > policy_.volume_share:
        reasons.append(
            f"quarantines {len(chosen)} of {total} files, more than"
            f" {policy_.volume_share:.0%} (G7)"
        )
    if size > policy_.volume_bytes:
        reasons.append(
            f"quarantines {size:,} bytes, more than"
            f" {policy_.volume_bytes / 1_000_000_000:g} GB (G7)"
        )
    return Volume(total, len(chosen), size, share, bool(reasons), tuple(reasons))
