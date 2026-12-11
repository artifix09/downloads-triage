import { useEffect, useState } from "react";
import { errorText } from "../bridge";
import { useBridge } from "../context";
import { SafeText } from "../names";
import { t } from "../strings";
import type { CloudState, Mode, Settings, Setup, SetupPull } from "../types";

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

// M10 (D75, D79): the cloud choice. The key is typed once, sent to the engine
// through the host, and never shown or read back: the page only learns
// whether one is set. Nothing leaves the PC until the person ticks the box
// under the warning, which names the company.
function CloudSection() {
  const bridge = useBridge();
  const [cloud, setCloud] = useState<CloudState | null>(null);
  const [key, setKey] = useState("");
  const [models, setModels] = useState<string[] | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    bridge.cloud().then(setCloud).catch((e) => setError(errorText(e)));
  }, [bridge]);

  async function act(step: () => Promise<void>) {
    setError(null);
    try {
      await step();
    } catch (e) {
      setError(errorText(e));
    }
  }

  if (!cloud) return error ? <p className="error" role="alert">{error}</p> : null;

  const chosen = cloud.providers.find((p) => p.id === cloud.provider) ?? null;
  const ready = chosen && cloud.key_set && cloud.model && cloud.consent;

  function pickProvider(id: string) {
    act(async () => {
      setModels(null);
      setCloud(await bridge.setCloud(id, "", false));
    });
  }

  function saveKey() {
    act(async () => {
      const typed = key;
      setKey("");
      await bridge.setCloudKey(typed);
      setCloud(await bridge.cloud());
    });
  }

  function removeKey() {
    act(async () => {
      await bridge.removeCloudKey();
      setCloud(await bridge.cloud());
    });
  }

  function loadModels() {
    act(async () => setModels((await bridge.cloudModels()).models));
  }

  function pickModel(model: string) {
    act(async () => setCloud(await bridge.setCloud(cloud!.provider, model, cloud!.consent)));
  }

  function agree(consent: boolean) {
    act(async () => setCloud(await bridge.setCloud(cloud!.provider, cloud!.model, consent)));
  }

  const choices = models ?? (cloud.model ? [cloud.model] : []);

  return (
    <section className="cloud">
      <h3>{t.cloud.title}</h3>
      <p>{t.cloud.intro}</p>
      {!cloud.key_storage ? <p className="note">{t.cloud.noStorage}</p> : (
        <>
          <label>
            {t.cloud.provider}{" "}
            <select value={cloud.provider} onChange={(e) => pickProvider(e.target.value)}>
              <option value="" disabled>{t.cloud.choose}</option>
              {cloud.providers.map((p) => (
                <option key={p.id} value={p.id}>{p.name} ({p.company})</option>
              ))}
            </select>
          </label>
          {chosen && (
            <>
              <p className="note" role="note">{t.cloud.warning(chosen.company)}</p>
              <p className="hint">{t.cloud.keyHint}</p>
              {cloud.key_set ? (
                <p>
                  <span className="ok">{t.cloud.keySet}</span>{" "}
                  <button onClick={removeKey}>{t.cloud.removeKey}</button>
                </p>
              ) : (
                <p>
                  <label>
                    {t.cloud.keyLabel}{" "}
                    <input type="password" autoComplete="off" spellCheck={false} value={key}
                           onChange={(e) => setKey(e.target.value)} />
                  </label>{" "}
                  <button onClick={saveKey} disabled={key.trim().length === 0}>{t.cloud.saveKey}</button>
                </p>
              )}
              {cloud.key_set && (
                <p>
                  <button onClick={loadModels}>{t.cloud.loadModels}</button>{" "}
                  {choices.length > 0 && (
                    <label>
                      {t.cloud.model}{" "}
                      <select value={cloud.model} onChange={(e) => pickModel(e.target.value)}>
                        <option value="" disabled>{t.cloud.chooseModel}</option>
                        {choices.map((m) => <option key={m} value={m}>{m}</option>)}
                      </select>
                    </label>
                  )}
                </p>
              )}
              <label className="choice">
                <input type="checkbox" checked={cloud.consent}
                       onChange={(e) => agree(e.target.checked)} />
                {t.cloud.consent(chosen.name)}
              </label>
              <p className={ready ? "ok" : "hint"}>{ready ? t.cloud.ready(chosen.name) : t.cloud.notReady}</p>
            </>
          )}
        </>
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
      <CloudSection />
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
