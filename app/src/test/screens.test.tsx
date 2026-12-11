// The screens (D65), each against a fake bridge and the engine API's shapes.

import { act, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import type { ReactElement } from "react";
import type { Bridge } from "../bridge";
import { BridgeProvider } from "../context";
import { Done } from "../screens/Done";
import { HistoryScreen } from "../screens/History";
import { Home } from "../screens/Home";
import { PlanReview } from "../screens/PlanReview";
import { Progress } from "../screens/Progress";
import { SettingsScreen } from "../screens/Settings";
import type { EngineEvent } from "../types";
import { current, fakeBridge, line, plan, runLines, settings } from "./fakes";

function show(ui: ReactElement, bridge: Bridge) {
  return render(<BridgeProvider bridge={bridge}>{ui}</BridgeProvider>);
}

// Home

test("Home has one button, and it starts a run", async () => {
  const bridge = fakeBridge();
  const refresh = vi.fn();
  show(<Home runs={[]} settings={settings()} refresh={refresh} />, bridge);
  fireEvent.click(screen.getByRole("button", { name: "Tidy my Downloads" }));
  await waitFor(() => expect(bridge.start).toHaveBeenCalledTimes(1));
  expect(refresh).toHaveBeenCalled();
});

test("Home says when sorting is by rules only", () => {
  show(<Home runs={[]} settings={settings({ mode: "rules" })} refresh={vi.fn()} />, fakeBridge());
  expect(screen.getByText(/Rules only/)).toBeTruthy();
});

test("Home offers finish or undo for an interrupted run, and no new run", async () => {
  const bridge = fakeBridge();
  const runs = [{ run_id: "run-0", started_at: "x", finished_at: null, status: "started",
                  recovery: "finish or undo" as const }];
  show(<Home runs={runs} settings={settings()} refresh={vi.fn()} />, bridge);
  expect(screen.getByText(/stopped in the middle of moving files/)).toBeTruthy();
  expect(screen.queryByRole("button", { name: "Tidy my Downloads" })).toBeNull();
  fireEvent.click(screen.getByRole("button", { name: "Put everything back" }));
  await waitFor(() => expect(bridge.recover).toHaveBeenCalledWith("run-0", "undo"));
  fireEvent.click(screen.getByRole("button", { name: "Finish it" }));
  await waitFor(() => expect(bridge.recover).toHaveBeenCalledWith("run-0", "finish"));
});

// Progress

test("Progress offers Stop, and Stop asks the engine to stop", async () => {
  const bridge = fakeBridge();
  show(<Progress current={current({ state: "working", waiting_for: null })} />, bridge);
  fireEvent.click(screen.getByRole("button", { name: "Stop" }));
  await waitFor(() => expect(bridge.stop).toHaveBeenCalledTimes(1));
  expect(screen.getByText(/Files already moved stay moved/)).toBeTruthy();
});

test("Progress counts moved files from the event stream, which carries no names", async () => {
  let push: (event: EngineEvent) => void = () => {};
  const bridge = fakeBridge({
    follow: vi.fn(async (onEvent) => {
      push = onEvent;
    }),
  });
  show(<Progress current={current({ state: "working", waiting_for: null, task: "approve" })} />,
       bridge);
  await waitFor(() => expect(bridge.follow).toHaveBeenCalled());
  const event = (n: number, name: string): EngineEvent => ({
    kind: "journal", run_id: "run-1", entry_no: n, time: "t", actor: "executor", event: name,
    rule_or_guard_id: null,
  });
  act(() => {
    push(event(1, "apply_started"));
    push(event(2, "move_done"));
    push(event(3, "quarantine_done"));
  });
  expect(screen.getByText("Moving files")).toBeTruthy();
  expect(screen.getByText("2 files")).toBeTruthy();
});

// Plan review

test("the plan is grouped by category, with every name inert", async () => {
  const hostile = plan({
    lines: [line({ untrusted_name: "invoice‮fdp.exe" }), ...plan().lines.slice(1)],
  });
  show(<PlanReview current={current()} refresh={vi.fn()} />,
       fakeBridge({ plan: vi.fn(async () => hostile) }));
  await screen.findByText("Your plan");
  for (const heading of ["Documents", "Important", "Quarantine"]) {
    expect(screen.getByRole("heading", { name: new RegExp(heading) })).toBeTruthy();
  }
  expect(document.body.textContent).toContain("invoice⟨U+202E⟩fdp.exe");
  expect(document.body.textContent).not.toContain("‮");
});

test("the agent's reason is labelled as its claim, and a flag is shown", async () => {
  const model = plan({ lines: [line({ rule_id: "model.classify", reason: "looks like notes" }),
                               ...plan().lines.slice(1)] });
  show(<PlanReview current={current()} refresh={vi.fn()} />,
       fakeBridge({ plan: vi.fn(async () => model) }));
  await screen.findByText("Your plan");
  expect(screen.getByText("The agent sorted this into Documents.")).toBeTruthy();
  expect(screen.getByText("The agent says:")).toBeTruthy();
  // The agent's own words stay in view, labelled, not folded away.
  expect(screen.getByText("looks like notes").closest("details")).toBeNull();
  expect(screen.getByText("Looks important")).toBeTruthy();
});

test("a rule's reason is in plain words, with the rule's record folded under Details (D67)", async () => {
  show(<PlanReview current={current()} refresh={vi.fn()} />, fakeBridge());
  await screen.findByText("Your plan");
  expect(screen.getByText("Sorted into Documents by its kind of file.")).toBeTruthy();
  expect(screen.getByText("Looks like an ID card (CNIC), so it goes to Important/Identity.")).toBeTruthy();
  expect(screen.getByText(/The file is empty\. It goes to Quarantine/)).toBeTruthy();
  const record = screen.getByText(/identity\.cnic flagged it as Identity/).closest("details")!;
  expect(record).not.toBeNull();
  expect(record.open).toBe(false);
  expect(within(record).getByText("Details")).toBeTruthy();
  expect(record.textContent).toContain("rules.important.flagged");
});

test("approve sends the plan id and digest that were shown", async () => {
  const bridge = fakeBridge();
  const refresh = vi.fn();
  show(<PlanReview current={current()} refresh={refresh} />, bridge);
  fireEvent.click(await screen.findByRole("button", { name: "Approve and tidy" }));
  await waitFor(() =>
    expect(bridge.approve).toHaveBeenCalledWith("run-1-plan", "d".repeat(64), undefined));
  expect(refresh).toHaveBeenCalled();
});

test("cancel leaves everything as it is", async () => {
  const bridge = fakeBridge();
  show(<PlanReview current={current()} refresh={vi.fn()} />, bridge);
  fireEvent.click(await screen.findByRole("button", { name: "Leave everything as it is" }));
  await waitFor(() => expect(bridge.cancel).toHaveBeenCalledTimes(1));
});

test("a change is sent as one edit round, and approve waits until it is used", async () => {
  const bridge = fakeBridge();
  show(<PlanReview current={current()} refresh={vi.fn()} />, bridge);
  const row = (await screen.findByText("notes.txt")).closest("li")!;
  fireEvent.change(within(row).getByLabelText("Change"), { target: { value: "move:Archives" } });
  const approve = screen.getByRole("button", { name: "Approve and tidy" }) as HTMLButtonElement;
  expect(approve.disabled).toBe(true);
  fireEvent.click(screen.getByRole("button", { name: /Use my 1 change \(round 1 of 3\)/ }));
  await waitFor(() =>
    expect(bridge.edit).toHaveBeenCalledWith("run-1-plan", "d".repeat(64), [
      { line_no: 1, action: "move", category: "Archives" },
    ]));
});

test("moving to Important asks for a sub-folder", async () => {
  const bridge = fakeBridge();
  show(<PlanReview current={current()} refresh={vi.fn()} />, bridge);
  const row = (await screen.findByText("notes.txt")).closest("li")!;
  fireEvent.change(within(row).getByLabelText("Change"), { target: { value: "move:Important" } });
  fireEvent.change(within(row).getByLabelText("Sub-folder"), { target: { value: "Finance" } });
  fireEvent.click(screen.getByRole("button", { name: /Use my 1 change/ }));
  await waitFor(() =>
    expect(bridge.edit).toHaveBeenCalledWith("run-1-plan", "d".repeat(64), [
      { line_no: 1, action: "move", category: "Important", subfolder: "Finance" },
    ]));
});

test("keep and quarantine are offered for each line", async () => {
  const bridge = fakeBridge();
  show(<PlanReview current={current()} refresh={vi.fn()} />, bridge);
  const row = (await screen.findByText("notes.txt")).closest("li")!;
  const select = within(row).getByLabelText("Change") as HTMLSelectElement;
  const values = Array.from(select.options).map((o) => o.value);
  expect(values).toContain("keep");
  expect(values).toContain("quarantine");
});

test("after three rounds no fourth is offered", async () => {
  show(<PlanReview current={current({ edit_rounds: 3 })} refresh={vi.fn()} />, fakeBridge());
  await screen.findByText("Your plan");
  expect(screen.queryAllByLabelText("Change")).toHaveLength(0);
  expect(screen.getByText(/used all 3 rounds/)).toBeTruthy();
  expect(screen.getByRole("button", { name: "Approve and tidy" })).toBeTruthy();
});

test("a refused change says why, and the plan shown is still the plan", async () => {
  const refused = current({ edit_rounds: 1,
    last_edit: { accepted: false, reason: "G5: a file flagged important cannot be quarantined" } });
  show(<PlanReview current={refused} refresh={vi.fn()} />, fakeBridge());
  expect(await screen.findByText(/cannot be quarantined/)).toBeTruthy();
  expect(screen.getByText("That change was not made:")).toBeTruthy();
});

test("G7 asks a second time, and the answer is sent as the second confirmation", async () => {
  const big = plan({ waiting_for: "g7_confirmation",
    g7: { total: 10, quarantined: 6, quarantined_bytes: 3_000_000, share: 0.6, over: true,
          reasons: ["share"] } });
  const bridge = fakeBridge({ plan: vi.fn(async () => big) });
  show(<PlanReview current={current({ waiting_for: "g7_confirmation" })} refresh={vi.fn()} />,
       bridge);
  const dialog = await screen.findByRole("dialog");
  expect(within(dialog).getByText(/quarantines 6 of 10 files/)).toBeTruthy();
  fireEvent.click(within(dialog).getByRole("button", { name: "Yes, go ahead" }));
  await waitFor(() =>
    expect(bridge.approve).toHaveBeenCalledWith("run-1-plan", "d".repeat(64), true));
});

test("G7's No is sent as a refusal, not as silence", async () => {
  const big = plan({ waiting_for: "g7_confirmation" });
  const bridge = fakeBridge({ plan: vi.fn(async () => big) });
  show(<PlanReview current={current({ waiting_for: "g7_confirmation" })} refresh={vi.fn()} />,
       bridge);
  fireEvent.click(await screen.findByRole("button", { name: "No, don't move anything" }));
  await waitFor(() =>
    expect(bridge.approve).toHaveBeenCalledWith("run-1-plan", "d".repeat(64), false));
});

// Done

test("Done says what moved and offers Undo", async () => {
  const bridge = fakeBridge();
  show(<Done current={current({ state: "finished", waiting_for: null, status: "applied" })}
             refresh={vi.fn()} onHome={vi.fn()} />, bridge);
  expect(await screen.findByText("2 files moved")).toBeTruthy();
  fireEvent.click(screen.getByRole("button", { name: "Undo everything" }));
  await waitFor(() => expect(bridge.undo).toHaveBeenCalledWith("run-1", undefined));
});

test("after a halt the person chooses Undo or keeping things as they are", async () => {
  const bridge = fakeBridge();
  show(<Done current={current({ state: "waiting", waiting_for: "undo_offer", status: "halted" })}
             refresh={vi.fn()} onHome={vi.fn()} />, bridge);
  fireEvent.click(await screen.findByRole("button", { name: "Keep things as they are" }));
  await waitFor(() => expect(bridge.cancel).toHaveBeenCalledTimes(1));
  fireEvent.click(screen.getByRole("button", { name: "Undo everything" }));
  await waitFor(() => expect(bridge.undo).toHaveBeenCalledWith("run-1", undefined));
});

test("a cancelled run says nothing moved, and offers no Undo", async () => {
  show(<Done current={current({ state: "finished", waiting_for: null, status: "cancelled" })}
             refresh={vi.fn()} onHome={vi.fn()} />, fakeBridge());
  expect(await screen.findByText("Nothing was moved.")).toBeTruthy();
  expect(screen.queryByRole("button", { name: "Undo everything" })).toBeNull();
});

// History

test("History lists runs, explains a line, and undoes chosen lines", async () => {
  const bridge = fakeBridge({
    history: vi.fn(async () => ({
      runs: [{ run_id: "run-1", started_at: "2026-11-28T10:00:00", finished_at: "x",
               status: "applied", recovery: null }],
      current: null,
    })),
    why: vi.fn(async () => ({ why: "rule rules.type: a text document\nscan: 1 KB" })),
  });
  show(<HistoryScreen />, bridge);
  fireEvent.click(await screen.findByRole("button", { name: "Show files" }));
  await waitFor(() => expect(bridge.runLines).toHaveBeenCalledWith("run-1"));
  const row = (await screen.findByText("notes.txt")).closest("li")!;
  fireEvent.click(within(row).getByRole("button", { name: "Why?" }));
  await waitFor(() => expect(bridge.why).toHaveBeenCalledWith("run-1", 1));
  // D67: plain words first; the engine's full record folded under Details.
  expect(await within(row).findByText("Sorted into Documents by its kind of file. It was moved."))
    .toBeTruthy();
  const record = (await screen.findByText(/rule rules.type/)).closest("details")!;
  expect(record).not.toBeNull();
  expect(record.open).toBe(false);
  expect(within(record).getByText("Details")).toBeTruthy();
  fireEvent.click(within(row).getByRole("checkbox"));
  fireEvent.click(screen.getByRole("button", { name: "Undo 1 chosen file" }));
  await waitFor(() => expect(bridge.undo).toHaveBeenCalledWith("run-1", ["run-1-1"]));
});

test("only moved lines can be chosen for undo", async () => {
  const lines = runLines({
    lines: [
      { ...line(), outcome: "moved" },
      { ...line({ line_no: 2, file_id: "run-1-2", untrusted_name: "kept.txt", action: "keep" }),
        outcome: "kept" },
      { ...line({ line_no: 3, file_id: "run-1-3", untrusted_name: "back.txt" }), outcome: "undone" },
    ],
  });
  const bridge = fakeBridge({
    history: vi.fn(async () => ({
      runs: [{ run_id: "run-1", started_at: "t", finished_at: "t", status: "applied",
               recovery: null }],
      current: null,
    })),
    runLines: vi.fn(async () => lines),
  });
  show(<HistoryScreen />, bridge);
  fireEvent.click(await screen.findByRole("button", { name: "Show files" }));
  await screen.findByText("kept.txt");
  expect(screen.getAllByRole("checkbox")).toHaveLength(1);
  expect(screen.getByText("Put back")).toBeTruthy();
});

// Settings

test("Settings change the mode, and only the mode", async () => {
  const bridge = fakeBridge({
    settings: vi.fn(async () => settings({ keep: [{ match_kind: "name", pattern: "tax.pdf" }] })),
  });
  show(<SettingsScreen />, bridge);
  expect(await screen.findByText("tax.pdf")).toBeTruthy();
  fireEvent.click(screen.getByLabelText(/Rules only/));
  await waitFor(() => expect(bridge.setMode).toHaveBeenCalledWith("rules"));
  expect(await screen.findByText("Saved.")).toBeTruthy();
  expect(screen.getByText(/cannot be changed in this version/)).toBeTruthy();
  expect(screen.queryAllByRole("textbox")).toHaveLength(0);
});

test("the smaller model is shown, not offered, with the reason (D59)", async () => {
  show(<SettingsScreen />, fakeBridge());
  const small = (await screen.findByLabelText(/Smaller model/)) as HTMLInputElement;
  expect(small.disabled).toBe(true);
  expect(screen.getByText(/has not passed the app's checks/)).toBeTruthy();
});

// Done, after an Undo: the engine's undo task has no graph status, only its
// summary (engine/api/runs.py: restored, left_alone, folders_left).

test("after Undo, Done says everything is back, and that empty folders stay", async () => {
  show(<Done current={current({ task: "undo", state: "finished", waiting_for: null, status: null,
                                undo: { restored: 539, left_alone: 0, folders_left: 8 } })}
             refresh={vi.fn()} onHome={vi.fn()} />,
       fakeBridge({ runLines: vi.fn(async () => runLines({ status: "undone" })) }));
  expect(await screen.findByText("Everything is back where it was.")).toBeTruthy();
  expect(screen.getByText("539 files put back")).toBeTruthy();
  expect(screen.getByText(/8 empty folders the tidy-up made are left in place/)).toBeTruthy();
  expect(screen.queryByRole("button", { name: "Undo everything" })).toBeNull();
});

test("after an Undo that had to leave files alone, Done says so", async () => {
  show(<Done current={current({ task: "undo", state: "finished", waiting_for: null, status: null,
                                undo: { restored: 5, left_alone: 2, folders_left: 0 } })}
             refresh={vi.fn()} onHome={vi.fn()} />, fakeBridge());
  expect(await screen.findByText("5 files put back")).toBeTruthy();
  expect(screen.getByText(/2 files were moved again since, so they were left where they are/))
    .toBeTruthy();
  expect(screen.queryByText("Everything is back where it was.")).toBeNull();
});

// A big plan opens folded (a real Downloads folder has hundreds of files):
// each category is a heading with its count; "Needs your look" and
// "Quarantine" start open, and any heading opens with a click.

function bigPlan() {
  const lines = [];
  let n = 0;
  for (const [category, count, action] of [
    ["Documents", 30, "move"], ["Important", 5, "move"], ["Needs your look", 2, "move"],
    ["Quarantine", 3, "quarantine"],
  ] as const) {
    for (let i = 0; i < count; i++) {
      n += 1;
      lines.push(line({ line_no: n, file_id: `run-1-${n}`, untrusted_name: `${category}-${i}.txt`,
                        category, action }));
    }
  }
  return plan({ lines });
}

test("a big plan opens folded, with the two categories that need a look open", async () => {
  show(<PlanReview current={current()} refresh={vi.fn()} />,
       fakeBridge({ plan: vi.fn(async () => bigPlan()) }));
  await screen.findByText("Your plan");
  expect(screen.queryByText("Documents-0.txt")).toBeNull();
  expect(screen.queryByText("Important-0.txt")).toBeNull();
  expect(screen.getByText("Needs your look-0.txt")).toBeTruthy();
  expect(screen.getByText("Quarantine-0.txt")).toBeTruthy();
  fireEvent.click(screen.getByRole("button", { name: /Documents \(30\)/ }));
  expect(screen.getByText("Documents-29.txt")).toBeTruthy();
  fireEvent.click(screen.getByRole("button", { name: /Documents \(30\)/ }));
  expect(screen.queryByText("Documents-0.txt")).toBeNull();
});

test("folding hides lines, never a pending change or the approve button", async () => {
  const bridge = fakeBridge({ plan: vi.fn(async () => bigPlan()) });
  show(<PlanReview current={current()} refresh={vi.fn()} />, bridge);
  fireEvent.click(await screen.findByRole("button", { name: /Important \(5\)/ }));
  const row = screen.getByText("Important-0.txt").closest("li")!;
  fireEvent.change(within(row).getByLabelText("Change"), { target: { value: "keep" } });
  fireEvent.click(screen.getByRole("button", { name: /Important \(5\)/ }));
  expect(screen.getByRole("button", { name: /Use my 1 change/ })).toBeTruthy();
  expect(screen.getByRole("button", { name: "Approve and tidy" })).toBeTruthy();
});
