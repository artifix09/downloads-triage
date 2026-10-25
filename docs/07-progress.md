# 07 Progress log

Update this at the end of every session. Newest entry first.

## Template
- Date:
- Milestone:
- Done:
- Tests and eval results:
- Next step:
- Open questions for the product owner or architect:

## Entries
- 2026-10-25 (session 2): Repo created at D:\pc agent. git init on branch main; handoff kit committed (CLAUDE.md at the root, docs/01 to 08, five diagrams, the development plan). Folder layout from CLAUDE.md created as empty placeholders: engine, tools, executor, app, evals. Added .gitignore (ignores *.sqlite, evals/fixtures/, .env) and README.md. Still no code.
  - Tests and eval results: none. Nothing to test yet.
  - Next step: M0. Awaiting the milestone brief from the architect.
  - Open questions for the product owner or architect:
    - Q1 Tooling not installed on this PC: uv is missing, pnpm is missing, and the system Python is 3.10.9 while docs/02 requires 3.12. M0 needs uv at minimum. Installs need approval, so M0 is blocked until uv is approved and installed. pnpm is not needed before M8.
    - Q2 No GitHub remote yet. The development plan asks the owner to create an empty repository (for example downloads-triage). Until it exists there is nowhere to open the one pull request per milestone, so M0 would have to be a local branch only.
    - Q3 docs/02 names Qwen3.5 4B on Ollama as the default model, and Qwen3.5 2B and Qwen3-VL 8B as the alternatives. These tags should be confirmed against what Ollama actually publishes before M5. Not blocking for M0 to M4.
- 2026-10-25: Design complete (scope, architecture, harness spec, decisions, milestones, testing). No code yet. Next: M0.
