# Downloads Triage Agent

A Windows desktop app that sorts a person's Downloads folder. An LLM agent proposes a
plan, the person approves it, and a separate executor with no LLM carries it out.
Every action is journaled, and every action can be undone.

The design in `docs/` is the source of truth. Start with [CLAUDE.md](CLAUDE.md), which
gives the reading order, the non-negotiable safety rules and the stack.

## First-time setup

After cloning, point git at the repository's hooks:

```
git config core.hooksPath .githooks
```

`core.hooksPath` lives in `.git/config`, which is not committed, so every clone needs
this once. It enables `.githooks/pre-push`, which refuses any push to `main`. Until it is
set, the PreToolUse hook in `.claude/settings.json` refuses `git push` outright.

Then, with [uv](https://docs.astral.sh/uv/) installed and nothing else:

```
uv run pytest
```

uv fetches Python 3.12 and the locked dependencies on first run.

| Doc | What it holds |
|-----|---------------|
| [docs/01-product-and-scope.md](docs/01-product-and-scope.md) | Problem, users, scope, categories, actions |
| [docs/02-architecture.md](docs/02-architecture.md) | The five processes, boundaries, allowed dependencies, model choice |
| [docs/03-harness-spec.md](docs/03-harness-spec.md) | The four tools, guards G1 to G11, control flow, journal, undo, memory |
| [docs/04-decisions.md](docs/04-decisions.md) | Decisions D1 to D27, with reasons. The repository's copy is the source of truth (D27) |
| [docs/05-milestones.md](docs/05-milestones.md) | Milestones M0 to M9 and their acceptance checks |
| [docs/briefs/](docs/briefs/) | The architect's brief for each milestone, as handed over |
| [docs/06-testing.md](docs/06-testing.md) | The 500-file fixture, the answer key, the pass marks |
| [docs/07-progress.md](docs/07-progress.md) | Where the last session stopped |
| [docs/08-review.md](docs/08-review.md) | The milestone report format and how it is judged |
| [docs/diagrams/](docs/diagrams/) | System design, agent architecture, harness architecture, control flow, development loop |

## Where it is

M0 to M3 are merged: the repository and its guardrails, the 500-file fixture and the
eval runner, the store, journal, executor and undo, and the scanner, detectors and
rule-only planner. **M4, the MCP tool server and the guard pipeline, is in review.**

There is no model yet. Two paths plan a real folder today, and both are driven from
`python -m evals.cli` against a generated fixture in a temporary folder, never a real
one:

```
python -m evals.cli build --out <empty temp folder> --seed 1729
python -m evals.cli rules --data <folder> --root <fixture>   # M3: no tools, no model
python -m evals.cli mock  --data <folder> --root <fixture>   # M4: the four tools over MCP
python -m evals.cli apply --data <folder> --root <fixture> --run run-1 --plan plan-1
python -m evals.cli undo  --data <folder> --root <fixture> --run run-1
python -m evals.cli score --key <fixture>__answer_key.json --mode mock                           --data <folder> --root <fixture> --run run-1 --plan plan-1
```
