// M9: the first-run check in Settings (D70), and plan acceptance in History (D72).

import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import type { ReactElement } from "react";
import type { Bridge } from "../bridge";
import { BridgeProvider } from "../context";
import { HistoryScreen } from "../screens/History";
import { SettingsScreen } from "../screens/Settings";
import { fakeBridge, pull, runLines, setupStatus } from "./fakes";

function show(ui: ReactElement, bridge: Bridge) {
  return render(<BridgeProvider bridge={bridge}>{ui}</BridgeProvider>);
}

test("Settings says when the model is ready", async () => {
  show(<SettingsScreen />, fakeBridge());
  expect(await screen.findByText("The model is ready.")).toBeTruthy();
});

test("with no Ollama, its address is text to copy, never a link", async () => {
  const bridge = fakeBridge({
    setup: vi.fn(async () => setupStatus({ ollama: "not installed",
                                           model: { name: "qwen3.5:4b", state: "unknown" } })),
  });
  show(<SettingsScreen />, bridge);
  expect(await screen.findByText(/Ollama is not installed/)).toBeTruthy();
  expect(screen.getByText("https://ollama.com/download")).toBeTruthy();
  expect(document.querySelector("a")).toBeNull();
  expect(screen.getByText(/rules only until then/)).toBeTruthy();
  expect(screen.queryByRole("button", { name: /Download the model/ })).toBeNull();
});

test("a missing model is downloaded only when the person asks, with progress", async () => {
  const statuses = [pull({ state: "pulling", completed: 250, total: 1000 }),
                    pull({ state: "done", completed: 1000, total: 1000 })];
  const bridge = fakeBridge({
    setup: vi.fn(async () => setupStatus({ model: { name: "qwen3.5:4b", state: "missing" } })),
    pullStatus: vi.fn(async () => statuses.shift() ?? pull({ state: "done" })),
  });
  show(<SettingsScreen />, bridge);
  const button = await screen.findByRole("button", { name: /Download the model/ });
  expect(bridge.startPull).not.toHaveBeenCalled();
  fireEvent.click(button);
  await waitFor(() => expect(bridge.startPull).toHaveBeenCalledTimes(1));
  expect(await screen.findByText(/Downloading… 25%/, undefined, { timeout: 4000 })).toBeTruthy();
  expect(await screen.findByText("The model is ready.", undefined, { timeout: 4000 })).toBeTruthy();
});

test("a failed download shows the engine's own words", async () => {
  const bridge = fakeBridge({
    setup: vi.fn(async () => setupStatus({ model: { name: "qwen3.5:4b", state: "missing" } })),
    startPull: vi.fn(async () => pull({ state: "pulling" })),
    pullStatus: vi.fn(async () => pull({ state: "failed",
                                         error: "Ollama could not download the model." })),
  });
  show(<SettingsScreen />, bridge);
  fireEvent.click(await screen.findByRole("button", { name: /Download the model/ }));
  expect((await screen.findByRole("alert", undefined, { timeout: 4000 })).textContent)
    .toContain("Ollama could not download the model.");
});

test("a model of another version means rules only, and says so", async () => {
  const bridge = fakeBridge({
    setup: vi.fn(async () => setupStatus({ model: { name: "qwen3.5:4b", state: "different" } })),
  });
  show(<SettingsScreen />, bridge);
  expect(await screen.findByText(/not the version this app was tested with/)).toBeTruthy();
});

test("a PC with less than 8 GB of memory is told the model may not fit", async () => {
  const bridge = fakeBridge({
    setup: vi.fn(async () => setupStatus({ memory_bytes: 4 * 1024 ** 3 })),
  });
  show(<SettingsScreen />, bridge);
  expect(await screen.findByText(/This PC has 4 GB of memory/)).toBeTruthy();
});

test("History shows how many suggestions were kept as they were (D72)", async () => {
  const bridge = fakeBridge({
    history: vi.fn(async () => ({
      runs: [{ run_id: "run-1", started_at: "t", finished_at: "t", status: "applied",
               recovery: null }],
      current: null,
    })),
    runLines: vi.fn(async () => runLines({ acceptance: { lines: 50, as_proposed: 47 } })),
  });
  show(<HistoryScreen />, bridge);
  fireEvent.click(await screen.findByRole("button", { name: "Show files" }));
  expect(await screen.findByText("You kept 47 of 50 suggestions as they were (94%).")).toBeTruthy();
});

test("a run with no approved plan shows no figure", async () => {
  const bridge = fakeBridge({
    history: vi.fn(async () => ({
      runs: [{ run_id: "run-1", started_at: "t", finished_at: "t", status: "cancelled",
               recovery: null }],
      current: null,
    })),
    runLines: vi.fn(async () => runLines({ status: "cancelled", acceptance: null })),
  });
  show(<HistoryScreen />, bridge);
  fireEvent.click(await screen.findByRole("button", { name: "Show files" }));
  await screen.findByText("notes.txt");
  expect(screen.queryByText(/suggestions as they were/)).toBeNull();
});
