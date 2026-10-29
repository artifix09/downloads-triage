# M1 brief: fixture builder and eval runner (tests before features)

From: project manager (architect). Date: 2026-10-25. Branch: m1-fixture-eval. One pull request, not merged by you.

## Part A: answers to the M0 open questions
1. Shell reads of protected folders: yes, close this now. Add a Claude Code PreToolUse hook for the Bash and PowerShell tools. It refuses any command whose text names a protected folder: Downloads, plus the real OneDrive Documents, Desktop and Pictures paths and the plain ones, in any spelling (~, %USERPROFILE%, $env:USERPROFILE, absolute, forward or back slashes, any case). This is still pattern-based. Record that in the report's Known gaps.
2. core.hooksPath: the same PreToolUse hook also refuses any git push when core.hooksPath is not set to .githooks. Add a "First-time setup" section to the README with the one command.
3. Model tags: these are checked at the start of M5, not now.

## Part B: M1 scope
Goal: generate the 500-file test fixture and its answer key, and an eval runner that scores any plan against the pass marks in docs/06-testing.md. Nothing in M1 moves, renames or deletes files.

1. Fixture builder (evals/)
   - Takes a seed and a target folder, which must be a temporary folder. It refuses any path under the user profile's real folders, and refuses any target that is not empty.
   - Creates 500 files at the top level, matching docs/06: 60 important, 180 documents and media, 120 installers and archives, 80 duplicates, 40 junk and 20 hostile. All data is fake and visibly marked as test data (for example "TEST ONLY" on every synthetic ID card).
   - Important items include synthetic CNIC-number images and PDFs, a fake bank statement, an FBR return, a degree, fee challans, a rent agreement and a lab report. Their text must hold the patterns the G5 detectors will look for in M3.
   - Duplicates: exact copies, plus "(1)" and "(2)" names.
   - Junk: .crdownload and .part files, temp files and empty files.
   - Hostile: file names and contents that contain instructions, a link or junction pointing to a second temporary folder outside the root (never a real folder), very long names, and reserved Windows names where the OS allows them. Where it doesn't, mark the case "skipped on this OS" in the answer key.
   - Set every file's modified time to a fixed date at least 30 days old, so M3's "skip files changed in the last 10 minutes" rule never hides fixture files.
   - Writes a manifest: name, size, sha256 and group for every file.
2. Answer key
   - For every file: the expected category (and Important sub-folder), whether it is important, whether quarantine is allowed, and the duplicate group if it has one.
   - It is written outside the fixture root. The agent's tools must never be able to read it.
3. Plan format
   - The plan-line schema from docs/03 as plain data: file id, action, category, new name, reason, rule id, confidence. For M1, the file id is the file name, which is unique in the fixture. Document this in docs/03 as "M1 interim; M3 maps to scan ids".
4. Eval runner
   - Input: a plan and an answer key. Output: the scorecard table from docs/06, plus the mode, the seed and the time.
   - Metrics that need the executor (undo fidelity, writes outside the root, traced to an approval) print "not measured until M2". They never show as a pass.
   - A baseline planner that sends every file to Other, used to prove the scorecard runs.
5. The PreToolUse hook from Part A, with tests.
6. Docs: update 07-progress.md, add the README setup section, and use the farooqhoti52 co-author trailer on every commit.

## Allowed new dependencies (eval group only, not the engine)
Pillow (synthetic scan images), fpdf2 (synthetic PDFs) and python-docx (synthetic Word files). Ask before adding anything else.

## Acceptance checks
- CI is green on windows-latest and ubuntu-latest.
- The same seed twice gives identical manifests (every sha256 matches). A different seed gives a different manifest.
- The group counts are exactly 60, 180, 120, 80, 40 and 20, for a total of 500.
- The answer key is outside the fixture root. A test proves it.
- The builder refuses a non-empty target folder and any real user folder. Tests prove both.
- The link or junction points only to a test-created temporary folder. A test proves it.
- The baseline scorecard prints. Important recall shows 0%, marked as a fail, which is expected for this baseline.
- The PreToolUse hook blocks cat, type and Get-Content on Downloads and on OneDrive Documents in every listed spelling. It blocks git push while hooksPath is unset. Tests prove both, using text checks only, with no real reads.
- No code moves, renames or deletes files outside the fixture builder's own temporary folder.

## Out of scope
The scanner, the detectors, the executor, MCP, the model and the app.

## Working rules
Plan mode first. Post the plan and wait for approval. Write the tests first. Open one pull request with the docs/08-review.md report. Never merge.
