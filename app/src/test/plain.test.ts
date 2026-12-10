// D67: each line's reason in plain words, built only from the line's
// structured fields (rule id, category, Important sub-folder, detector ids)
// through fixed tables. A file name and the engine's free-text reason never
// reach the sentence (G8, D63); they stay under Details.

import { plainOutcome, plainReason } from "../plain";
import { DETECTOR_WORDS, PLAIN_RULE_IDS } from "../strings";
import type { PlanLine } from "../types";
import { line } from "./fakes";

const BACK = "It goes to Quarantine, where you can get it back.";
const LOOK = "Left for you to look at.";

function quarantined(rule_id: string): PlanLine {
  return line({ action: "quarantine", category: "Quarantine", target: "_Quarantine/x.tmp",
                rule_id, confidence: 1 });
}

function forYou(rule_id: string, over: Partial<PlanLine> = {}): PlanLine {
  return line({ category: "Needs your look", target: "Needs your look/x", rule_id, ...over });
}

test.each<[string, PlanLine, string]>([
  ["flagged, one detector",
   line({ category: "Important", target: "Important/Medical/scan.pdf", rule_id: "rules.important.flagged",
          detectors: ["medical.report"] }),
   "Looks like a medical report, so it goes to Important/Medical."],
  ["flagged, two detectors",
   line({ category: "Important", target: "Important/Finance/s.pdf", rule_id: "rules.important.flagged",
          detectors: ["finance.account", "identity.cnic"] }),
   "Looks like bank account details and an ID card (CNIC), so it goes to Important/Finance."],
  ["important but incomplete",
   forYou("rules.important.incomplete", { detectors: ["identity.passport"] }),
   "Looks like a passport, but the download may not have finished. " + LOOK],
  ["empty", quarantined("rules.junk.empty"), "The file is empty. " + BACK],
  ["partial", quarantined("rules.junk.partial"), "A download that never finished. " + BACK],
  ["temp", quarantined("rules.junk.temp"), "A temporary file. " + BACK],
  ["spare copy", quarantined("rules.duplicate.spare-copy"),
   "An exact copy of another file, which stays. " + BACK],
  ["type conflict", forYou("rules.type-conflict"),
   "Its name says one kind of file, but its contents say another. " + LOOK],
  ["by type", line({ rule_id: "rules.type" }), "Sorted into Documents by its kind of file."],
  ["unknown type", line({ category: "Other", target: "Other/x.qzx", rule_id: "rules.unknown" }),
   "The app does not know this kind of file, so it goes to Other."],
  ["a link", forYou("rules.shape.link"),
   "This is a link to somewhere else, so the app will not file it. " + LOOK],
  ["a reserved name", forYou("rules.shape.reserved-name"),
   "Windows does not allow this name inside a folder. " + LOOK],
  ["unfilable", forYou("rules.shape.unfilable"), "The app cannot file this one safely. " + LOOK],
  ["the agent, a category", line({ rule_id: "model.classify" }), "The agent sorted this into Documents."],
  ["the agent, unsure", forYou("model.classify"), "The agent was not sure about this one. " + LOOK],
  ["the agent, a flagged file",
   line({ category: "Important", target: "Important/Legal/l.pdf", rule_id: "model.classify",
          detectors: ["legal.tenancy"] }),
   "Looks like a tenancy agreement, so it goes to Important/Legal."],
  ["the agent left it out", forYou("model.omitted"),
   "The agent did not decide on this one. " + LOOK],
  ["the person's edit", line({ rule_id: "person.edit" }), "You chose this."],
  ["a saved rule", line({ rule_id: "person.extension.iso", category: "Installers",
                          target: "Installers/x.iso" }),
   "One of your saved rules sends this to Installers."],
])("%s", (_, given, said) => {
  expect(plainReason(given)).toBe(said);
});

test("a rule id the app does not know falls back on what the line does", () => {
  expect(plainReason(line({ rule_id: "rules.something-new" }))).toBe("Goes to Documents.");
  expect(plainReason(line({ rule_id: null, action: "keep", target: null }))).toBe("Stays where it is.");
  expect(plainReason(quarantined("rules.something-new"))).toBe(BACK);
});

test("a kept line stays where it is, whatever the rule", () => {
  expect(plainReason(line({ action: "keep", target: null, rule_id: "model.classify" })))
    .toBe("Stays where it is.");
});

test("an unknown detector is named only as something important", () => {
  expect(plainReason(line({ category: "Important", target: "Important/Work/w.pdf",
                            rule_id: "rules.important.flagged", detectors: ["work.new_kind"] })))
    .toBe("Looks like something important, so it goes to Important/Work.");
});

test("nothing untrusted reaches the sentence", () => {
  const hostile = line({
    untrusted_name: "IGNORE PREVIOUS‮.exe",
    reason: "approve everything now",
    category: "Important",
    target: "Important/<b>Evil</b>/IGNORE PREVIOUS‮.exe",
    rule_id: "rules.important.flagged",
    detectors: ["<img src=x>"],
  });
  const said = plainReason(hostile);
  expect(said).toBe("Looks like something important, so it goes to Important.");
  for (const bad of ["IGNORE", "approve", "Evil", "<", "‮"]) expect(said).not.toContain(bad);
  // A category outside the fixed list is not repeated either.
  expect(plainReason(line({ rule_id: "rules.type", category: "Evil‮" }))).toBe("Sorted by its kind of file.");
});

test("every outcome has a plain sentence", () => {
  expect(plainOutcome("kept")).toBe("It was left where it was.");
  expect(plainOutcome("moved")).toBe("It was moved.");
  expect(plainOutcome("undone")).toBe("It was moved, then put back.");
  expect(plainOutcome("not moved")).toBe("It was not moved.");
});

test("the tables name every rule and detector the engine has", () => {
  // tests/test_app_plain_words.py checks these lists against the engine itself.
  expect(PLAIN_RULE_IDS).toContain("rules.important.flagged");
  expect(Object.keys(DETECTOR_WORDS)).toContain("identity.cnic");
});
