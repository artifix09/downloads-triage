// M10: the cloud choice in Settings (D75, D76, D79).

import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import type { Bridge } from "../bridge";
import { BridgeProvider } from "../context";
import { SettingsScreen } from "../screens/Settings";
import { cloudState, fakeBridge, settings } from "./fakes";

const KEY = "AIza-test-key-0123456789";

function show(bridge: Bridge) {
  return render(<BridgeProvider bridge={bridge}><SettingsScreen /></BridgeProvider>);
}

test("the cloud is offered as a mode, and the section lists the providers", async () => {
  show(fakeBridge({ settings: vi.fn(async () => settings({ modes: ["local", "small", "rules", "cloud"] })) }));
  expect(await screen.findByLabelText(/A cloud model \(your own key/)).toBeTruthy();
  expect(await screen.findByRole("option", { name: "Gemini (Google)" })).toBeTruthy();
  expect(screen.queryByRole("checkbox")).toBeNull();
});

test("choosing a provider shows the warning naming the company before anything else", async () => {
  const bridge = fakeBridge();
  show(bridge);
  const select = await screen.findByLabelText("Provider");
  fireEvent.change(select, { target: { value: "gemini" } });
  expect(await screen.findByRole("note")).toBeTruthy();
  expect(screen.getByRole("note").textContent).toMatch(/sent to Google/);
  expect(screen.getByRole("note").textContent).toMatch(/never sent/);
  expect(bridge.setCloud).toHaveBeenCalledWith("gemini", "", false);
  const box = screen.getByRole("checkbox") as HTMLInputElement;
  expect(box.checked).toBe(false);
});

test("the key is typed into a password field, sent once, cleared, and never shown", async () => {
  let state = cloudState({ provider: "gemini" });
  const bridge = fakeBridge({
    cloud: vi.fn(async () => state),
    setCloudKey: vi.fn(async () => {
      state = { ...state, key_set: true };
      return { key_set: true };
    }),
  });
  show(bridge);
  const input = (await screen.findByLabelText("Your key")) as HTMLInputElement;
  expect(input.type).toBe("password");
  expect(input.autocomplete).toBe("off");
  fireEvent.change(input, { target: { value: KEY } });
  fireEvent.click(screen.getByRole("button", { name: "Save the key" }));
  expect(await screen.findByText("A key is saved.")).toBeTruthy();
  expect(bridge.setCloudKey).toHaveBeenCalledTimes(1);
  expect(bridge.setCloudKey).toHaveBeenCalledWith(KEY);
  expect(document.body.innerHTML).not.toContain(KEY);
});

test("the model list is fetched only when asked, and a model can be chosen", async () => {
  const bridge = fakeBridge({ cloud: vi.fn(async () => cloudState({ provider: "gemini", key_set: true })) });
  show(bridge);
  const load = await screen.findByRole("button", { name: "Show the provider's models" });
  expect(bridge.cloudModels).not.toHaveBeenCalled();
  fireEvent.click(load);
  const model = await screen.findByLabelText("Model");
  fireEvent.change(model, { target: { value: "gemini-pro" } });
  await waitFor(() => expect(bridge.setCloud).toHaveBeenCalledWith("gemini", "gemini-pro", false));
});

test("ticking the box records the consent, and then it says ready", async () => {
  const bridge = fakeBridge({
    cloud: vi.fn(async () => cloudState({ provider: "gemini", key_set: true, model: "gemini-flash" })),
    setCloud: vi.fn(async (provider, model, consent) =>
      cloudState({ provider, model: model ?? "", consent: consent ?? false, key_set: true })),
  });
  show(bridge);
  fireEvent.click(await screen.findByRole("checkbox"));
  await waitFor(() => expect(bridge.setCloud).toHaveBeenCalledWith("gemini", "gemini-flash", true));
  expect(await screen.findByText(/Ready\. To use Gemini/)).toBeTruthy();
});

test("a refused key is reported in the app's own words", async () => {
  const bridge = fakeBridge({
    cloud: vi.fn(async () => cloudState({ provider: "gemini", key_set: true })),
    cloudModels: vi.fn(async () => {
      throw { status: 502, message: "the key was refused; check it, or make a new one on the provider's site" };
    }),
  });
  show(bridge);
  fireEvent.click(await screen.findByRole("button", { name: "Show the provider's models" }));
  expect((await screen.findByRole("alert")).textContent).toMatch(/the key was refused/);
});

test("where keys cannot be saved, the cloud is not offered", async () => {
  show(fakeBridge({ cloud: vi.fn(async () => cloudState({ key_storage: false })) }));
  expect(await screen.findByText(/Keys can only be saved on Windows/)).toBeTruthy();
  expect(screen.queryByLabelText("Provider")).toBeNull();
});

test("the cloud section has no links", async () => {
  show(fakeBridge({ cloud: vi.fn(async () => cloudState({ provider: "gemini", key_set: true })) }));
  await screen.findByRole("note");
  expect(document.querySelector("a")).toBeNull();
});
