"""The validate node: the merged plan, judged before a person sees it.

D36 (3): every model line goes through G4, G5, G6, G7 and D30 exactly like a
tool-loop line. In order:

1. The merge's own events (D30, D31, D32, G6, unknown ids) are journaled, one
   entry per file, under the guard or decision that caused each.
2. Backstop. D30: a model line that still asks for a quarantine becomes Needs
   your look. G6: any line under the floor becomes Needs your look. The merge
   already did both; this catches a merge bug, and every change it makes is
   journaled as a change.
3. G4 on every line, with the scan's ids as the only known ids, and G4's
   coverage check: one line per scanned file. A refusal stops the run. No plan
   is stored, so there is nothing to approve.
4. The plan is stored, and G5 runs on it. A refusal marks the stored plan
   refused, which store.approve_plan will never approve.
5. G7's volume, for the approve node to act on.

Nothing here moves a file or calls a model.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Optional

from engine import journal, model_batch, policy as policy_module, rules_planner, store
from engine.guards import g4, g5, g6, g7

MODEL_EVENT = "model_line_event"
CHANGED = "plan_line_changed"
PLAN_VALIDATED = "plan_validated"

D30_REASON = "the model can never cause a quarantine (D30)"

# Which guard or decision each merge event belongs to.
EVENT_OWNER = {
    model_batch.EV_OMITTED: "D32",
    model_batch.EV_NOT_UPGRADE: "D31",
    model_batch.EV_INVALID: "D31",
    model_batch.EV_NO_SUBFOLDER: "G4",
    model_batch.EV_D30: "D30",
    model_batch.EV_G6: "G6",
    model_batch.EV_UNKNOWN_ID: "G4",
    model_batch.EV_DUPLICATE: "G4",
}


@dataclass(frozen=True)
class Validated:
    plan_id: Optional[str]
    digest: Optional[str]
    volume: Optional[g7.Volume]
    stop_reason: Optional[str]
    changed: int = 0


def _is_rule_line(line, rule_lines):
    """A line is a rule's only if the rules planner made that very line for
    that file. In the tool loop the model writes each line's rule id, so a
    `rules.` prefix alone is a claim, not a fact (M7)."""
    if not str(line.get("rule_id") or "").startswith("rules."):
        return False
    made = rule_lines.get(line.get("file_id"))
    return made is not None and all(
        made.get(field) == line.get(field)
        for field in ("rule_id", "action", "category", "target_relpath"))


def journal_events(conn, run_id, events):
    for event in events:
        detail = event.get("detail")
        journal.append(
            conn, run_id, actor="guard", event=MODEL_EVENT,
            rule_or_guard_id=EVENT_OWNER.get(event["event"], "G4"),
            input_=str(event["file_id"])[:64],
            output_=event["event"] if detail is None else f"{event['event']}: {detail}",
        )


def _changed(conn, run_id, line, guard_id, why):
    journal.append(
        conn, run_id, actor="guard", event=CHANGED, rule_or_guard_id=guard_id,
        input_=line["file_id"], output_=why,
    )


def _backstop(conn, run_id, lines, floor, person_ids=frozenset(), rule_lines=None):
    rule_lines = rule_lines or {}
    out, changed = [], 0
    for line in lines:
        # D30 binds the model. A line the person edited is exempt, and which
        # lines those are comes from the harness (`person_ids`), never from a
        # line's own rule id, which a model in the tool loop can write.
        if not _is_rule_line(line, rule_lines) and line.get("file_id") not in person_ids and (
            line.get("action") == "quarantine" or line.get("category") == rules_planner.QUARANTINE
        ):
            line = g6.to_needs_your_look(line, D30_REASON)
            _changed(conn, run_id, line, "D30", D30_REASON)
            changed += 1
        result = g6.apply(line, floor=floor)
        if result.changed:
            _changed(conn, run_id, line, g6.GUARD_ID,
                     f"{g6.REASON}; confidence {result.confidence:.2f}")
            changed += 1
        out.append(result.line)
    return out, changed


def validate(conn, run_id, root, plan_id, lines, events, *, policy_=None,
             person_ids=frozenset()):
    policy_ = policy_ or policy_module.DEFAULT

    journal_events(conn, run_id, events)
    rule_lines = {row["file_id"]: row for row in rules_planner.plan_rows(conn, run_id, root)}
    lines, changed = _backstop(conn, run_id, list(lines), policy_.confidence_floor,
                               person_ids, rule_lines)

    scan_ids = {row["scan_id"] for row in store.scan_files(conn, run_id)}
    refusals = g4.check(lines, policy_=policy_, known_file_ids=scan_ids)
    refusals += g4.coverage(lines, scan_ids)
    if refusals:
        g4.record(conn, run_id, refusals)
        return Validated(None, None, None, f"G4 refused {len(refusals)} line(s)", changed)

    rules_planner.write_plan(conn, run_id, plan_id, lines, rename_enabled=policy_.rename_enabled)

    flagged = g5.check(conn, run_id, plan_id)
    if flagged:
        store.set_plan_status(conn, plan_id, store.PLAN_REFUSED)
        return Validated(plan_id, None, None, f"G5 refused {len(flagged)} line(s)", changed)

    volume = g7.check(lines, policy_=policy_)
    digest = store.plan_lines_digest(conn, plan_id)
    journal.append(
        conn, run_id, actor="guard", event=PLAN_VALIDATED, input_=plan_id,
        output_=(
            f"{len(lines)} line(s), {changed} changed by validation;"
            f" quarantine {volume.quarantined} ({volume.share:.1%},"
            f" {volume.quarantined_bytes:,} bytes); second confirmation"
            f" {'needed' if volume.over else 'not needed'}; digest {digest}"
        ),
    )
    return Validated(plan_id, digest, volume, None, changed)
