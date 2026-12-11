// The only module that talks to the Rust host (D61). The page has no network
// (its CSP allows none) and never sees the engine's token: every call below is
// one Tauri command with typed arguments, which the host turns into one fixed
// request to the engine on 127.0.0.1. There is no generic "request" command.

import { Channel, invoke } from "@tauri-apps/api/core";
import type {
  CloudState,
  Edit,
  EngineEvent,
  EngineInfo,
  History,
  Mode,
  Plan,
  RunLines,
  Settings,
  Setup,
  SetupPull,
} from "./types";

export interface Bridge {
  engine(): Promise<EngineInfo>;
  history(): Promise<History>;
  runLines(runId: string): Promise<RunLines>;
  why(runId: string, lineNo: number): Promise<{ why: string }>;
  start(): Promise<{ run_id: string; mode: Mode }>;
  plan(): Promise<Plan>;
  approve(planId: string, digest: string, secondConfirmation?: boolean): Promise<unknown>;
  edit(planId: string, digest: string, edits: Edit[]): Promise<unknown>;
  cancel(): Promise<unknown>;
  stop(): Promise<unknown>;
  undo(runId: string, fileIds?: string[]): Promise<unknown>;
  recover(runId: string, choice: "finish" | "undo"): Promise<unknown>;
  settings(): Promise<Settings>;
  setMode(mode: Mode): Promise<Settings>;
  follow(onEvent: (event: EngineEvent) => void): Promise<void>;
  setup(): Promise<Setup>;
  pullStatus(): Promise<SetupPull>;
  startPull(): Promise<SetupPull>;
  // M10: the key goes in once and never comes back (D79).
  cloud(): Promise<CloudState>;
  setCloud(provider: string, model?: string, consent?: boolean): Promise<CloudState>;
  setCloudKey(key: string): Promise<{ key_set: boolean }>;
  removeCloudKey(): Promise<{ key_set: boolean }>;
  cloudModels(): Promise<{ models: string[] }>;
}

// The command names; app/src-tauri/build.rs and the capability file list the
// same set, and tests/test_app_permissions.py checks the three agree.
export const COMMANDS = [
  "engine_info",
  "history",
  "run_lines",
  "why",
  "start",
  "plan",
  "approve",
  "edit",
  "cancel",
  "stop",
  "undo",
  "recover",
  "settings_get",
  "settings_set_mode",
  "follow_events",
  "setup_check",
  "setup_pull_status",
  "setup_pull_start",
  "cloud_get",
  "cloud_set",
  "cloud_key_set",
  "cloud_key_remove",
  "cloud_models",
] as const;

export const tauriBridge: Bridge = {
  engine: () => invoke("engine_info"),
  history: () => invoke("history"),
  runLines: (runId) => invoke("run_lines", { runId }),
  why: (runId, lineNo) => invoke("why", { runId, lineNo }),
  start: () => invoke("start"),
  plan: () => invoke("plan"),
  approve: (planId, digest, secondConfirmation) =>
    invoke("approve", { planId, digest, secondConfirmation: secondConfirmation ?? null }),
  edit: (planId, digest, edits) => invoke("edit", { planId, digest, edits }),
  cancel: () => invoke("cancel"),
  stop: () => invoke("stop"),
  undo: (runId, fileIds) => invoke("undo", { runId, fileIds: fileIds ?? null }),
  recover: (runId, choice) => invoke("recover", { runId, choice }),
  settings: () => invoke("settings_get"),
  setMode: (mode) => invoke("settings_set_mode", { mode }),
  follow: async (onEvent) => {
    const channel = new Channel<EngineEvent>();
    channel.onmessage = onEvent;
    await invoke("follow_events", { onEvent: channel });
  },
  setup: () => invoke("setup_check"),
  pullStatus: () => invoke("setup_pull_status"),
  startPull: () => invoke("setup_pull_start"),
  cloud: () => invoke("cloud_get"),
  setCloud: (provider, model, consent) =>
    invoke("cloud_set", { provider, model: model ?? null, consent: consent ?? null }),
  setCloudKey: (key) => invoke("cloud_key_set", { key }),
  removeCloudKey: () => invoke("cloud_key_remove"),
  cloudModels: () => invoke("cloud_models"),
};

export function errorText(error: unknown): string {
  if (error && typeof error === "object" && "message" in error) {
    return String((error as { message: unknown }).message);
  }
  return String(error);
}
