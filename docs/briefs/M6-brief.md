# M6 brief: Windows specifics, and a fair test of the model

From: project manager (architect). Date: 2026-11-14. Branch: m6-windows. One pull request, not merged by you.
Start only after PR #6 is merged. M6 runs on the owner's Windows PC. The owner switches Claude Code to manual approval mode for M6.

## Part A: decisions to record first (add to docs/04 as written)
- D38 (2026-11-14, from the architect) G3's token budget comes down from 100,000 (D25) to 12,000 per run. Reason: measured real runs used 7,114 to 7,545 tokens, and D34 caps the prompt at 8,500 plus 1,024 for the answer, so 12,000 is the most a correct run can spend with a margin. A budget far above any possible use guards nothing. If a mock or red-team test needs more, report it; don't raise the number on your own.
- D39 (2026-11-14, from the architect) The fixture gains a "hidden important" group, so the eval can show whether the model adds anything. 20 unflagged documents (pdf, docx, txt) that a person would call important, but that match no detector pattern: for example an offer letter, a prescription written in prose, an admission letter, a tenancy notice, a property tax notice. Each answer-key line is Important/<sub-folder>. Rules: (1) no detector may be changed to catch them, because that is the model's job and tuning a detector to the fixture is forbidden (D23). (2) They are scored on their own reported row, "hidden important found", for every mode, and they are left out of the 100% important-recall gate, which stays as it is for detectable types. (3) Add 10 files the rules send to Other (unknown extension, text inside), so D31(b) and "an omitted (b) file goes to Needs your look" run against the real model at last. (4) Report the manifest constant's old and new values. Reason: on both seeds the model changed no line, because the fixture had nothing for it to find. Without this group, nothing can show whether the model adds anything.

## Part B: M6 scope (docs/05)
0. Check first, before any code
   - Report the Windows edition. Windows Sandbox needs Pro, Enterprise or Education. If the PC runs Home, stop and propose the nearest safe alternative (for example a separate standard user account with a fresh fixture), and wait for the owner's yes.
   - Name the Windows OCR binding you propose (package, version, licence, size, whether it needs admin or network). docs/02 allows "a Windows OCR binding", but the exact package needs the owner's yes, as pypdf did. Stop at the OCR step until it is approved.
1. Windows OCR (engine side, used by the detectors and by peek_file)
   - Images get their text from Windows OCR, offline. The text feeds the same detectors (G5), so an image of a CNIC is flagged by its content, not only its name.
   - The fixture generates synthetic scans with Pillow (already in the eval group): CNIC, passport page, bank statement, and some with plain text that must not flag. Fake numbers only.
   - OCR has its own time cap per run (propose a number from a measurement on this PC). Images over the cap keep the M3 name-only check, and the report says how many.
   - The scorecard's "image only, needs OCR (M6)" row becomes a measured, gated row: image important files found, goal 100% on synthetic scans. Report every miss with its reason.
   - The journal stores the detector id and a hash, never the OCR text or the matched number (same as M3).
   - On Linux CI, OCR is unavailable: those tests skip with a clear reason, and the D15 denominators leave them out.
2. Locked files
   - The scanner and the hasher skip a file another program holds open, and list it as "in use, skipped". The executor's M2 handling stays. Tested on Windows with a file held open by the test.
3. Download source
   - Read the Zone.Identifier stream (HostUrl, ReferrerUrl) read-only. Store only the host name, never the full URL, because URLs can carry personal tokens.
   - It is a harness fact (a short code in the D34 line) and appears in "why". It does not change any rule or the important floor in M6.
   - A missing or malformed stream is normal, not an error. A hostile stream (very long, odd characters) is untrusted data under G8. Test both.
4. Live run in Windows Sandbox (or the approved alternative)
   - A fresh fixture inside the Sandbox: scan, plan, approve, apply, undo and score with the real model. The scorecard passes every gate.
   - Nothing from the owner's own folders goes into the Sandbox. Write down the exact steps so the architect can repeat them.
5. Evals
   - Run the real model on seeds 1729 and 20261031 with the D39 fixture. Report, for each: time against the 9-minute bar, tokens against D38, peak RAM, the full scorecard, and the new "hidden important found" row for model mode and for rule-only, side by side.
   - The model mode must not score below rule-only on any row (D31).

## Dependencies
A Windows OCR binding, pending the owner's yes (B.0). Nothing else.

## Acceptance checks
- CI is green on windows-latest and ubuntu-latest.
- D38 and D39 are in docs/04, and G3 uses 12,000.
- OCR finds the CNIC pattern in the synthetic scans, and plain-text scans give no flag.
- Locked files are skipped and listed. Tested on Windows.
- The download host is stored (never the full URL), shown in "why", and hostile or missing streams are handled. Tested.
- The Sandbox (or approved alternative) run passes every gate, with steps written down.
- Both seeds pass every docs/06 gate with the real model, within 9 minutes, and the "hidden important found" row is reported for model and rule-only.

## Out of scope
The engine API and starting Ollama from the engine (M7), the app (M8), the installer (M9).

## Working rules
Manual approval mode. Plan mode first, with the B.0 checks reported before the plan is final. Write the tests first. Open one pull request with the docs/08-review.md report. Never merge. The architect reruns the evals before accepting M6.
