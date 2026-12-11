# 02 Architecture

Diagrams: docs/diagrams/agent-architecture.png, system-design.png, harness-architecture.png, control-flow.png.

## Processes on the host PC
The app runs as the signed-in user. It never asks for admin rights, installs no Windows service and adds no startup entry.

| # | Process | Inputs | Outputs | Boundary |
|---|---------|--------|---------|----------|
| 1 | Desktop app (Tauri + React) | Clicks, approvals, settings | Commands to the engine | No file system or shell permissions. Talks only to the engine on 127.0.0.1 with a per-launch token |
| 2 | Engine (Python, LangGraph) | Commands, tool results, model replies | Plan, progress events, journal | Cannot write to Downloads |
| 3 | Ollama (external install) | Prompt and previews | Structured plan lines | localhost only |
| 4 | MCP tool server (child of the engine, stdio) | Tool calls | Metadata, previews, rules | Read-only. Root fixed to Downloads |
| 5 | Executor (child of the engine) | An approved plan id | Moves, renames, quarantines, results | The only writer. Downloads and Downloads\_Quarantine only. No delete, no overwrite |

Other components:
- Windows OCR: built in, offline. Turns images and scans into text.
- SQLite at %LOCALAPPDATA%\Triage: journal, plans, rules, LangGraph checkpoints.
- Quarantine at Downloads\_Quarantine. It sits on the same drive, so moves are instant renames.
- Cloud model (M10, D75 to D79): off by default. The person may choose one provider from a fixed list, with their own key (free tiers included), after a warning that names the company. Only previews are sent, never a file the rules decided, with numbers and addresses masked (D76), and only to that provider's own HTTPS host (G11, D77). The key is stored with Windows DPAPI (D79).

## Harness engine
- Orchestrator: a LangGraph state graph with six nodes in a fixed order: scan, classify, validate, approve (interrupt), apply, then done or undo.
- Only the classify node calls the LLM. Inside it is a bounded agent loop: the model asks for a tool, pre-call guards run, the tool runs, post-call guards run, and the result goes back to the model.
- Guard pipeline: see docs/03-harness-spec.md.
- Services used by every node: policy (versioned), detectors, budget meter, checkpointer, journal writer, memory store.

## Allowed dependencies
Engine: langgraph, langchain-core, langchain-ollama, langchain-mcp-adapters, mcp (the MCP Python SDK, over stdio; in use from M4, version 2.3), a SQLite checkpointer for LangGraph, a Windows OCR binding (pywinrt 3.2.1: winrt-runtime, winrt-Windows.Media.Ocr, winrt-Windows.Graphics.Imaging, winrt-Windows.Storage.Streams, winrt-Windows.Foundation, winrt-Windows.Foundation.Collections and winrt-Windows.Globalization, MIT, pinned with the marker `sys_platform == 'win32'`; approved 2026-11-14, D40), pypdf (PDF text for the detectors and peek_file; approved 2026-10-30, D21), starlette 1.10.0 and uvicorn 0.54.0 (the engine API on 127.0.0.1, only in engine/api/; approved 2026-11-27, D49), pytest.
App: tauri 2, react, typescript; and from D60 (approved 2026-11-28): react-dom, @tauri-apps/api, @tauri-apps/cli, vite, @vitejs/plugin-react, @types/react, @types/react-dom, vitest, jsdom, @testing-library/react; in the Rust host tauri-build, serde, serde_json, ureq (TLS off) and tauri-plugin-single-instance. No Tauri plugin that gives the web page a file system, shell, HTTP, dialog, opener or process.
Packaging (D68, D69, approved 2026-11-28): the uv-managed CPython 3.12 (python-build-standalone) shipped as the engine's runtime, and NSIS, fetched by the Tauri CLI at build time. No new runtime dependency.
Anything else needs approval. Record it in docs/04-decisions.md.

## Model
- Default: Qwen3.5 4B on Ollama (tag `qwen3.5:4b`, 3.32 GB), local and free.
- Hard scans: Qwen3-VL 8B (tag `qwen3-vl:8b`, 6.19 GB), only on machines with 16 GB of RAM or a 6 GB GPU.
- Low-end machines: Qwen3.5 2B (tag `qwen3.5:2b`, 2.68 GB) or rule-only mode.
- Tags and sizes checked against registry.ollama.ai on 2026-11-03 (M5, step B.1).
- Optional, the person's choice: a cloud model through the model gateway, from a fixed list (Gemini, Grok, Groq, OpenRouter, Mistral, OpenAI) over their OpenAI-compatible APIs, with the standard library's urllib (D78, no new dependency). Free tiers may train on what is sent and allow human review; the app says so before anything is sent (D75; this replaces the earlier "never the free Gemini tier").
