# M9 brief: packaging and beta

**Status: drafted by Claude Code on 2026-11-28. The owner approved the proposals the same day ("go for it and do the best you can"), so D68 to D72 are recorded in docs/04, and the open questions are answered below; the architect confirms at the M9 review.** Branch `m9-packaging`, cut from `m8-desktop-app` because #8, #9 and #10 are not merged.

## Goal (docs/05)
One installer with no admin prompt. A first-run check for Ollama, with the model download. Rule-only mode while the model downloads. A clean uninstall that offers to restore the quarantine.

Accept (docs/05): installs and runs on a clean Windows 11 VM with 8 GB of RAM. 5 beta users reach 85% or more plan acceptance.

## What changes in kind at M9
Until now no build of the app could touch a real Downloads folder: the debug build refuses to start without a temporary dev root (D62). **A release build is the first one that does.** That raises the bar for M9:
- The coding agent never runs a release build on this PC (CLAUDE.md). A release build is run only inside Windows Sandbox (the M6 kit, `docs/sandbox-run.md`) or a VM, with a generated fixture placed in that machine's own Downloads.
- Every guard, the write boundary and undo are unchanged; M9 adds no new way to write a file.

## Part A: decisions (docs/04)

- **D68 The packaged engine: a relocatable CPython, not a freezer.**
  - Built by a script with uv, which is already approved: the uv-managed CPython 3.12 (python-build-standalone) and the locked wheels from `uv.lock`, with the project installed non-editable, into `engine-runtime/` among the app's resources.
  - The host starts `engine-runtime\python.exe -I -m engine.api.server --data %LOCALAPPDATA%\Triage --watch-stdin`. That is one process, so the host's fallback kill reaches the engine itself (M8 gap 3). `-I` keeps out the user's site-packages and environment variables.
  - Why not PyInstaller: it is a new dependency, and its one-file mode unpacks into the temp folder on every launch. That pattern is often flagged by antivirus, which is a poor first impression for an app that moves files.
  - Cost: the runtime is about 60 to 100 MB unpacked (to be measured; it includes LangGraph and the pywinrt OCR wheels).
- **D69 The installer: Tauri's NSIS bundler, per user.**
  - `bundle.windows.nsis.installMode: "currentUser"` installs under `%LOCALAPPDATA%\Programs`, with no admin prompt (docs/02).
  - Not MSI: WiX installs per machine by default.
  - The Tauri CLI fetches NSIS at build time. That is a build-tool download, so it needs approval (question 1).
  - No auto-updater in version 1: it would be a network action that docs/01 does not allow.
- **D70 The first-run check.**
  - A read-only engine endpoint, `GET /setup`, reports:
    - whether Ollama is installed (`ollama_process.installed_command()`) and answering on loopback;
    - whether `qwen3.5:4b` is present;
    - the PC's RAM, against docs/02's model table.
  - `POST /setup/pull` asks the local Ollama to pull the model. Ollama does the download, so the engine still makes no network call beyond loopback (G11). Progress arrives as `/events`-style status, with sizes only.
  - Until the model is present, a run is rule-only, and Home says why. This is the same mechanism as D59's rule-only reason.
  - If Ollama is not installed, the app shows its download address as text to copy, because D60 allows no opener. The app stays rule-only.
- **D71 Uninstall restores the quarantine, and nothing else.**
  - The NSIS uninstaller asks one yes-or-no question: "Put the files in quarantine back in Downloads?". On yes, it runs the packaged engine once with a new `--restore-quarantine` flag.
  - That flag calls the executor's existing undo, limited to quarantine lines whose file is still where the app put it, with a matching hash. A file moved since is left alone, and undo's own report says so.
  - The tidy-up itself is not undone, and the category folders and the files in them stay. Deleting would break the "never deletes" rule, and docs/05 asks only for the quarantine.
  - `%LOCALAPPDATA%\Triage` (the journal) is kept, so the history survives a reinstall.
- **D72 How beta acceptance is measured, with no telemetry.**
  - Plan acceptance is the share of a run's lines approved as first proposed, with no edit. The engine works it out from the plan and the journaled edits.
  - History shows it per run, for example "You kept 47 of 50 suggestions as they were". Beta users send that number themselves, as a screenshot or in words.
  - Nothing leaves the PC, and no file name is in the number.

## Part B: scope (once Part A is decided)
1. `packaging/`: the runtime build script (D68) and its test, which checks that the packaged engine starts, prints `ready`, and passes the API's security tests.
2. `app/src-tauri`: the release launcher (the packaged runtime and `%LOCALAPPDATA%\Triage`), the NSIS settings (D69), and an uninstall hook (D71).
3. The engine: `GET /setup`, `POST /setup/pull` (D70), `--restore-quarantine` (D71) and the acceptance figure (D72), tests first.
4. The app: a first-run screen (D70) and the acceptance figure in History (D72).
5. CI: build the installer on windows-latest as an artifact, never run on the runner's real profile. Linux keeps the current jobs.

## Tests first (from the acceptance checks)
- The packaged engine starts from `engine-runtime` with `-I`, refuses a non-loopback host, needs the token, and imports nothing from outside its own folder.
- `--restore-quarantine`: on a fixture, quarantine lines go back byte for byte; a file changed since is left alone; nothing else moves; the journal chain stays intact.
- `/setup`: needs the token. With no Ollama it reports "not installed" and the run is rule-only. A pull is refused when Ollama is not on loopback (G11).
- Acceptance figure: an unedited plan is 100%; edits lower it by exactly the edited lines.
- The installer: per-user install mode and no elevation request in its settings (a static check, like `tests/test_app_permissions.py`).

## Acceptance checks
- docs/05: installs and runs on a clean Windows 11 VM with 8 GB of RAM. Proposed: Windows Sandbox with the M6 kit's settings (8 GB, networking off, and on for one Ollama download test), with a generated fixture as the sandbox user's Downloads. Install with no admin prompt; tidy; approve; undo; uninstall with the quarantine restored.
- docs/05: 5 beta users reach 85% or more plan acceptance (D72's figure). This needs people, and it is the owner's to run.

## Out of scope
Auto-update; code signing, unless the owner decides otherwise (question 2); telemetry of any kind; a CLI; other languages.

## Open questions for the owner or the architect
1. **Packaging tools (D68, D69):** may M9 ship the uv-managed CPython runtime, and may the Tauri CLI fetch NSIS at build time? Neither is a new runtime dependency, but both are new in what is shipped or built.
2. **Code signing:** without a certificate, Windows SmartScreen warns on first run ("Windows protected your PC"). For 5 beta users, instructions may do. For a public release, a certificate costs money every year. Which one for the beta?
3. **The model download (D70):** docs/01 allows "any network action apart from the model call". A model pull is done by Ollama, not the app, and docs/05 asks for it. Confirm that it is in scope.
4. **Uninstall (D71):** restore the quarantine only, and keep the journal. Agreed?
5. **Beta (D72):** who are the 5 users, and is a figure they report themselves enough evidence for the reviewer?
6. **Order:** M9 stacks on three unmerged pull requests (#8, #9, #10). Start once these questions are answered, or wait for the merges?

## Answers (2026-11-28, Claude Code at the owner's direction)
1. Yes to both (D68, D69).
2. Unsigned for the beta, with instructions for SmartScreen; a certificate is the owner's call before a public release (D69).
3. In scope, pulled only when the person asks (D70).
4. Yes (D71).
5. The owner recruits the 5 users. The figure is computed by the engine from the journal, so it is the same number whoever reads it out (D72).
6. Start now, stacked; rebase once #8, #9 and #10 merge.
