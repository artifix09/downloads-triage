# 03 Harness spec

## Tools (MCP server; the agent sees only these four)
| Tool | Input | Output | Limits |
|------|-------|--------|--------|
| scan_folder | page number (the root is fixed; no path argument) | Per file: id, name, size, type, created and modified dates, hash, download source if recorded | Read-only. 200 files per page, 5,000 per run. Skips partial downloads and files modified in the last 10 minutes |
| peek_file | file id | Up to 2,000 characters of text, OCR text, image caption, page count | Read-only. Output labelled as untrusted. 60 peeks per run |
| read_rules | none | The person's saved rules and keep list | Read-only |
| propose_plan | Plan lines: file id, action, category, new name (optional), reason, rule id, confidence | Accepted plan id, or the refused lines with their guard ids | Writes only to the plan store. At most 2 calls per round |

Executor operations (move, rename, quarantine, restore) are not tools. The agent cannot reach them.

## Guards (code, not prompt)
- G1 Scope lock: resolve the real path, following links and junctions. Refuse anything outside Downloads.
- G2 Tool allowlist: only the four tools above.
- G3 Budgets: 40 tool calls, 10 minutes and a token budget per run.
- G4 Plan schema: allowed actions and categories only, a file id from this scan, and a reason plus a rule id on every line.
- G5 Important floor: detectors (CNIC and passport patterns, IBAN and account numbers, bank, FBR tax, degree, contract and medical keywords) run before the LLM. A flagged file can never be quarantined.
- G6 Low confidence: a line under 0.7 goes to Needs your look, not Quarantine.
- G7 Volume check: quarantining more than 30% of files, or more than 2 GB, needs a second confirmation.
- G8 Untrusted content: names and previews are passed as labelled data. Only the plan schema can cause action.
- G9 Fresh file: the hash must still match the scan before a move. If it doesn't, skip the file and log it.
- G10 No overwrite: if the target exists, add a number to the name.
- G11 Data leaving the PC: previews only. The local model is the default.
Every refusal is journaled with its guard id.

## Control flow
States: scan, classify, plan, await approval, apply, done, undo.
Stop conditions: the plan is approved and applied; the person cancels; any budget is hit; guards refuse the plan twice in one round; three executor failures in a row; the person presses Stop.
The edit and replan loop runs at most 3 rounds per run.

| Failure | Response |
|---------|----------|
| Model down | Retry once after 5 seconds, then stop. Nothing has changed |
| Malformed tool call | Refused by G4, counts toward the budget |
| Locked file | Skipped and listed |
| Disk full | Halt and offer Undo |
| Crash mid-apply | On the next start, read the journal and offer Finish or Undo |

## Journal (append-only, one per run)
Fields: run id, entry number, time, actor (person, agent, guard or executor), event type, input, output (previews stored as a hash, not text), rule or guard id, path before, path after, file hash, approval id, previous entry hash.
The agent's stated reason is stored as a claim, next to the detector results and the rule that fired.

## Undo
- Whole run or single lines. Walk the journal backwards, restore each file and verify its hash.
- If the original location is now taken, restore beside it with a number.
- If the person has since moved the file, leave it and report it.
- Undo is itself journaled.

## Memory
- In context: the scan summary, current previews and the plan in progress.
- Per session: the journal, approvals and refusals.
- Long term: rules and the keep list. A rule is learned only when the person makes the same edit twice or saves it by hand. Never learned from file contents.
