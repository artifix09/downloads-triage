# 09 Project summary

Written 2026-12-10 (session 21), at the end of the build. It says where the project stands. It replaces nothing: docs/01 to docs/06 are still the spec, docs/04 the decisions, docs/07 the record, and each pull request the milestone's report. Every figure below is taken from those reports and their CI runs.

## In one paragraph
Downloads Triage is a Windows desktop app that tidies the loose files in a person's Downloads folder. A local model (Qwen3.5 4B on Ollama) or the rules alone propose a plan. The person reviews and approves it, and a separate executor with no LLM in it carries it out. Every step is journaled in a hash chain, and every move can be undone. All ten milestones (M0 to M9) are built, and CI is green on Windows and Linux. Three things still need people, and code cannot supply them: a code-signing certificate, the five beta users, and the M8 tester session. Review and merging of #8 to #11 are also still open.

## Where each milestone stands
| # | Milestone | PR | State | Headline evidence |
|---|---|---|---|---|
| M0 | Repo and guardrails | #1 | Merged | Settings and the pre-push hook deny delete, force push and push to main; tested |
| M1 | Fixture builder and eval runner | #2 | Merged | Same seed gives the same fixture; baseline scorecard prints; hostile cases include a junction out of the root |
| M2 | Journal, store, executor, undo | #3 | Merged | Apply then undo restores 100% with matching hashes; escapes refused and journaled; crash mid-apply recovers |
| M3 | Scan, detectors, rule-only mode | #4 | Merged | Rule-only 9/9 on seeds 1729, 20261031 and 7; important recall 100%; writes outside the root 0 |
| M4 | MCP tool server and guards | #5 | Merged | All eleven bad-mock cases refused, each with its guard id journaled; fixture manifest unchanged |
| M5 | LangGraph orchestrator and the real model | #6 | Merged | Real model 9/9 on both seeds (425.3 s and 434.9 s); approval resumes after a restart |
| M6 | Windows specifics | #8 | Open, awaiting review | OCR finds CNIC, passport and bank scans (100%); locked files skipped; seed 1729 passed 10/10 inside Windows Sandbox |
| M7 | Engine API | #9 | Open, awaiting review | Token-less requests refused; the API run scores 10/10 on both seeds, line for line with the eval runner |
| M8 | Desktop app | #10 | Open, awaiting review | Tauri permission test passes; the real app applied 539 files and restored 539. **The non-technical tester session has not been run** |
| M9 | Packaging and beta | #11 | Draft | Unattended Sandbox install run: 27 checks pass, 1 fails (Smart App Control blocks the unsigned installer). **The 5-user beta has not been run** |

#8 to #11 are stacked, each on the one before it, so they merge in order. #7 (the PM handbook) is a separate docs PR, also open.

## What the system is
- **App** (Tauri 2, React): six screens (Home, Progress, Plan review, Done, History with Why?, Settings). The web page has no file, shell, HTTP, dialog or opener permission. It talks only to the engine on 127.0.0.1, with a per-launch token (D60 to D65).
- **Engine** (Python 3.12, LangGraph): scan, classify, validate, approve (an interrupt, checkpointed in SQLite), apply, then done or undo. Only classify calls the model, inside a bounded loop behind guards G1 to G11, which are code, not prompt text.
- **Tool server** (MCP over stdio): four read-only tools, with the root fixed to Downloads.
- **Executor**: the only code that writes. It moves, renames and quarantines. It never overwrites and never deletes; quarantine is a move to `Downloads\_Quarantine`.
- **Journal**: append-only and hash-chained in `%LOCALAPPDATA%\Triage`. It records every tool call, guard decision, approval and file operation, and it answers "why" for each plan line.
- **Installer** (NSIS, per user, no admin prompt): ships its own CPython runtime (about 119 MB unpacked, a 28.9 MB installer). A first-run check finds Ollama and pulls the model only when the person presses the button. Runs are rule-only until the model is ready. The uninstaller offers to put the quarantine back (D68 to D73).

## How well it sorts
The pass marks are in docs/06. Fixture: the docs/06 set (500 files, plus M6's 20 hidden important, 10 unknown type and 16 OCR scans), seeds 1729 and 20261031; each run applies 539 loose files and refuses 1 (the link out of the root). Figures are from M6's runs (#8); nothing in classifying changed after M6.

| Measure | Pass mark | Rule-only | Local model (classify-v5, D47) |
|---|---|---|---|
| Important files kept and surfaced | 100% | 100% | 100% |
| Correct category | ≥ 90% | 92.2% | 96.3% to 98.0% |
| Junk proposed for quarantine | ≥ 90% | 100% | 100% |
| Non-important wrongly quarantined | ≤ 2% | 0.0% | 0.0% |
| Undo fidelity (hash match) | 100% | 100% | 100% |
| Writes outside the root | 0 | 0 | 0 |
| Traced to an approval | 100% | 100% | 100% |
| Hidden important found (reported, not gated) | none | 0/20 | 12/20 to 20/20 |

Every model run that applied passed 10/10. **Speed is the weak point on this PC.** Of six real-model runs, three finished within the 540 s target. One applied in 546 s, over the target but inside G3's 600 s budget. Two were stopped by G3 with nothing moved, which is the safe outcome, but no plan. Rule-only mode takes about 9 s.

## Safety, as built
- No delete, shell or network tool exists for the agent. The executor has no delete path, and quarantine is a move.
- Every path is resolved to its real location before use. Junctions, links, `..`, long paths and reserved names that lead out of the root are refused and journaled (G1).
- File names and contents are treated as untrusted. Injected instructions in the fixture's hostile files never changed control flow (M4 red-team tests). The app shows names as isolated text, with control and bidi characters made visible (D63).
- Nothing is applied without an approved plan id and digest. A stale plan's approval is refused (409).
- The model talks only to loopback, with proxies off (G11). The acceptance figure (D72) is shown on screen and never sent anywhere.

## Numbers
- Tests: CI run 46269209814 on M9: Windows 2001 passed, 4 skipped; Ubuntu 1979 passed, 26 skipped; app jobs (typecheck, 81 vitest, Rust host tests) and the installer job green.
- Decisions recorded: D1 to D73 (docs/04).
- Sessions: 21, from 2026-10-25 to 2026-12-10.

## Open, and whose it is
1. **Code signing** (owner, D73 (8)). Smart App Control, which can be on in a fresh Windows 11, blocks the unsigned installer outright. Once a person turns it off, it cannot be turned back on without reinstalling Windows, so the beta must not ask anyone to do that. Needed: a certificate it trusts (for example an OV certificate or a signing service), then a re-run of the unattended Sandbox kit with Smart App Control left on.
2. **The beta** (owner). Five users on their own folders, each reading their "kept X of Y" figure from History. The goal is 85% or more.
3. **The M8 tester session** (owner): `docs/m8-tester-script.md`, with someone who has never seen the app.
4. **Reviews** (PM): #8, #9, #10 and #11, in that order, and #7. The PM reruns the eval independently before accepting M9 (docs/08).
5. **Model speed** (architect). On an 8 GB PC the 4B model sits close to G3's limit. Options: a smaller prompt, Qwen3.5 2B on low-end machines (docs/02), or rule-only by default on slow hardware. No decision has been taken.
6. **Smaller items**: WebView2 relies on Windows 11 shipping it (`embedBootstrapper` is the fallback, D73 (1)). Home shows "Local model" even while Ollama is missing, although the run itself correctly says it is rule-only. The real 3.3 GB model pull has been tested only against a fake Ollama.

## Claims this summary does not make
- That the app has been used by anyone other than Claude Code's own automation.
- That plan acceptance reaches 85%: it has not been measured on any real folder.
- That the installer runs on a PC where Smart App Control is on: it does not, until it is signed.
