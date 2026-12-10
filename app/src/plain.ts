// D67: a plan line's reason in plain words.
//
// Built only from the line's structured fields (action, rule id, category,
// the Important sub-folder and the detector ids), each looked up in a fixed
// table in strings.ts. The file name, the target's file name and the engine's
// free-text reason never reach the sentence: those are untrusted (G8, D63)
// and stay under Details. A value outside the fixed tables is not repeated.

import { CATEGORIES, DETECTOR_WORDS, IMPORTANT_SUBFOLDERS, t } from "./strings";
import type { Outcome, PlanLine } from "./types";

const KNOWN_CATEGORIES = new Set<string>([...CATEGORIES, "Quarantine"]);
const KNOWN_SUBFOLDERS = new Set<string>(IMPORTANT_SUBFOLDERS);
const NEEDS_YOUR_LOOK = "Needs your look";
const p = t.plain;

function category(line: PlanLine): string | null {
  return KNOWN_CATEGORIES.has(line.category) ? line.category : null;
}

// "Important/Medical" from a target "Important/Medical/<name>", or
// "Important" alone when the sub-folder is not one of the fixed six.
function importantPlace(line: PlanLine): string {
  const parts = (line.target ?? "").split("/");
  const sub = parts.length >= 3 && parts[0] === "Important" ? parts[1] : "";
  return KNOWN_SUBFOLDERS.has(sub) ? `Important/${sub}` : "Important";
}

function detected(line: PlanLine): string {
  const words = [...new Set(line.detectors.map((id) => DETECTOR_WORDS[id] ?? p.somethingImportant))];
  return words.length > 0 ? words.join(p.and) : p.somethingImportant;
}

function goesTo(line: PlanLine): string {
  if (line.action === "keep") return p.stays;
  if (line.action === "quarantine") return p.toQuarantine;
  const where = category(line);
  return where ? p.goesTo(where) : p.goesElsewhere;
}

export function plainReason(line: PlanLine): string {
  const rule = line.rule_id ?? "";
  if (rule === "person.edit") return p.personEdit;
  if (line.action === "keep") return p.stays;
  if (line.category === "Important" && line.detectors.length > 0) {
    return p.looksLike(detected(line), importantPlace(line));
  }
  switch (rule) {
    case "rules.important.flagged":
      return p.looksLike(detected(line), importantPlace(line));
    case "rules.important.incomplete":
      return `${p.incomplete(detected(line))} ${p.forYou}`;
    case "rules.junk.empty":
      return `${p.empty} ${p.toQuarantine}`;
    case "rules.junk.partial":
      return `${p.partial} ${p.toQuarantine}`;
    case "rules.junk.temp":
      return `${p.temp} ${p.toQuarantine}`;
    case "rules.duplicate.spare-copy":
      return `${p.spareCopy} ${p.toQuarantine}`;
    case "rules.type-conflict":
      return `${p.typeConflict} ${p.forYou}`;
    case "rules.type": {
      const where = category(line);
      return where ? p.byType(where) : p.byTypeNoCategory;
    }
    case "rules.unknown":
      return p.unknownType;
    case "rules.shape.link":
      return `${p.link} ${p.forYou}`;
    case "rules.shape.reserved-name":
      return `${p.reservedName} ${p.forYou}`;
    case "rules.shape.unfilable":
      return `${p.unfilable} ${p.forYou}`;
    case "model.omitted":
      return `${p.agentOmitted} ${p.forYou}`;
    case "model.classify": {
      if (line.category === NEEDS_YOUR_LOOK) return `${p.agentUnsure} ${p.forYou}`;
      const where = category(line);
      return where ? p.agentSorted(where) : goesTo(line);
    }
  }
  if (rule.startsWith("person.")) {
    const where = category(line);
    if (where) return p.savedRule(where);
  }
  return goesTo(line);
}

export function plainOutcome(outcome: Outcome): string {
  return p.outcome[outcome] ?? "";
}
