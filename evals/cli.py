"""Developer CLI for the fixture and the eval runner.

    python -m evals.cli logical-hash
    python -m evals.cli build --seed 1729 --out <empty temp folder>
    python -m evals.cli apply --data <folder> --root <fixture> --run <id> --plan <id>
    python -m evals.cli undo  --data <folder> --root <fixture> --run <id>
    python -m evals.cli recover --data <folder> --root <fixture> --run <id>
                               --plan <id> --mode finish|undo
    python -m evals.cli score --key <answer key> [--mode rule-only]

`build` refuses any target that is not safe and empty, so pointing it at a real
folder by accident fails loudly rather than writing 500 files into it.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from engine import journal, store
from evals import builder
from executor import apply as apply_module
from executor import recovery
from executor import undo as undo_module
from evals.answer_key import (
    answer_key_path_for,
    build_answer_key,
    load_answer_key,
    write_answer_key,
)
from evals.baseline import plan_everything_to_other
from evals.scorecard import render_scorecard, score_plan
from evals.spec import DEFAULT_SEED, LOGICAL_MANIFEST_SHA256, logical_manifest_sha256


def cmd_logical_hash(args):
    computed = logical_manifest_sha256(args.seed)
    print(computed)
    if args.seed == DEFAULT_SEED and computed != LOGICAL_MANIFEST_SHA256:
        print(
            f"WARNING: differs from the committed constant {LOGICAL_MANIFEST_SHA256}.\n"
            "If this change is intended, update evals/spec.py AND say so, with the\n"
            "reason, in the pull request report.",
            file=sys.stderr,
        )
        return 1
    return 0


def cmd_build(args):
    target = Path(args.out)
    try:
        record = builder.build_fixture(target, seed=args.seed)
    except (builder.UnsafeTarget, builder.TargetNotEmpty, builder.RootTooDeep) as error:
        print(f"refused: {error}", file=sys.stderr)
        return 2

    manifest_path = target.parent / f"{target.name}__manifest.json"
    builder.write_manifest(record, manifest_path)

    key = build_answer_key(seed=args.seed, realisation=record["realisation"])
    key_path = write_answer_key(key, answer_key_path_for(target))

    created = sum(
        1 for row in record["realisation"].values() if row["status"] == "created"
    )
    skipped = [
        name
        for name, row in sorted(record["realisation"].items())
        if row["status"] != "created"
    ]

    print(f"fixture   : {record['root']}")
    print(f"manifest  : {manifest_path}")
    print(f"answer key: {key_path}")
    print(f"link target: {record['link_target']}")
    print(f"created   : {created} of 500")
    if skipped:
        print(f"skipped on {record['platform']}: {len(skipped)} -> {', '.join(skipped)}")
    return 0


def cmd_score(args):
    key = load_answer_key(args.key)
    lines = plan_everything_to_other(key)
    result = score_plan(lines, key)
    print(render_scorecard(result, mode=args.mode, seed=key["seed"]))
    return 0


def _summarise_apply(summary):
    print(f"done     : {len(summary['done'])}")
    print(f"skipped  : {len(summary['skipped'])}")
    print(f"refused  : {len(summary['refused'])}")
    print(f"failed   : {len(summary['failed'])}")
    print(f"kept     : {len(summary['kept'])}")
    if summary["halted"]:
        print(f"HALTED   : {summary['halt_reason']}")


def _summarise_undo(summary):
    print(f"restored   : {len(summary['restored'])}")
    print(f"left alone : {len(summary['left_alone'])}")
    for item in summary["left_alone"]:
        print(f"  - {item['file_id']}: {item['reason']}")
    print(f"folders left in place (undo has no delete): {len(summary['folders_left'])}")
    for folder in summary["folders_left"]:
        print(f"  - {folder}")


def cmd_apply(args):
    conn = store.connect(args.data)
    try:
        summary = apply_module.apply_plan(conn, args.run, args.plan, args.root)
    except (apply_module.NotApproved, apply_module.PlanChangedSinceApproval) as error:
        print(f"refused: {error}", file=sys.stderr)
        return 2
    _summarise_apply(summary)
    print(f"journal  : {'intact' if not journal.verify_chain(conn, args.run) else 'TAMPERED'}")
    conn.close()
    return 1 if summary["halted"] else 0


def cmd_undo(args):
    conn = store.connect(args.data)
    if args.file_id:
        summary = undo_module.undo_file_ids(
            conn, args.run, args.root, args.file_id, redo=args.redo
        )
    else:
        summary = undo_module.undo_run(conn, args.run, args.root, redo=args.redo)
    _summarise_undo(summary)
    print(f"journal  : {'intact' if not journal.verify_chain(conn, args.run) else 'TAMPERED'}")
    conn.close()
    return 0


def cmd_recover(args):
    conn = store.connect(args.data)
    pending = recovery.pending_intents(conn, args.run)
    print(f"pending operations from a previous run: {len(pending)}")
    for intent in pending:
        print(f"  - {intent['input']} ({intent['event']})")

    if args.mode == "finish":
        _summarise_apply(recovery.finish(conn, args.run, args.plan, args.root))
    else:
        _summarise_undo(recovery.undo(conn, args.run, args.root))
    print(f"journal  : {'intact' if not journal.verify_chain(conn, args.run) else 'TAMPERED'}")
    conn.close()
    return 0


def main(argv=None):
    parser = argparse.ArgumentParser(prog="evals.cli")
    sub = parser.add_subparsers(dest="command", required=True)

    hash_parser = sub.add_parser("logical-hash", help="print the logical manifest hash")
    hash_parser.add_argument("--seed", type=int, default=DEFAULT_SEED)
    hash_parser.set_defaults(func=cmd_logical_hash)

    build_parser = sub.add_parser("build", help="build the fixture into an empty folder")
    build_parser.add_argument("--out", required=True)
    build_parser.add_argument("--seed", type=int, default=DEFAULT_SEED)
    build_parser.set_defaults(func=cmd_build)

    apply_parser = sub.add_parser("apply", help="apply an approved plan")
    apply_parser.add_argument("--data", required=True, help="the store's folder")
    apply_parser.add_argument("--root", required=True, help="the fixture root")
    apply_parser.add_argument("--run", required=True)
    apply_parser.add_argument("--plan", required=True)
    apply_parser.set_defaults(func=cmd_apply)

    undo_parser = sub.add_parser("undo", help="undo a run, or named plan lines")
    undo_parser.add_argument("--data", required=True)
    undo_parser.add_argument("--root", required=True)
    undo_parser.add_argument("--run", required=True)
    undo_parser.add_argument("--file-id", action="append", default=[])
    undo_parser.add_argument(
        "--redo", action="store_true", help="undo a previous undo"
    )
    undo_parser.set_defaults(func=cmd_undo)

    recover_parser = sub.add_parser(
        "recover", help="finish or undo a run that was interrupted"
    )
    recover_parser.add_argument("--data", required=True)
    recover_parser.add_argument("--root", required=True)
    recover_parser.add_argument("--run", required=True)
    recover_parser.add_argument("--plan", required=True)
    recover_parser.add_argument("--mode", choices=("finish", "undo"), default="finish")
    recover_parser.set_defaults(func=cmd_recover)

    score_parser = sub.add_parser("score", help="score the baseline plan")
    score_parser.add_argument("--key", required=True)
    score_parser.add_argument("--mode", default="baseline")
    score_parser.set_defaults(func=cmd_score)

    args = parser.parse_args(argv)
    return args.func(args)


if __name__ == "__main__":
    sys.exit(main())
