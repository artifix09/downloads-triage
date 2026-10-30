# M3 brief: scan, detectors and rule-only mode

From: project manager (architect). Date: 2026-10-29. Branch: m3-scan-detectors. One pull request, not merged by you.
Start only after PR #3 is merged.

## Part A: answers to the M2 open questions, plus one conflict found in review
Add D16 to D19 to docs/04-decisions.md in this PR, exactly as written in the kit.
1. D16, rename lines: the executor keeps refusing them while rename_enabled is false, even after G4 owns the rule. Both read the one policy flag. That is a second lock, not a second copy of logic.
2. D17, long-name case: size it against the deepest target path (the root plus the longest category and Important sub-folder). The builder sets a fixed maximum root length and refuses deeper roots with a clear message. The deliberate over-limit test stays. The manifest constant will change, so report the old and new values.
3. D18, quarantine dates: the journal is the source of truth and the table is an index. Add a test that rebuilds the table from the journal and checks they match.
4. D19, partial downloads: docs/03 says the scan skips partial downloads, but the answer key sends stale partials to quarantine. Resolution: skip partials modified in the last 24 hours, because they may still be downloading. Older ones are scanned and treated as junk. Update the docs/03 scan_folder row.

## Part B: M3 scope
Goal: the whole loop with no model. Scan the fixture, flag important files with detectors, build a plan from rules, approve it, apply it through the M2 executor and score it.

1. Scanner (engine/scan.py)
   - Top level only (D13). Sub-folders are listed and never entered. App-created folders recorded in the store are skipped.
   - Skips files modified in the last 10 minutes, and partials under D19.
   - Per file: scan id, name, size, type (by extension and by the first bytes of the file, so a renamed .exe is caught), created and modified times, and sha256. The download source is an empty field until M6.
   - The scan is stored in pages of 200, with a cap of 5,000 files. The answer key and plan now use scan ids. Retire the M1 interim "file id = file name" and update docs/03.
   - Every entry passes G1. A link or junction in the root is listed and never followed.
   - Files are opened read-only. The M2 write-boundary test must still pass.
2. Detectors (engine/detectors/), the G5 important floor
   - Plain deterministic code with no model. Text is read from the file name, .txt, .docx (standard library zip and XML) and PDF text.
   - Patterns: CNIC (#####-#######-#), Pakistani passport, PK IBAN, bank account wording, FBR and NTN, degree and transcript, rent agreement and contract, and lab or medical report. Each detector maps to one Important sub-folder: Identity, Finance, Education, Legal, Medical or Work.
   - The journal stores the detector id and a hash, never the matched number or text.
   - Images have no OCR until M6. An image is flagged from its name only, and the scorecard reports image-only important files on their own line as "needs OCR (M6)".
   - No overfitting: detectors must not use any string specific to the fixture. Run the scorecard on a second seed. Add a small hand-written negative set: 13 random digits that are not in CNIC format, the word "agreement" in an installer readme, and a fake IBAN with the wrong length. Report the false-positive rate on the non-important groups.
3. G5 at validation (engine/guards/g5.py)
   - Before approval, any plan line that would quarantine a flagged file is refused with G5 and journaled. Test it with a hand-written bad plan.
4. Rule-only planner (engine/rules_planner.py)
   - Type to category, using the docs/01 list. A detector flag sends the file to Important/<sub-folder>.
   - Junk (empty files, stale partials, temp files) goes to quarantine.
   - Exact-hash duplicates: the oldest copy stays and the others go to quarantine, unless the file is flagged, in which case every copy goes to Important.
   - Unknown types go to Other.
   - Every line has a rule id and a reason. Plans go through the M2 approval and executor unchanged.
5. Developer CLI (engine/dev.py)
   - Runs scan, plan, preview, approve, apply and summary. --yes is allowed in tests only.
   - It refuses any root that is not inside a temp folder, using the same check as the fixture builder. In M3 it must never be able to run on a real Downloads folder.
6. Scorecard in rule-only mode
   - All seven rows, with the mode printed.
   - Important recall is split into detectable file types and "needs OCR (M6)".

## Dependency, pending the owner's yes
pypdf (pure Python) to read PDF text, for the engine. The product needs it for peek_file anyway. If the owner has not approved it, stop at the PDF step and ask. Record it in docs/02 and docs/04.

## Acceptance checks
- CI is green on windows-latest and ubuntu-latest.
- The scorecard prints in rule-only mode for two seeds.
- Important recall on detectable types is reported, with a goal of 100%. Every miss is listed with its reason. Don't tune a detector to a fixture file name.
- Non-important files wrongly quarantined: 2% or less.
- Writes outside the root are 0. Undo fidelity is 100% after a rule-only apply and undo.
- The G5 refusal test passes. The negative set gives no flags.
- The scanner skips sub-folders, app folders, fresh files and fresh partials, and never follows the junction. A test proves each one.
- The developer CLI refuses a non-temp root.

## Out of scope
MCP and the tools (M4), the model (M5), OCR and the download source (M6), and the app.

## Working rules
Plan mode first. Post the plan and wait for approval. Write the tests first. Open one pull request with the docs/08-review.md report. Never merge.
