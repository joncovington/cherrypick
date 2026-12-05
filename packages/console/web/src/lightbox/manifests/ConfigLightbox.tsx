import { Card } from "../../components/DataTable";
import { HelpSection } from "../../components/CardHelp";
import { Section } from "../../components/Section";
import { LockHero } from "../../pages/Config/LockHero";
import { LiveArmCard } from "../../pages/Config/LiveArm";
import { ConfigSection } from "../../pages/Config/ConfigSection";
import { IntentsCard } from "../../pages/Config/IntentsCard";
import { SECTIONS } from "../../pages/Config/fieldMeta";
import { useConfigModel, useLockStatus } from "../../pages/Config/useConfigModel";
import { useBoolPref, usePrefsVersion, getPref, writePref } from "../../lib/prefs";
import { clearAllStaged, useDirtyCount } from "../../pages/Config/stagedStore";
import { ModuleFrame } from "../ModuleFrame";
import type { SlideDef } from "../types";

/**
 * Config on the module frame (2026-09-25; a lightbox before that): one page per section (`fieldMeta.ts`'s own `SECTIONS`, the
 * same grouping the standalone page stacked as cards -- `arms`, `modules`, `timing`, `notify`,
 * `dev` -- plus a `prefs` slide for the browser-local console preferences) instead of scrolling
 * past all six. `LockHero` -- the live-trading halt toggle, this page's one bounded write
 * exception -- rides `persistentTop` rather than a slide: it is the single highest-stakes control
 * in the app (asymmetric friction by design -- set is one click, clear needs a typed
 * confirmation), so it stays visible on every section rather than a click away.
 */

const PREFS: Array<{ key: string; label: string; help: string }> = [
  { key: "denseTables", label: "Dense tables", help: "Tighter row height across the read pages." },
  {
    key: "defaultLiveMode",
    label: "Default to live tab",
    help: "Open module pages on live rather than paper. A ?mode= in the URL always wins over this.",
  },
];

/** The theme is a string pref, not a boolean: `dark` is the house default, `light` the
 *  prototype's original palette. The boot script in index.html reads the same mirror before
 *  first paint, so a saved choice never flashes dark on its way to light. */
function ThemePref() {
  usePrefsVersion();
  const theme = getPref("theme") === "light" ? "light" : "dark";
  return (
    <div className="cfg-row">
      <div className="cfg-row-label">
        <label>Theme</label>
        <p className="cfg-help">
          Dark is the house palette; light is the summary slide's original one. A change reloads the page so the canvas charts re-read it.
        </p>
      </div>
      <div className="cfg-row-control">
        <div className="mode-toggle" role="group" aria-label="Theme">
          <button type="button" className={`mode-btn ${theme === "dark" ? "active" : ""}`} onClick={() => void writePref("theme", "dark")}>
            dark
          </button>
          <button
            type="button"
            className={`mode-btn ${theme === "light" ? "active" : ""}`}
            onClick={() => void writePref("theme", "light")}
          >
            light
          </button>
        </div>
      </div>
    </div>
  );
}

function PrefToggle({ pref }: { pref: { key: string; label: string; help: string } }) {
  const on = useBoolPref(pref.key);
  return (
    <div className="cfg-row">
      <div className="cfg-row-label">
        <label>{pref.label}</label>
        <p className="cfg-help">{pref.help}</p>
      </div>
      <div className="cfg-row-control">
        <div className="mode-toggle" role="group" aria-label={pref.label}>
          <button type="button" className={`mode-btn ${!on ? "active" : ""}`} onClick={() => void writePref(pref.key, false)}>
            off
          </button>
          <button type="button" className={`mode-btn ${on ? "active" : ""}`} onClick={() => void writePref(pref.key, true)}>
            on
          </button>
        </div>
      </div>
    </div>
  );
}

export function ConfigLightbox({ slide }: { slide: string }) {
  const model = useConfigModel();
  const lock = useLockStatus();
  const dirty = useDirtyCount();

  const failed = Object.entries(model.data?.targets ?? {}).filter(([, t]) => t.error !== undefined);

  const slides: SlideDef[] = [
    {
      id: "live",
      label: "live",
      render: () => (
        <div className="pf-layout">
          <Section concept="live" tag="live" question="Which arm does each live loop run?">
            <LiveArmCard />
          </Section>
        </div>
      ),
    },
    ...SECTIONS.map((s) => ({
      id: s.id,
      label: s.title.toLowerCase(),
      render: () => (
        <div className="pf-layout">
          <Section concept="room" tag={s.title.toLowerCase()} question={`What is configured under ${s.title.toLowerCase()}?`}>
            <ConfigSection section={s} model={model.data} updatedAt={model.dataUpdatedAt} />
            {s.id === "rules" && <IntentsCard model={model.data} updatedAt={model.dataUpdatedAt} />}
          </Section>
        </div>
      ),
    })),
    {
      id: "prefs",
      label: "prefs",
      render: () => (
        <div className="pf-layout">
          <Section concept="room" tag="preferences" question="How should this browser show the console?">
            <Card
              title="Console preferences"
              className="lv-12"
              collapseKey="config-prefs"
              updatedAt={model.dataUpdatedAt}
              help={{
                title: "Console preferences",
                body: (
                  <HelpSection title="Where they are kept">
                    <p>
                      This browser's own display choices, kept in the console's store. They save as you change them — nothing here reaches
                      another package.
                    </p>
                  </HelpSection>
                ),
              }}
            >
              <div className="cfg-fields">
                <ThemePref />
                {PREFS.map((p) => (
                  <PrefToggle key={p.key} pref={p} />
                ))}
              </div>
            </Card>
          </Section>
        </div>
      ),
    },
  ];

  return (
    <ModuleFrame
      module="config"
      slide={slide}
      slides={slides}
      session={null}
      badge={lock.data?.halted === true ? <span className="chip chip-warn">live halted</span> : undefined}
      headerControls={
        dirty > 0 ? (
          <>
            <span className="chip chip-warn">
              {dirty} unsaved change{dirty === 1 ? "" : "s"}
            </span>
            <button type="button" className="btn btn-quiet" onClick={clearAllStaged}>
              discard all
            </button>
          </>
        ) : undefined
      }
      persistentTop={
        <div className="lb-persistent">
          <LockHero />
          {model.isError && (
            <p className="stale-note">
              Could not read the config model. The lock above still works — it does not go through the config editor.
            </p>
          )}
          {failed.length > 0 && (
            <p className="stale-note">
              Not editable right now: {failed.map(([id]) => id).join(", ")} — {failed[0]?.[1].error}
            </p>
          )}
          <p className="fine-label muted cfg-footnote">
            Edits go through the orchestrator's own config editor, which backs up each file before writing and refuses the guarded
            live-trading fields in either direction. The one exception is the arm a live loop runs (the live tab), which has its own guarded
            operation. Arming live trading is not something this page can do.
          </p>
        </div>
      }
    />
  );
}
