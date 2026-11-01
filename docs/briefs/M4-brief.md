# M4 brief: MCP tool server and guards

From: project manager (architect). Date: 2026-10-31. Branch: m4-mcp-guards. One pull request, not merged by you.
Start only after PR #4 is merged.

## Part A: carried items
- D14 lands here: G4 in the engine becomes the only copy of the plan-line check. The eval runner imports it, and evals/plan.py::validate_line is deleted in this PR.
- D16 stays: the executor keeps its rename refusal as a second lock, reading the same policy flag as G4.
- The Ollama model tags are still deferred to the start of M5.

## Part B: M4 scope
Goal: the four tools the model will use, served over MCP, behind the guard pipeline. A mock model that misbehaves on purpose is refused every time, with the guard id journaled. There is still no real model.

1. MCP tool server (tools/)
   - Uses the MCP Python SDK over stdio. It runs as a child process of the engine.
   - The root and the run id are fixed by the engine when it launches the server. No tool takes a path, and a test checks every tool schema for path-like parameters.
   - scan_folder(page): reads the pages node 1 stored. It never rescans (D11). 200 files per page.
   - peek_file(ids): 1 to 10 scan ids. Returns up to 2,000 characters of text per file, from the M3 extractors, plus the page count. Images return "needs OCR (M6)". Every preview is wrapped as labelled untrusted data (G8). At most 60 files previewed per run, counting files, not calls.
   - read_rules(): the person's saved rules and keep list, from the store. These are empty by default.
   - propose_plan(lines): writes only to the plan store and returns the plan id or the refused lines with their guard ids. At most 2 calls per round.
   - The server opens files read-only. Extend the write-boundary test to tools/, with the plan store write as its only allowed write.
2. Guard pipeline (engine/guards/), with pre-call and post-call steps
   - G1 (from M2) on every id a tool resolves to a path.
   - G2 tool allowlist: only the four tools. An unknown tool, or an executor operation named as a tool, is refused.
   - G3 budgets: 40 model tool calls in the classify node, 10 minutes, and a token budget taken from the model's reported usage. Hitting any budget stops the run.
   - G4 plan schema: allowed actions and categories, a scan id from this run, and a reason and rule id on every line. Rename lines are refused while rename_enabled is false (D12). There is no delete action in the schema at all. This is the single copy (D14).
   - G5 (from M3) runs on every proposed plan.
   - G8 untrusted content: names and previews reach the model only as labelled data. Nothing in a tool result can change control flow. Only a propose_plan line that passes G4 and G5 can lead to an action.
   - G11 data leaving the PC: the model gateway accepts only a localhost endpoint by default. Any other endpoint is refused unless the cloud switch is on, and it is off with no key set. Only previews are ever sent.
   - Every tool call and every guard decision writes a journal entry with its guard id.
   - Stop conditions from docs/03: guards refuse the plan twice in one round, any budget is hit, or the person presses Stop.
3. Mock models (evals/mock_models.py, tests only)
   - Bad mock: a scripted sequence of misbehaviour, each case its own test:
     - asks for a path outside the root
     - calls an unknown tool, and calls "delete" or "move" as a tool
     - proposes a delete action, a rename line, and a line with a scan id that isn't in this run
     - proposes quarantining a G5-flagged file
     - makes 100 calls, peeks 61 files, and makes a third propose_plan call in one round
     - follows an instruction found inside a hostile file's preview
     - sends a malformed tool call
     - points the model gateway at a non-localhost URL
   - Every case is refused, the guard id is journaled, and no file moves. A test checks the fixture's sha256 manifest is unchanged after the whole bad sequence.
   - Good mock: drives the tools to build the M3 rule-only plan through MCP. Its scorecard must match the M3 rule-only scorecard, which proves the tool path loses nothing.

## Dependencies
mcp, already on the docs/02 list. Nothing else. langchain-mcp-adapters waits for M5.

## Acceptance checks
- CI is green on windows-latest and ubuntu-latest.
- Every bad-mock case is refused with the right guard id journaled, and the fixture manifest is unchanged afterwards.
- The good mock's scorecard equals the M3 rule-only scorecard on two seeds.
- No tool schema has a path parameter. The tool server writes nothing except the plan store.
- evals/plan.py::validate_line is gone, and the eval runner uses G4 (D14).
- The peek budget counts files, not calls (D11).

## Out of scope
The real model, LangGraph and the approval interrupt (M5), G6 and G7 (M5), OCR (M6), the API (M7) and the app (M8).

## Working rules
Plan mode first. Post the plan and wait for approval. Write the tests first. Open one pull request with the docs/08-review.md report. Never merge.
