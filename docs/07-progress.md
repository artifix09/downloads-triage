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
- 2026-10-25 (session 3): M0 complete on branch m0-setup. Pull request opened, not merged.
  - Date: 2026-10-25
  - Milestone: M0, repo, CI and guardrails for the coding agent
  - Done: Part A spec amendments D11 to D13; uv project on Python 3.12; empty packages; CI on Windows and Linux; .claude/settings.json guardrails; .githooks/pre-push; commit trailer and no-force-push rules in CLAUDE.md.
  - Tests and eval results: 86 tests pass on windows-latest and ubuntu-latest (CI run 40211670994). No eval scorecard: the fixture and runner are M1 and the rule-only planner is M3, so there is nothing to score yet.
  - Next step: M1, fixture builder and eval runner. Awaiting the brief.
  - Open questions for the product owner or architect: see headings 8 and 9 of the report below.

### M0 milestone report

## 1. Milestone

M0, repo, CI and guardrails for the coding agent.

## 2. What was built

**Part A, the spec amendments** (commit `837c87a`)

- D11, D12, D13 appended to `docs/04-decisions.md`, worded as the brief gave them.
- `docs/03-harness-spec.md`: `scan_folder` row (D11 paging, D13 scan shape), `peek_file` row (batch of 1 to 10 ids, the 60 limit counts files not calls), G3 (the 40 calls count only what the model asks for inside classify), G4 (`rename_enabled`, default false, refusal reason `rename disabled (D9)`).
- `docs/01-product-and-scope.md`: scope sentence and out-of-scope list carry the D13 non-recursive shape.
- `docs/07-progress.md`: Q4, Q5, Q6 marked resolved against the decision that answers each.

**Part B, the project** (commits `f264006`, `92cc80b`)

| Component | Files | Spec |
|---|---|---|
| uv project, Python 3.12, pytest only | `pyproject.toml`, `.python-version`, `uv.lock` | CLAUDE.md Stack; `02-architecture` allowed dependencies |
| Empty packages | `engine/`, `tools/`, `executor/`, `evals/` `__init__.py` | CLAUDE.md Layout |
| Test suite | `tests/` | CLAUDE.md Layout (line added this PR, owner approved) |
| CI on both OSes | `.github/workflows/ci.yml` | `05-milestones` M0; D10 |
| Coding-agent guardrails | `.claude/settings.json` | M0 brief item 5; development plan section 7 |
| Pre-push backstop | `.githooks/pre-push` | M0 brief item 5, third bullet |
| Commit trailer and no-force-push rules | `CLAUDE.md` | Owner instruction, 2026-10-25 |

## 3. Acceptance checks

| Check (M0 brief) | Result | Evidence |
|---|---|---|
| CI green on windows-latest and ubuntu-latest | **Pass** | Run `40211670994` on `92cc80b`: `tests (ubuntu-latest) -> success`, `tests (windows-latest) -> success`, `86 passed` on each |
| Settings test passes, and fails if any one deny rule is removed | **Pass** | `tests/test_agent_guardrails.py::test_required_deny_rule_is_present`; demonstration below |
| `uv run pytest` works on a fresh clone with uv as the only prerequisite | **Pass** | Cloned `m0-setup` into an empty temp dir and ran `uv run pytest`: uv created the venv, fetched CPython 3.12.15, installed 6 packages, `42 passed`. Re-verified in CI at 86 after the rework |
| docs/03, docs/04, docs/07 contain D11 to D13 as written | **Pass** | Commit `837c87a` |
| No feature code present | **Pass** | `git diff --stat`: docs, config, four one-line `__init__.py`, two test files. No engine, tool, executor or fixture logic |

**The required demonstration that removing a rule fails the build.** Deleted the single
line `"Bash(git clean:*)"` from `.claude/settings.json` and ran the suite:

```
E   AssertionError: deny rule 'Bash(git clean:*)' is missing from settings.json.
    It is required by the M0 brief; restore it rather than changing this test.
FAILED tests/test_agent_guardrails.py::test_required_deny_rule_is_present[Bash(git clean:*)]
1 failed, 41 passed in 0.14s
```

Exactly one test went red and it named the missing rule. The rule was restored and the
suite returned to `42 passed` (86 after the later rework).

**The guardrails were also checked against the live tool layer, not only the file.** Each
attempt below was refused:

| Attempt | Result |
|---|---|
| `rm <temp>/throwaway.txt` (Bash) | Denied |
| `Remove-Item <temp>\throwaway.txt` (PowerShell) | Denied |
| `del <temp>\throwaway.txt` (PowerShell alias) | Denied |
| `Read` of a non-existent name under `~/Downloads` | Denied; the directory was refused before existence was checked |
| `Read` of a non-existent name under `~/OneDrive/Documents` | Denied |
| `git push origin main` | Denied |
| `pre-push` fed a `refs/heads/main` ref line | Exit 1, `refusing to push to main` |
| `pre-push` fed a `refs/heads/m0-setup` ref line | Exit 0 |

The delete attempts all used one throwaway file inside a temp folder created for the
purpose, never a real path. It survived all four; the file is still there.

## 4. Eval scorecard

**Not applicable at M0, and not run.** The fixture, the answer key and the eval runner are
M1, and the rule-only planner that would produce a first scorecard is M3. There are no
numbers to report and none were invented. Every measure in `docs/06-testing.md` stays
unmeasured until M1 and M3.

## 5. Guards touched

**None of G1 to G11.** Those are engine guards and begin at M2. M0's guardrails constrain
Claude Code itself, which is a different mechanism with a different failure mode, and they
are not a substitute for the engine guards.

## 6. Deviations

1. **`tests/` added to the CLAUDE.md layout.** Approved by the owner before implementation.
2. **CI action versions.** The approved plan named `setup-uv@v5` and `checkout@v4`. Both were stale guesses; the real current releases are `astral-sh/setup-uv@v10.3.2` and `actions/checkout@v7.0.1`, which is what is pinned. Checked against the upstream release lists rather than assumed.
3. **Both rule spellings kept.** The Claude Code docs state `Bash(rm:*)` and `Bash(rm *)` are equivalent, so the pairs in the deny list are redundant. They were written before that was confirmed and are kept deliberately, this being the file where a silent non-match is the entire failure mode. Say the word and I will reduce each pair to one.
4. **PowerShell `git push` rules added.** The PM review asked for PowerShell equivalents of the delete rules only. Denying pushes under Bash while leaving the PowerShell tool open would have been a hole, so the push rules were mirrored too.
5. **Commit trailer changed mid-milestone.** Commits `837c87a` and `f264006` were already pushed and carry the previous Claude co-author line. They were not rewritten, on the owner's instruction, because that needs a force push and force pushing is blocked on purpose. `92cc80b` onward carries `Co-Authored-By: farooqhoti52`.

## 7. New dependencies

| Dependency | Reason | Status |
|---|---|---|
| `uv` (0.13.5) | Build tool named in CLAUDE.md Stack; supplies Python 3.12 without touching system Python 3.10.9 | Approved in the M0 brief |
| `pytest` (9.1.1) | Test runner | Already on the `02-architecture` allowed list |
| `astral-sh/setup-uv@v10.3.2` | Installs uv in CI | Approved by the owner; pinned exactly |
| `actions/checkout@v7.0.1` | Checks out the repo in CI | Standard; pinned exactly |

No engine dependency was added. `langgraph`, `langchain-*`, `mcp` and the rest arrive at
their own milestones.

## 8. Known gaps and risks

1. **These are pattern rules, not a sandbox.** They match the text of a command. `cat`, `head`, `less`, `type`, `Get-Content` and `Get-ChildItem` can still read Downloads, Documents, Desktop and Pictures, because only the `Read` and `Edit` tools are bound by the path rules; the shell tools are not. The same holds for deletes: an indirect spelling, a variable, a script or a `bash -c` wrapper gets past a pattern. These rules raise the cost of a careless action; they do not contain a determined one.
2. **The `~/Documents`, `~/Desktop` and `~/Pictures` rules protect nothing on this machine.** All three are redirected into OneDrive here. The OneDrive paths are denied, which is what matters; the plain paths are kept for a machine without redirection.
3. **The pre-push hook is not automatic.** `core.hooksPath` lives in `.git/config`, which is not committed, so a fresh clone needs `git config core.hooksPath .githooks`. It is set on this machine. The hook is also bypassable with `--no-verify`, which is denied by pattern, which returns to gap 1.
4. **A bare `git push` is denied outright**, which is blunt: it also blocks the harmless case of pushing a feature branch that already has an upstream. `git push origin <branch>` is the way through, which is what this PR used.
5. **None of this protects a user's files.** It protects the development machine while building. What protects a user is G1 to G11 in the engine, and the first of those lands at M2.

## 9. Open questions

1. **Should the shell read commands be denied for the four protected folders too?** Closing gap 1 properly needs a `PreToolUse` hook that inspects the command for those paths, rather than more patterns. That is a small piece of work and arguably belongs with the M1 hook that development plan section 7 already calls for. Fold it into M1?
2. **Should `git config core.hooksPath .githooks` be documented for fresh clones**, in the README or a CONTRIBUTING file, or run from a setup script?
3. **Carried from the last session, still open and still not blocking:** the Ollama model tags in `docs/02` (`Qwen3.5 4B`, `Qwen3.5 2B`, `Qwen3-VL 8B`) have not been checked against what Ollama actually publishes. This needs settling before M5, not before M1.

## 10. Next step

M1, the fixture builder and the eval runner: the 500-file deterministic fixture, the answer
key, and a runner that scores a plan against the pass marks in `docs/06-testing.md`.
Awaiting the M1 brief.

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
