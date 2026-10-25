"""Developer CLI for the fixture and the eval runner.

    python -m evals.cli logical-hash
    python -m evals.cli build --seed 1729 --out <empty temp folder>
    python -m evals.cli score --key <answer key> [--mode rule-only]

`build` refuses any target that is not safe and empty, so pointing it at a real
folder by accident fails loudly rather than writing 500 files into it.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from evals import builder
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

    score_parser = sub.add_parser("score", help="score the baseline plan")
    score_parser.add_argument("--key", required=True)
    score_parser.add_argument("--mode", default="baseline")
    score_parser.set_defaults(func=cmd_score)

    args = parser.parse_args(argv)
    return args.func(args)


if __name__ == "__main__":
    sys.exit(main())
