import { useCallback, useEffect, useRef, useState } from "react";
import { errorText } from "./bridge";
import { useBridge } from "./context";
import { SafeText } from "./names";
import { Done } from "./screens/Done";
import { HistoryScreen } from "./screens/History";
import { Home } from "./screens/Home";
import { PlanReview } from "./screens/PlanReview";
import { Progress } from "./screens/Progress";
import { SettingsScreen } from "./screens/Settings";
import { t } from "./strings";
import type { History, Settings } from "./types";

type Tab = "home" | "history" | "settings";

export function App({ pollMs = 500 }: { pollMs?: number }) {
  const bridge = useBridge();
  const [engine, setEngine] = useState<{ ready: boolean; error: string | null }>({
    ready: false, error: null });
  const [history, setHistory] = useState<History | null>(null);
  const [settings, setSettings] = useState<Settings | null>(null);
  const [tab, setTab] = useState<Tab>("home");
  const [dismissed, setDismissed] = useState<string | null>(null);
  const timer = useRef<number | undefined>(undefined);

  const refresh = useCallback(() => {
    bridge.history().then(setHistory).catch(() => undefined);
  }, [bridge]);

  // Wait for the host to have the engine (D62).
  useEffect(() => {
    let live = true;
    const check = async () => {
      try {
        const info = await bridge.engine();
        if (!live) return;
        setEngine(info);
        if (!info.ready && !info.error) window.setTimeout(check, 300);
      } catch (e) {
        if (live) setEngine({ ready: false, error: errorText(e) });
      }
    };
    void check();
    return () => {
      live = false;
    };
  }, [bridge]);

  useEffect(() => {
    if (!engine.ready) return;
    refresh();
    bridge.settings().then(setSettings).catch(() => undefined);
    timer.current = window.setInterval(refresh, pollMs);
    return () => window.clearInterval(timer.current);
  }, [bridge, engine.ready, pollMs, refresh]);

  if (engine.error) {
    return (
      <main className="app">
        <h1>{t.appName}</h1>
        <p className="error" role="alert">{t.engineFailed}</p>
        <pre className="why"><SafeText text={engine.error} /></pre>
      </main>
    );
  }
  if (!engine.ready || !history) {
    return <main className="app"><h1>{t.appName}</h1><p>{t.starting}</p></main>;
  }

  const current = history.current;
  let body;
  let open = false;
  if (current && current.state === "working") {
    open = true;
    body = <Progress key={`${current.run_id}:${current.task}`} current={current} />;
  } else if (current && current.state === "waiting" &&
             (current.waiting_for === "approval" || current.waiting_for === "g7_confirmation")) {
    open = true;
    body = <PlanReview current={current} refresh={refresh} />;
  } else if (current && (current.waiting_for === "undo_offer" ||
             ((current.state === "finished" || current.state === "failed") &&
              dismissed !== `${current.run_id}:${current.task}`))) {
    open = true;
    body = <Done current={current} refresh={refresh}
                 onHome={() => { setDismissed(`${current.run_id}:${current.task}`); setTab("home"); }} />;
  } else if (tab === "history") {
    body = <HistoryScreen refresh={refresh} />;
  } else if (tab === "settings") {
    body = <SettingsScreen onSaved={setSettings} />;
  } else {
    body = <Home runs={history.runs} settings={settings} refresh={refresh}
                 ruleOnlyReason={current?.rule_only_reason ?? null} />;
  }

  return (
    <main className="app">
      <header>
        <h1>{t.appName}</h1>
        {!open && (
          <nav>
            {(["home", "history", "settings"] as Tab[]).map((name) => (
              <button key={name} className={tab === name ? "tab active" : "tab"}
                      aria-current={tab === name ? "page" : undefined}
                      onClick={() => setTab(name)}>
                {t.nav[name]}
              </button>
            ))}
          </nav>
        )}
      </header>
      {body}
    </main>
  );
}
