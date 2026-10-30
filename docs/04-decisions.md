# 04 Decisions

Each entry gives the decision, the reason and the date. Change one only with the product owner's approval, and add a new entry rather than editing an old one.

- D1 (2026-10-25) Build one narrow agent, the Downloads Triage Agent, not a general PC agent. Reason: general desktop agents are broad and risky. There was a reported 2026 incident in which an agent deleted family photos through the terminal.
- D2 Windows first. Reason: Sparkle covers Mac. Windows has no plan, approve and undo organizer for non-technical users.
- D3 The agent has no shell and no delete tool. A separate executor with no LLM applies approved plans. Reason: the model can be wrong, but it cannot be dangerous.
- D4 Single agent, not a supervisor with workers or a swarm. Reason: one chore, one scope, the easiest to lock down and trace. Revisit when there are 3 or more chore agents.
- D5 Orchestration uses LangGraph, with LangChain only for its adapters. Strands is not used in version 1. Reason: the flow is a fixed state machine with a human pause, and a second agent runtime would double the surface to secure and test.
- D6 GUI first, using Tauri 2 and React. A CLI comes later on the same engine API.
- D7 Free local model by default: Qwen3.5 4B on Ollama. Reason: it is free and private. The free Gemini tier trains on data and allows human review. Confirmed by the owner, 2026-10-25.
- D8 Quarantine instead of delete, kept 30 days. Confirmed by the owner, 2026-10-25.
- D9 Renaming is off by default in version 1. Confirmed by the owner, 2026-10-25.
- D10 Development and CI run on Windows. Pure engine logic is also tested on Linux.
- D11 (2026-10-25, answers Q4, budgets) G3's 40-call budget counts only the tool calls the model makes inside the classify node. The scan in node 1 is harness code and does not count. peek_file takes a batch of 1 to 10 file ids per call. The 60-peek limit counts files, not calls, so 60 previews fit in 6 calls. scan_folder, when the agent calls it, reads pages of the scan already stored by node 1. It never rescans, and each page counts as one call.
- D12 (2026-10-25, answers Q5, rename) Built but disabled. The plan schema keeps the rename and move-and-rename actions. A policy flag, rename_enabled, defaults to false. While it is off, G4 refuses any line that renames, with the reason "rename disabled (D9)". The executor still supports moving a file to a target name, because G10 needs it to add a number on a name clash. That path is tested at M2.
- D13 (2026-10-25, answers Q6, scan shape) Scan only the files directly in the Downloads root. It is not recursive. Sub-folders are never entered or moved. They are listed in the summary as "folders left as they are". Folders the app creates (the category folders and _Quarantine) are recorded in the store when they are created, and are always skipped. A second run therefore sees only new loose files.
- D14 (2026-10-25) One copy of each guard's logic. The plan-line check in evals/plan.py is temporary. At M4, G4 in the engine becomes the only copy, the eval runner imports it, and evals/plan.py::validate_line is deleted in the same pull request. The eval side may depend on the engine, never the other way round.
- D15 (2026-10-25) Answer-key entries marked "skipped on this OS" are left out of every scorecard denominator. The scorecard prints the operating system and the number of entries left out, so a smaller denominator is never silent.
