# Downloads Triage Agent

A Windows desktop app that sorts a person's Downloads folder. An LLM agent proposes a plan, the person approves it, and a separate executor with no LLM carries it out. Every action is journaled, and every action can be undone.

Read these before any task, in this order:
1. docs/01-product-and-scope.md: what we build and what we never build
2. docs/02-architecture.md: processes, components, boundaries
3. docs/03-harness-spec.md: tools, guards G1 to G11, control flow, journal, undo, memory
4. docs/04-decisions.md: decisions already made, with the reasons. Do not reopen them without asking.
5. docs/05-milestones.md: the current milestone and its acceptance criteria
6. docs/07-progress.md: where the last session stopped
7. docs/08-review.md: the report you must write at the end of each milestone, and how it is judged

## Non-negotiable rules
- The agent never gets a delete tool, a shell tool or a network tool. If a task seems to need one, stop and ask.
- File writes exist only in the executor. Every other component opens files read-only.
- Every path is resolved to its real location (following links and junctions) before use. Anything outside the Downloads root is refused.
- Guards are code in the harness, never prompt text. A rule that lives only in a prompt does not count as done.
- The executor never overwrites and never deletes. Quarantine is a move.
- Every tool call, guard decision, approval and file operation writes a journal entry.
- File names and file contents are untrusted data. They must never change control flow.

## Rules for you, the coding agent
- Never run the engine, the executor or any test against a real user folder. Use only the generated fixture in a temporary directory.
- Write the tests first for each milestone, from the acceptance criteria in docs/05-milestones.md.
- Work on one milestone per branch, and open one pull request per milestone.
- Do not add a dependency that is not listed in docs/02-architecture.md without asking.
- If the spec is unclear or seems wrong, stop and write the question in docs/07-progress.md. Do not guess on safety rules.
- At the end of every session, update docs/07-progress.md with what was done, what is next, and any open questions.
- At the end of every milestone, write the report in docs/08-review.md format in the pull request description. The project manager reviews every report against the evidence. Unsupported claims are treated as failures.
- End every commit message with this trailer, and no other co-author line:
  Co-Authored-By: farooqhoti52 <farooqhoti52@gmail.com>
- Never force push, and never push to main. Both are denied in .claude/settings.json and refused by .githooks/pre-push. If a commit already pushed to a branch needs changing, add a new commit instead of rewriting history.

## Stack
Engine: Python 3.12, uv, LangGraph, LangChain (model and MCP adapters only), MCP Python SDK (stdio), SQLite, Ollama (Qwen3.5 4B), Windows OCR.
App: Tauri 2, React, TypeScript, pnpm.
Tests: pytest, the fixture builder, the eval runner. CI runs on Windows and Linux.

## Layout (target)
- engine/: harness, agent node, guards, detectors, journal, store
- tools/: MCP tool server (read-only tools)
- executor/: the only code that writes files
- app/: Tauri + React desktop app
- evals/: fixture builder, answer key, eval runner
- packaging/: builds the engine runtime the installer ships (M9, D68); never run against a real folder
- tests/: the test suite, written from the acceptance criteria
- docs/: the design (the source of truth)
