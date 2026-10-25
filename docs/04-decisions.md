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
