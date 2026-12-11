"""Applying an approved plan.

Nothing happens here without an approval that still matches. Two refusals come
before any file is touched:

- **no approval at all.** The run stops before the first operation.
- **the plan changed after it was approved.** The approval is bound to a sha256
  over every column of every plan line, the harness-resolved target path and
  expected hash included, so a plan whose wording is untouched but whose
  destination has been rewritten is caught as readily as an obvious edit.

Both are journaled, because a refusal nobody can find is a refusal that might
as well not have happened.

Renaming is off in version 1 (D9, D12). G4 will refuse a renaming line at M4;
until then this module refuses it, on the principle that the component which
would do the damage is the right one to say no.

Two stop conditions from docs/03 live here: three executor failures in a row,
and a disk-full halt. Both end the run with Undo offered rather than carrying
on through a filesystem that has stopped cooperating.
"""

from __future__ import annotations

from pathlib import Path

from engine import journal, stop as stop_module, store
from executor import fault, operations

APPROVAL_MISSING = "approval.missing"
APPROVAL_STALE = "approval.changed"

RENAME_DISABLED = "rename disabled (D9)"
UNSUPPORTED_ACTION = "unsupported-action"

# docs/03, stop conditions: "three executor failures in a row".
MAX_CONSECUTIVE_FAILURES = 3

RENAMING_ACTIONS = ("rename", "move and rename")
APPLIED_ACTIONS = ("move", "quarantine")


class NotApproved(Exception):
    """The plan has no approval. Nothing was touched."""


class PlanChangedSinceApproval(Exception):
    """The plan's lines no longer hash to what was approved."""


def _empty_summary():
    return {
        "done": [],
        "skipped": [],
        "refused": [],
        "failed": [],
        "kept": [],
        "halted": False,
        "halt_reason": None,
        "stopped": False,
    }


def check_approval(conn, run_id, plan_id):
    """The approval this plan may be applied under, or a journaled refusal."""
    approval = store.approval_for_plan(conn, plan_id)
    if approval is None:
        journal.append(
            conn,
            run_id,
            actor="guard",
            event="plan_refused",
            rule_or_guard_id=APPROVAL_MISSING,
            input_=plan_id,
            output_="the plan has no approval, so nothing may be applied",
        )
        raise NotApproved(
            f"plan {plan_id!r} has no approval; nothing was touched"
        )

    digest = store.plan_lines_digest(conn, plan_id)
    if digest != approval["plan_lines_sha256"]:
        journal.append(
            conn,
            run_id,
            actor="guard",
            event="plan_refused",
            rule_or_guard_id=APPROVAL_STALE,
            input_=plan_id,
            approval_id=approval["approval_id"],
            output_=(
                "the plan's lines have changed since they were approved:"
                f" approved {approval['plan_lines_sha256'][:12]},"
                f" now {digest[:12]}"
            ),
        )
        raise PlanChangedSinceApproval(
            f"plan {plan_id!r} changed after approval {approval['approval_id']!r};"
            " nothing was touched"
        )

    return approval


def _refuse_line(conn, run_id, root, line, reason, approval_id, guard_id):
    source = Path(root) / line["source_relpath"]
    journal.append(
        conn,
        run_id,
        actor="guard",
        event="line_refused",
        path_before=source,
        rule_or_guard_id=guard_id,
        input_=line["file_id"],
        approval_id=approval_id,
        output_=reason,
    )
    return operations.Result(
        status=operations.REFUSED,
        operation=line["action"],
        path_before=str(source),
        reason=reason,
        guard_id=guard_id,
    )


def _halt(conn, run_id, summary, reason, approval_id):
    summary["halted"] = True
    summary["halt_reason"] = reason
    journal.append(
        conn,
        run_id,
        actor="executor",
        event="run_halted",
        approval_id=approval_id,
        output_=reason,
    )
    store.set_run_status(conn, run_id, "halted", finished_at=store.now())
    return summary


RUN_STOPPED = "run_stopped"


def _stop(conn, run_id, summary, completed, approval_id, should_stop):
    """The person pressed Stop (M7 B.2): nothing more moves. What already
    moved stays moved, and the graph offers Undo, as after a halt."""
    reason = (f"the person pressed Stop after {completed} operation(s); what moved"
              " stays moved and Undo is offered")
    summary["halted"] = True
    summary["stopped"] = True
    summary["halt_reason"] = reason
    stop_module.journal_request(conn, run_id, should_stop)
    journal.append(conn, run_id, actor="executor", event=RUN_STOPPED,
                   approval_id=approval_id, output_=reason)
    store.set_run_status(conn, run_id, "stopped", finished_at=store.now())
    return summary


def apply_plan(conn, run_id, plan_id, root, *, skip_file_ids=(), should_stop=None):
    """Apply every line of an approved plan. Returns a summary.

    `should_stop`, when given, is asked before every line; once it answers
    yes, nothing more is touched."""
    fault.announce(conn, run_id)

    approval = check_approval(conn, run_id, plan_id)
    approval_id = approval["approval_id"]

    journal.append(
        conn,
        run_id,
        actor="executor",
        event="apply_started",
        input_=plan_id,
        approval_id=approval_id,
    )

    summary = _empty_summary()
    skip_file_ids = set(skip_file_ids)
    completed = 0
    consecutive_failures = 0

    for line in store.plan_lines(conn, plan_id):
        if should_stop is not None and should_stop():
            return _stop(conn, run_id, summary, completed, approval_id, should_stop)
        file_id = line["file_id"]
        if file_id in skip_file_ids:
            continue

        action = line["action"]

        if action == "keep":
            journal.append(
                conn,
                run_id,
                actor="executor",
                event="kept",
                path_before=Path(root) / line["source_relpath"],
                input_=file_id,
                approval_id=approval_id,
                output_="left where it is",
            )
            summary["kept"].append(file_id)
            continue

        if action in RENAMING_ACTIONS:
            summary["refused"].append(
                _refuse_line(
                    conn, run_id, root, line, RENAME_DISABLED, approval_id, "D12"
                )
            )
            continue

        if action not in APPLIED_ACTIONS:
            summary["refused"].append(
                _refuse_line(
                    conn,
                    run_id,
                    root,
                    line,
                    f"{UNSUPPORTED_ACTION}: {action!r}",
                    approval_id,
                    "G4",
                )
            )
            continue

        try:
            fault.before_operation(completed)
        except fault.DiskFull as error:
            return _halt(
                conn,
                run_id,
                summary,
                f"disk full after {completed} operations ({error});"
                " the run is halted and Undo is offered",
                approval_id,
            )

        source = Path(root) / line["source_relpath"]
        shared = {
            "approval_id": approval_id,
            "expected_sha256": line["expected_sha256"],
            "expected_size": line["expected_size"],
            "file_id": file_id,
        }

        if action == "quarantine":
            result = operations.quarantine(conn, run_id, root, source, **shared)
        else:
            result = operations.move(
                conn, run_id, root, source, Path(root) / line["target_relpath"], **shared
            )

        if result.status == operations.DONE:
            summary["done"].append(result)
            completed += 1
            consecutive_failures = 0
        elif result.status == operations.FAILED:
            summary["failed"].append(result)
            consecutive_failures += 1
            if consecutive_failures >= MAX_CONSECUTIVE_FAILURES:
                return _halt(
                    conn,
                    run_id,
                    summary,
                    f"three executor failures in a row after {completed}"
                    " operations; the run is halted and Undo is offered",
                    approval_id,
                )
        elif result.status == operations.REFUSED:
            summary["refused"].append(result)
        else:
            summary["skipped"].append(result)

    journal.append(
        conn,
        run_id,
        actor="executor",
        event="apply_finished",
        input_=plan_id,
        approval_id=approval_id,
        output_=(
            f"{len(summary['done'])} done, {len(summary['skipped'])} skipped,"
            f" {len(summary['refused'])} refused, {len(summary['failed'])} failed,"
            f" {len(summary['kept'])} kept"
        ),
    )
    store.set_run_status(conn, run_id, "applied", finished_at=store.now())
    return summary
