# M7 brief (DRAFT): the engine API

**Status: a draft by Claude Code, 2026-11-27, for the owner acting for the architect while the PM is away. Nothing here is decided until the owner approves it. No M7 code is written before that.** Every "Proposed" item below needs a yes, a change or a no. Branch: `m7-engine-api`, cut from `m6-windows` because M6 (pull request #8) is not merged; it is rebased onto `main` once #8 merges. One pull request, not merged by Claude Code.

## Part A: decisions to record first (docs/04), once approved

- **D49 (proposed) The HTTP server.** docs/02 allows no HTTP library, so one must be approved. Two options:
  - (a) **starlette and uvicorn, pinned to the versions already in `uv.lock`** (starlette 1.10.0, uvicorn 0.54.0, sse-starlette 3.6.0, all BSD-3-Clause). They are installed today as dependencies of `mcp` 2.3, so nothing new is downloaded; they would become direct dependencies, used only in `engine/api/`. Tests use starlette's TestClient (httpx, already locked). *Recommended*: mature request parsing and limits, and the test client exercises the real app with no socket.
  - (b) **The standard library**, `http.server.ThreadingHTTPServer` and a hand-written event stream. No dependency, but the library's own documentation says it implements only basic security checks, and every limit (body size, header size, slow clients) would be ours to write and test.
- **D50 (proposed) Bound to loopback, with a per-launch token.**
  1. The server binds `127.0.0.1` only, on a port the OS picks (port 0). A bind to any other address is refused in code before the socket opens.
  2. The token is 32 random bytes (`secrets.token_urlsafe(32)`), made at launch, held in memory only, and never written to the journal, a log, a file or a command line. The engine prints one handshake line on stdout, `ready <port> <token>`, which the app (M8) reads from its child process.
  3. Every request, the event stream included, needs `Authorization: Bearer <token>`, compared with `hmac.compare_digest`. A missing or wrong token gets 401 and nothing else runs. A token in the query string is refused, so it cannot leak into a log or a history.
  4. The `Host` header must be `127.0.0.1:<port>` (against DNS rebinding); any `Origin` other than the app's own is refused; no CORS headers are sent.
  5. Request bodies are capped (proposed 256 KB) and parsed only as JSON with a fixed schema per endpoint.
  6. Refused requests are counted and written to an engine-level log with the reason, never the presented token.
- **D51 (proposed) The folder is fixed at launch, never sent over HTTP.** The engine is started with its root, the person's Downloads folder (the Windows Known Folder) by default and a fixture root only under a developer flag. No endpoint takes a path, a file name to open, or a data folder. This is the API's version of the MCP rule "the root is fixed; no path argument", and how "the API reaches no file except through the graph" is enforced.
- **D52 (proposed) The event stream is the journal.** `GET /events` is Server-Sent Events, carried over `fetch` so the token can go in a header. Each event is one journal entry for the current run: entry number, time, actor, event type, guard or rule id, and the counts the entry already holds. No preview text, OCR text or detector match is ever sent, because the journal holds only their hashes. File names reach the app only through `GET /plan`, labelled as untrusted data (G8). `Last-Event-ID` resumes from an entry number.
- **D53 (proposed) One run at a time**, on a worker thread. `POST /start` while a run is active returns 409. The graph's existing checkpoint lets a run that was waiting for approval be found again after a restart (M5's resume).
- **D54 (proposed) Ollama is started by the engine (the M6 brief left this to M7).** At launch the engine looks for Ollama on 127.0.0.1:11434; if none answers, it starts the installed `ollama serve` as its own child process with `OLLAMA_HOST=127.0.0.1:11434`, checks the model's digest before any run, and stops the child when the engine exits. It never pulls a model: no model, or a wrong digest, means rule-only mode with a message. This is harness code starting a known program, not a tool the agent can call; the agent still has no shell. Open: one server for the engine's life, or a fresh one per run (M5 saw `llama-server.exe` grow across back-to-back runs on one server; every M6 run used a fresh one).

## Part B: scope

1. **Endpoints** (all JSON, all behind the token):
   - `POST /start`: begin a run on the launch root, in the mode from settings. Returns the run id. No path in the body.
   - `GET /plan`: the plan waiting for approval: one entry per line with id, file name (labelled untrusted), action, category, sub-folder, confidence, reason (labelled as the agent's claim), rule or detector, and the G7 figures.
   - `POST /approve`: approve the plan as shown, by plan id and its hash, so a plan that changed after it was shown cannot be approved. G7's second confirmation is its own request.
   - `POST /edit`: change lines before approval. Every edited line goes back through validate (G4, G5, G6, G7) and is journaled as the person's action. At most 3 edit rounds per run (docs/03).
   - `POST /cancel`: answer "cancel" at the approval question. Nothing moves.
   - `POST /stop`: the person presses Stop at any point. See B.2.
   - `POST /undo`: undo the run, or named lines, through the executor's existing undo.
   - `GET /history`: past runs with their status and counts; `GET /history/<run>/why/<line>`: the existing "why" answer.
   - `GET /settings`, `PUT /settings`: the mode (local model, a smaller model, rule-only), the keep list and saved rules. Not settable: the root, `rename_enabled` (D9), any guard number, the cloud model.
2. **Stop mid-run.** A stop flag the graph checks between nodes, the classify node checks before and after the model call (and the model call is cut by closing its request), and the executor checks between files. Files already moved stay moved, and Undo is offered. Journaled as `stop_requested` and `run_stopped`. This is the docs/03 stop condition "the person presses Stop", not yet built.
3. **Crash recovery over the API.** On launch, a run whose journal shows an unfinished apply is reported by `GET /history` with "Finish or Undo" (docs/03), using the executor's existing recovery.
4. **Write boundary.** `engine/api/` opens no file. The existing write-boundary test is extended to it, and a new test proves no endpoint accepts a path.

## Tests first (from the acceptance checks)
- For every endpoint: no token → 401; a wrong token → 401; the token in the query string → refused; nothing in the store changes.
- A bind to `0.0.0.0` or any non-loopback address is refused; a wrong `Host` header is refused; a foreign `Origin` is refused.
- The token never appears in the journal, the engine log, stdout after the handshake, or any response.
- No endpoint accepts a path, and `engine/api/` imports no file-writing call (the write-boundary test).
- End to end over HTTP with the good mock model (CI) on a fresh fixture: start, events, plan, approve, apply, undo; the journal chain intact; the scorecard equal to `evals.cli model --mock` on the same seed.
- Edit: an edited line that would quarantine a flagged file is refused by G5; a fourth edit round is refused; approval of a stale plan hash is refused.
- Stop: during classify and during apply (a fault-injected slow executor); nothing moves after the stop; Undo restores what moved.
- One run at a time: a second start gets 409.
- Ollama start: with a fake Ollama binary, the engine starts it on loopback, checks the digest, and stops it on exit; a wrong digest gives rule-only mode.

## Acceptance checks (docs/05, plus the above)
- CI is green on windows-latest and ubuntu-latest.
- A request without the token is refused, for every endpoint.
- The API reaches no file except through the graph.
- The end-to-end API run gives the same scorecard as the eval runner, with the mock model, on both seeds.

## Out of scope
The app (M8), the installer and signing (M9), the cloud model, a CLI, background or scheduled runs, model pulls.

## Open questions for the owner (answer before Part A is recorded)
1. D49: starlette and uvicorn (a), or the standard library (b)?
2. D54: may the engine start Ollama itself? One server per engine, or a fresh one per run?
3. Edit: may the person quarantine a file the detectors flagged, if they choose to? docs/03 says G5 is absolute ("can never be quarantined"); this draft keeps it absolute for the person too.
4. Rules: should M7 learn a rule when the person makes the same edit twice (docs/03, Memory), or only store edits and leave learning to a later milestone?
5. Start M7 now on a branch cut from `m6-windows`, or wait until #8 is reviewed? The M6 timing escalation could change the classify node, which M7 drives but does not change.
