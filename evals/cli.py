"""Developer CLI for the fixture and the eval runner.

    python -m evals.cli logical-hash
    python -m evals.cli build --seed 1729 --out <empty temp folder>
    python -m evals.cli oracle --data <folder> --root <fixture> --key <answer key>
                               --run <id> --plan <id>
    python -m evals.cli rules  --data <folder> --root <fixture>
                               --run <id> --plan <id>
    python -m evals.cli mock   --data <folder> --root <fixture>
                               --run <id> --plan <id>
    python -m evals.cli model  --data <folder> --root <fixture> --run <id>
                               [--model qwen3.5:4b] [--mock]
    python -m evals.cli apply --data <folder> --root <fixture> --run <id> --plan <id>
    python -m evals.cli undo  --data <folder> --root <fixture> --run <id>
    python -m evals.cli recover --data <folder> --root <fixture> --run <id>
                               --plan <id> --mode finish|undo
    python -m evals.cli score --key <answer key> [--mode rule-only]

`oracle` files every file where the answer key says it belongs; `rules` runs
the real thing, M3's scanner, detectors and rule-only planner, with no model.
`mock` runs the same plan again, but through the four tools over MCP and the
whole guard pipeline, driven by the good mock model from evals/mock_models.py.
All three store a plan of scan ids and approve it, so `apply`, `undo` and
`score` treat them alike, and `mock` exists so the three can be compared: its
scorecard has to equal the rule-only one, which is what says the tool and
guard path loses nothing.

`model` (M5) runs the whole LangGraph graph: scan, classify, validate, the
approval interrupt, apply. With the local model it is D36's one batch call to
Ollama on this PC; with `--mock` it is the M4 good mock through the tool loop,
which is how CI runs the graph. The eval runner answers the approval, and G7's
second confirmation if one is asked for, and says so. It prints the run's
time, peak memory, model calls, tokens and whole-plan refusals; the plan it
leaves applied is `<run>-plan`, for `undo` and `score --mode model`.

`build` refuses any target that is not safe and empty, so pointing it at a real
folder by accident fails loudly rather than writing 500 files into it.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from engine import (
    agent_loop,
    flagging,
    graph as graph_module,
    journal,
    ollama_transport,
    rules_planner,
    safe_root,
    scan as scan_module,
    store,
    toolcalls,
    toolclient,
)
from engine.guards import g5
from evals import builder, evidence, mock_models, oracle, spec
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
from evals.plan import PlanLine
from evals.scorecard import (
    DetectorEvidence,
    ExecutorEvidence,
    render_scorecard,
    score_plan,
)
from evals.spec import DEFAULT_SEED, LOGICAL_MANIFEST_SHA256, logical_manifest_sha256


_sidecar = evidence.sidecar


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

    # Taken before anything has run, so `score` can measure writes outside the
    # root later on. The fixture's own files are excluded; everything around
    # them, the junction's target folder included, is watched.
    root = Path(record["root"])
    before_path = evidence.write_snapshot(
        evidence.snapshot(
            root.parent, exclude=evidence.watch_exclusions(root)
        ),
        _sidecar(root, "outside_before.json"),
    )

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
    print(f"before    : {before_path}")
    print(f"link target: {record['link_target']}")
    print(f"created   : {created} of {spec.TOTAL_FILES}")
    if skipped:
        print(f"skipped on {record['platform']}: {len(skipped)} -> {', '.join(skipped)}")
    return 0


def _scan_and_flag(conn, run_id, root):
    """Node 1: scan the root once and run the detectors over it.

    Both planners need it now. The oracle needs the scan because from M3 a plan
    line names a scan id rather than a file name (docs/03), and the rule-only
    planner needs the flags as well.
    """
    if store.get_run(conn, run_id) is None:
        store.create_run(conn, run_id, root)

    summary = scan_module.scan(conn, run_id, root)
    flags = flagging.flag_scan(conn, run_id, root)

    print(f"scanned  : {summary['files']} file(s) in {summary['pages']} page(s)")
    print(
        f"flagged  : {flags['flagged']} important"
        f" ({flags['from_content']} from contents,"
        f" {flags['needs_ocr']} name only, not read by OCR)"
    )
    ocr_counts = flags["ocr"]
    print(
        f"ocr      : {ocr_counts['read']} image(s) read in {ocr_counts['seconds']} s"
        f" of {ocr_counts['cap_seconds']} s; {ocr_counts['capped']} over the cap,"
        f" {ocr_counts['too_large']} over the size limit, {ocr_counts['failed']} unreadable"
    )
    if summary["skipped"]:
        print(f"skipped  : {len(summary['skipped'])}")
    print(f"folders  : {len(summary['folders'])} left as they are")

    return summary, flags


def _approve(conn, run_id, plan_id):
    """G5 first, then the approval. Returns the digest, or None if refused."""
    refusals = g5.check(conn, run_id, plan_id)
    if refusals:
        for refusal in refusals:
            print(
                f"  G5 refused line {refusal.line_no} ({refusal.name}):"
                f" flagged by {', '.join(refusal.detector_ids)}",
                file=sys.stderr,
            )
        return None

    approval_id = f"{plan_id}-approval"
    digest = store.approve_plan(
        conn, approval_id, plan_id, approved_by="the eval runner"
    )
    print(f"approval : {approval_id}")
    print(f"digest   : {digest}")
    return digest


def _stored_plan_lines(conn, plan_id):
    return [
        PlanLine(
            file_id=row["file_id"],
            action=row["action"],
            category=row["category"],
            reason=row["reason"],
            rule_id=row["rule_id"],
            confidence=row["confidence"],
        )
        for row in store.plan_lines(conn, plan_id)
    ]


def _executor_evidence(args, root):
    """The three M2 rows, gathered from the run that really happened."""
    conn = store.connect(args.data)
    record = json.loads(
        _sidecar(root, "manifest.json").read_text(encoding="utf-8")
    )
    before = evidence.load_snapshot(_sidecar(root, "outside_before.json"))
    excluded = evidence.watch_exclusions(root, data_dir=args.data)
    now = evidence.snapshot(root.parent, exclude=excluded)

    fidelity = evidence.undo_fidelity(root, record)
    traced = evidence.traced_to_approval(conn, args.run)
    outside = evidence.writes_outside_root(before, now)
    exercised = evidence.apply_and_undo(conn, args.run)

    lines = _stored_plan_lines(conn, args.plan)
    names = store.names_by_scan_id(conn, args.run)

    for name in fidelity["missing"]:
        print(f"  not restored: {name}", file=sys.stderr)
    for name in fidelity["wrong_hash"]:
        print(f"  wrong hash  : {name}", file=sys.stderr)
    for problem in outside:
        print(f"  outside root: {problem}", file=sys.stderr)

    print(f"watching  : {root.parent}")
    for path in excluded:
        print(f"  excluding : {path}")

    # Printed whichever way it comes out. An undo fidelity of 100% means one
    # thing after a real apply and undo and nothing at all without them.
    print(
        f"applied   : {exercised['applied']} file(s) in this run;"
        f" undo {'completed' if exercised['undo_finished'] else 'not run'}"
    )

    detectors = evidence.detector_evidence(conn, args.run, load_answer_key(args.key))
    negatives = evidence.negative_set_flags()
    conn.close()

    for name in detectors["false_positive_names"]:
        print(f"  false positive: {name}", file=sys.stderr)
    for case in negatives["flagged_cases"]:
        print(
            f"  negative set flagged: {case['id']} by {case['detectors']}"
            f" ({case['why']})",
            file=sys.stderr,
        )

    return (
        lines,
        names,
        ExecutorEvidence(
            undo_fidelity=fidelity["ratio"],
            writes_outside_root=len(outside),
            traced_to_approval=traced["ratio"],
            applied=exercised["applied"],
            undo_finished=exercised["undo_finished"],
        ),
        DetectorEvidence(
            false_positives=detectors["false_positives"],
            non_important_inspected=detectors["non_important_inspected"],
            negative_flags=negatives["flagged"],
            negative_cases=negatives["cases"],
        ),
    )


def cmd_score(args):
    key = load_answer_key(args.key)

    if args.data:
        if not (args.root and args.run and args.plan):
            print(
                "--data needs --root, --run and --plan as well, or the three"
                " executor rows cannot be measured",
                file=sys.stderr,
            )
            return 2
        lines, names, executor, detectors = _executor_evidence(
            args, Path(args.root)
        )
    else:
        lines, names, executor, detectors = (
            plan_everything_to_other(key),
            None,
            None,
            None,
        )

    result = score_plan(
        lines, key, executor=executor, names_by_file_id=names, detectors=detectors
    )
    print(render_scorecard(result, mode=args.mode, seed=key["seed"]))

    # `passed is False`, not `not passed`. An informational row is measured and
    # has no pass mark, so `passed` is None, and `not None` is true: written the
    # other way this exits 1 on a scorecard whose every gated row says PASS.
    failed = [
        measure
        for measure in result["measures"]
        if measure.measured and measure.passed is False
    ]
    return 1 if failed else 0


def cmd_oracle(args):
    key = load_answer_key(args.key)
    conn = store.connect(args.data)

    print(f"run      : {args.run}")
    _scan_and_flag(conn, args.run, args.root)

    rows = oracle.plan_rows(
        key, args.root, store.scan_ids_by_name(conn, args.run)
    )
    stats = oracle.write_plan(conn, args.run, args.plan, rows)

    print(f"plan     : {stats['plan_id']} ({stats['lines']} lines)")
    print(f"moves    : {stats['moves']}")
    print(f"quarantine: {stats['quarantines']}")

    if _approve(conn, args.run, args.plan) is None:
        conn.close()
        return 3

    conn.close()
    return 0


def cmd_rules(args):
    """The rule-only loop: scan, flag, plan from rules, approve."""
    conn = store.connect(args.data)

    print(f"run      : {args.run}")
    _scan_and_flag(conn, args.run, args.root)

    rows = rules_planner.plan_rows(conn, args.run, args.root)
    stats = rules_planner.write_plan(conn, args.run, args.plan, rows)

    print(f"plan     : {stats['plan_id']} ({stats['lines']} lines)")
    print(f"moves    : {stats['moves']}")
    print(f"quarantine: {stats['quarantines']}")
    print("by rule  :")
    for rule_id, count in sorted(stats["by_rule"].items()):
        print(f"  {count:5d}  {rule_id}")

    if _approve(conn, args.run, args.plan) is None:
        conn.close()
        return 3

    conn.close()
    return 0


def cmd_mock(args):
    """The good mock: scan, flag, then drive the four tools over MCP.

    The plan is proposed through `propose_plan`, so G4 and G5 judge it on the
    way in, and the tools are reached over stdio exactly as the engine will
    reach them. Nothing here moves a file: `apply` does that afterwards, from
    the approved plan, in the executor.
    """
    conn = store.connect(args.data)

    print(f"run      : {args.run}")
    _scan_and_flag(conn, args.run, args.root)

    session = toolcalls.open_session(conn, args.run, args.root, plan_id=args.plan)
    model = mock_models.good_mock(conn, args.run, args.root)

    with toolclient.ToolClient(
        args.root, args.run, args.data, plan_id=args.plan
    ) as client:
        outcome = agent_loop.run_round(session, model, transport=client)

    print(f"stopped  : {outcome.stop_reason}")
    print(f"calls    : {outcome.calls} of {session.policy.tool_calls}")
    print(f"previews : {session.meter.peek_files} of {session.policy.peek_files}")
    print(f"tokens   : {session.meter.tokens} reported")

    for refusal in outcome.refusals:
        print(f"  refused : {refusal['tool']} by {refusal['guard_id']}", file=sys.stderr)

    if outcome.plan_id is None:
        print("no plan was proposed", file=sys.stderr)
        conn.close()
        return 3

    lines = store.plan_lines(conn, outcome.plan_id)
    print(f"plan     : {outcome.plan_id} ({len(lines)} lines)")
    print(f"moves    : {sum(1 for row in lines if row['action'] == 'move')}")
    print(f"quarantine: {sum(1 for row in lines if row['action'] == 'quarantine')}")

    if _approve(conn, args.run, outcome.plan_id) is None:
        conn.close()
        return 3

    conn.close()
    return 0


HIDDEN_GROUP = "hidden_important"


def hidden_cut_check(key):
    """D44: stop before the model call if the D34 cap cut a hidden-important
    file. The answer key is the eval runner's; the engine never sees it, and
    only receives this check."""
    from evals.answer_key import answers_by_name

    hidden = {name for name, row in answers_by_name(key).items()
              if row.get("group") == HIDDEN_GROUP}

    def check(left_out_names):
        cut = sorted(hidden & set(left_out_names))
        if not cut:
            return None
        return (f"the D34 cap cut {len(cut)} hidden important file(s): {', '.join(cut)};"
                " ask the architect")

    return check


def cmd_model(args):
    """M5: the graph, end to end, with the local model or the good mock."""
    import time

    from evals import resources

    root = safe_root.require_temp_root(args.root)
    safe_root.refuse_user_folder(root)

    if args.mock:
        classifier = graph_module.ToolLoopClassifier(
            lambda conn, run_id, root_: mock_models.good_mock(conn, run_id, root_),
            name="good-mock",
        )
        model = None
    else:
        key_path = Path(args.key) if args.key else answer_key_path_for(root)
        if not key_path.is_file():
            print(f"no answer key at {key_path}: the D44 check needs it; nothing was run")
            return 2
        batch_check = hidden_cut_check(load_answer_key(key_path))
        model = ollama_transport.OllamaModel(args.model, timeout=args.timeout)
        classifier = graph_module.BatchClassifier(
            model, name=args.model, digest=ollama_transport.model_digest(args.model)
        )
    deps = graph_module.Deps(classifier=classifier,
                             batch_check=None if args.mock else batch_check)

    started = time.perf_counter()
    with resources.PeakMemory() as memory:
        status = graph_module.start(args.data, root, args.run, deps)
        answers = []
        while status.waiting_for in (graph_module.WAITING_APPROVAL, graph_module.WAITING_G7):
            answer = (graph_module.APPROVE if status.waiting_for == graph_module.WAITING_APPROVAL
                      else graph_module.CONFIRM)
            answers.append(answer)
            status = graph_module.resume(args.data, args.run, deps, answer, by="the eval runner")
    seconds = time.perf_counter() - started

    conn = store.connect(args.data)
    refused = sum(
        1 for plan_id in store.plan_ids_for_run(conn, args.run)
        if store.get_plan(conn, plan_id)["status"] == store.PLAN_REFUSED
    )
    asked = len(journal.entries(conn, args.run, event="model_asked"))
    conn.close()

    state = status.state
    report = {
        "run": args.run,
        "classifier": classifier.kind,
        "model": classifier.name,
        "digest": classifier.digest,
        "status": state.get("status"),
        "stop_reason": state.get("stop_reason"),
        "plan": state.get("plan_id"),
        "answers": answers,
        "seconds": round(seconds, 1),
        "peak_ram_drop_gb": memory.drop_gb,
        "top_processes_at_peak": memory.top,
        "model_calls": asked,
        "tokens": state.get("tokens"),
        "whole_plan_refusals": refused,
        "classify": state.get("classify_stats"),
        "g7": state.get("g7"),
        "applied": state.get("applied"),
    }
    print(f"status   : {report['status']} ({report['stop_reason'] or 'no stop reason'})")
    print(f"plan     : {report['plan']}")
    print(f"answers  : {', '.join(answers) or 'none'} (by the eval runner)")
    print(f"time     : {report['seconds']} s, budget {deps.policy.run_seconds} s")
    print(f"peak RAM : available memory fell by {memory.drop_gb} GB")
    for name, pid, ws, peak in memory.top[:2]:
        print(f"  at peak: {name} ({pid}) {ws} GB, peak {peak} GB")
    print(f"model    : {asked} call(s), {report['tokens']} token(s) reported")
    print(f"refusals : {refused} whole plan(s) refused")
    # One line, for the milestone report. Printed rather than written: the
    # eval runner is not one of the files allowed to write (test_write_boundary).
    print("report   : " + json.dumps(report))
    return 0 if report["status"] == graph_module.APPLIED else 3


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

    oracle_parser = sub.add_parser(
        "oracle", help="store and approve the oracle plan for a built fixture"
    )
    oracle_parser.add_argument("--data", required=True)
    oracle_parser.add_argument("--root", required=True)
    oracle_parser.add_argument("--key", required=True)
    oracle_parser.add_argument("--run", default="run-1")
    oracle_parser.add_argument("--plan", default="plan-1")
    oracle_parser.set_defaults(func=cmd_oracle)

    rules_parser = sub.add_parser(
        "rules", help="scan, flag, plan from rules and approve, with no model"
    )
    rules_parser.add_argument("--data", required=True)
    rules_parser.add_argument("--root", required=True)
    rules_parser.add_argument("--run", default="run-1")
    rules_parser.add_argument("--plan", default="plan-1")
    rules_parser.set_defaults(func=cmd_rules)

    mock_parser = sub.add_parser(
        "mock",
        help="drive the four tools over MCP with the good mock model, and approve",
    )
    mock_parser.add_argument("--data", required=True)
    mock_parser.add_argument("--root", required=True)
    mock_parser.add_argument("--run", default="run-1")
    mock_parser.add_argument("--plan", default="plan-1")
    mock_parser.set_defaults(func=cmd_mock)

    model_parser = sub.add_parser(
        "model", help="run the M5 graph with the local model (or --mock) and approve"
    )
    model_parser.add_argument("--data", required=True)
    model_parser.add_argument("--root", required=True)
    model_parser.add_argument("--run", default="run-1")
    model_parser.add_argument("--model", default="qwen3.5:4b")
    model_parser.add_argument("--timeout", type=float, default=600.0)
    model_parser.add_argument("--key", default=None,
                              help="the answer key, for D44's check (default: beside the root)")
    model_parser.add_argument("--mock", action="store_true",
                              help="the M4 good mock through the tool loop, as CI runs it")
    model_parser.set_defaults(func=cmd_model)

    score_parser = sub.add_parser(
        "score",
        help="score a plan; with --data the three executor rows are measured too",
    )
    score_parser.add_argument("--key", required=True)
    score_parser.add_argument("--mode", default="baseline")
    score_parser.add_argument("--data", help="the store's folder, for a real run")
    score_parser.add_argument("--root", help="the fixture root")
    score_parser.add_argument("--run")
    score_parser.add_argument("--plan")
    score_parser.set_defaults(func=cmd_score)

    args = parser.parse_args(argv)
    return args.func(args)


if __name__ == "__main__":
    sys.exit(main())
