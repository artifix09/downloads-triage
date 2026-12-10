import { useEffect, useState } from "react";
import { errorText } from "../bridge";
import { useBridge } from "../context";
import { SafeText } from "../names";
import { t } from "../strings";
import type { Mode, Settings } from "../types";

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
