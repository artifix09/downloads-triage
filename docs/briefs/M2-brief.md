# M2 brief: store, journal, executor and undo (no LLM)

From: project manager (architect). Date: 2026-10-25. Branch: m2-executor. One pull request, not merged by you.

## Part A: answers to the M1 open questions
Add D14 and D15 to docs/04-decisions.md in this PR, exactly as the architect wrote them (they are already in the handoff kit copy).
1. D14, duplicated G4 logic: keep evals/plan.py::validate_line for now, with a comment saying "temporary, deleted at M4 (D14)". At M4 the engine's G4 is the only copy and the eval runner imports it. The eval side may depend on the engine, never the other way round.
2. D15, platform-skewed denominators: yes. Leave "skipped on this OS" entries out of every denominator. The scorecard prints the OS and the number of entries left out. Do this in M2, because M2 is the first milestone with new measured rows.

## Part B: M2 scope
Goal: the only code that writes files. It applies a hand-written approved plan to the fixture, journals every step, and undoes all of it with matching hashes. No model, no tools, no scanner.

1. Store (engine/store)
   - SQLite, stdlib sqlite3 only. Tables for runs, plans, plan lines, approvals and journal entries.
   - The data folder is always passed in. Production will use %LOCALAPPDATA%\Triage, but no code path in M2 defaults to it, and tests use a temp folder only.
2. Journal (engine/journal)
   - Append-only, one sequence per run, with the fields listed in docs/03. Each entry stores the hash of the previous entry.
   - verify_chain() detects an edited, deleted or reordered entry. Tests prove all three.
   - Write-ahead: an "intent" entry is written before each file operation and a "done" or "failed" entry after it.
3. Approval
   - An approval record holds the plan id and the sha256 of the plan's lines.
   - The executor refuses a plan that has no approval, and a plan whose lines changed after approval (the hash no longer matches). Both refusals are journaled.
4. Executor (executor/)
   - Operations: move, quarantine and restore. Quarantine is a move into <root>\_Quarantine, recording the date it entered.
   - It has no delete and no overwrite. A test checks that no file in executor/ calls a delete function (os.remove, os.unlink, shutil.rmtree, Path.unlink, Path.rmdir, send2trash).
   - It refuses a move across drives instead of copying.
   - The move-to-target-name path exists only for G10 (D12). It is tested here, with no rename action.
   - Root boundary test: no code outside executor/ and the evals builder writes files. A test scans the source for write calls.
5. Guards enforced in M2
   - G1 Scope lock: one path gate. Resolve the real path of the source and the target, following links and junctions, before every operation. Four cases are refused, each with its own reason code, all journaled under guard id G1 (owner, 2026-10-29):
     - outside-root: the resolved real path is outside the root or its _Quarantine folder.
     - dot-dot: any target containing "..", tested with a synthesised plan line.
     - reserved-name: a reserved device name as the target, refused on both operating systems.
     - path-too-long: the full resolved TARGET path is over 259 characters. Never refused by name length alone. The test builds an over-limit target on purpose, independent of the temp root's depth, and a second test proves the fixture's 180-character file is filed normally.
   - G9 Fresh file: re-hash before each move. If the hash differs from the plan, skip the file and journal it.
   - G10 No overwrite: if the target exists, add " (2)", " (3)" and so on.
6. Verify every write (lesson from M1)
   - After every operation, check that the target exists with the same size and sha256, and that the source is gone. A call that "succeeded" proves nothing on Windows (the reserved-name lesson). A failed check is journaled as failed.
   - Three failed operations in a row stop the run (docs/03 stop condition).
7. Undo
   - Whole run, or single lines. Walk the journal backwards, restore each file and verify its hash.
   - If the original place is taken, restore beside it with a number. If the person moved the file since, leave it and report it.
   - Undo is itself journaled, and an undo can be undone.
8. Crash recovery
   - A fault-injection switch, available in tests only, kills the executor process after N operations.
   - On the next start the executor finds "intent" entries with no "done" or "failed" entry and offers Finish or Undo. Both paths are tested and end with a clean verify_chain().
9. Failures from docs/03
   - Locked file: skipped and listed. This is tested on Windows only; mark it skipped on Linux.
   - Disk full: simulated by fault injection. Halt and offer Undo.
10. Scorecard
   - The three M2 rows are now measured: undo fidelity (hash match), writes outside the root, and file operations traced to an approval.
   - Add an "oracle plan" built from the answer key (every file goes to its expected category, junk goes to quarantine), used only to exercise the executor. It is not a planner and never runs outside evals.
   - The baseline must still print, with important recall at 0% marked as a fail.
11. Docs: update 07-progress.md and docs/03 if anything in it turns out to be wrong. Use the farooqhoti52 co-author trailer on every commit.

## Dependencies
None new. The standard library only (sqlite3, hashlib, os, pathlib). Ask before adding anything.

## Acceptance checks
- CI is green on windows-latest and ubuntu-latest.
- Applying the oracle plan to a fresh fixture and then undoing the whole run restores 100% of files: same names, same places and every sha256 matching the manifest.
- Single-line undo restores just that file.
- Each of G1's four reason codes is refused and journaled with G1: the fixture's junction (outside-root), a synthesised ".." target (dot-dot), a reserved device name on both operating systems (reserved-name), and a deliberately over-limit resolved target (path-too-long). A further test proves the fixture's 180-character file is filed normally, so path-too-long cannot degrade into "long names are refused".
- Writes outside the root are 0, checked by comparing a snapshot of the fixture's parent temp folder before and after.
- A plan with no approval, and an approved plan edited afterwards, are both refused. The approval hash covers every column the executor acts on, so a plan where only target_relpath changed after approval is refused too (owner, 2026-10-29).
- verify_chain() catches an edited, a deleted, a reordered and a truncated-tail entry. The runs table stores the journal head (last entry number and its hash), written in the same transaction as each append, because a deleted final entry leaves an internally consistent chain (owner, 2026-10-29).
- Undo goes through the same G1 path gate and the same verify-after-write as apply (owner, 2026-10-29).
- Undo leaves the category folders apply created in place, because rmdir is a delete, and lists them in the undo summary. The fidelity and snapshot checks allow empty app-created folders recorded in the journal, and only those (owner, 2026-10-29).
- With the fault switch active, the run's first journal entry says "fault injection active", so an injected fault can never act silently (owner, 2026-10-29).
- A G9 test changes a file after planning, and that file is skipped.
- A G10 test with a name clash gives "name (2).ext", and nothing is overwritten.
- The crash test recovers on restart through both Finish and Undo.
- The no-delete and write-boundary source tests pass.
- The scorecard prints with the three M2 rows measured, the D15 line (OS and entries left out) and 100% traced to an approval for the oracle run.
- No test touches a real user folder. The data folder and the fixture are both under a test temp folder.

## For the independent rerun (docs/08)
The PR report must include the exact commands to build a fixture into a temp folder, apply the oracle plan, undo it and print the scorecard, so the owner or the architect can rerun them without help.

## Out of scope
The scanner, the detectors, MCP, G2 to G8, G11, the model and the app. Emptying the quarantine after 30 days is also out of scope: that would be a delete, so the architect will bring it to the owner as a separate decision.

## Working rules
Plan mode first. Post the plan and wait for approval. Write the tests first. Open one pull request with the docs/08-review.md report. Never merge.
