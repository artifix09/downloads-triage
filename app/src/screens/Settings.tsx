import { useEffect, useState } from "react";
import { errorText } from "../bridge";
import { useBridge } from "../context";
import { SafeText } from "../names";
import { t } from "../strings";
import type { Mode, Settings, Setup, SetupPull } from "../types";

// D70: how often the page asks for the download's progress.
const PULL_POLL_MS = 1000;
// An 8 GB PC reports a little under 8 GiB; below this, the model may not fit.
const LOW_MEMORY_BYTES = 7 * 1024 ** 3;

function ModelSection() {
  const bridge = useBridge();
  const [status, setStatus] = useState<Setup | null>(null);
  const [pull, setPull] = useState<SetupPull | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    let live = true;
    bridge.setup()
      .then((s) => {
        if (!live) return;
        setStatus(s);
        if (s.pull.state === "pulling") setPull(s.pull);
      })
      .catch((e) => live && setError(errorText(e)));
    return () => {
      live = false;
    };
  }, [bridge]);

  const pulling = pull?.state === "pulling";
  useEffect(() => {
    if (!pulling) return;
    const timer = setInterval(async () => {
      try {
        setPull(await bridge.pullStatus());
      } catch (e) {
        setError(errorText(e));
      }
    }, PULL_POLL_MS);
    return () => clearInterval(timer);
  }, [bridge, pulling]);

  async function download() {
    setError(null);
    try {
      setPull(await bridge.startPull());
    } catch (e) {
      setError(errorText(e));
    }
  }

  function body() {
    if (!status) return <p>{error ? null : t.setup.checking}</p>;
    if (status.ollama === "not installed") {
      return (
        <>
          <p>{t.setup.noOllama}</p>
          <p><code className="copy"><SafeText text={status.download_url} /></code></p>
          <p>{t.setup.rulesUntil}</p>
        </>
      );
    }
    if (status.ollama !== "running") return <p>{t.setup.notRunning} {t.setup.rulesUntil}</p>;
    if (pull?.state === "done") return <p className="ok">{t.setup.ready}</p>;
    if (pulling) {
      const percent = pull && pull.total > 0 ? Math.floor((100 * pull.completed) / pull.total) : null;
      return (
        <>
          <p>{t.setup.downloading(percent)}</p>
          {percent !== null && <progress max={100} value={percent} />}
          <p className="hint">{t.setup.downloadHint}</p>
        </>
      );
    }
    const state = status.model.state;
    if (state === "ready") return <p className="ok">{t.setup.ready}</p>;
    const offer = (
      <button onClick={download}>{t.setup.download}</button>
    );
    if (state === "missing") return <><p>{t.setup.missing}</p>{offer}</>;
    if (state === "different") return <><p>{t.setup.different}</p>{offer}</>;
    return <p>{t.setup.unknown}</p>;
  }

  const memory = status?.memory_bytes;
  return (
    <section className="model">
      <h3>{t.setup.title}</h3>
      {memory != null && memory < LOW_MEMORY_BYTES && (
        <p className="note">{t.setup.lowMemory(Math.round(memory / 1024 ** 3))}</p>
      )}
      {body()}
      {pull?.state === "failed" && pull.error && (
        <p className="error" role="alert">{pull.error}</p>
      )}
      {error && <p className="error" role="alert">{error}</p>}
    </section>
  );
}

// D59: a mode is offered only once its model has passed the eval gates.
const NOT_OFFERED: Mode[] = ["small"];

function describe(entry: Record<string, unknown>): string {
  const pattern = String(entry.pattern ?? "");
  const where = entry.category ? ` → ${entry.category}${entry.subfolder ? `/${entry.subfolder}` : ""}` : "";
  return `${pattern}${where}`;
}

export function SettingsScreen({ onSaved }: { onSaved?: (s: Settings) => void }) {
  const bridge = useBridge();
  const [settings, setSettings] = useState<Settings | null>(null);
  const [saved, setSaved] = useState(false);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    bridge.settings().then(setSettings).catch((e) => setError(errorText(e)));
  }, [bridge]);

  async function choose(mode: Mode) {
    setSaved(false);
    try {
      const next = await bridge.setMode(mode);
      setSettings(next);
      setSaved(true);
      onSaved?.(next);
    } catch (e) {
      setError(errorText(e));
    }
  }

  if (!settings) return <section>{error ?? t.busy}</section>;

  return (
    <section className="settings">
      <h2>{t.settings.title}</h2>
      <fieldset>
        <legend>{t.settings.mode}</legend>
        {settings.modes.map((mode) => (
          <div key={mode} className="choice">
            <label>
              <input type="radio" name="mode" value={mode} checked={settings.mode === mode}
                     disabled={NOT_OFFERED.includes(mode)} onChange={() => choose(mode)} />
              {t.mode[mode] ?? mode}
            </label>
            {NOT_OFFERED.includes(mode) && <p className="note">{t.settings.smallNote}</p>}
          </div>
        ))}
      </fieldset>
      {saved && <p className="ok">{t.settings.saved}</p>}
      <ModelSection />
      <h3>{t.settings.keepList}</h3>
      {settings.keep.length === 0 ? <p>{t.settings.none}</p> : (
        <ul>{settings.keep.map((k, i) => <li key={i}><SafeText text={describe(k)} /></li>)}</ul>
      )}
      <h3>{t.settings.rules}</h3>
      {settings.rules.length === 0 ? <p>{t.settings.none}</p> : (
        <ul>{settings.rules.map((r, i) => <li key={i}><SafeText text={describe(r)} /></li>)}</ul>
      )}
      <p className="hint">{t.settings.readOnly}</p>
      {error && <p className="error" role="alert">{error}</p>}
    </section>
  );
}
