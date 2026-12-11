import { useEffect, useState } from "react";
import { errorText } from "../bridge";
import { useBridge } from "../context";
import { t } from "../strings";
import type { Current, EngineEvent } from "../types";

// The stage, from event types alone: the stream carries no names (D52).
const STAGE_OF: Record<string, keyof typeof t.progress> = {
  scan_started: "scan",
  scan_finished: "read",
  ocr_finished: "read",
  model_batch_sent: "sort",
  model_not_used: "sort",
  model_not_needed: "sort",
  plan_validated: "check",
  apply_started: "apply",
  undo_started: "undo",
};
const COUNTED: Record<string, string[]> = {
  apply: ["move_done", "quarantine_done", "kept"],
  undo: ["restore_done"],
};

export function Progress({ current }: { current: Current }) {
  const bridge = useBridge();
  const [stage, setStage] = useState<string>(current.task === "undo" ? "undo" : "scan");
  const [count, setCount] = useState(0);
  const [stopping, setStopping] = useState(false);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    let stageNow = current.task === "undo" ? "undo" : "scan";
    void bridge.follow((event: EngineEvent) => {
      if (event.kind !== "journal" || event.run_id !== current.run_id) return;
      const next = STAGE_OF[event.event];
      if (next) {
        stageNow = next;
        setStage(next);
        setCount(0);
      } else if ((COUNTED[stageNow] ?? []).includes(event.event)) {
        setCount((n) => n + 1);
      }
    }).catch(() => undefined);
  }, [bridge, current.run_id, current.task]);

  async function stop() {
    setStopping(true);
    try {
      await bridge.stop();
    } catch (e) {
      setError(errorText(e));
      setStopping(false);
    }
  }

  const label = t.progress[stage as "scan"] as string;
  return (
    <section className="progress">
      <h2>{t.progress.title}</h2>
      <p className="stage">{label}</p>
      {COUNTED[stage] && <p className="count">{t.progress.files(count)}</p>}
      <div className="spinner" aria-hidden="true" />
      {current.task !== "undo" && current.task !== "recover" && (
        <>
          <button className="danger" disabled={stopping} onClick={stop}>
            {stopping ? t.progress.stopping : t.progress.stop}
          </button>
          <p className="hint">{t.progress.stopHint}</p>
        </>
      )}
      {error && <p className="error" role="alert">{error}</p>}
    </section>
  );
}
