# 03 Harness spec

## Tools (MCP server; the agent sees only these four)
| Tool | Input | Output | Limits |
|------|-------|--------|--------|
| scan_folder | page number (the root is fixed; no path argument) | Per file: id, name, size, type, created and modified dates, hash, download source if recorded | Read-only. Reads a page of the scan already stored by node 1; it never rescans the disk. Each page is one call (D11). 200 files per page, 5,000 per run. Only the files directly in the Downloads root: not recursive, sub-folders are never entered, and the folders the app created (the category folders and _Quarantine) are always skipped (D13). Skips files modified in the last 10 minutes. A partial download (.crdownload, .part and similar) modified in the last 24 hours is skipped, because it may still be downloading; an older one is scanned and treated as junk (D19) |
| peek_file | a batch of 1 to 10 file ids | Per file: up to 2,000 characters of text, OCR text, image caption, page count | Read-only. Output labelled as untrusted. 60 files per run, counted in files and not in calls, so 60 previews fit in 6 calls (D11) |
| read_rules | none | The person's saved rules and keep list | Read-only |
| propose_plan | Plan lines: file id, action, category, new name (optional), reason, rule id, confidence | Accepted plan id, or the refused lines with their guard ids | Writes only to the plan store. At most 2 calls per round |

Executor operations (move, rename, quarantine, restore) are not tools. The agent cannot reach them.

File id: the id scan_folder hands out, and nothing else. It is opaque and sequential within a run (scan-0001 and so on), assigned in name order so that the same fixture gives the same ids on Windows and on Linux. A file name is never a file id: a name is untrusted data (G8), and an id that was a name would carry that data into the plan schema and the journal. The M1 interim, where the id was the file name, was retired at M3. The eval runner reads the stored scan to map an id back to a name.

## Guards (code, not prompt)
- G1 Scope lock: resolve the real path, following links and junctions. Refuse anything outside Downloads.
- G2 Tool allowlist: only the four tools above.
- G3 Budgets: 40 tool calls, 10 minutes and a token budget per run. The 40 counts only the tool calls the model makes inside the classify node. The scan in node 1 is harness code and does not count against it (D11).
- G4 Plan schema: allowed actions and categories only, a file id from this scan, and a reason plus a rule id on every line. Renaming is built but disabled: the schema keeps the rename and move-and-rename actions, and the policy flag rename_enabled defaults to false. While it is off, G4 refuses any line that renames, with the reason "rename disabled (D9)". The executor still supports moving a file to a target name, because G10 needs it to add a number on a name clash; that path is tested at M2 (D12).
- G5 Important floor: detectors (CNIC and passport patterns, IBAN and account numbers, bank, FBR tax, degree, contract and medical keywords) run before the LLM. A flagged file can never be quarantined.
- G6 Low confidence: a line under 0.7 goes to Needs your look, not Quarantine.
- G7 Volume check: quarantining more than 30% of files, or more than 2 GB, needs a second confirmation.
- G8 Untrusted content: names and previews are passed as labelled data. Only the plan schema can cause action.
- G9 Fresh file: the hash must still match the scan before a move. If it doesn't, skip the file and log it.
- G10 No overwrite: if the target exists, add a number to the name.
- G11 Data leaving the PC: previews only. The local model is the default. With a cloud model chosen (M10), only the chosen provider's own HTTPS host may be sent anything, compared whole (D77); its previews are masked (D76).
Every refusal is journaled with its guard id.

## Control flow
States: scan, classify, plan, await approval, apply, done, undo.
Stop conditions: the plan is approved and applied; the person cancels; any budget is hit; guards refuse the plan twice in one round; three executor failures in a row; the person presses Stop. Exception (D80): in the batch path, a model that runs out G3's time or cannot be reached does not stop the run; the call is ended, its answer discarded, and the rule plan of D36 (4) is shown for approval, with the reason. A blown token budget still stops the run.
The edit and replan loop runs at most 3 rounds per run.

The classify node and the real model (D36, from M5): the real model is sent one batch call (engine/model_batch.py, engine/classify.py) through the model gateway, not the tool loop, so the 40 tool calls and the propose_plan limit apply only to the tool loop, which stays for the mock models and the red-team tests. G11 judges the batch call, and G3's time and token budgets are checked before it and after it; a failed call is retried once only if time is left. An answer that cannot be parsed is journaled with no retry, and the rule plan stands, with D31(b) files in Needs your look; this replaces D24's whole-plan refusal for the real model. From D45 the answer is plain lines, `id|code|subfolder or -|confidence 0-100|reason`, each parsed on its own against a strict pattern: a line that does not match is ignored and journaled under G4 (`model_line_rejected`, by its sha256 and length, never its text), and every line that matches still meets D30, D31, G6 and validate. A cut-off answer keeps its complete lines, drops a partial last line and journals `model_answer_cut` (D45 amends D36 (4) for the batch). No JSON schema is requested. D44 renders set (b) first, with no preview, then set (a); a check passed in by the caller (the eval runner's hidden-file check) may stop the run before the model call, and the product passes none. The validate node (engine/validate.py) then runs D30, G6, G4 (with a check that the plan has exactly one line per scanned file), G5 and G7 on the merged plan, and journals every change under its guard id. The approve node is a LangGraph interrupt on a SQLite checkpointer in the store's folder; G7 adds a second one, and the plan's digest is checked again on resume. G6 is engine/guards/g6.py and G7 is engine/guards/g7.py; "2 GB" is read as 2,000,000,000 bytes. G8's per-run marker token is random and never derived from the run id; it is journaled as `model_marker_token` only after the model call has returned, so a run can be replayed (D37).

| Failure | Response |
|---------|----------|
| Model down | Retry once after 5 seconds. Then the tool loop stops with nothing changed; the batch path keeps the rule plan, with the reason shown (D80) |
| Malformed tool call | Refused by G4, counts toward the budget |
| Locked file | Skipped and listed. In the scan (M6): a file another program holds open is not stored, journaled as `file_skipped` with "in use, skipped", and listed in `scan_finished`; any other unreadable file is skipped as "unreadable: <error>". The executor's M2 handling is unchanged |
| Disk full | Halt and offer Undo |
| Crash mid-apply | On the next start, read the journal and offer Finish or Undo |

The download source (M6): the scanner reads each file's `Zone.Identifier` stream read-only (engine/zone.py, at most 8 KB) and keeps only the host name from `HostUrl`, or `ReferrerUrl` when that has none; never the full URL, which can carry personal tokens. A missing or malformed stream is normal and gives no host. A host that is not a plain ASCII host name is refused under G8, journaled as `download_source_refused` with nothing from the stream. The host is a harness fact: fact code `s` in the D34 line, with the host itself inside the file's G8 envelope (`name :: from <host> :: preview`), and a `download` line in "why". It changes no rule and not the important floor. The classify prompt that describes it is `classify-v2`.

Windows OCR (M6 B.1, engine/ocr.py): images are read by Windows OCR, offline, and the text feeds the same G5 detectors, so a scan is flagged by its content and not only its name. The engine reads the image bytes read-only (engine/text.py) and hands them to the decoder through an in-memory stream; OCR never opens a file. Each run has one OCR budget, `policy.ocr_seconds` = 60 s, proposed from a measurement on the owner's PC on 2026-11-18 (the fixture's 128 and 132 images in 1.57 s and 1.61 s; a 4000x3000 photo 0.33 to 0.41 s, a 6000x4500 photo 0.74 to 0.87 s, so about 70 to 150 full-size photos fit), and an image over `policy.ocr_image_bytes` = 10 MB is not read. An image past either limit, or one OCR cannot decode, keeps the M3 name-only check; each one left over the time cap is journaled as `ocr_capped`, and the run's counts as `ocr_finished`. The journal keeps the detector id and the flag table the evidence hash, never the OCR text or the matched number. peek_file returns the OCR text from the session's own budget. Off Windows there is no OCR, the name-only check stands, and the OCR-only fixture scans are left out by D15. Policy version `policy-4`.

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
