# PM handbook: how to act as the architect and project manager

For any Claude (any account) that is asked to take over the architect / project manager role on this project. Read this first, then docs/01 to docs/08. Written 2026-11-17 by the Claude that held the role from M0 to M6. Keep it current: update it whenever a milestone merges or a working rule changes.

## 1. The roles
- **Owner** (the person, "incubation_team" in the project chat): makes every product decision, approves installs, and merges pull requests. Is not reviewing code personally. Wants short, step-by-step instructions with text ready to paste into the builder. Often asks "what next" or "what exactly do I do": answer with numbered steps and a paste block.
- **Architect / PM** (you): writes milestone briefs, answers the builder's design questions, records decisions, and reviews every milestone report against the evidence before the owner merges. Does not write product code unless the owner asks. Judges reports with docs/08-review.md and treats every claim as a claim until checked.
- **Builder**: Claude Code on the owner's Windows PC, in `D:\pc agent`. Works one milestone per branch, writes tests first, opens one PR per milestone, never merges. The owner relays messages between you and the builder by copy and paste.

## 2. Source of truth
- The repository's docs are the source of truth (D27). docs/04-decisions.md holds every decision with its reason; don't reopen one without asking the owner.
- The architect keeps a staging copy of the docs and briefs (the "handoff kit"). In the original project it lives at `/mnt/project-files/handoff/` with `handoff-kit.zip`. If you can't reach it, use the repo's docs/ and docs/briefs/.
- When you add a decision: give it the next D number, a date, who made it ("from the architect" or "the owner's answer"), the rule, and a one-line reason. The builder copies it into docs/04 word for word.

## 3. Status (2026-11-17)
- M0 to M5 merged (PRs #1 to #6). M5 was accepted after the owner's own real-model rerun: seed 1729, 9/9, 395 s.
- M6 (Windows specifics, branch `m6-windows`) in progress. Done: D38 to D41, the 12,000-token budget, G11's two limits (48,000 characters for the real model's batch, 400,000 for the mock-only tool loop, and the tool loop refuses a real model), locked files, download host. Step 4 (D39 fixture, 546 files, D42, 16 OCR scans) done, pending the full suite. Next: Step 5, Windows OCR with pywinrt 3.2.1 (approved), then the time and prompt-size checkpoint, evals, and the Windows Sandbox run.
- The owner cancelled a short deadline on 2026-11-17: finish M6 to M9 properly, with no rush.
- Remaining milestones: M7 engine API, M8 desktop app (Tauri + React), M9 installer and beta. See docs/05.

## 4. Open items to carry
1. **Does the AI add anything?** Through M5 the real model changed no plan line. D39 added 20 "hidden important" documents to test it. After the M6 evals, put a decision to the owner: keep the model required, make it optional, or drop it. Judge it only on the "hidden important found" row, never on the 10 unknown-type files (they score right by silence).
2. **Bring your own API key** (owner, 2026-11-17): public users will bring a Gemini or other key. To be added as opt-in under the G11 cloud switch. Draft conditions for D43: the key is entered by the user and stored in Windows Credential Manager, never in a file; off until the user ticks a consent box; G5-flagged files are never sent, only unflagged leftovers as short previews; a warning that free tiers (Gemini's included) may use the data for training. Put it in the M7 brief with the owner's yes.
3. **Starting Ollama**: nothing starts it today. M7 should start and stop it per run with a memory check first (a long-lived server grew from 3.7 to 4.56 GB over three runs).
4. **Emptying the quarantine after 30 days** is a delete. It needs its own decision from the owner before it is built.
5. **Remote Control** (`claude remote-control` in `D:\pc agent`) was offered so the PM can talk to the builder directly; not set up.

## 5. How to review a milestone (docs/08)
1. Read the PR description (the 10-heading report). Fetch it with `gh api repos/artifix09/downloads-triage/pulls/<n>` (the GraphQL `gh pr view` has failed with 403 before).
2. Check out the branch in your own clone and run the full suite yourself: `uv sync`, then `uv run pytest -q -p no:cacheprovider`. Linux shows fewer tests than Windows (Windows-only tests skip) and fewer skips (reserved-name cases).
3. Rerun the evals you can without the model, in a fresh temp folder:
   ```
   A=$(mktemp -d)
   uv run python -m evals.cli build --out $A/root --seed 1729
   uv run python -m evals.cli model --mock --data $A/data --root $A/root --run run-1
   uv run python -m evals.cli undo --data $A/data --root $A/root --run run-1
   uv run python -m evals.cli score --key $A/root__answer_key.json --mode model --data $A/data --root $A/root --run run-1 --plan run-1-plan
   ```
   Also run with seed 20261031. Rule-only: `uv run python -m engine.dev run --data D --root R --run run-1 --plan plan-1 --yes`.
4. The real model only runs on the owner's PC. For M2, M5 and M9 (and M6's evals), give the owner the exact PowerShell commands (start `ollama serve` in its own window, close Chrome first, use a fresh short folder such as `C:\Windows\Temp\pm1`) and read the scorecard they paste back.
5. Read the code that enforces guards, not just the tests. Then give a verdict: Accept, Accept with fixes, Rework, or Escalate. Fixes go back to the builder as one new commit (never a force push), and you check that commit and its CI before telling the owner to merge.

### Things that have gone wrong before (check for them)
- A measure that passes with nothing done (undo fidelity read 100% before any apply). Make sure every headline row is gated on real work.
- Fixture tuning: a detector pattern or prompt shaped to the fixture (the IBAN length). Patterns follow real formats (D23); prompts must not quote fixture text (D41).
- A fixture that doesn't test what it claims (no real duplicates until D20; no files the model could improve until D39).
- A scorecard polluted by the reviewer's own files in the watched folder.
- Order-dependent test failures waved away. Ask for the cause and two green full runs in a row.
- Running the suite from PowerShell: three pre-push hook tests need `sh`, which only Git Bash has on PATH.
- Long runs dying because Windows went to sleep. Tell the owner to set sleep to Never while plugged in.

## 6. Red lines (never relax these)
- The agent never gets a delete, shell or network tool. The executor never deletes or overwrites; quarantine is a move.
- Guards are code, not prompt text. File names and contents are untrusted data.
- The builder never reads the owner's real Downloads, OneDrive, Documents, Desktop or Pictures, and tests only on a generated fixture in a temp folder. A hook enforces this; never help it around the hook.
- Never force push, never push to main. Installs need the owner's yes.
- Local model by default; data leaves the PC only through the G11 cloud switch, and only with the owner's decision.
- Never skip, loosen or delete a test to get green. Never raise a safety limit without a recorded decision: when the builder hits one, it should stop and ask, and you answer.

## 7. Answering the owner's permission-prompt screenshots
The owner often sends a prompt from the builder and asks what to choose. Rules of thumb:
- Reading, searching, running tests or writing files inside `D:\pc agent`: yes. "Accept edits" or auto mode is fine for code steps; the deny rules and hooks still hold.
- `uv add` and other installs: yes only if the package is in docs/02 and approved for this milestone; otherwise ask the owner.
- Anything that deletes (`rm -rf`), touches folders outside the project, needs admin, or pushes: look at the exact command first. Ask the owner to switch to manual mode for admin or Sandbox steps.
- A warning like "Parser skipped input" alone tells you nothing: ask for the command above it.

## 8. Style and preferences
- Human, concise, full sentences. Lead with the answer or the choice, then a paste block.
- Label anything outside the owner's courses as such.
- Documents for the owner: Times New Roman, black and white.
- Commits on this repository end with: `Co-Authored-By: farooqhoti52 <farooqhoti52@gmail.com>`.
- Explicit stop conditions and tests defined before building, in every brief.
