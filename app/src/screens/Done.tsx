import { useEffect, useState } from "react";
import { errorText } from "../bridge";
import { useBridge } from "../context";
import { SafeText } from "../names";
import { t } from "../strings";
import type { Current, RunLines } from "../types";

// engine/classify.py PERSON_STOPPED: the person's own Stop.
const PERSON_STOPPED = "the person pressed Stop";

export function Done({ current, refresh, onHome }: {
  current: Current;
  refresh: () => void;
  onHome: () => void;
}) {
  const bridge = useBridge();
  const [lines, setLines] = useState<RunLines | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    let live = true;
    bridge.runLines(current.run_id).then((l) => live && setLines(l)).catch(() => undefined);
    return () => {
      live = false;
    };
  }, [bridge, current.run_id, current.status, current.state]);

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

  const moved = lines?.lines.filter((l) => l.outcome === "moved") ?? [];
  const quarantined = moved.filter((l) => l.action === "quarantine").length;
  const filed = moved.length - quarantined;
  const kept = lines?.lines.filter((l) => l.outcome === "kept").length ?? 0;
  // Undo is offered only for a run that moved something on purpose: an
  // applied run, a run stopped part way, or the undo offer after a halt.
  const offerUndo = current.waiting_for === "undo_offer" ||
    (current.state === "finished" && current.task !== "undo" && moved.length > 0 &&
     (current.status === "applied" || current.status === "stopped"));

  // An Undo or a recovery is its own task: it has no graph status, only the
  // executor's summary (engine/api/runs.py).
  const undo = current.task === "undo" && current.state === "finished" ? current.undo : null;
  const count = (key: string) => Number((undo ?? {})[key] ?? 0);

  let headline: string;
  let detail: string | null = null;
  let reason: string | null = null;
  if (undo) {
    headline = count("left_alone") === 0 ? t.done.undone : t.done.undoPartial;
  } else if (current.task === "recover" && current.state === "finished") {
    headline = t.done.recovered;
  } else if (current.state === "failed") {
    headline = t.done.failed;
    detail = current.error;
  } else if (current.waiting_for === "undo_offer" && current.status === "halted") {
    headline = t.done.halted;
  } else if (current.status === "stopped") {
    headline = t.done.stopped;
    detail = moved.length ? t.done.stoppedMoved : null;
    // A run that stopped by itself says why; the person's own Stop needs no echo.
    if (current.stop_reason && current.stop_reason !== PERSON_STOPPED) {
      reason = current.stop_reason;
    }
  } else if (current.status === "cancelled") {
    headline = t.done.cancelled;
  } else if (current.status === "undone") {
    headline = t.done.undone;
  } else {
    headline = t.done.applied;
  }

  return (
    <section className="done">
      <h2>{headline}</h2>
      {detail && <p><SafeText text={detail} /></p>}
      {reason && <p>{t.done.stoppedWhy} <SafeText text={reason} /></p>}
      {undo && (
        <ul className="counts">
          <li>{t.done.putBack(count("restored"))}</li>
          {count("left_alone") > 0 && <li>{t.done.leftAlone(count("left_alone"))}</li>}
          {count("folders_left") > 0 && <li>{t.done.foldersLeft(count("folders_left"))}</li>}
        </ul>
      )}
      {!undo && current.task !== "recover" && lines && current.status !== "cancelled" &&
        current.status !== "undone" && (
        <ul className="counts">
          {filed > 0 && <li>{t.done.moved(filed)}</li>}
          {quarantined > 0 && <li>{t.done.quarantined(quarantined)}</li>}
          {kept > 0 && <li>{t.done.kept(kept)}</li>}
        </ul>
      )}
      <div className="actions">
        {offerUndo && (
          <button className="primary" disabled={busy}
                  onClick={() => act(() => bridge.undo(current.run_id, undefined))}>
            {t.done.undo}
          </button>
        )}
        {current.waiting_for === "undo_offer" ? (
          <button disabled={busy} onClick={() => act(() => bridge.cancel())}>{t.done.keepAsIs}</button>
        ) : (
          <button onClick={onHome}>{t.done.home}</button>
        )}
      </div>
      {error && <p className="error" role="alert">{error}</p>}
    </section>
  );
}
