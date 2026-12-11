// D80: when the model was late or failed, the plan is the rules' own, and the
// person is told so on the plan screen, in the app's own words. A run that
// still stops says why, instead of a bare "Stopped.".
import { render, screen } from "@testing-library/react";
import type { ReactElement } from "react";
import type { Bridge } from "../bridge";
import { BridgeProvider } from "../context";
import { Done } from "../screens/Done";
import { PlanReview } from "../screens/PlanReview";
import { current, fakeBridge } from "./fakes";

function show(ui: ReactElement, bridge: Bridge) {
  return render(<BridgeProvider bridge={bridge}>{ui}</BridgeProvider>);
}

test("the plan says when the model was not used, and why", async () => {
  show(<PlanReview current={current({
         model_fallback: "the model did not answer within the run's 10 minutes" })}
                   refresh={vi.fn()} />, fakeBridge());
  await screen.findByText("Your plan");
  const note = screen.getByRole("status");
  expect(note.textContent).toMatch(/this plan uses the rules only/i);
  expect(note.textContent).toContain("the model did not answer within the run's 10 minutes");
});

test("a plan the model helped with carries no such note", async () => {
  show(<PlanReview current={current({ model_fallback: null })} refresh={vi.fn()} />, fakeBridge());
  await screen.findByText("Your plan");
  expect(screen.queryByText(/this plan uses the rules only/i)).toBeNull();
});

test("the reason is shown as inert text", async () => {
  show(<PlanReview current={current({ model_fallback: "limit‮reached" })}
                   refresh={vi.fn()} />, fakeBridge());
  await screen.findByText("Your plan");
  expect(document.body.textContent).toContain("limit⟨U+202E⟩reached");
  expect(document.body.textContent).not.toContain("‮");
});

test("a run that stopped by itself says why", async () => {
  show(<Done current={current({ state: "finished", waiting_for: null, status: "stopped",
                                stop_reason: "a budget is spent" })}
             refresh={vi.fn()} onHome={vi.fn()} />, fakeBridge());
  expect(await screen.findByText("Stopped.")).toBeTruthy();
  expect(document.body.textContent).toContain("Why: a budget is spent");
});

test("a run the person stopped does not repeat it back as a reason", async () => {
  show(<Done current={current({ state: "finished", waiting_for: null, status: "stopped",
                                stop_reason: "the person pressed Stop" })}
             refresh={vi.fn()} onHome={vi.fn()} />, fakeBridge());
  expect(await screen.findByText("Stopped.")).toBeTruthy();
  expect(document.body.textContent).not.toContain("Why:");
});
