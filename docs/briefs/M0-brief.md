# M0 brief: repo, CI and guardrails for the coding agent

From: project manager (architect). Date: 2026-10-25.

## Part A: answers to Q4, Q5 and Q6 (spec amendments, approved)
Apply these to the docs in this same PR, exactly as written: add D11 to D13 to docs/04-decisions.md and update the named sections of docs/03-harness-spec.md. Mark Q4 to Q6 as resolved in docs/07-progress.md.

- D11 (answers Q4, budgets): G3's 40-call budget counts only the tool calls the model makes inside the classify node. The scan in node 1 is harness code and does not count. peek_file takes a batch of 1 to 10 file ids per call. The 60-peek limit counts files, not calls, so 60 previews fit in 6 calls. scan_folder, when the agent calls it, reads pages of the scan already stored by node 1. It never rescans, and each page counts as one call. Update the docs/03 Tools table and G3 to match.
- D12 (answers Q5, rename): built but disabled. The plan schema keeps the rename and move-and-rename actions. A policy flag, rename_enabled, defaults to false. While it is off, G4 refuses any line that renames, with the reason "rename disabled (D9)". The executor still supports moving a file to a target name, because G10 needs it to add a number on a name clash. That path is tested at M2. Update the docs/03 plan line rules.
- D13 (answers Q6, scan shape): scan only the files directly in the Downloads root. It is not recursive. Sub-folders are never entered or moved. They are listed in the summary as "folders left as they are". Folders the app creates (the category folders and _Quarantine) are recorded in the store when they are created, and are always skipped. A second run therefore sees only new loose files. Update the docs/03 scan_folder row and docs/01 scope.

## Part B: M0 scope
Goal: an empty but safe project with nothing yet built.

1. Tooling: install uv for the current user. This is approved by the owner and needs no admin rights. Use uv to provide Python 3.12. Do not change the system Python 3.10. pnpm is not needed until M8, so don't install it.
2. Remote: add https://github.com/artifix09/downloads-triage.git as origin. Push the existing three commits to main. Then create the branch m0-setup for this work. If gh is not signed in, stop and ask the owner to run the GitHub CLI sign-in. Never type or store a token yourself.
3. Python project: create a uv project pinned to 3.12, with pytest as the only dependency for now. Create empty packages for engine, tools, executor and evals, matching the layout in CLAUDE.md. Add one trivial test so the suite runs.
4. CI: a GitHub Actions workflow that runs the tests on windows-latest and ubuntu-latest, on every push and pull request.
5. Guardrails for the coding agent: a project .claude/settings.json that does the following.
   - Deny delete commands (rm, del, Remove-Item, rmdir, rd, and git clean).
   - Deny reading or writing the real user folders: Downloads, Documents, Desktop and Pictures under the user profile.
   - Deny force push and any push to main.
   - Require approval for package installs.
6. A test that loads the settings file and checks that each deny rule above is present. A deny rule that gets removed must make CI fail.
7. Update docs/07-progress.md with what was done, and include the D11 to D13 amendments.

## Acceptance checks (all must pass)
- CI is green on windows-latest and ubuntu-latest for the M0 pull request.
- The settings test passes, and fails if any one deny rule is removed. Show this once in the report.
- uv run pytest works on a fresh clone with uv as the only prerequisite.
- docs/03, docs/04 and docs/07 contain D11 to D13 exactly as written above.
- No feature code is present: no engine logic, tools, executor or fixture.

## Out of scope
The fixture builder (M1), any engine code, the app, and pnpm.

## Working rules
- Start in plan mode. Post the plan for review and wait for approval before you edit anything.
- Open one pull request from m0-setup to main, with the docs/08-review.md report in the description. Do not merge it.
