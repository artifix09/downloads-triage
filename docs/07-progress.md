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
    - Q4 RESOLVED by D11 (M0 brief, Part A). Budget arithmetic in docs/03 does not add up. G3 allows 40 tool calls per run, but peek_file allows 60 peeks per run, and scan_folder pages at 200 files with a 5,000 file ceiling, which is 25 calls to page through a full scan. Reading the harness diagram, node 1 (scan) is plain code and only node 2 (classify) is the agent loop, so paging may sit outside the 40, but 60 peeks still cannot fit inside 40 calls. Which number is right? Blocking for M4.
    - Q5 RESOLVED by D12 (M0 brief, Part A). Renaming. D9 turns renaming off by default in version 1, but docs/01 lists rename and move and rename among the five actions, and propose_plan takes an optional new name. Is rename built and disabled by policy, so the schema and the executor support it and G4 refuses it while the setting is off, or is it left out of version 1 entirely? Blocking for M3 and M4.
    - Q6 RESOLVED by D13 (M0 brief, Part A). Scan shape. docs/03 does not say whether scan_folder is top level only or recursive, nor whether it excludes the folders the app itself creates. Quarantine lives at Downloads\_Quarantine, and the categories in docs/01 become sub-folders of Downloads, so a second run would re-scan everything the first run filed and everything it quarantined. Are the category folders and _Quarantine excluded from the scan? Blocking for M3.
- 2026-10-25: Design complete (scope, architecture, harness spec, decisions, milestones, testing). No code yet. Next: M0.
