import { useEffect, useMemo, useState } from "react";
import { errorText } from "../bridge";
import { useBridge } from "../context";
import { SafeName, SafeText } from "../names";
import { plainReason } from "../plain";
import { CATEGORIES, IMPORTANT_SUBFOLDERS, MAX_EDIT_ROUNDS, t } from "../strings";
import type { Current, Edit, Plan, PlanLine } from "../types";

const GROUP_ORDER = [...CATEGORIES, "Quarantine"];

// A plan longer than this opens folded, with only the categories that most
// need the person's eye open; a short plan opens whole.
const FOLD_OVER = 30;
const OPEN_WHEN_FOLDED = new Set(["Needs your look", "Quarantine"]);

function claimLabel(line: PlanLine): string | null {
  if (line.rule_id === "person.edit") return null;
  return line.rule_id?.startsWith("rules.") ? t.plan.ruleSays : t.plan.agentSays;
}

function toEdit(line: PlanLine, choice: string, subfolder: string | undefined): Edit {
  if (choice === "keep") return { line_no: line.line_no, action: "keep" };
  if (choice === "quarantine") return { line_no: line.line_no, action: "quarantine" };
  const category = choice.slice("move:".length);
  return category === "Important"
    ? { line_no: line.line_no, action: "move", category, subfolder }
    : { line_no: line.line_no, action: "move", category };
}

interface Pending {
  choice: string;
  subfolder?: string;
}

function LineRow({ line, editable, pending, onChange }: {
  line: PlanLine;
  editable: boolean;
  pending: Pending | undefined;
  onChange: (p: Pending | undefined) => void;
}) {
  const label = claimLabel(line);
  const choice = pending?.choice ?? "";
  return (
    <li className={pending ? "line changed" : "line"}>
      <div className="line-main">
        <SafeName name={line.untrusted_name} />
        {line.detectors.length > 0 && <span className="flag">{t.plan.important}</span>}
      </div>
      <div className="line-detail">
        <span className="where">
          {line.action === "keep" || !line.target ? t.plan.stays : (
            <>{t.plan.destination} <SafeName name={line.target} /></>
          )}
        </span>
        <span className="plain">{plainReason(line)}</span>
        {line.confidence != null && label === t.plan.agentSays && (
          <span className="confidence">{t.plan.confidence(line.confidence)}</span>
        )}
        {line.reason && label === t.plan.agentSays && (
          <span className="claim"><span className="claim-label">{label}</span>{" "}
            <SafeText text={line.reason} /></span>
        )}
        {line.reason && label === t.plan.ruleSays && (
          // D67: the rule's own record, for whoever wants it, folded.
          <details className="record">
            <summary>{t.plain.details}</summary>
            <span className="claim-label">{label}</span>{" "}
            <SafeText text={line.rule_id ?? ""} />{": "}<SafeText text={line.reason} />
          </details>
        )}
      </div>
      {editable && (
        <div className="line-edit">
          <select aria-label={t.plan.change} value={choice}
                  onChange={(e) => onChange(e.target.value ? { choice: e.target.value } : undefined)}>
            <option value="">{t.plan.change}…</option>
            <option value="keep">{t.plan.keep}</option>
            {CATEGORIES.map((c) => (
              <option key={c} value={`move:${c}`}>{t.plan.moveTo(c)}</option>
            ))}
            <option value="quarantine">{t.plan.quarantine}</option>
          </select>
          {choice === "move:Important" && (
            <select aria-label={t.plan.subfolder} value={pending?.subfolder ?? ""}
                    onChange={(e) => onChange({ choice, subfolder: e.target.value || undefined })}>
              <option value="">{t.plan.subfolder}…</option>
              {IMPORTANT_SUBFOLDERS.map((s) => <option key={s} value={s}>{s}</option>)}
            </select>
          )}
        </div>
      )}
    </li>
  );
}

function G7Dialog({ plan, busy, answer }: {
  plan: Plan;
  busy: boolean;
  answer: (yes: boolean) => void;
}) {
  const mb = `${(plan.g7.quarantined_bytes / 1_000_000).toFixed(1)} MB`;
  return (
    <div className="overlay">
      <div className="dialog" role="dialog" aria-modal="true" aria-labelledby="g7-title">
        <h2 id="g7-title">{t.g7.title}</h2>
        <p>{t.g7.body(plan.g7.quarantined, plan.g7.total, mb)}</p>
        <div className="actions">
          <button className="primary" disabled={busy} onClick={() => answer(true)}>{t.g7.yes}</button>
          <button disabled={busy} onClick={() => answer(false)}>{t.g7.no}</button>
        </div>
      </div>
    </div>
  );
}

export function PlanReview({ current, refresh }: { current: Current; refresh: () => void }) {
  const bridge = useBridge();
  const [plan, setPlan] = useState<Plan | null>(null);
  const [pending, setPending] = useState<Record<number, Pending>>({});
  const [open, setOpen] = useState<Record<string, boolean>>({});
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    let live = true;
    bridge.plan().then((p) => live && setPlan(p)).catch((e) => live && setError(errorText(e)));
    setPending({});
    return () => {
      live = false;
    };
  }, [bridge, current.run_id, current.edit_rounds, current.waiting_for]);

  const groups = useMemo(() => {
    const by = new Map<string, PlanLine[]>();
    for (const line of plan?.lines ?? []) {
      by.set(line.category, [...(by.get(line.category) ?? []), line]);
    }
    return [...by.entries()].sort(
      ([a], [b]) => GROUP_ORDER.indexOf(a as never) - GROUP_ORDER.indexOf(b as never));
  }, [plan]);

  if (!plan) {
    return <section className="plan">{error ? <p className="error">{error}</p> : t.busy}</section>;
  }

  const folded = plan.lines.length > FOLD_OVER;
  const isOpen = (category: string) => open[category] ?? (!folded || OPEN_WHEN_FOLDED.has(category));

  const roundsLeft = MAX_EDIT_ROUNDS - current.edit_rounds;
  const editable = roundsLeft > 0 && plan.waiting_for === "approval";
  const changes = Object.entries(pending);
  const incomplete = changes.some(([, p]) => p.choice === "move:Important" && !p.subfolder);

  async function act(call: () => Promise<unknown>) {
    setBusy(true);
    setError(null);
    try {
      await call();
      refresh();
    } catch (e) {
      setError(errorText(e));
    } finally {
      setBusy(false);
    }
  }

  const byNo = new Map(plan.lines.map((l) => [l.line_no, l]));
  const edits = changes.map(([no, p]) => toEdit(byNo.get(Number(no))!, p.choice, p.subfolder));

  return (
    <section className="plan">
      <h2>{t.plan.title}</h2>
      <p>{t.plan.intro(plan.lines.length)}</p>
      {current.model_fallback && (
        <p className="note" role="status">
          {t.plan.fallback} {t.plan.fallbackWhy} <SafeText text={current.model_fallback} />
        </p>
      )}
      {current.last_edit && !current.last_edit.accepted && (
        <div className="banner warning" role="alert">
          <strong>{t.plan.editRefused}</strong> <SafeText text={current.last_edit.reason} />
        </div>
      )}
      {!editable && plan.waiting_for === "approval" && <p className="note">{t.plan.noMoreRounds}</p>}
      {groups.map(([category, lines]) => (
        <div key={category} className="group">
          <h3>
            <button className="group-toggle" aria-expanded={isOpen(category)}
                    onClick={() => setOpen((all) => ({ ...all, [category]: !isOpen(category) }))}>
              <span aria-hidden="true">{isOpen(category) ? "▾" : "▸"}</span>{" "}
              {category} ({lines.length})
            </button>
          </h3>
          {isOpen(category) && <ul>
            {lines.map((line) => (
              <LineRow key={line.line_no} line={line} editable={editable}
                       pending={pending[line.line_no]}
                       onChange={(p) => setPending((all) => {
                         const next = { ...all };
                         if (p) next[line.line_no] = p;
                         else delete next[line.line_no];
                         return next;
                       })} />
            ))}
          </ul>}
        </div>
      ))}
      <div className="actions sticky">
        {changes.length > 0 && (
          <>
            <button className="primary" disabled={busy || incomplete}
                    onClick={() => act(() => bridge.edit(plan.plan_id, plan.digest, edits))}>
              {t.plan.sendEdits(changes.length, current.edit_rounds + 1)}
            </button>
            <button disabled={busy} onClick={() => setPending({})}>{t.plan.dropEdits}</button>
          </>
        )}
        <button className="primary" disabled={busy || changes.length > 0}
                title={changes.length > 0 ? t.plan.pendingFirst : undefined}
                onClick={() => act(() => bridge.approve(plan.plan_id, plan.digest, undefined))}>
          {t.plan.approve}
        </button>
        <button disabled={busy} onClick={() => act(() => bridge.cancel())}>{t.plan.cancel}</button>
      </div>
      {error && <p className="error" role="alert">{error}</p>}
      {plan.waiting_for === "g7_confirmation" && (
        <G7Dialog plan={plan} busy={busy}
                  answer={(yes) => act(() => bridge.approve(plan.plan_id, plan.digest, yes))} />
      )}
    </section>
  );
}
