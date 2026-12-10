// Which screen the app shows, from the engine's state alone.

import { fireEvent, render, screen } from "@testing-library/react";
import { App } from "../App";
import type { Bridge } from "../bridge";
import { BridgeProvider } from "../context";
import type { Current } from "../types";
import { current, fakeBridge } from "./fakes";

function show(bridge: Bridge) {
  return render(<BridgeProvider bridge={bridge}><App pollMs={60_000} /></BridgeProvider>);
}

function withCurrent(now: Current | null): Bridge {
  return fakeBridge({ history: vi.fn(async () => ({ runs: [], current: now })) });
}

test("an engine that could not start says so, and why", async () => {
  show(fakeBridge({
    engine: vi.fn(async () => ({ ready: false, error: "A developer build needs TRIAGE_DEV_ROOT" })),
  }));
  expect(await screen.findByText("The app could not start its engine.")).toBeTruthy();
  expect(screen.getByText(/TRIAGE_DEV_ROOT/)).toBeTruthy();
  expect(screen.queryByRole("button", { name: "Tidy my Downloads" })).toBeNull();
});

test("with no run, Home and its tabs", async () => {
  show(withCurrent(null));
  expect(await screen.findByRole("button", { name: "Tidy my Downloads" })).toBeTruthy();
  fireEvent.click(screen.getByRole("button", { name: "Settings" }));
  expect(await screen.findByText("How files are sorted")).toBeTruthy();
});

test("a working run shows progress and hides the tabs", async () => {
  show(withCurrent(current({ state: "working", waiting_for: null })));
  expect(await screen.findByRole("button", { name: "Stop" })).toBeTruthy();
  expect(screen.queryByRole("button", { name: "History" })).toBeNull();
});

test("a run waiting for approval shows the plan", async () => {
  show(withCurrent(current()));
  expect(await screen.findByText("Your plan")).toBeTruthy();
});

test("a finished run shows Done until the person goes back home", async () => {
  show(withCurrent(current({ state: "finished", waiting_for: null, status: "applied" })));
  fireEvent.click(await screen.findByRole("button", { name: "Back to Home" }));
  expect(await screen.findByRole("button", { name: "Tidy my Downloads" })).toBeTruthy();
});

test("the undo offer after a halt is shown even though the run is waiting", async () => {
  show(withCurrent(current({ state: "waiting", waiting_for: "undo_offer", status: "halted" })));
  expect(await screen.findByText(/Something went wrong while moving files/)).toBeTruthy();
});
