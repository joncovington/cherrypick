import { useEffect, useState } from "react";
import { Link, useSearchParams } from "react-router-dom";
import { useQueryClient } from "@tanstack/react-query";
import type {
  BuilderAutomation,
  BuilderBlock,
  BuilderDraftResult,
  BuilderSchema,
  BuilderSuggestion,
  BuilderToday,
  BuilderWindow,
} from "@console/shared";
import { changedParts, replaceKey } from "./replaceDiff";
import {
  builderBacktest,
  builderDraft,
  builderReference,
  builderSave,
  builderToday,
  fullSetAdd,
  fullSetPlan,
  useAutomationsBuilder,
  useAutomationsPerformance,
  useBuilderRuns,
  useBuilderSchema,
  useGroupsEdit,
  type FullSetAdded,
  type FullSetPlan,
} from "../../lib/api";
import { BuilderForm, type OpenSections, type Preset, type Spec, type Strategy } from "./BuilderForm";
import { Coverage } from "./builderTips";
import { Marked } from "./sentence";
import { automationWords } from "./specWords";
import { groupAllocationOf } from "./sizeNotes";
import { ShapeZoom, usePayoff } from "./TradeShape";
import { ExploreRunsList, RunCardPanel } from "./BuilderRunCard";
import { GridsPanel } from "./BuilderGrid";
import { IdeasPanel } from "./BuilderIdeas";
import { VariantsPanel } from "./BuilderVariants";
import { TodayView } from "./BuilderToday";
import { CardHelpButton } from "../../components/CardHelp";
import { SECTION_HELP } from "./BuilderHelp";

/**
 * The Builder (Automations' Builder tab, 2026-11-20): one automation at a time on one page. A summary
 * paragraph in the module's own words sits above the five sections (the trade, the entry, the filters,
 * the exits, the size and limits; `BuilderForm`), with Check, Save (off) and the engine's decision of
 * it today. Every line writes the spec the paper loop reads; Check is the module's own rule, Save goes
 * through the orchestrator's config editor and is always off, Explore run queues the saved automation
 * where our data covers it, and Find ideas and Try settings search its runs for what to declare. Adding
 * a register row and turning an automation on happen outside the page: on the Groups tab beside it.
 */

/** What each block label says, in words. */
export const STATE_TEXT: Record<BuilderBlock["state"], string> = {
  backtested: "backtested",
  changed: "changed since its backtest",
  not_backtested: "not backtested",
};

/** "Our data covers a backtest" (naming a licensed store when it is one) or which need falls short,
 *  and the nearest store. */
export function SuggestionLine({ s }: { s: BuilderSuggestion }) {
  if (s.possible) {
    const vendor = [...new Set(s.needs.filter((n) => n.licensed && n.source).map((n) => n.source as string))];
    return (
      <div className="builder-suggestion" data-possible="yes" data-licensed={s.licensed ? "yes" : "no"}>
        {s.licensed
          ? `The licensed vendor store (${vendor.join(", ")}) covers a backtest of ${s.blocks.join(", ")} from ${s.window[0]} to ${s.window[1]}, where our own data falls short. Its result is licensed: it stays on this machine and shows only while licensed results may.`
          : `Our own data covers a backtest of ${s.blocks.join(", ")} from ${s.window[0]} to ${s.window[1]}.`}
      </div>
    );
  }
  const short = s.needs.filter((n) => !n.covered);
  return (
    <div className="builder-suggestion" data-possible="no">
      No backtest yet: our data does not cover {s.window[0]} to {s.window[1]} for{" "}
      {short.map((n) => `${n.field}${n.expiry ? ` (${n.expiry})` : ""} at ${n.cadence}`).join(", ")}.
      {short.map((n) =>
        n.nearest ? (
          <div key={n.field} className="muted">
            nearest for {n.field}: {n.nearest.source} {n.nearest.first} to {n.nearest.last}
            {n.nearest.why ? ` (${n.nearest.why})` : ""}
          </div>
        ) : n.why ? (
          <div key={n.field} className="muted">
            {n.field}: {n.why}
          </div>
        ) : null,
      )}
      {short.some((n) => n.monthly) && (
        <div className="muted">
          With the expiry rule's "monthly" set, {short.find((n) => n.monthly)!.monthly!.source} would cover it
          {short.find((n) => n.monthly)!.monthly!.first ? ` from ${short.find((n) => n.monthly)!.monthly!.first}` : ""}.
        </div>
      )}
      {(s.windows ?? []).length > 0 && <div>Our stores hold other windows for it: pick one beside Explore run.</div>}
    </div>
  );
}

/** For an automation on an underlying outside the full set that our data does not cover: add the
 *  underlying to the set. The plan (the backtest planner's counts) is shown first; the addition queues
 *  its fetches on the vendor's queue and this automation's backtest after them. The span, the cap and
 *  the rows are the orchestrator's; the page sends the symbol and the name. */
export function AddToFullSet({ name, symbol, s }: { name: string; symbol: string; s: BuilderSuggestion }) {
  const qc = useQueryClient();
  const [plan, setPlan] = useState<FullSetPlan | null>(null);
  const [done, setDone] = useState<FullSetAdded | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  if (s.possible || s.full_set !== false) return null;
  const sym = symbol.toUpperCase();
  const run = async <T,>(f: () => Promise<T>, then: (v: T) => void) => {
    setBusy(true);
    setError(null);
    try {
      then(await f());
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setBusy(false);
    }
  };
  if (done) {
    return (
      <div className="builder-suggestion" data-fullset="added">
        {sym} is added to the full set from {done.from} to {done.through}: {done.tasks.length} fetches queued on the vendor's queue.{" "}
        {done.run
          ? `This automation's backtest runs when they finish (task ${String(done.run.task)}).`
          : `Its backtest was not queued: ${done.run_error ?? "unknown"}.`}
      </div>
    );
  }
  const total = plan
    ? Object.entries(plan.requests)
        .filter(([k]) => k !== "sessions")
        .reduce((a, [, v]) => a + v, 0)
    : 0;
  return (
    <div className="builder-suggestion" data-fullset={plan ? "planned" : "offer"}>
      {plan === null ? (
        <>
          {sym} is not one of the full set's underlyings.{" "}
          <button type="button" className="btn btn-quiet" disabled={busy} onClick={() => run(() => fullSetPlan(sym), setPlan)}>
            {busy ? "Planning…" : `Add ${sym} to the full set…`}
          </button>
        </>
      ) : (
        <>
          Adding {sym} fetches {plan.from} to {plan.through}: {total.toLocaleString()} requests over {plan.requests["sessions"] ?? 0}{" "}
          sessions, {plan.concurrent ?? 1} at a time on the vendor's queue, then this automation's backtest. The data and the result are
          licensed.
          {plan.within_cap ? (
            <div>
              <button
                type="button"
                className="btn"
                disabled={busy}
                onClick={() =>
                  run(
                    () => fullSetAdd(name, sym),
                    (v) => {
                      setDone(v);
                      void qc.invalidateQueries({ queryKey: ["automations-builder-runs", name] });
                    },
                  )
                }
              >
                {busy ? "Adding…" : "Add and backtest"}
              </button>{" "}
              <button type="button" className="btn btn-quiet" disabled={busy} onClick={() => setPlan(null)}>
                Cancel
              </button>
            </div>
          ) : (
            <div className="muted">
              That is more than one click adds ({plan.cap_sessions} sessions). A longer span is added by hand with the full set's script.
            </div>
          )}
        </>
      )}
      {error && (
        <div className="muted" role="alert">
          {error}
        </div>
      )}
    </div>
  );
}

/** The keys the editor never shows: the name is its own field, a register label is a study's to
 *  write and a save is always off. */
const HIDDEN = new Set(["name", "register", "enabled"]);

export function editableSpec(spec: Spec): Spec {
  return Object.fromEntries(Object.entries(spec).filter(([k]) => !HIDDEN.has(k)));
}

export function editorText(spec: Spec): string {
  return JSON.stringify(editableSpec(spec), null, 2);
}

/** A new automation's starting point: every key the loop requires, nothing it would guess. */
export const NEW_SPEC: Spec = {
  symbol: "SPX",
  expiry: { kind: "dte", days: 0 },
  entry: { kind: "time", at: "10:00" },
  weekdays: [0, 1, 2, 3, 4],
  legs: [],
  size: { contracts: 1 },
  limits: { max_open: 1, per_day: 1 },
};

function viewBlocks(view: Record<string, unknown> | null | undefined): Record<string, BuilderBlock["state"]> {
  const blocks = Array.isArray(view?.["blocks"]) ? (view!["blocks"] as Array<Record<string, unknown>>) : [];
  return Object.fromEntries(blocks.map((b) => [String(b["block"] ?? ""), (b["state"] as BuilderBlock["state"]) ?? "not_backtested"]));
}

/** A save under a name that is already saved: what it would change, and whether it was switched on. */
interface Replaces {
  changes: string[];
  wasOn: boolean;
}

type Outcome =
  | { kind: "idle" }
  | { kind: "error"; text: string; problems?: string[] }
  | { kind: "checked"; isNew: boolean; replaces?: Replaces | null }
  | { kind: "replace"; replaces: Replaces; key: string }
  | { kind: "saved"; added: boolean; backup: string | null }
  | { kind: "queued"; text: string };

/** What the workspace holds: a saved automation (read-only), a copy of one, or a new one (`n` counts
 *  New presses, so each starts afresh). */
export type Mode = { kind: "saved"; name: string } | { kind: "copy"; from: string } | { kind: "new"; n: number };

/** Whether a spec's own size switch is on as it stands, so turning it on would be no change. */
function compoundsAsSaved(spec: Record<string, unknown>): boolean {
  return (spec["size"] as Record<string, unknown> | undefined)?.["compound"] === true;
}

/** What a save over a saved name does: it replaces that entry, switches it off, and changes these parts. */
function ReplaceNote({ name, replaces }: { name: string; replaces: Replaces }) {
  return (
    <div className="b-replace">
      <p>
        {name} is already saved. Saving replaces it{replaces.wasOn ? ", and it is switched on now: it will be off afterwards" : ""}. Its
        trades and runs stay with the name.
      </p>
      {replaces.changes.length > 0 ? (
        <ul>
          {replaces.changes.map((c) => (
            <li key={c}>{c}</li>
          ))}
        </ul>
      ) : (
        <p className="muted">Nothing in it differs from what is saved.</p>
      )}
    </div>
  );
}

/** The automation's explore runs, and one run's card when opened. `onRunAnyway` queues the run again
 *  past the pre-flight, over the window and sizing chosen above. */
function RunsPanel({ name, onRunAnyway, busy = false }: { name: string; onRunAnyway?: () => void; busy?: boolean }) {
  const q = useBuilderRuns(name, true);
  const builder = useAutomationsBuilder();
  const qc = useQueryClient();
  const [open, setOpen] = useState<string | null>(null);
  const [pinning, setPinning] = useState(false);
  const [pinError, setPinError] = useState<string | null>(null);
  const reference = builder.data?.automations.find((a) => a.name === name)?.reference ?? null;
  const pin = async (run: string | null) => {
    setPinning(true);
    setPinError(null);
    const r = await builderReference(name, run);
    setPinning(false);
    if (!r.ok) setPinError(r.problems?.join("; ") ?? r.error ?? "The pin was not saved.");
    void qc.invalidateQueries({ queryKey: ["automations-builder"] });
    void qc.invalidateQueries({ queryKey: ["automations-readiness"] });
  };
  if (open !== null) return <RunCardPanel name={name} run={open} onClose={() => setOpen(null)} />;
  if (q.isLoading) return <div className="muted">Reading the runs…</div>;
  if (q.error || !q.data) return <div className="error">Could not read the runs.</div>;
  return (
    <>
      <ExploreRunsList
        data={q.data}
        onOpen={setOpen}
        reference={reference}
        onPin={(run) => void pin(run)}
        pinning={pinning}
        onRunAnyway={onRunAnyway}
        busy={busy}
      />
      {pinError && <p className="error">{pinError}</p>}
    </>
  );
}

/** "Today, live", read when asked: an unsaved edit is decided as it stands. */
function TodayPanel({ name, spec, dirty }: { name: string; spec: Spec | null; dirty: boolean }) {
  const [t, setT] = useState<BuilderToday | null>(null);
  const [busy, setBusy] = useState(false);
  const read = async () => {
    setBusy(true);
    const r = await builderToday(name, dirty && spec ? editableSpec(spec) : undefined);
    setBusy(false);
    setT(r.error ? { name, state: "not_decided", reason: r.error } : r);
  };
  return (
    <>
      <div className="builder-run-section-head">
        <h4>Today, live</h4>
        <CardHelpButton cardTitle="Today, live" help={SECTION_HELP["today"]!} />
        <button type="button" className="btn" disabled={busy || !spec} onClick={() => void read()}>
          {t ? "Read again" : "Read now"}
        </button>
        <span className="muted">{dirty ? "the edit as it stands" : "as saved"}</span>
      </div>
      {t ? (
        <TodayView t={t} />
      ) : (
        <p className="muted">The engine's checks for this automation on today's stream cache, as paper would read them.</p>
      )}
    </>
  );
}

/** One window as the picker lists it: its dates, its store, and what to know before choosing it. */
export function windowLabel(w: BuilderWindow): string {
  const bits = [`${w.start} → ${w.end}`, w.source];
  if (w.thin && w.density !== null) bits.push(`thin: ${String(Math.round(w.density * 100))}% of sessions`);
  if (w.licensed) bits.push("licensed");
  return bits.join(" · ");
}

/** The action row: check, save off, explore run over a chosen window; declaring and switching on are
 *  outside the page. */
export function ActionRow({
  busy,
  canCheck,
  canRun,
  runWhy,
  windows = [],
  chosen = null,
  onChoose = () => {},
  oneContract = false,
  onOneContract = () => {},
  onCheck,
  onSave,
  onRun,
  editable = true,
}: {
  busy: boolean;
  /** False for a saved automation: no Check or Save, only its runs. */
  editable?: boolean;
  canCheck: boolean;
  canRun: boolean;
  runWhy: string | null;
  windows?: BuilderWindow[];
  chosen?: string | null;
  onChoose?: (key: string) => void;
  /** Run at one contract, the group's caps set aside, without saving a copy. */
  oneContract?: boolean;
  onOneContract?: (on: boolean) => void;
  onCheck: () => void;
  onSave: () => void;
  onRun: () => void;
}) {
  const pick = windows.find((w) => w.key === chosen) ?? null;
  return (
    <div className="builder-section builder-actions">
      <div className="builder-editor-actions">
        {editable && (
          <>
            <button type="button" className="btn" disabled={busy || !canCheck} onClick={onCheck}>
              Check
            </button>
            <button type="button" className="btn" disabled={busy || !canCheck} onClick={onSave}>
              Save (off)
            </button>
          </>
        )}
        {windows.length > 0 && (
          <span className="builder-window">
            <label className="builder-lbl" htmlFor="builder-window">
              over
            </label>
            <select
              id="builder-window"
              className="builder-input"
              value={chosen ?? ""}
              disabled={busy}
              onChange={(e) => onChoose(e.currentTarget.value)}
            >
              {windows.map((w) => (
                <option key={w.key} value={w.key}>
                  {windowLabel(w)}
                </option>
              ))}
            </select>
          </span>
        )}
        <label className="builder-one-contract" title="Replays at one contract, its group's caps set aside, without saving a copy">
          <input type="checkbox" checked={oneContract} disabled={busy} onChange={(e) => onOneContract(e.currentTarget.checked)} />
          one contract
        </label>
        <button type="button" className="btn btn-primary" disabled={busy || !canRun} title={runWhy ?? undefined} onClick={onRun}>
          Explore run
        </button>
        <span className="builder-actions-gap" />
        <button
          type="button"
          className="btn"
          disabled
          title="A study declaration (RULE, CHAIN, the register row) is written and reviewed outside the page"
        >
          Declare…
        </button>
        <button type="button" className="btn" disabled title="Turning an automation on is a hand edit or its group's switch">
          Promote to paper
        </button>
      </div>
      {runWhy && <p className="muted">Explore run: {runWhy}</p>}
      {pick && (
        <p className="muted builder-window-note">
          {pick.source}: {pick.holds}.{pick.thin ? " A thin span: sessions it lacks are skipped, not filled." : ""}
          {pick.licensed ? " Its result is licensed: it stays on this machine and shows only while licensed results may." : ""}
        </p>
      )}
      <p className="muted">
        Explore run queues the saved automation over the window you pick, each a span one of our stores holds for every block (the
        vendor&apos;s only where it reaches further back than ours). It is descriptive, never a trial or a verdict, and moves no label. Read
        an automation at one contract first: whether the trade works, before how its sizing behaves. A one-contract run is never pinned as
        the reference or read for a budget. Before it replays, a pre-flight reads a few sessions for whether the store can price it, and
        stops a run it cannot. Declare is a study declaration made and reviewed outside the page. Promote turns the automation on, which
        stays a hand edit or its group's switch.
      </p>
    </div>
  );
}

/** Why Explore run is not offered, or null when it is. */
export function runBlocked(a: BuilderAutomation | null, dirty: boolean, mode: Mode): string | null {
  if (mode.kind !== "saved" || a === null) return "save the automation first";
  if (dirty) return "save the edit first: a run reads the saved automation";
  if (!a.suggestion) return "every block is backtested already";
  if (!a.suggestion.possible && (a.suggestion.windows ?? []).length === 0) return "our data does not cover it (see the coverage above)";
  return null;
}

/** Which sections a workspace opens with: a new automation or a copy at section 1, a saved one closed. */
export function firstOpen(mode: Mode): OpenSections {
  const open = mode.kind !== "saved";
  return { trade: open, entry: false, filters: false, exits: false, size: false };
}

export function Workspace({
  a,
  schema,
  mode,
  onSaved,
  onCopy,
}: {
  a: BuilderAutomation | null;
  schema: BuilderSchema;
  mode: Mode;
  onSaved: (name: string) => void;
  /** Start a copy of this saved automation under a new name: the one way to change it. */
  onCopy?: () => void;
}) {
  const qc = useQueryClient();
  // A saved automation is shown, never edited here: a change is a new automation, copied from it.
  const readOnly = mode.kind === "saved";
  const source = mode.kind === "saved" ? mode.name : mode.kind === "copy" ? mode.from : null;
  const [name, setName] = useState(mode.kind === "saved" ? mode.name : mode.kind === "copy" ? `${mode.from}-copy` : "my-automation");
  const [spec, setSpec] = useState<Spec | null>(mode.kind === "new" ? { ...NEW_SPEC } : null);
  const [dirty, setDirty] = useState(mode.kind !== "saved");
  const [json, setJson] = useState<string | null>(null);
  const [labels, setLabels] = useState<Record<string, BuilderBlock["state"]>>(
    mode.kind === "saved" && a ? Object.fromEntries(a.blocks.map((b) => [b.block, b.state])) : {},
  );
  const [outcome, setOutcome] = useState<Outcome>({ kind: "idle" });
  const [coverage, setCoverage] = useState<BuilderSuggestion | null>(null);
  const [busy, setBusy] = useState(false);
  const [open, setOpen] = useState<OpenSections>(() => firstOpen(mode));
  const [strategy, setStrategy] = useState<Strategy | null>(null);
  // A new automation's entry is the page's starting point, not the person's: a preset replaces it unasked.
  const [preset, setPreset] = useState<Preset | null>(
    mode.kind === "new" ? { name: "custom", entry: JSON.stringify(NEW_SPEC["entry"]), gates: [] } : null,
  );
  const [today, setToday] = useState(false);
  const windows = mode.kind === "saved" ? (a?.suggestion?.windows ?? []) : [];
  const [windowKey, setWindowKey] = useState<string | null>(null);
  const [oneContract, setOneContract] = useState(false);
  const chosen = windows.some((w) => w.key === windowKey) ? windowKey : (windows[0]?.key ?? null);
  // The note on turning compounding on counts the trades this name has closed. It is for the saved
  // automation being edited (not another name typed over a copy) and not once it compounds as saved.
  // null until the saved automation of this name has been read: unknown is not "not compounding".
  const [wasCompounding, setWasCompounding] = useState<boolean | null>(null);
  const traded = useAutomationsPerformance().data?.arms?.[name]?.trades ?? null;
  const closedTrades = name === source && wasCompounding === false ? traded : null;
  const groupAllocation = groupAllocationOf(useGroupsEdit().data?.groups, spec?.["group"]);
  const payoff = usePayoff(name, dirty && spec ? spec : undefined);

  useEffect(() => {
    if (source === null) return;
    let live = true;
    setWasCompounding(null);
    void builderDraft(source).then((r) => {
      if (!live) return;
      if (r.ok && r.automation) {
        setSpec(editableSpec(r.automation));
        setWasCompounding(compoundsAsSaved(r.automation));
      } else setOutcome({ kind: "error", text: r.error ?? `${source} could not be read` });
    });
    return () => {
      live = false;
    };
  }, [source]);

  const edit = (next: Spec) => {
    setSpec(next);
    setDirty(true);
    setOutcome({ kind: "idle" });
  };

  /** The spec as it stands, from the JSON text when that is open. */
  const current = (): Spec | null => {
    if (json === null) return spec;
    try {
      const v = JSON.parse(json) as unknown;
      if (typeof v === "object" && v !== null && !Array.isArray(v)) return v as Spec;
    } catch {
      /* reported below */
    }
    setOutcome({ kind: "error", text: "The automation is not a JSON object." });
    return null;
  };

  /** The module's check of the spec as it stands, and, when the name is already saved, what a save over it
   *  would change. It fails closed: a check that cannot say whether the name exists is an error, never a
   *  new name. */
  const inspect = async (s: Spec): Promise<{ fail: Outcome } | { r: BuilderDraftResult; replaces: Replaces | null }> => {
    const r = await builderDraft(name, s);
    if (!r.ok) return { fail: { kind: "error", text: r.error ?? "the check failed" } };
    if (r.problems && r.problems.length > 0) return { fail: { kind: "error", text: "Not saved as it stands:", problems: r.problems } };
    if (r.new === true) return { r, replaces: null };
    const saved = r.new === false ? await builderDraft(name) : null;
    if (!saved?.ok || !saved.automation)
      return { fail: { kind: "error", text: `Could not read the saved ${name} to compare, so nothing was changed.` } };
    return {
      r,
      replaces: { changes: changedParts(editableSpec(saved.automation), editableSpec(s)), wasOn: saved.automation["enabled"] === true },
    };
  };

  const check = async () => {
    const s = current();
    if (!s) return;
    setBusy(true);
    try {
      const got = await inspect(s);
      if ("fail" in got) {
        setOutcome(got.fail);
        return;
      }
      setLabels(viewBlocks(got.r.view));
      setCoverage((got.r.view as { suggestion?: BuilderSuggestion | null } | undefined)?.suggestion ?? null);
      setOutcome({ kind: "checked", isNew: got.replaces === null, replaces: got.replaces });
    } finally {
      setBusy(false);
    }
  };

  /** A save over an existing name asks first, with what it would change; `confirmed` is the key of what
   *  the person was shown, so an edit made while the question was open asks again. */
  const save = async (confirmed?: string) => {
    const s = current();
    if (!s) return;
    setBusy(true);
    try {
      const got = await inspect(s);
      if ("fail" in got) {
        setOutcome(got.fail);
        return;
      }
      if (got.replaces) {
        const key = replaceKey(name, editableSpec(s));
        if (key !== confirmed) {
          setOutcome({ kind: "replace", replaces: got.replaces, key });
          return;
        }
      }
      const r = await builderSave(name, s);
      if (!r.ok) {
        setOutcome({ kind: "error", text: r.problems?.length ? "Not saved:" : (r.error ?? "the save failed"), problems: r.problems });
        return;
      }
      setOutcome({ kind: "saved", added: r.added === true, backup: r.backup ?? null });
      if (name === source) setWasCompounding(compoundsAsSaved(s));
      setDirty(false);
      void qc.invalidateQueries({ queryKey: ["automations-builder"] });
      void qc.invalidateQueries({ queryKey: ["automations-readiness"] });
      onSaved(name);
    } finally {
      setBusy(false);
    }
  };

  const run = async (goOn = false) => {
    setBusy(true);
    const r = await builderBacktest(name, chosen ?? undefined, { oneContract, goOn });
    setBusy(false);
    if (!r.ok) setOutcome({ kind: "error", text: `Not queued: ${r.error}` });
    else {
      const how = [r.one_contract ? "at one contract" : null, r.go_on ? "past the pre-flight" : null].filter(Boolean).join(", ");
      setOutcome({
        kind: "queued",
        text: `Queued ${r.run} (task ${r.task ?? "?"}), ${r.window?.[0]} to ${r.window?.[1]}${how ? `, ${how}` : ""}.`,
      });
      void qc.invalidateQueries({ queryKey: ["automations-builder-runs", name] });
    }
  };

  const why = runBlocked(a, dirty, mode);
  const W = schema.words;
  const paragraph = W && spec ? automationWords(W, schema, spec, strategy).paragraph : null;
  const sketch = (payoff.data ?? payoff.last)?.sketch;
  const all = (v: boolean): OpenSections => ({ trade: v, entry: v, filters: v, exits: v, size: v });
  return (
    <>
      <div className="b-top">
        <div className="b-name">
          <input
            id="builder-name"
            className="ctl b-name-input"
            aria-label="Automation name"
            value={name}
            disabled={mode.kind === "saved"}
            onChange={(e) => setName(e.target.value)}
          />
          <span className="chip">{mode.kind === "saved" ? (a?.enabled ? "on" : "off") : "draft · off"}</span>
          {a?.group && mode.kind === "saved" && <span className="chip">group {a.group}</span>}
          {mode.kind === "saved" && <span className="chip">start {a?.start || "not set"}</span>}
          {a?.register && mode.kind === "saved" && (
            <span className="chip">
              item {a.register.item}: {a.register.verdict.replace("_", " ")}
            </span>
          )}
        </div>
        <div className="b-tools">
          <button type="button" className="btn" disabled={json !== null} onClick={() => setOpen(all(true))}>
            Open every section
          </button>
          <button type="button" className="btn" disabled={json !== null} onClick={() => setOpen(all(false))}>
            Close every section
          </button>
        </div>
      </div>
      {readOnly && (
        <p className="builder-readonly" role="note">
          A saved automation is read-only here. For a similar one, copy it as new: the copy opens under its own name, and this one stays as
          it was backtested.
          {onCopy && (
            <button type="button" className="btn" onClick={onCopy}>
              Copy as new
            </button>
          )}
        </p>
      )}
      {mode.kind === "saved" && a?.suggestion && <SuggestionLine s={a.suggestion} />}
      {mode.kind === "saved" && a?.suggestion && <AddToFullSet name={a.name} symbol={a.symbol} s={a.suggestion} />}

      <section className="b-summary" aria-label="This automation">
        <div>
          <h3 className="b-h3">This automation</h3>
          <p className="b-para">{paragraph ? <Marked segs={paragraph} /> : spec === null ? `Reading ${source ?? ""}…` : ""}</p>
          <div className="b-actions">
            {!readOnly && (
              <>
                <button type="button" className="btn" disabled={busy || spec === null} onClick={() => void check()}>
                  Check
                </button>
                <button type="button" className="btn btn-primary" disabled={busy || spec === null} onClick={() => void save()}>
                  Save (off)
                </button>
              </>
            )}
            <button type="button" className="btn" aria-expanded={today} onClick={() => setToday(!today)}>
              Today, live
            </button>
            <button type="button" className="btn btn-quiet" onClick={() => setJson(json === null ? editorText(spec ?? {}) : null)}>
              {json === null ? (readOnly ? "View as JSON" : "Edit as JSON") : "Back to the sections"}
            </button>
          </div>
          {outcome.kind === "error" && (
            <div className="error" role="alert">
              {outcome.text}
              {outcome.problems && (
                <ul>
                  {outcome.problems.map((p) => (
                    <li key={p}>{p}</li>
                  ))}
                </ul>
              )}
            </div>
          )}
          {outcome.kind === "replace" && (
            <div className="builder-check" role="alert">
              <ReplaceNote name={name} replaces={outcome.replaces} />
              <div className="b-actions">
                <button type="button" className="btn btn-primary" disabled={busy} onClick={() => void save(outcome.key)}>
                  Replace {name} (off)
                </button>
                <button type="button" className="btn btn-quiet" disabled={busy} onClick={() => setOutcome({ kind: "idle" })}>
                  Cancel
                </button>
              </div>
            </div>
          )}
          {outcome.kind === "checked" && (
            <div className="builder-check" role="status">
              No problems. {outcome.isNew ? "A new automation" : "This edit"} would save off, with the labels shown on each section.
              {outcome.replaces && <ReplaceNote name={name} replaces={outcome.replaces} />}
              {coverage && (
                <div className="b-coverage">
                  <Coverage s={coverage} />
                </div>
              )}
            </div>
          )}
          {outcome.kind === "saved" && (
            <div className="builder-check" role="status">
              Saved {name} off ({outcome.added ? "added" : "replaced"}){outcome.backup ? "; the previous file is backed up" : ""}.
            </div>
          )}
          {outcome.kind === "queued" && (
            <div className="builder-check" role="status">
              {outcome.text}
            </div>
          )}
          {mode.kind !== "saved" && (
            <div className="b-after">
              <span>After you save:</span>
              <span className="b-step">Explore run</span>→
              <Link className="b-step" to="/automations/groups">
                Add to a group
              </Link>
              →<span className="b-step">Switched on from its next entry</span>
            </div>
          )}
        </div>
        {sketch && (
          <div className="b-sum-shape" aria-label="The trade's shape">
            <ShapeZoom s={sketch} />
          </div>
        )}
      </section>
      {today && (
        <div className="builder-section">
          <TodayPanel name={name} spec={spec} dirty={dirty} />
        </div>
      )}

      {spec === null ? (
        <div className="muted">Reading {source}…</div>
      ) : json !== null ? (
        <textarea
          className="builder-editor-text"
          aria-label="automation"
          spellCheck={false}
          rows={Math.min(40, json.split("\n").length + 1)}
          value={json}
          readOnly={readOnly}
          onChange={(e) => {
            setJson(e.target.value);
            setDirty(true);
            setOutcome({ kind: "idle" });
          }}
        />
      ) : (
        <BuilderForm
          schema={schema}
          spec={spec}
          labels={labels}
          onChange={edit}
          readOnly={readOnly}
          open={open}
          onOpen={setOpen}
          strategy={strategy}
          setStrategy={setStrategy}
          preset={preset}
          setPreset={setPreset}
          payoff={payoff}
          closedTrades={closedTrades}
          groupAllocation={groupAllocation}
        />
      )}

      {mode.kind === "saved" && (
        <>
          <ActionRow
            busy={busy}
            editable={false}
            canCheck={false}
            canRun={why === null}
            runWhy={why}
            windows={windows}
            chosen={chosen}
            onChoose={setWindowKey}
            oneContract={oneContract}
            onOneContract={setOneContract}
            onCheck={() => {}}
            onSave={() => {}}
            onRun={() => void run()}
          />
          <div className="b-panels">
            <div className="builder-section">
              <div className="builder-run-section-head">
                <h4>Explore runs · this automation</h4>
                <CardHelpButton cardTitle="Explore runs" help={SECTION_HELP["runs"]!} />
              </div>
              <RunsPanel name={mode.name} onRunAnyway={why === null ? () => void run(true) : undefined} busy={busy} />
            </div>
            <div className="builder-section">
              <div className="builder-run-section-head">
                <h4>Ideas · entry filters to declare</h4>
                <CardHelpButton cardTitle="Ideas" help={SECTION_HELP["ideas"]!} />
              </div>
              <IdeasPanel name={mode.name} />
            </div>
            <div className="builder-section">
              <div className="builder-run-section-head">
                <h4>Settings · exits and width to declare</h4>
                <CardHelpButton cardTitle="Settings" help={SECTION_HELP["grid"]!} />
              </div>
              <GridsPanel name={mode.name} />
            </div>
            <div className="builder-section b-variants">
              <div className="builder-run-section-head">
                <h4>Variants · changes a model proposes</h4>
                <CardHelpButton cardTitle="Variants" help={SECTION_HELP["variants"]!} />
              </div>
              <VariantsPanel name={mode.name} />
            </div>
          </div>
        </>
      )}
    </>
  );
}

export function BuilderPage() {
  const q = useAutomationsBuilder();
  const s = useBuilderSchema();
  // `?automation=<name>` opens that saved automation (read-only, as every saved one opens); else nothing.
  const [params] = useSearchParams();
  const asked = params.get("automation");
  const [mode, setMode] = useState<Mode | null>(asked ? { kind: "saved", name: asked } : null);
  if (q.isLoading || s.isLoading) return <div className="muted">Loading the automations…</div>;
  if (q.error) return <div className="error">Could not read the automations: {String(q.error)}</div>;
  const data = q.data;
  if (!data) return null;
  if (data.error) return <div className="error">{data.error}</div>;
  const schema = s.data?.schema;
  if (!schema) return <div className="error">The form's choices could not be read{s.data?.error ? `: ${s.data.error}` : "."}</div>;
  // The page opens on nothing: no automation is chosen for you, and no form shows until one is.
  const current: Mode | null = mode;
  const a = current?.kind === "saved" ? (data.automations.find((x) => x.name === current.name) ?? null) : null;
  const key = !current
    ? ""
    : current.kind === "saved"
      ? `saved:${current.name}`
      : current.kind === "copy"
        ? `copy:${current.from}`
        : `new:${current.n}`;
  return (
    <div className="builder-page">
      <div className="builder-picker">
        <label className="builder-lbl" htmlFor="builder-pick">
          open
        </label>
        <select
          id="builder-pick"
          className="builder-input"
          value={current?.kind === "saved" ? current.name : ""}
          onChange={(e) => {
            const v = e.currentTarget.value;
            setMode(v ? { kind: "saved", name: v } : null);
          }}
        >
          {current?.kind !== "saved" && (
            <option value="">
              {!current ? "choose an automation…" : current.kind === "copy" ? `a copy of ${current.from}` : "a new automation"}
            </option>
          )}
          {data.automations.map((x) => (
            <option key={x.name} value={x.name}>
              {x.name}
            </option>
          ))}
        </select>
        <button type="button" className="btn" onClick={() => setMode({ kind: "new", n: (current?.kind === "new" ? current.n : 0) + 1 })}>
          New
        </button>
        <button
          type="button"
          className="btn"
          disabled={current?.kind !== "saved"}
          onClick={() => current?.kind === "saved" && setMode({ kind: "copy", from: current.name })}
        >
          Copy as new
        </button>
      </div>
      {!current && (
        <p className="muted b-start">
          Open a saved automation to read it, or start a new one: pick a strategy, then its entry, filters, exits and size, each in its own
          section. A new automation saves off.
        </p>
      )}
      {current && (
        <Workspace
          key={key}
          a={a}
          schema={schema}
          mode={current}
          onSaved={(n) => setMode({ kind: "saved", name: n })}
          onCopy={current.kind === "saved" ? () => setMode({ kind: "copy", from: current.name }) : undefined}
        />
      )}
    </div>
  );
}
