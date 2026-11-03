# M5 brief: the LangGraph orchestrator and the real model

From: project manager (architect). Date: 2026-11-03. Branch: m5-graph-model. One pull request, not merged by you.
Start only after PR #5 is merged. M5 runs on the owner's Windows PC, because the model runs locally.

## Part A: decisions to record first (add to docs/04 as written)
- D29 (2026-11-03) Rules first, model second. The rule-only planner from M3 decides every case it can decide from evidence: G5-flagged files, junk, exact-hash duplicates, and files G1 would refuse. The model classifies only the remaining files. The model sees the harness's facts for each file (type, size, flag and sub-folder, duplicate group) as labelled harness data, kept separate from the untrusted file name and preview. Reason: a 4B model is weakest exactly where rules are certain, and this keeps the important floor deterministic. It answers the M4 question of whether the model may see the G5 flags: yes, as harness data, and it can never change them.
- D30 (2026-11-03) The model can never cause a quarantine. A model line proposing quarantine is turned into "Needs your look" by validation and journaled with its reason. Only the rules can propose quarantine, from evidence (junk shape or exact hash). Reason: with this, the worst a wrong model answer can do is put a file in the wrong folder, which one click undoes.
- D24 and D25 are revisited here with measured numbers: the model's whole-plan refusal rate, and its real token usage per run. Change them by new decisions if the numbers say so.

## Part B: M5 scope
1. Model check first, before any other code
   - Install Ollama for the current user. The owner approves this install through the normal ask prompt.
   - Check that the docs/02 tags exist in the Ollama library: Qwen3.5 4B, Qwen3.5 2B and Qwen3-VL 8B. If a tag doesn't exist, stop and propose the nearest available model of the same size and family, with its tag and download size, and wait for the owner's yes.
   - Report the PC's RAM, GPU and VRAM. The model choice in docs/02 depends on them.
2. The graph (engine/graph.py), using LangGraph
   - The six nodes in fixed order: scan, classify, validate, approve, apply, then done or undo. They are the M2 to M4 pieces you already have. Don't rewrite them, wire them together.
   - classify is the only node that calls the model. It runs the M4 bounded loop through the M4 guard pipeline and gateway, using langchain-ollama, langchain-mcp-adapters for the MCP tools, structured output for plan lines, temperature 0 and a fixed seed.
   - validate runs G4, G5, G6 (confidence under 0.7 goes to "Needs your look"), G7 (quarantining more than 30% of files, or more than 2 GB, needs a second confirmation) and D30.
   - approve is a LangGraph interrupt backed by the SQLite checkpointer, in the same data folder as the store.
   - The system prompt lives in its own versioned file. Its version and the model's digest are journaled at the start of every run.
3. The journal answers "why" for every line
   - Each line links the rule that fired or the model's stated reason (stored as a claim), the detector results, and any guard that changed it. Add a "why" command to the developer CLI that prints this for one file.
4. Resume
   - A test kills the process while it waits at approval. On restart the run resumes at approval with the same plan, and nothing has moved.
5. Evals
   - Add a model mode to the scorecard. Run the full fixture with the local model on seeds 1729 and 20261031.
   - Report each run's time, peak RAM, model calls, tokens and whole-plan refusals.
   - CI has no model. CI runs the graph with the M4 mock models, and the real-model runs happen on the PC, with their exact commands in the report so they can be rerun.

## Dependencies
langgraph, langchain-core, langchain-ollama, langchain-mcp-adapters and langgraph-checkpoint-sqlite, all on the docs/02 list. Ollama itself is a user-level install that needs the owner's yes. Nothing else.

## Acceptance checks
- CI is green on windows-latest and ubuntu-latest, using the mock models.
- With the local model, both seeds meet every docs/06 pass mark: important 100%, category 90% or more, junk 90% or more, wrongly quarantined 2% or less, undo fidelity 100%, writes outside the root 0, and traced to an approval 100%.
- The model makes no quarantine of its own (D30), and a test proves validation converts one.
- G6 and G7 each have tests, including the second confirmation for G7.
- Killing the process at approval and restarting resumes the run with nothing moved.
- "why" prints a full answer for any line.
- A run finishes within G3's 10-minute budget on the owner's PC, or the report says by how much it misses and why.

## Out of scope
OCR and the download source (M6), the engine API (M7) and the app (M8).

## Working rules
Plan mode first, and the model check (B.1) is reported before the plan is final. Write the tests first. Open one pull request with the docs/08-review.md report. Never merge. The architect reruns the real-model eval independently before accepting M5.
