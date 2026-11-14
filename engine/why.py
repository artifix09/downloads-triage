"""Why a plan line says what it says (M5 brief B.3).

For one file: the decision, the rule that fired or the model's stated reason
(labelled a claim, because it is the model's word and not the harness's), the
detector results, every guard that changed or judged the line, and what the
executor did with it. Everything comes from the store and the journal; nothing
is recomputed, so the answer is what happened rather than what would happen now.

The detector results name the detector and the sub-folder, never the match:
the same rule the journal keeps (engine/guards/g5.py).
"""

from __future__ import annotations

from engine import journal, store

GUARD_EVENTS_ACTOR = "guard"
EXECUTOR_EVENTS = ("move_done", "quarantine_done", "move_failed", "move_refused",
                   "quarantine_failed", "quarantine_refused", "restore_done", "kept")


class NotInPlan(LookupError):
    """No line of this plan names that file."""


def _resolve(conn, run_id, file):
    by_name = store.scan_ids_by_name(conn, run_id)
    if file in by_name:
        return by_name[file]
    names = store.names_by_scan_id(conn, run_id)
    if file in names:
        return file
    return None


def explain(conn, run_id, plan_id, file):
    scan_id = _resolve(conn, run_id, file)
    lines = {row["file_id"]: row for row in store.plan_lines(conn, plan_id)}
    if scan_id is None or scan_id not in lines:
        raise NotInPlan(f"{file!r} is not in plan {plan_id!r} of run {run_id!r}")

    line = lines[scan_id]
    name = store.names_by_scan_id(conn, run_id)[scan_id]
    rule_id = line["rule_id"]
    is_model = not str(rule_id).startswith("rules.")

    if line["action"] == "keep":
        decision = "keep where it is"
    elif line["action"] == "quarantine":
        decision = f"quarantine, to {line['target_relpath']}"
    else:
        decision = f"{line['action']} to {line['target_relpath']}"

    out = [
        f"{name}  (scan id {scan_id}, line {line['line_no']} of {plan_id})",
        f"  decision  : {decision}",
        f"  category  : {line['category']}",
        f"  rule      : {rule_id}",
    ]
    if is_model:
        out.append(f"  reason    : {line['reason']}")
        out.append("              (the model's claim, not a fact the harness checked)")
    else:
        out.append(f"  reason    : {line['reason']}")
    out.append(f"  confidence: {line['confidence']:.2f}")

    # M6 B.3: the host only (engine/zone.py), never the URL. A fact shown to
    # the person; it changes no rule.
    scan_row = store.scan_file(conn, run_id, scan_id)
    source = scan_row["download_source"] if scan_row is not None else None
    out.append(f"  download  : {source or 'not known'}")

    flags = store.scan_flags(conn, run_id, scan_id=scan_id)
    if flags:
        found = ", ".join(
            f"{flag['detector_id']} ({flag['subfolder'] or 'no sub-folder'})" for flag in flags
        )
        out.append(f"  detectors : flagged important by detector {found}")
    else:
        out.append("  detectors : no detector flagged it")

    entries = [e for e in journal.entries(conn, run_id) if e["input"] == scan_id]
    guards = [e for e in entries if e["actor"] == GUARD_EVENTS_ACTOR]
    if guards:
        out.append("  guards    :")
        for entry in guards:
            out.append(f"    {entry['rule_or_guard_id'] or '-'}: {entry['event']}: {entry['output']}")
    else:
        out.append("  guards    : no guard changed it")

    approval = store.approval_for_plan(conn, plan_id)
    out.append(
        f"  approval  : {approval['approval_id']} by {approval['approved_by']}"
        if approval else "  approval  : not approved"
    )

    done = [e for e in entries if e["actor"] == "executor" and e["event"] in EXECUTOR_EVENTS]
    if done:
        out.append("  executor  :")
        for entry in done:
            out.append(f"    {entry['event']}: {entry['path_after'] or entry['output'] or ''}")
    else:
        out.append("  executor  : nothing done to it")
    return "\n".join(out)
