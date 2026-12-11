"""The developer CLI: the whole loop with no model and no app.

    python -m engine.dev scan    --data <dir> --root <fixture> --run <id>
    python -m engine.dev plan    --data <dir> --root <fixture> --run <id> --plan <id>
    python -m engine.dev preview --data <dir> --run <id> --plan <id>
    python -m engine.dev approve --data <dir> --run <id> --plan <id>
    python -m engine.dev apply   --data <dir> --root <fixture> --run <id> --plan <id>
    python -m engine.dev summary --data <dir> --run <id> [--plan <id>]
    python -m engine.dev run     --data <dir> --root <fixture> --run <id> --plan <id>
    python -m engine.dev why     --data <dir> --run <id> --plan <id> --file <name or scan id>

**It cannot be pointed at a real folder.** Every command resolves the root and
refuses it unless it is under the system temporary folder, and the refusal
happens before the store is opened, so a refused command does not even leave a
database behind. The commands that take no `--root` read it back off the run and
check that, because a run stored last week whose root is now somebody's real
folder is exactly the case an argument check would miss.

That is deliberately stricter than the shipped product will be. By M7 the root
is the person's real Downloads folder and the protection is G1 plus the
approval step. Until then there is no reason for any of this to be able to
reach a real file, and "no reason to" is worth turning into "cannot".

`--yes` skips the approval prompt. It exists for the tests; a person gets the
prompt.
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from engine import flagging, journal, rules_planner, safe_root, scan as scan_module, store, why
from engine.guards import g5
from executor import apply as apply_module


def _check_root(root):
    """The two refusals, before anything else happens."""
    resolved = safe_root.require_temp_root(root)
    safe_root.refuse_user_folder(resolved)
    return resolved


def _root_for(args):
    """The root this command works on, checked.

    From `--root` when the command takes one, otherwise from the run it was
    given. Either way it goes through the same two refusals.
    """
    if getattr(args, "root", None):
        return _check_root(args.root)

    # Read the stored root without going through `store.connect`, which would
    # create the data folder: a command about to be refused should leave
    # nothing behind.
    database = Path(args.data) / store.DB_NAME
    if not database.exists():
        raise safe_root.NotATempRoot(
            f"no store at {database}, so there is no run to read a root from."
            " Run `scan` first."
        )

    conn = store.connect(args.data)
    try:
        run = store.get_run(conn, args.run)
    finally:
        conn.close()

    if run is None:
        raise safe_root.NotATempRoot(
            f"no run {args.run!r} in {args.data}, so there is no root to check"
        )

    return _check_root(run["root"])


def _open(args, root):
    conn = store.connect(args.data)
    if store.get_run(conn, args.run) is None:
        store.create_run(conn, args.run, root)
    return conn


# scan.


def cmd_scan(args):
    root = _root_for(args)
    conn = _open(args, root)

    summary = scan_module.scan(conn, args.run, root)
    flags = flagging.flag_scan(conn, args.run, root)

    print(f"root     : {summary['root']}")
    print(f"scanned  : {summary['files']} file(s) in {summary['pages']} page(s)")
    if summary["capped"]:
        print(f"CAPPED   : stopped at the {summary['cap']}-file limit")
    print(
        f"flagged  : {flags['flagged']} important"
        f" ({flags['from_content']} from contents,"
        f" {flags['needs_ocr']} from the name only, not read by OCR)"
    )
    ocr_counts = flags["ocr"]
    print(
        f"ocr      : {ocr_counts['read']} image(s) read in {ocr_counts['seconds']} s"
        f" of {ocr_counts['cap_seconds']} s; {ocr_counts['capped']} over the cap,"
        f" {ocr_counts['too_large']} over the size limit, {ocr_counts['failed']} unreadable"
    )

    if summary["skipped"]:
        print(f"skipped  : {len(summary['skipped'])}")
        for item in summary["skipped"]:
            print(f"  - {item['name']}: {item['reason']}")

    print(f"folders left as they are: {len(summary['folders'])}")
    for folder in summary["folders"]:
        ours = " (created by this app)" if folder["is_app_folder"] else ""
        print(f"  - {folder['name']}{ours}")

    if flags["failures"]:
        print(f"unreadable: {len(flags['failures'])}")
        for failure in flags["failures"]:
            print(f"  - {failure['scan_id']}: {failure['error']}")

    conn.close()
    return 0


# plan.


def cmd_plan(args):
    root = _root_for(args)
    conn = _open(args, root)

    if not store.scan_files(conn, args.run):
        print(
            f"run {args.run!r} has no scan; run `scan` first", file=sys.stderr
        )
        conn.close()
        return 2

    rows = rules_planner.plan_rows(conn, args.run, root)
    stats = rules_planner.write_plan(conn, args.run, args.plan, rows)

    print(f"plan     : {stats['plan_id']} ({stats['lines']} lines)")
    print(f"moves    : {stats['moves']}")
    print(f"quarantine: {stats['quarantines']}")
    print("by rule  :")
    for rule_id, count in sorted(stats["by_rule"].items()):
        print(f"  {count:5d}  {rule_id}")

    conn.close()
    return 0


# preview.


def _describe(conn, run_id, line, names):
    name = names.get(line["file_id"], line["source_relpath"])
    target = line["target_relpath"] or "(stays where it is)"
    return f"  {name}\n      -> {target}\n      {line['rule_id']}: {line['reason']}"


def cmd_preview(args):
    _root_for(args)
    conn = store.connect(args.data)

    lines = store.plan_lines(conn, args.plan)
    if not lines:
        print(f"no plan {args.plan!r} to preview", file=sys.stderr)
        conn.close()
        return 2

    names = store.names_by_scan_id(conn, args.run)

    print(f"plan {args.plan} ({len(lines)} lines)\n")
    for line in lines:
        print(_describe(conn, args.run, line, names))

    refusals = g5.check(conn, args.run, args.plan, record=False)
    if refusals:
        print(f"\nG5 would refuse {len(refusals)} line(s):")
        for refusal in refusals:
            print(f"  - {refusal.name}: flagged by {', '.join(refusal.detector_ids)}")

    conn.close()
    return 0


# approve.


def cmd_approve(args):
    _root_for(args)
    conn = store.connect(args.data)

    if not store.plan_lines(conn, args.plan):
        print(f"no plan {args.plan!r} to approve", file=sys.stderr)
        conn.close()
        return 2

    # G5 before the person is even asked. A plan that would quarantine a
    # flagged file is not a plan anyone should be invited to approve.
    try:
        g5.require_clean(conn, args.run, args.plan)
    except g5.ImportantFileQuarantined as refusal:
        print(f"refused: {refusal}", file=sys.stderr)
        conn.close()
        return 3

    if not args.yes:
        lines = store.plan_lines(conn, args.plan)
        answer = input(f"approve {len(lines)} line(s)? type yes to confirm: ")
        if answer.strip().lower() not in ("y", "yes"):
            print("not approved; nothing was touched", file=sys.stderr)
            conn.close()
            return 1

    approval_id = f"{args.plan}-approval"
    digest = store.approve_plan(
        conn, approval_id, args.plan, approved_by=args.approved_by
    )
    journal.append(
        conn, args.run, actor="person", event="plan_approved",
        input_=args.plan, approval_id=approval_id, output_=digest,
    )

    print(f"approval : {approval_id}")
    print(f"digest   : {digest}")
    conn.close()
    return 0


# apply.


def cmd_apply(args):
    root = _root_for(args)
    conn = store.connect(args.data)

    try:
        summary = apply_module.apply_plan(conn, args.run, args.plan, root)
    except (apply_module.NotApproved, apply_module.PlanChangedSinceApproval) as error:
        print(f"refused: {error}", file=sys.stderr)
        conn.close()
        return 2

    print(f"done     : {len(summary['done'])}")
    print(f"skipped  : {len(summary['skipped'])}")
    print(f"refused  : {len(summary['refused'])}")
    print(f"failed   : {len(summary['failed'])}")
    print(f"kept     : {len(summary['kept'])}")
    if summary["halted"]:
        print(f"HALTED   : {summary['halt_reason']}", file=sys.stderr)

    conn.close()
    return 1 if summary["halted"] else 0


# summary.


def cmd_summary(args):
    _root_for(args)
    conn = store.connect(args.data)

    run = store.get_run(conn, args.run)
    entries = journal.entries(conn, args.run)
    problems = journal.verify_chain(conn, args.run)

    print(f"run      : {args.run} ({run['status']})")
    print(f"root     : {run['root']}")
    print(f"scanned  : {len(store.scan_files(conn, args.run))} file(s)")
    print(f"flagged  : {len(store.flagged_scan_ids(conn, args.run))} important")
    print(f"folders  : {len(store.scan_folders(conn, args.run))} left as they are")
    print(f"quarantine: {len(store.quarantine_entries(conn, args.run))} entry(ies)")
    print(f"journal  : {len(entries)} entries, {'intact' if not problems else 'TAMPERED'}")

    counts = {}
    for entry in entries:
        counts[entry["event"]] = counts.get(entry["event"], 0) + 1
    for event, count in sorted(counts.items()):
        print(f"  {count:5d}  {event}")

    for problem in problems:
        print(f"  PROBLEM: {problem}", file=sys.stderr)

    conn.close()
    return 1 if problems else 0


# run: the whole loop.


def cmd_why(args):
    """M5 brief B.3: why one plan line says what it says."""
    _root_for(args)
    conn = store.connect(args.data)
    try:
        print(why.explain(conn, args.run, args.plan, args.file))
    except why.NotInPlan as missing:
        print(f"why: {missing}", file=sys.stderr)
        return 1
    finally:
        conn.close()
    return 0


def cmd_run(args):
    for step in (cmd_scan, cmd_plan, cmd_preview, cmd_approve, cmd_apply, cmd_summary):
        print(f"\n--- {step.__name__.removeprefix('cmd_')} ---")
        code = step(args)
        if code != 0:
            return code
    return 0


# Every command, named here so `tests/test_dev_cli.py` can assert that each one
# is covered by a root-refusal test. A new command added without one would
# otherwise be a new way to reach a real folder, found by nobody.
COMMANDS = ("scan", "plan", "preview", "approve", "apply", "summary", "run", "why")


def main(argv=None):
    parser = argparse.ArgumentParser(
        prog="engine.dev",
        description="The whole loop with no model. Temporary roots only (M3).",
    )
    sub = parser.add_subparsers(dest="command", required=True)

    def add(name, function, *, root=True, plan=True, yes=False):
        command = sub.add_parser(name)
        command.add_argument("--data", required=True, help="the store's folder")
        command.add_argument("--run", default="run-1")
        if root:
            command.add_argument("--root", required=True, help="the fixture root")
        if plan:
            command.add_argument("--plan", default="plan-1")
        if yes:
            command.add_argument(
                "--yes",
                action="store_true",
                help="skip the approval prompt; for tests",
            )
            command.add_argument("--approved-by", default="the developer CLI")
        command.set_defaults(func=function)
        return command

    add("scan", cmd_scan, plan=False)
    add("plan", cmd_plan)
    add("preview", cmd_preview, root=False)
    add("approve", cmd_approve, root=False, yes=True)
    add("apply", cmd_apply)
    add("summary", cmd_summary, root=False)
    add("run", cmd_run, yes=True)
    add("why", cmd_why, root=False).add_argument(
        "--file", required=True, help="a file name from the scan, or its scan id"
    )

    args = parser.parse_args(argv)

    # The root check is the first thing, and a refusal is never a traceback.
    try:
        return args.func(args)
    except (safe_root.NotATempRoot, safe_root.UnsafeRoot) as refusal:
        print(f"refused: {refusal}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
