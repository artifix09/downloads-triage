import { useState } from "react";
import { errorText } from "../bridge";
import { useBridge } from "../context";
import { t } from "../strings";
import type { RunRow, Settings } from "../types";

export function Home({ runs, settings, refresh, ruleOnlyReason }: {
  runs: RunRow[];
  settings: Settings | null;
  refresh: () => void;
  ruleOnlyReason?: string | null;
}) {
  const bridge = useBridge();
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const interrupted = runs.find((run) => run.recovery === "finish or undo");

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

  return (
    <section className="home">
      {interrupted ? (
        <div className="banner warning" role="alert">
          <p>{t.recoveryBanner}</p>
          <div className="actions">
            <button disabled={busy}
                    onClick={() => act(() => bridge.recover(interrupted.run_id, "finish"))}>
              {t.finish}
            </button>
            <button disabled={busy}
                    onClick={() => act(() => bridge.recover(interrupted.run_id, "undo"))}>
              {t.putBack}
            </button>
          </div>
        </div>
      ) : (
        <>
          <button className="primary big" disabled={busy}
                  onClick={() => act(() => bridge.start())}>
            {t.tidy}
          </button>
          <p className="hint">{t.tidyHint}</p>
        </>
      )}
      {settings && <p className="mode">{t.mode[settings.mode] ?? settings.mode}</p>}
      {ruleOnlyReason && settings?.mode !== "rules" && (
        <p className="note">{t.ruleOnly} {ruleOnlyReason}</p>
      )}
      {error && <p className="error" role="alert">{error}</p>}
    </section>
  );
}
