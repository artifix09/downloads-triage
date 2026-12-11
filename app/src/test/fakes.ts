import { vi } from "vitest";
import type { Bridge } from "../bridge";
import type { CloudState, Current, History, Plan, PlanLine, RunLines, Settings, Setup, SetupPull } from "../types";

export function line(over: Partial<PlanLine> = {}): PlanLine {
  return {
    line_no: 1,
    file_id: "run-1-1",
    untrusted_name: "notes.txt",
    action: "move",
    category: "Documents",
    target: "Documents/notes.txt",
    confidence: 0.9,
    rule_id: "rules.type",
    reason: "a text document",
    detectors: [],
    ...over,
  };
}

export function plan(over: Partial<Plan> = {}): Plan {
  return {
    run_id: "run-1",
    plan_id: "run-1-plan",
    digest: "d".repeat(64),
    waiting_for: "approval",
    g7: { total: 3, quarantined: 1, quarantined_bytes: 10, share: 0.33, over: false, reasons: [] },
    lines: [
      line(),
      line({ line_no: 2, file_id: "run-1-2", untrusted_name: "cnic_scan.jpg", category: "Important",
             target: "Important/Identity/cnic_scan.jpg", detectors: ["identity.cnic"],
             rule_id: "rules.important.flagged", reason: "identity.cnic flagged it as Identity (G5)" }),
      line({ line_no: 3, file_id: "run-1-3", untrusted_name: "blank.txt", action: "quarantine",
             category: "Quarantine", target: "_Quarantine/blank.txt", rule_id: "rules.junk.empty",
             reason: "empty file" }),
    ],
    ...over,
  };
}

export function current(over: Partial<Current> = {}): Current {
  return {
    run_id: "run-1",
    task: "start",
    state: "waiting",
    waiting_for: "approval",
    status: null,
    stop_reason: null,
    error: null,
    undo: null,
    classifier: "qwen3.5:4b",
    rule_only_reason: null,
    model_fallback: null,
    edit_rounds: 0,
    last_edit: null,
    ...over,
  };
}

export function settings(over: Partial<Settings> = {}): Settings {
  return { mode: "local", modes: ["local", "small", "rules"], editable: ["mode"], keep: [],
           rules: [], ...over };
}

export function runLines(over: Partial<RunLines> = {}): RunLines {
  return {
    run_id: "run-1",
    started_at: "2026-11-28T10:00:00",
    finished_at: "2026-11-28T10:01:00",
    status: "applied",
    recovery: null,
    plan_id: "run-1-plan",
    lines: plan().lines.map((l) => ({ ...l, outcome: "moved" as const })),
    acceptance: { lines: 3, as_proposed: 3 },
    ...over,
  };
}

export function pull(over: Partial<SetupPull> = {}): SetupPull {
  return { state: "idle", completed: 0, total: 0, error: null, ...over };
}

export function setupStatus(over: Partial<Setup> = {}): Setup {
  return {
    ollama: "running",
    model: { name: "qwen3.5:4b", state: "ready" },
    memory_bytes: 16 * 1024 ** 3,
    download_url: "https://ollama.com/download",
    pull: pull(),
    ...over,
  };
}

export function cloudState(over: Partial<CloudState> = {}): CloudState {
  return {
    provider: "",
    model: "",
    consent: false,
    key_set: false,
    key_storage: true,
    providers: [
      { id: "gemini", name: "Gemini", company: "Google" },
      { id: "groq", name: "Groq", company: "Groq" },
    ],
    ...over,
  };
}

export function fakeBridge(over: Partial<Bridge> = {}): Bridge {
  const history: History = { runs: [], current: null };
  return {
    engine: vi.fn(async () => ({ ready: true, error: null })),
    history: vi.fn(async () => history),
    runLines: vi.fn(async () => runLines()),
    why: vi.fn(async () => ({ why: "rule: a text document" })),
    start: vi.fn(async () => ({ run_id: "run-1", mode: "local" as const })),
    plan: vi.fn(async () => plan()),
    approve: vi.fn(async () => ({})),
    edit: vi.fn(async () => ({})),
    cancel: vi.fn(async () => ({})),
    stop: vi.fn(async () => ({})),
    undo: vi.fn(async () => ({})),
    recover: vi.fn(async () => ({})),
    settings: vi.fn(async () => settings()),
    setMode: vi.fn(async (mode) => settings({ mode })),
    follow: vi.fn(async () => undefined),
    setup: vi.fn(async () => setupStatus()),
    pullStatus: vi.fn(async () => pull()),
    startPull: vi.fn(async () => pull({ state: "pulling" })),
    cloud: vi.fn(async () => cloudState()),
    setCloud: vi.fn(async (provider, model, consent) =>
      cloudState({ provider, model: model ?? "", consent: consent ?? false })),
    setCloudKey: vi.fn(async () => ({ key_set: true })),
    removeCloudKey: vi.fn(async () => ({ key_set: false })),
    cloudModels: vi.fn(async () => ({ models: ["gemini-flash", "gemini-pro"] })),
    ...over,
  };
}
