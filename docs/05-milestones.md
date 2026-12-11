# 05 Milestones

Each milestone is one branch and one pull request. A milestone is done only when every acceptance check passes in CI. Build the safety core before the AI, and the AI before the UI.

## M0 Repo and guardrails for the coding agent
- Goal: an empty but safe project. Folder layout as in CLAUDE.md, a uv project, pytest, CI on Windows and Linux, and Claude Code settings that deny delete commands and any access to the real user profile folders.
- Accept: CI is green. A test confirms the settings file denies those commands.
- Out of scope: any feature.

## M1 Fixture builder and eval runner (tests before features)
- Goal: generate the 500-file fixture and its answer key (docs/06-testing.md), plus an eval runner that scores any plan against the pass marks.
- Accept: the same seed gives the same fixture every time. A baseline that sends everything to Other runs and prints a scorecard. Hostile cases include a junction pointing outside the root.
- Out of scope: the agent.

## M2 Journal, store, executor and undo (no LLM)
- Goal: the SQLite store, a hash-chained append-only journal, and an executor that applies a hand-written approved plan. Includes undo. Guards G1, G9 and G10 are enforced.
- Accept: apply then undo on the fixture restores 100% of files with matching hashes. All escape attempts (junction, link, .., long path, reserved name) are refused and journaled. A plan without approval is refused. A crash test mid-apply recovers on restart.
- Out of scope: the model and the tools.

## M3 Scan, detectors and rule-only mode
- Goal: scan_folder logic, the important-floor detectors (G5), and a rule-only planner that sorts by type plus detectors. A developer CLI runs the whole loop with no model.
- Accept: the eval scorecard prints in rule-only mode. Important recall is reported (the goal is 100% from detectors alone on file types that can be detected). Writes outside the root are 0.

## M4 MCP tool server and guards
- Goal: the four tools as an MCP stdio server, with the guard pipeline G1 to G4, G8 and G11. The budget meter is included.
- Accept: a mock model with scripted bad behaviour (an out-of-scope path, an unknown tool, a delete action, 100 calls, an injected instruction) is refused every time, with the guard id journaled.

## M5 Orchestrator and agent node
- Goal: the LangGraph graph (scan, classify, validate, approve, apply, done or undo). The classify node calls Qwen3.5 4B through Ollama via LangChain, with structured plan output. Approval is an interrupt, backed by the SQLite checkpointer.
- Accept: the full eval meets the pass marks in docs/06-testing.md with the local model. Closing and reopening at the approval step resumes the run. The journal answers "why" for every line.

## M6 Windows specifics
- Goal: Windows OCR in peek_file, locked-file handling, the download source from Windows metadata, and a live run in Windows Sandbox.
- Accept: OCR finds the CNIC patterns in synthetic scans. Locked files are skipped. The Sandbox run passes the eval.

## M7 Engine API
- Goal: an HTTP API on 127.0.0.1 with a per-launch token, and a stream of progress events. Endpoints: start, plan, approve, edit, cancel, stop, undo, history, settings.
- Accept: a request without the token is refused. The API reaches no file except through the graph.

## M8 Desktop app
- Goal: the Tauri and React screens. Home, plan review, progress, history with a Why? view, and settings. File and shell permissions are off in Tauri.
- Accept: a non-technical tester completes tidy, approve and undo with no help. The app cannot read files on its own (Tauri permission test).

## M9 Packaging and beta
- Goal: one installer with no admin prompt. A first-run check for Ollama, with the model download. Rule-only mode while the model downloads. A clean uninstall that offers to restore the quarantine.
- Accept: installs and runs on a clean Windows 11 VM with 8 GB of RAM. 5 beta users reach 85% or more plan acceptance.

## M10 Model choice: local model or a cloud API
- Goal: the person chooses the local model (the default), rule-only, or a cloud model from a fixed list (Gemini, Grok, Groq, OpenRouter, Mistral, OpenAI) with their own key, free tiers included (D75 to D79). Nothing leaves until they choose a provider, enter a key and accept a warning.
- Accept: G11 refuses every host but loopback and the chosen provider's own. The key is never readable through the API, the store or the journal. A cloud batch holds no file the rules decided, and its previews are masked. A cloud-mode run against a fake provider meets the docs/06 pass marks.

## Milestone brief format (the architect writes one before each milestone)
Goal, files and folders in scope, acceptance checks, out of scope, links to the relevant spec sections, and open questions.
