// The engine API's shapes (engine/api/app.py), as the Rust host passes them on.
// File names only ever arrive as `untrusted_name` (G8, D63).

export type Action = "keep" | "move" | "quarantine" | "rename" | "move_rename";

export interface PlanLine {
  line_no: number;
  file_id: string;
  untrusted_name: string | null;
  action: Action;
  category: string;
  target: string | null;
  confidence: number | null;
  rule_id: string | null;
  reason: string | null;
  detectors: string[];
}

export interface G7Figures {
  total: number;
  quarantined: number;
  quarantined_bytes: number;
  share: number;
  over: boolean;
  reasons: string[];
}

export interface Plan {
  run_id: string;
  plan_id: string;
  digest: string;
  waiting_for: "approval" | "g7_confirmation";
  g7: G7Figures;
  lines: PlanLine[];
}

export type RunState = "working" | "waiting" | "finished" | "failed";

export interface Current {
  run_id: string;
  task: string;
  state: RunState;
  waiting_for: "approval" | "g7_confirmation" | "undo_offer" | null;
  status: string | null;
  stop_reason: string | null;
  error: string | null;
  undo: Record<string, unknown> | null;
  classifier: string | null;
  rule_only_reason: string | null;
  // D80: the model was late or failed, so the plan is the rules' own.
  model_fallback?: string | null;
  edit_rounds: number;
  last_edit: { accepted: boolean; reason: string | null; edited?: number } | null;
}

export interface RunRow {
  run_id: string;
  started_at: string;
  finished_at: string | null;
  status: string | null;
  recovery: "finish or undo" | null;
}

export interface History {
  runs: RunRow[];
  current: Current | null;
}

export type Outcome = "kept" | "moved" | "undone" | "not moved";

export interface RunLine extends PlanLine {
  outcome: Outcome;
}

export interface RunLines {
  run_id: string;
  started_at: string;
  finished_at: string | null;
  status: string | null;
  recovery: "finish or undo" | null;
  plan_id: string | null;
  lines: RunLine[];
  // D72: for an approved plan, how many lines were approved as proposed.
  acceptance: { lines: number; as_proposed: number } | null;
}

export type Mode = "local" | "small" | "rules" | "cloud";

// M10 (D75, D79): the cloud choice. The key is never in it, only whether one is set.
export interface CloudProvider {
  id: string;
  name: string;
  company: string;
}

export interface CloudState {
  provider: string;
  model: string;
  consent: boolean;
  key_set: boolean;
  key_storage: boolean;
  providers: CloudProvider[];
}

// D70: the first-run check (GET /setup) and the model download.
export interface SetupPull {
  state: "idle" | "pulling" | "done" | "failed";
  completed: number;
  total: number;
  error: string | null;
}

export interface Setup {
  ollama: "not installed" | "not running" | "running" | "unknown";
  model: { name: string; state: "ready" | "missing" | "different" | "unknown" };
  memory_bytes: number | null;
  download_url: string;
  pull: SetupPull;
}

export interface Settings {
  mode: Mode;
  modes: Mode[];
  editable: string[];
  keep: Array<Record<string, unknown>>;
  rules: Array<Record<string, unknown>>;
}

export interface Edit {
  line_no: number;
  action: "keep" | "move" | "quarantine";
  category?: string;
  subfolder?: string;
}

// One event from GET /events (D52): never a name, never free text.
export interface JournalEvent {
  kind: "journal";
  run_id: string;
  entry_no: number;
  time: string;
  actor: string;
  event: string;
  rule_or_guard_id: string | null;
}

export interface StatusEvent {
  kind: "status";
  current: Current;
}

export interface EndEvent {
  kind: "end";
}

export type EngineEvent = JournalEvent | StatusEvent | EndEvent;

export interface EngineError {
  status: number;
  message: string;
}

export interface EngineInfo {
  ready: boolean;
  error: string | null;
}
