import { useEffect, useState } from "react";
import { errorText } from "../bridge";
import { useBridge } from "../context";
import { SafeName, SafeText } from "../names";
import { plainOutcome, plainReason } from "../plain";
import { t } from "../strings";
import type { RunLine, RunLines, RunRow } from "../types";

function when(stamp: string): string {
  const date = new Date(stamp);
  return Number.isNaN(date.getTime()) ? stamp : date.toLocaleString();
}

function Line({ run, line, chosen, choose }: {
  run: string;
  line: RunLine;
  chosen: boolean;
  choose: (on: boolean) => void;
}) {
  const bridge = useBridge();
  const [why, setWhy] = useState<{ record: string; failed: boolean } | null>(null);
  return (
    <li className="line">
      <div className="line-main">
        {line.outcome === "moved" && (
          <input type="checkbox" checked={chosen} aria-label={t.history.choose}
                 onChange={(e) => choose(e.target.checked)} />
        )}
        <SafeName name={line.untrusted_name} />
        <span className={`outcome ${line.outcome.replace(" ", "-")}`}>
          {t.history.outcome[line.outcome]}
        </span>
        <button className="link" onClick={async () => {
          if (why !== null) return setWhy(null);
          try {
            setWhy({ record: (await bridge.why(run, line.line_no)).why, failed: false });
          } catch (e) {
            setWhy({ record: errorText(e), failed: true });
          }
        }}>
          {why === null ? t.history.why : t.history.close}
        </button>
      </div>
      {why !== null && (why.failed ? <p className="error" role="alert">{why.record}</p> : (
        // D67: plain words first; the engine's full record folded under Details.
        <div className="why">
          <p>{plainReason(line)} {plainOutcome(line.outcome)}</p>
          <details className="record">
            <summary>{t.plain.details}</summary>
            <pre><SafeText text={why.record} /></pre>
          </details>
        </div>
      ))}
    </li>
  );
}

export function HistoryScreen({ refresh }: { refresh?: () => void }) {
  const bridge = useBridge();
  const [runs, setRuns] = useState<RunRow[] | null>(null);
  const [open, setOpen] = useState<RunLines | null>(null);
  const [chosen, setChosen] = useState<Set<string>>(new Set());
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    bridge.history().then((h) => setRuns(h.runs)).catch((e) => setError(errorText(e)));
  }, [bridge]);

  async function show(runId: string) {
    setChosen(new Set());
    try {
      setOpen(await bridge.runLines(runId));
    } catch (e) {
      setError(errorText(e));
    }
  }

  async function undo(fileIds?: string[]) {
    if (!open) return;
    try {
      await bridge.undo(open.run_id, fileIds);
      refresh?.();
    } catch (e) {
      setError(errorText(e));
    }
  }

  if (open) {
    const moved = open.lines.filter((l) => l.outcome === "moved");
    return (
      <section className="history">
        <button className="link" onClick={() => setOpen(null)}>{t.history.back}</button>
        <h2>{when(open.started_at)}</h2>
        {open.acceptance && open.acceptance.lines > 0 && (
          // D72: the beta's measure, counts only; nothing leaves the PC.
          <p className="acceptance">
            {t.history.acceptance(open.acceptance.as_proposed, open.acceptance.lines)}
          </p>
        )}
        <ul>
          {open.lines.map((line) => (
            <Line key={line.line_no} run={open.run_id} line={line}
                  chosen={chosen.has(line.file_id)}
                  choose={(on) => setChosen((all) => {
                    const next = new Set(all);
                    if (on) next.add(line.file_id);
                    else next.delete(line.file_id);
                    return next;
                  })} />
          ))}
        </ul>
        <div className="actions sticky">
          {chosen.size > 0 && (
            <button className="primary" onClick={() => undo([...chosen])}>
              {t.history.undoChosen(chosen.size)}
            </button>
          )}
          {moved.length > 0 && <button onClick={() => undo(undefined)}>{t.history.undoRun}</button>}
        </div>
        {error && <p className="error" role="alert">{error}</p>}
      </section>
    );
  }

  return (
    <section className="history">
      <h2>{t.history.title}</h2>
      {runs && runs.length === 0 && <p>{t.history.empty}</p>}
      <ul>
        {(runs ?? []).map((run) => (
          <li key={run.run_id} className="run">
            <span>{when(run.started_at)}</span>
            <span className="status">{t.history.status[run.status ?? ""] ?? run.status}</span>
            <button onClick={() => show(run.run_id)}>{t.history.open}</button>
          </li>
        ))}
      </ul>
      {error && <p className="error" role="alert">{error}</p>}
    </section>
  );
}
