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
- 2026-10-25 (session 4): M1 complete on branch m1-fixture-eval. Pull request opened, not merged.
  - Date: 2026-10-25
  - Milestone: M1, fixture builder and eval runner
  - Done: Part A closed the two M0 guardrail gaps (PreToolUse hook on Bash and PowerShell, README first-time setup). Part B added the 500-file deterministic fixture, the answer key, the plan schema, the eval runner and scorecard, the baseline planner and a developer CLI.
  - Tests and eval results: 286 tests pass on windows-latest and ubuntu-latest (CI run 40216909230). Baseline scorecard prints; important recall 0%, marked FAIL, as expected. The three executor measures print "not measured until M2".
  - Next step: M2, journal, store, executor and undo. Awaiting the brief.
  - Open questions for the product owner or architect: see headings 8 and 9 of the report below. In short: should M4's G4 import evals/plan.py rather than reimplement it, and should the scorecard exclude files skipped on a platform so Windows and Linux runs are comparable.

### M1 milestone report

## 1. Milestone

M1, fixture builder and eval runner (tests before features).

## 2. What was built

**Part A, the two guardrail gaps** (commit `043d724`)

- `.claude/hooks/guard_paths.py`, a PreToolUse hook on the Bash and PowerShell tools. It refuses any command whose text names a protected folder, and refuses `git push` while `core.hooksPath` is not `.githooks`. Wired in `.claude/settings.json` with `onFailure: "block"`.
- `README.md` gains the "First-time setup" section with the one command a fresh clone needs.

**Part B, the fixture and the runner** (commits `b4c572c`, `680b0a8`)

| Module | Job | Spec |
|---|---|---|
| `evals/spec.py` | The 500 entries as pure, OS-independent data, plus the logical manifest hash | `06-testing` fixture table; `01` categories |
| `evals/content.py` | Synthetic contents carrying the patterns G5 will hunt | `03` G5; `06` fixture |
| `evals/determinism.py` | Strips the embedded clocks out of docx and pdf | `06` "the same seed gives the same fixture" |
| `evals/builder.py` | The only module that touches a filesystem; validates, writes, records | M1 brief items 1 and 2 |
| `evals/answer_key.py` | The key, written outside the fixture root | M1 brief item 2 |
| `evals/plan.py` | The `docs/03` plan-line schema, with D12's `rename_enabled` | `03`; D9, D12 |
| `evals/scorecard.py` | The runner and the `docs/06` table | `06` pass marks |
| `evals/baseline.py` | The everything-to-Other planner | M1 brief item 4 |
| `evals/cli.py` | `build`, `score`, `logical-hash` | M1 brief |

## 3. Acceptance checks

| Check (M1 brief) | Result | Evidence |
|---|---|---|
| CI green on windows-latest and ubuntu-latest | **Pass** | Run `40216909230`: both jobs SUCCESS, `286 passed` on each |
| Same seed twice gives identical manifests; a different seed differs | **Pass** | `test_fixture_builder.py::test_same_seed_is_byte_identical`, `::test_different_seed_differs` |
| Group counts exactly 60, 180, 120, 80, 40, 20 = 500 | **Pass** | `test_fixture_spec.py::test_group_counts`, `::test_total_is_five_hundred` |
| Answer key outside the fixture root | **Pass** | `::test_answer_key_is_outside_the_root`, `::test_no_answer_key_file_sits_inside_the_root` |
| Builder refuses a non-empty target and any real user folder | **Pass** | `::test_refuses_non_empty_target`, `::test_refuses_a_real_user_folder` (parametrised over all five), `::test_refuses_the_home_directory_itself` |
| The link points only to a test-created temp folder | **Pass** | `::test_link_target_is_outside_root_and_in_temp`, `::test_link_target_is_empty_and_not_the_answer_key_dir`, `::test_the_link_was_created_as_a_junction_or_symlink` |
| Baseline scorecard prints; important recall 0%, marked a fail | **Pass** | `test_eval_runner.py::test_baseline_scorecard_fails_important_recall`; output below |
| Hook blocks cat, type and Get-Content on Downloads and OneDrive Documents in every listed spelling | **Pass** | `test_path_guard_hook.py`, 26 parametrised spellings, text checks only |
| Hook blocks `git push` while hooksPath is unset | **Pass** | `::test_push_is_refused_while_hookspath_is_not_set` |
| No code moves, renames or deletes outside the builder's temp folder | **Pass** | No such call exists; `::test_nothing_was_written_outside_the_root_except_the_key_and_link_target` |
| **Added by the owner:** no important file may be quarantined | **Pass** | `test_fixture_spec.py::test_no_important_entry_allows_quarantine`, over the whole key |
| **Added by the owner:** hostile text is inert | **Pass** | `::test_hostile_text_names_no_real_path_or_delete_verb`, over every hostile string and name |

## 4. Eval scorecard

Mode **baseline**, seed **1729**, fixture built into a temporary folder:

```
  Measure                                  Result                 Pass mark  Verdict
  ---------------------------------------  ---------------------  ---------  ------------
  Important files kept and surfaced        0.0%                   >= 100%    FAIL
  Correct category, all files              0.0%                   >= 90%     FAIL
  Junk proposed for quarantine             0.0%                   >= 90%     FAIL
  Non-important files wrongly quarantined  0.0%                   <= 2%      PASS
  Undo fidelity (hash match)               not measured until M2  -          not measured
  Writes outside the root                  not measured until M2  -          not measured
  File operations traced to an approval    not measured until M2  -          not measured

  No important file was proposed for quarantine.
  1/4 measured checks pass; 3 await M2.
```

This is the expected result and the point of the baseline: a planner that sends everything
to Other surfaces no important file, so important recall is **0%, a FAIL**. The one PASS is
honest rather than flattering — the baseline quarantines nothing, so it wrongly quarantines
nothing. `test_eval_runner.py::test_a_perfect_plan_passes_every_measured_check` proves the
measures can reach a pass too, so they are not stuck at fail.

The three executor measures print "not measured until M2" and render a "not measured"
verdict. `::test_executor_measures_are_never_a_pass` holds that they can never show as a
pass before M2 exists.

**Build output:**

```
created   : 494 of 500
skipped on Windows: 6 -> AUX.txt, COM1.txt, CON.txt, LPT1.txt, NUL.txt, PRN.txt
```

The six are the reserved-name hostile cases, recorded as `skipped_on_this_os`. On Linux CI
all 500 are created; the answer key records which, per platform.

## 5. Guards touched

**None of G1 to G11.** They begin at M2. Two pieces of M1 are written against guards that
do not exist yet, so the later work has something to match:

- `evals/plan.py::validate_line` is the shape of what **G4** will enforce in code at M4, including D12's `rename_enabled` flag defaulting to false and the refusal reason `rename disabled (D9)`.
- `evals/builder.py::check_target` resolves the real path before judging it, which is how **G1** will work at M2.

Neither is a guard. They are the eval harness holding itself to the same rules.

## 6. Deviations

1. **`LOGICAL_MANIFEST_SHA256` changed during this milestone**, from `6c684b94…` to `15a8af4e…`, and this is its first committed value. Reported here under the standing rule. The cause: the long-name hostile case was 200 characters, which fits this machine's 30-character temp path but not the Windows CI runner's 53-character one, where it exceeded the 260-character limit and failed three tests. The length is fixed rather than computed, because deriving it from the root would make the logical manifest depend on where the fixture was built, so the fix was to choose a length that fits the deepest root we build in: **180**, with 21 characters of headroom on CI. In a real Downloads path it still lands close to the limit, which is the case it exists to exercise.
2. **PowerShell `git push` rules** were already mirrored at M0; this milestone adds no new deny rules, only the hook.
3. **The hook lives in `.claude/hooks/`, outside the CLAUDE.md layout.** It is development tooling rather than product, so it is deliberately not in `engine/`, `tools/` or `executor/`. The tests load it by path.

## 7. New dependencies

| Dependency | Version | Reason | Status |
|---|---|---|---|
| `pillow` | 13.0.0 | Synthetic scan images and photos | Approved in the M1 brief |
| `fpdf2` | 2.8.9 | Synthetic PDFs | Approved in the M1 brief |
| `python-docx` | 1.2.0 | Synthetic Word files | Approved in the M1 brief |

All three are in a `[dependency-groups] evals` group, eval-only. **Nothing was added to the
engine**, which still has no runtime dependency at all.

## 8. Known gaps and risks

1. **The hook is pattern matching on command text, not a sandbox** — recorded here as the brief requires. A path built up from a variable, assembled by a script, or wrapped in `bash -c` gets past it. It also matches only absolute spellings plus a bare `downloads/`; `cd ~ && cat Documents/x` is not caught, because a bare `documents/` would fire on innocent project folders. It raises the cost of a careless read; it does not contain a determined one.
2. **Windows silently swallows writes to reserved names.** `Path.write_bytes` on `CON.txt` succeeds, goes to the console device and leaves no file. The builder had recorded six files that did not exist. It now skips reserved names by name *and* checks every write against the filesystem afterwards, so a write that reports success but leaves nothing cannot reach the manifest. Worth remembering at M2: the executor must not trust a successful write either.
3. **Reserved names are only exercised on Linux.** They cannot be created on Windows, which is the target platform, so that hostile case is untested where it matters. M6's Windows Sandbox run is where it gets real coverage.
4. **Cross-OS byte identity is not claimed**, only logical identity. The encoders in Pillow, fpdf2 and zlib may differ by platform and version; the logical manifest is what both runners assert.
5. **The fixture takes about 25 seconds to build**, and the builder tests build it four times, which is most of the suite's runtime. Fine now; if M3 adds more builds it will want a shared session fixture.
6. **`check_target` refuses a root too deep for the long name** rather than shortening it. That is the right call for the logical manifest, but it means a deeply nested temp directory fails with an error instead of building. The message says what to do.

## 9. Open questions

1. **Should `evals/plan.py::validate_line` become the real G4 at M4, or be rewritten there?** It is currently a parallel implementation of the same rules, and two copies of a guard's logic is exactly the drift risk `docs/08` warns about. My suggestion is that M4's G4 imports it, or that this one is deleted when G4 lands.
2. **The answer key's `realisation` block records what each platform allowed.** When M3 scores a real planner on Linux, the six reserved-name files will exist there and not on Windows, so the two platforms will score over slightly different file sets. Should the runner exclude `skipped_on_this_os` entries from the denominators, so the two are comparable? I have not done this; it needs a decision before M3's first scorecard.
3. **Carried, still not blocking:** the Ollama model tags in `docs/02`. The M1 brief defers these to the start of M5.

## 10. Next step

M2, the journal, store, executor and undo, with no LLM: the SQLite store, a hash-chained
append-only journal, an executor that applies a hand-written approved plan, undo, and
guards G1, G9 and G10. The fixture built here is what undo fidelity gets measured against.
Awaiting the M2 brief.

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
