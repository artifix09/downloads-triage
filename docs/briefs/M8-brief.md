# M8 brief: the desktop app

**Status: drafted by Claude Code on 2026-11-28. The owner, acting for the architect while the PM is away, approved the new dependencies (D60) and the local toolchain the same day, and asked Claude Code to make the remaining design decisions itself ("go for the best and scaled decision you can make"). Those decisions are D61 to D65; the architect confirms them at the M8 review.** Branch `m8-desktop-app`, cut from `m7-engine-api` because #8 (M6) and #9 (M7) are not merged; it is rebased onto `main` once they are. One pull request, not merged by Claude Code.

## Goal (docs/05)
The Tauri and React screens: Home, plan review, progress, history with a Why? view, and settings. File and shell permissions are off in Tauri.

## Part A: decisions (docs/04)

- **D60 (the owner, 2026-11-28) Dependencies.** Web: react, react-dom, typescript, @tauri-apps/api, @tauri-apps/cli, vite and @vitejs/plugin-react, @types/react, @types/react-dom; tests: vitest, jsdom, @testing-library/react. Rust: tauri, tauri-build, serde, serde_json, ureq (TLS off) and tauri-plugin-single-instance. No plugin that gives the web page a file system, a shell, HTTP, dialogs or an opener. Versions pinned by `pnpm-lock.yaml` and `Cargo.lock`. Toolchain, per the owner: pnpm and Rust for the current user, VS 2022 Build Tools (C++) with the owner's one admin prompt.
- **D61 The web page never reaches the engine; the app's Rust host does.** The engine sends no CORS headers (D50), so a page cannot call it anyway. The host reads the handshake `ready <port> <token>`, keeps the token in its memory only, and offers the page one Tauri command per endpoint with typed arguments. There is no generic "request this path" command. The page's CSP allows no network at all (`connect-src` is the IPC channel only), and the event stream reaches the page through a Tauri channel. An injection in the page (for instance through a hostile file name) cannot read the token or reach the engine except through the same commands the buttons use.
- **D62 The host starts and stops the engine.**
  1. M8 is a developer build. The engine is started with `uv run --offline python -m engine.api.server` from the repository, with `--dev-root` and `--data` from the variables `TRIAGE_DEV_ROOT` and `TRIAGE_DEV_DATA`.
  2. A debug build refuses to start the engine unless both are set, so no development run, by a person or an agent, can touch a real Downloads folder. The engine's own check (`require_temp_root`) backs this up.
  3. A release build has no packaged engine until M9. It will pass no dev root and use `%LOCALAPPDATA%\Triage` as its data folder (D58).
  4. The engine exits when its standard input closes (a new `--watch-stdin` flag). So an app that crashes never leaves an engine, or the Ollama it started, running.
- **D63 Hostile file names in the screens.** Names are shown only as text: there is no `dangerouslySetInnerHTML`, `innerHTML` or `eval` in the app, and a test checks for each. Control, bidirectional and zero-width characters are shown as visible `⟨U+202E⟩`-style marks, so a name like `invoice⟨U+202E⟩fdp.exe` cannot pass for a PDF, and each name is isolated (`unicode-bidi: isolate`). The agent's reason is labelled "The agent says". No link is ever made from a name.
- **D64 `GET /history/<run>`.** The History screen needs a past run's lines, for Why? and for undoing single lines, and the M7 API lists only runs. The new endpoint is read-only and returns the plan the person was shown (the D52/G8 labels as in `/plan`) with each line's outcome from the journal: kept, moved, undone or not moved.
- **D65 Screens and words.**
  - Home: one button, "Tidy my Downloads"; the mode, and the reason when it is rule-only; a "finish or undo" banner when a run needs recovery.
  - Progress: the stage and counts from `/events` (no names, D52), with a Stop button.
  - Plan review: lines grouped by category. A line can be changed to keep, move (category and, for Important, a sub-folder) or quarantine, in at most 3 rounds. Approve sends the plan id and digest shown. G7 asks a second time in a dialog. Cancel is always there.
  - Done: what moved, with Undo.
  - History: runs, each line's Why?, and Undo for a run or for chosen lines.
  - Settings: the mode; `small` is shown with D59's reason; the keep list and saved rules are read-only (D57).

  English only in version 1, with every string in one module. A second copy of the app brings the first window forward instead of starting a second engine.

## Part B: scope
1. `app/`: Vite, React and TypeScript screens (D65), and the bridge (`app/src/bridge.ts`), the only module that calls `invoke`.
2. `app/src-tauri/`: the host (D61, D62). It has the engine launcher, the loopback client, the commands, and one capability file that grants the page the app's commands and nothing else.
3. The engine: `--watch-stdin` (D62) and `GET /history/<run>` (D64), tests first.
4. CI: a web job (type-check and vitest) and a Rust job (`cargo test`) on windows-latest and ubuntu-latest, next to the existing Python job.

## Tests first (from the acceptance checks)
- **The Tauri permission test** (docs/05: "the app cannot read files on its own"):
  - `tests/test_app_permissions.py`, a static check. The capability files grant only the app's own commands and the core defaults it needs. Neither `Cargo.toml` nor `package.json` names a file-system, shell, HTTP, dialog, opener or process plugin. The CSP has no network source. `withGlobalTauri` is off and the asset protocol is off. The commands registered in the host equal the allowlist. The page never calls `fetch`, `XMLHttpRequest`, `WebSocket` or `EventSource`, and has no `innerHTML`, `dangerouslySetInnerHTML` or `eval`.
  - In Rust, with the app's real capabilities: a call to `plugin:fs|read_file`, `plugin:shell|execute` or an unknown command is refused; the app's own commands pass.
- Host:
  - the handshake parser takes exactly `ready <port> <token>` and nothing else;
  - the client refuses any host but 127.0.0.1 and any path not in its endpoint table;
  - the token is never in an error, a log line or a command's answer;
  - a debug build will not launch without both dev variables.
- **End to end (Rust, CI):** the host launches the real engine on a fresh fixture in a temporary folder, in rule-only mode. Through the same client the commands use, it runs start, events, plan, edit, approve, history, Why? and undo. Every fixture file is back, byte for byte.
- Web (vitest, a fake bridge):
  - each screen renders from the API's real shapes;
  - approve sends the plan id and digest shown;
  - G7 asks twice;
  - a fourth edit round is not offered;
  - a hostile name is shown inert, with its controls visible;
  - Stop is offered during progress;
  - the rule-only reason and the recovery banner are shown.
- Engine (pytest): `--watch-stdin` exits on EOF and stops its Ollama; `GET /history/<run>` needs the token, takes no path, labels names untrusted, gives the right outcomes after apply and after a partial undo, and 404s a run on another root.

## Acceptance checks
- docs/05: a non-technical tester completes tidy, approve and undo with no help. The owner runs `docs/m8-tester-script.md` with a tester, on the developer build and a generated fixture (never a real Downloads folder in M8). It is not passed until that is done and written down.
- docs/05: the app cannot read files on its own (the permission tests above).
- CI is green on windows-latest and ubuntu-latest, for Python, the web and Rust.

## Out of scope
The installer, signing, a packaged engine and the first-run Ollama check (M9); model downloads; translations; a tray icon, autostart or background runs; the cloud model; editing the keep list or rules (D57).

## Open questions
1. Who is the non-technical tester, and when? (The owner arranges it; it is the last M8 check.)
