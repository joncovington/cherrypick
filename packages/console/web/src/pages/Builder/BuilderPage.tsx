import { useEffect, useRef, useState } from "react";
import { useSearchParams } from "react-router-dom";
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
  builderDraft,
  builderSave,
  builderStrategy,
  builderToday,
  fullSetAdd,
  fullSetPlan,
  useAutomationsBuilder,
  useAutomationsPerformance,
  useBuilderSchema,
  useGroupsEdit,
  type FullSetAdded,
  type FullSetPlan,
} from "../../lib/api";
import { CardHelpButton } from "../../components/CardHelp";
import { CardWait } from "../../components/CardWait";
import { Card } from "../../components/DataTable";
import { ExperimentalChip } from "../../components/ExperimentalChip";
import { Section } from "../../components/Section";
import { WarnChip } from "../../components/WarnChip";
import { LoopChip } from "../Automations/AutomationsDay";
import { help } from "../Earnings/EarningsParts";
import { Layout } from "../Screeners/IncomeParts";
import { withStrategy } from "./BuilderFields";
import { BuilderForm, type Preset, type SectionId, type Spec, type Strategy } from "./BuilderForm";
import { TodayView } from "./BuilderToday";
import { Coverage } from "./builderTips";
import { keepDraft, keptDraft, type KeptDraft } from "./draftKeep";
import { strategyStart } from "./presets";
import { SavedView } from "./SavedView";
import { groupAllocationOf } from "./sizeNotes";
import { automationWords } from "./specWords";
import { StartPage } from "./StartPage";
import { usePayoff } from "./TradeShape";
import { WhatItDoes } from "./WhatItDoes";

/**
 * Automations › builder. It opens on a start page (a strategy to begin from, or a saved automation to read);
 * a draft is set up one step at a time with what it will do beside the steps; a saved automation opens to read
 * and is changed by working on a copy. The address says which: `?automation=` is a saved one, `?copy=` a copy of
 * one and `?new=` a new one from a strategy (`custom` for none).
 *
 * The module owns every word, check and figure. Saving writes the home automations config through the
 * orchestrator's config editor and is always off. A saved automation is tested from Backtest › library's
 * Hand-built tab, which its "Test it" link opens: the coverage line and the label of a window below are that
 * panel's, kept here beside what they read. Adding a register row and turning an automation on happen outside
 * the page: on the Groups tab beside it.
 */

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
  | { kind: "saved"; added: boolean; backup: string | null };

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

/** One window as the picker lists it: its dates, its store, and what to know before choosing it. */
export function windowLabel(w: BuilderWindow): string {
  const bits = [`${w.start} → ${w.end}`, w.source];
  if (w.thin && w.density !== null) bits.push(`thin: ${String(Math.round(w.density * 100))}% of sessions`);
  if (w.licensed) bits.push("licensed");
  return bits.join(" · ");
}

/** Why Explore run is not offered, or null when it is. */
export function runBlocked(a: BuilderAutomation | null, dirty: boolean, mode: Mode): string | null {
  if (mode.kind !== "saved" || a === null) return "save the automation first";
  if (dirty) return "save the edit first: a run reads the saved automation";
  if (!a.suggestion) return "every block is backtested already";
  if (!a.suggestion.possible && (a.suggestion.windows ?? []).length === 0) return "our data does not cover it (see the coverage above)";
  return null;
}

const PAGE_HELP = help("Automations builder", [
  ["Paper only", "It builds rules the paper loop can trade. Nothing here places a live order."],
  ["Saved switched off", "A new automation never trades until its group turns it on."],
  [
    "Leaving a draft",
    "The last one you changed waits on the start page until you save it, discard it, change another or reload the console.",
  ],
]);

/** The page's header: a draft says it is one, where the loop's state says nothing about it. */
export function AutomationsBuilderHead() {
  const [params] = useSearchParams();
  const draft = params.has("new") || params.has("copy");
  return (
    <>
      <span className="pf-plain">
        <CardHelpButton cardTitle="Automations builder" help={PAGE_HELP} />
      </span>
      <span className="chip">paper</span>
      <ExperimentalChip id="automations" />
      <div className="mf-controls ly-head">{draft ? <span className="chip">draft, not saved</span> : <LoopChip />}</div>
    </>
  );
}

const NO_LEGS: Spec = { legs: [] };

/** A draft: a new automation or a copy of a saved one, set up a step at a time. */
export function Workspace({
  schema,
  mode,
  from = null,
  start = "custom",
  kept = null,
  onSaved,
  onLeave,
}: {
  schema: BuilderSchema;
  mode: Exclude<Mode, { kind: "saved" }>;
  /** The saved automation a copy starts from. */
  from?: BuilderAutomation | null;
  /** The strategy a new one starts from. */
  start?: string;
  /** The draft left here before, picked up where it was. */
  kept?: KeptDraft | null;
  onSaved: (name: string, note: string) => void;
  onLeave: () => void;
}) {
  const qc = useQueryClient();
  const source = mode.kind === "copy" ? mode.from : null;
  const fills = mode.kind === "new" && start !== "custom" && schema.strategy?.strategies[start] !== undefined;
  const [name, setName] = useState(kept?.name ?? (source === null ? "my-automation" : `${source}-copy`));
  const [spec, setSpec] = useState<Spec | null>(kept?.spec ?? (source !== null || fills ? null : { ...NEW_SPEC }));
  const [json, setJson] = useState<string | null>(null);
  const [labels, setLabels] = useState<Record<string, BuilderBlock["state"]>>({});
  const [outcome, setOutcome] = useState<Outcome>({ kind: "idle" });
  const [coverage, setCoverage] = useState<BuilderSuggestion | null>(null);
  const [today, setToday] = useState<BuilderToday | null>(null);
  const [busy, setBusy] = useState(false);
  const [step, setStep] = useState<SectionId>("trade");
  const [strategy, setStrategy] = useState<Strategy | null>(kept?.strategy ?? null);
  // A new automation's entry is the page's starting point, not the person's: a preset replaces it unasked.
  const [preset, setPreset] = useState<Preset | null>(
    kept?.preset ?? (source === null ? { name: "custom", entry: JSON.stringify(NEW_SPEC["entry"]), gates: [] } : null),
  );
  // The legs a copy arrived with: while they stand, the module's name for them does too.
  const [copied, setCopied] = useState<string | null>(null);
  // The note on turning compounding on counts the trades this name has closed. It is for the saved
  // automation being edited (not another name typed over a copy) and not once it compounds as saved.
  // null until the saved automation of this name has been read: unknown is not "not compounding".
  const [wasCompounding, setWasCompounding] = useState<boolean | null>(null);
  const traded = useAutomationsPerformance().data?.arms?.[name]?.trades ?? null;
  const closedTrades = name === source && wasCompounding === false ? traded : null;
  const groupAllocation = groupAllocationOf(useGroupsEdit().data?.groups, spec?.["group"]);
  const payoff = usePayoff(spec === null && source !== null ? source : name, spec ?? (source === null ? NO_LEGS : undefined));
  // Each ask for the engine's read: an edit makes an answer still on its way one of another automation.
  const asked = useRef(0);

  // Kept from the first change on, so the start page already has it when this one is left; a save clears it.
  const touched = useRef(kept !== null);
  useEffect(() => {
    if (touched.current && spec !== null) keepDraft({ name, from: source, spec, strategy, preset });
  }, [name, source, spec, strategy, preset]);

  useEffect(() => {
    if (source === null) return;
    let live = true;
    void builderDraft(source).then((r) => {
      if (!live) return;
      if (!r.ok || !r.automation) return setOutcome({ kind: "error", text: r.error ?? `${source} could not be read` });
      setWasCompounding(compoundsAsSaved(r.automation));
      const legs = JSON.stringify(r.automation["legs"] ?? []);
      setCopied(legs);
      if (kept) return;
      setSpec(editableSpec(r.automation));
      const s = from?.strategy;
      if (s?.exact) setStrategy({ name: s.strategy, settings: s.settings, legs });
    });
    return () => {
      live = false;
    };
    // Read once for a source: the row arriving again must not undo an edit.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [source]);

  useEffect(() => {
    if (!fills || kept || !schema.strategy) return;
    let live = true;
    const settings = strategyStart(schema.strategy, start);
    void builderStrategy(start, settings).then((r) => {
      if (!live) return;
      const problem = r.error ?? (r.problems?.length ? r.problems.join("; ") : null);
      if (problem) {
        setSpec({ ...NEW_SPEC });
        return setOutcome({ kind: "error", text: problem });
      }
      setSpec(withStrategy({ ...NEW_SPEC }, r));
      setStrategy({ name: start, settings, legs: JSON.stringify(r.legs ?? []) });
    });
    return () => {
      live = false;
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [start]);

  const changed = () => {
    touched.current = true;
    asked.current += 1;
    setOutcome({ kind: "idle" });
    setToday(null);
  };
  const edit = (next: Spec) => {
    setSpec(next);
    changed();
  };

  /** The spec as it stands, from the code when that is open. */
  const current = (): Spec | null => {
    if (json === null) return spec;
    const v = parsed(json);
    if (v === null) setOutcome({ kind: "error", text: "The automation is not a JSON object." });
    return v;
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
    const mine = ++asked.current;
    setBusy(true);
    try {
      const got = await inspect(s);
      if (mine !== asked.current) return;
      if ("fail" in got) {
        setOutcome(got.fail);
        setToday(null);
        return;
      }
      setLabels(viewBlocks(got.r.view));
      setCoverage((got.r.view as { suggestion?: BuilderSuggestion | null } | undefined)?.suggestion ?? null);
      setOutcome({ kind: "checked", isNew: got.replaces === null, replaces: got.replaces });
      const t = await builderToday(name, editableSpec(s));
      if (mine === asked.current) setToday(t.error ? { name, state: "not_decided", reason: t.error } : t);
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
      // Only its own: a draft saved as it came never took the place of the one waiting.
      if (touched.current) keepDraft(null);
      touched.current = false;
      void qc.invalidateQueries({ queryKey: ["automations-builder"] });
      void qc.invalidateQueries({ queryKey: ["automations-readiness"] });
      onSaved(
        name,
        `Saved, switched off${r.added ? "" : ", in place of the one it replaced"}${r.backup ? "; the previous file is backed up" : ""}. Next: test it, then turn it on in a group.`,
      );
    } finally {
      setBusy(false);
    }
  };

  const W = schema.words;
  const known =
    strategy === null && from?.strategy && copied !== null && JSON.stringify(spec?.["legs"] ?? []) === copied
      ? { name: from.strategy.strategy, settings: from.strategy.settings }
      : null;
  const named = strategy && JSON.stringify(spec?.["legs"] ?? []) === strategy.legs ? strategy : known;
  const paragraph = W && spec ? automationWords(W, schema, spec, named).paragraph : null;
  const back = () => {
    if (json !== null && current() === null) return;
    setJson(null);
  };
  return (
    <>
      <div className="bld-bar">
        <button type="button" className="btn" onClick={onLeave}>
          <span aria-hidden="true">‹</span> All automations
        </button>
        <label className="bld-name">
          <span>Name</span>
          <input
            id="builder-name"
            value={name}
            spellCheck={false}
            autoComplete="off"
            onChange={(e) => {
              setName(e.target.value);
              changed();
            }}
          />
        </label>
        {source !== null && <span className="chip">a copy of {source}</span>}
      </div>
      <Section concept="stand" question="Set it up, one step at a time" tag={null}>
        {json !== null ? (
          <Card title="As code" collapseKey="automations-builder-code" className="bld-code-card">
            <textarea
              className="builder-editor-text"
              aria-label="automation"
              spellCheck={false}
              rows={Math.min(40, json.split("\n").length + 1)}
              value={json}
              onChange={(e) => {
                setJson(e.target.value);
                const v = parsed(e.target.value);
                if (v) setSpec(v);
                changed();
              }}
            />
            <div className="bld-walk">
              <button type="button" className="btn btn-primary" onClick={back}>
                Back to the steps
              </button>
            </div>
          </Card>
        ) : spec === null ? (
          <div className="bld-code-card">{outcome.kind !== "error" && <CardWait shape="lines" rows={6} />}</div>
        ) : (
          <BuilderForm
            schema={schema}
            spec={spec}
            labels={labels}
            onChange={edit}
            step={step}
            onStep={setStep}
            strategy={strategy}
            setStrategy={setStrategy}
            preset={preset}
            setPreset={setPreset}
            payoff={payoff}
            said={known}
            today={today}
            closedTrades={closedTrades}
            groupAllocation={groupAllocation}
          />
        )}
        <WhatItDoes
          said={paragraph}
          payoff={payoff}
          chips={
            outcome.kind === "checked" ? (
              <WarnChip tone="ok" label="no problems found" title="Checked">
                The same check the paper loop runs before it loads an automation. It says it will run, not that it will make money.
              </WarnChip>
            ) : (
              <span className="chip">draft</span>
            )
          }
          foot={
            <button
              type="button"
              className="pf-more"
              disabled={spec === null}
              onClick={() => (json === null ? setJson(editorText(spec ?? {})) : back())}
            >
              {json === null ? "As code" : "As steps"} <span aria-hidden="true">›</span>
            </button>
          }
        >
          {today && <TodayView t={today} />}
          <Result
            name={name}
            outcome={outcome}
            coverage={coverage}
            busy={busy}
            onReplace={(key) => void save(key)}
            onKeep={() => setOutcome({ kind: "idle" })}
          />
          {outcome.kind !== "replace" && (
            <div className="bld-act">
              <button type="button" className="btn btn-primary" disabled={busy || spec === null} onClick={() => void save()}>
                Save, switched off
              </button>
              <button type="button" className="btn" disabled={busy || spec === null} onClick={() => void check()}>
                {busy ? "Checking…" : outcome.kind === "checked" ? "Read again" : "Check it"}
              </button>
            </div>
          )}
        </WhatItDoes>
      </Section>
    </>
  );
}

/** The code as an automation, or null when it is not a JSON object. */
function parsed(text: string): Spec | null {
  try {
    const v = JSON.parse(text) as unknown;
    return typeof v === "object" && v !== null && !Array.isArray(v) ? (v as Spec) : null;
  } catch {
    return null;
  }
}

/** What Check or Save answered: the problems, what a save would replace, or what data could test it. */
function Result({
  name,
  outcome,
  coverage,
  busy,
  onReplace,
  onKeep,
}: {
  name: string;
  outcome: Outcome;
  coverage: BuilderSuggestion | null;
  busy: boolean;
  onReplace: (key: string) => void;
  onKeep: () => void;
}) {
  if (outcome.kind === "error")
    return (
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
    );
  if (outcome.kind === "replace")
    return (
      <div className="builder-check" role="alert">
        <ReplaceNote name={name} replaces={outcome.replaces} />
        <div className="bld-act">
          <button type="button" className="btn btn-primary" disabled={busy} onClick={() => onReplace(outcome.key)}>
            Replace it, switched off
          </button>
          <button type="button" className="btn" disabled={busy} onClick={onKeep}>
            Cancel
          </button>
        </div>
      </div>
    );
  if (outcome.kind !== "checked") return null;
  return (
    <>
      {outcome.replaces && (
        <div className="builder-check" role="status">
          <ReplaceNote name={name} replaces={outcome.replaces} />
        </div>
      )}
      {coverage && (
        <div className="bld-cover">
          <h4 className="bld-h">Can it be backtested?</h4>
          <Coverage s={coverage} />
        </div>
      )}
    </>
  );
}

export function BuilderPage() {
  const q = useAutomationsBuilder();
  const s = useBuilderSchema();
  const [params, setParams] = useSearchParams();
  // The save that opened a saved automation, said once on it.
  const [note, setNote] = useState<{ name: string; text: string } | null>(null);
  const go = (to: { automation?: string; copy?: string; new?: string }) => {
    const next = new URLSearchParams(params);
    for (const k of ["automation", "copy", "new", "kept"]) next.delete(k);
    for (const [k, v] of Object.entries(to)) next.set(k, v);
    setParams(next);
  };
  if (q.isLoading || s.isLoading) return <CardWait shape="page" />;
  if (q.error) return <div className="error">Could not read the automations: {String(q.error)}</div>;
  const data = q.data;
  if (!data) return null;
  if (data.error) return <div className="error">{data.error}</div>;
  const schema = s.data?.schema;
  if (!schema) return <div className="error">The form's choices could not be read{s.data?.error ? `: ${s.data.error}` : "."}</div>;
  const row = (name: string) => data.automations.find((x) => x.name === name) ?? null;
  const [saved, copy, fresh] = [params.get("automation"), params.get("copy"), params.get("new")];
  if (copy !== null || fresh !== null) {
    const waiting = keptDraft();
    // The draft is picked up only where the address is its own: a copy of the same one, or a new one's `kept`.
    const kept = params.has("kept") && waiting && waiting.from === copy ? waiting : null;
    return (
      <Layout>
        <Workspace
          key={copy !== null ? `copy:${copy}` : `new:${fresh!}:${String(params.has("kept"))}`}
          schema={schema}
          mode={copy !== null ? { kind: "copy", from: copy } : { kind: "new", n: 1 }}
          from={copy === null ? null : row(copy)}
          start={fresh ?? "custom"}
          kept={kept}
          onLeave={() => go({})}
          onSaved={(name, text) => {
            setNote({ name, text });
            go({ automation: name });
          }}
        />
      </Layout>
    );
  }
  if (saved !== null)
    return (
      <Layout>
        <div className="bld-bar">
          <button type="button" className="btn" onClick={() => go({})}>
            <span aria-hidden="true">‹</span> All automations
          </button>
          <button type="button" className="btn" onClick={() => go({ new: "custom" })}>
            New
          </button>
        </div>
        <SavedView
          key={saved}
          name={saved}
          a={row(saved)}
          schema={schema}
          note={note?.name === saved ? note.text : null}
          onCopy={() => go({ copy: saved })}
        />
      </Layout>
    );
  return (
    <Layout>
      <StartPage
        schema={schema}
        automations={data.automations}
        onStrategy={(name) => go({ new: name })}
        onOpen={(name) => go({ automation: name })}
        onDraft={(d) => go(d.from === null ? { new: "custom", ...KEPT } : { copy: d.from, ...KEPT })}
      />
    </Layout>
  );
}

/** Marks the address of a draft picked up again, so a fresh start is never mistaken for it. */
const KEPT = { kept: "1" };
