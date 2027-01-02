import { useRef, useState, type ReactNode } from "react";
import type { BuilderBlock, BuilderFieldType, BuilderPayoff, BuilderSchema, BuilderToday, BuilderWords } from "@console/shared";
import { builderEntry, builderStrategy } from "../../lib/api";
import { FarExpiry, LegFields, eventName, withFilterGates, withKey, withStrategy, type Spec } from "./BuilderFields";
import { ExitsSection, FiltersSection } from "./FiltersExits";
import { Line, plain, Slot, without, type Seg } from "./sentence";
import { FormSelect, More, Row, TriggerLines, type MoreItem } from "./lines";
import { automationWords, capital, dayNames, joined, list, lower, obj } from "./specWords";
import { grouped, presetStart, presetSuits, strategyStart } from "./presets";
import { StrategyShape } from "./PayGraph";
import { StrategyTiles } from "./StrategyTiles";
import { Tip, TipText, holdsCloseSnapshot, useTips } from "./builderTips";
import { legLine, signedQty } from "./legWords";
import { CardHelpButton } from "../../components/CardHelp";
import { Card } from "../../components/DataTable";
import { WarnChip } from "../../components/WarnChip";
import { SECTION_HELP } from "./BuilderHelp";
import { allocationHint, compoundNote } from "./sizeNotes";

export { parseValue, showValue, withKey } from "./BuilderFields";
export type { Spec } from "./BuilderFields";

/**
 * The Builder's five steps (the trade, the entry, the filters, the exits, the size and limits), one open
 * at a time: a list of the steps with what each says now, then the open step's card. Every line is the
 * module's own (`words.py`, the schema's `words`) with a control in each slot, so the page words no rule of
 * its own; a line writes the same spec the code view holds and the paper loop reads. The strategy and the
 * entry preset fill in the trade and the entry through the module (`cli builder-strategy`, `cli
 * builder-entry`) and every value stays editable. Filters and exits are lines too (`FiltersExits.tsx`).
 */

type Obj = Record<string, unknown>;

export const SECTIONS = [
  { id: "trade", n: 1, name: "Trade", blocks: ["structure"], help: "underlying" },
  { id: "entry", n: 2, name: "Entry", blocks: ["entry"], help: "signal" },
  { id: "filters", n: 3, name: "Filters", blocks: ["gates"], help: "gates" },
  { id: "exits", n: 4, name: "Exits", blocks: ["exit"], help: "exits" },
  { id: "size", n: 5, name: "Size and limits", blocks: ["size"], help: "exits" },
] as const;
export type SectionId = (typeof SECTIONS)[number]["id"];

/** The strategy that filled the legs: its settings, and the legs as filled, so an edit reads Custom. */
export interface Strategy {
  name: string;
  settings: Record<string, string | number>;
  legs: string;
}

/** The entry preset that filled the entry: the entry as filled and the gates it added. */
export interface Preset {
  name: string;
  entry: string;
  gates: string[];
}

/** The module's payoff for the shape and the chain example (`usePayoff`). */
export interface Payoff {
  empty: boolean;
  data: BuilderPayoff | null;
  stale: boolean;
  last: BuilderPayoff | null;
}

const STATE_WORDS: Record<BuilderBlock["state"], string> = {
  backtested: "backtested",
  changed: "changed since its backtest",
  not_backtested: "not backtested",
};
const DAYS = ["Mon", "Tue", "Wed", "Thu", "Fri"];

/** One step's card: its controls, and the way back and on. Every step stays on the page while another is
 *  open, so a half-filled line is still there on the way back; only the open one is drawn. */
function Step({
  id,
  n,
  name,
  help,
  state,
  current,
  onStep,
  chips,
  children,
}: {
  id: SectionId;
  n: number;
  name: string;
  help: string;
  /** Its blocks' backtest label, once Check has read it. */
  state: BuilderBlock["state"] | undefined;
  current: SectionId;
  onStep: (id: SectionId) => void;
  chips?: ReactNode;
  children: ReactNode;
}) {
  const before = SECTIONS[n - 2];
  const next = SECTIONS[n];
  return (
    <Card
      id={`bld-step-${id}`}
      title={`${String(n)}. ${name}`}
      collapseKey={`automations-builder-${id}`}
      className={current === id ? "bld-step" : "bld-step bld-off"}
      help={SECTION_HELP[help]}
      warnings={
        <>
          {chips}
          {state && <StateChip state={state} />}
        </>
      }
    >
      <div className="bld-body">{children}</div>
      <div className="bld-walk">
        {before && (
          <button type="button" className="btn" onClick={() => onStep(before.id)}>
            Back: {before.name}
          </button>
        )}
        {next && (
          <button type="button" className="btn btn-primary" onClick={() => onStep(next.id)}>
            Next: {next.name}
          </button>
        )}
      </div>
    </Card>
  );
}

const STATE_WHY: Record<BuilderBlock["state"], string> = {
  backtested: "These settings are the ones its backtest ran.",
  changed: "Changed since its backtest, so that result no longer describes it.",
  not_backtested: "No backtest has run these settings.",
};

/** A part's backtest label, as the module gives it. */
export function StateChip({ state }: { state: BuilderBlock["state"] }) {
  return (
    <WarnChip
      tone={state === "backtested" ? "ok" : state === "changed" ? "warn" : "plain"}
      label={state === "changed" ? "changed" : STATE_WORDS[state]}
      title={STATE_WORDS[state]}
    >
      {STATE_WHY[state]}
    </WarnChip>
  );
}

/** A strategy setting's type, from the strategy schema. */
function settingType(schema: BuilderSchema, k: string): BuilderFieldType | undefined {
  const s = schema.strategy?.settings[k];
  if (!s) return undefined;
  return { type: s.type, options: s.options, min: s.min, max: s.max, above: s.above } as BuilderFieldType;
}

/** The legs, one plain line each, with the strike each lands on in the example. */
export function LegList({ W, legs, payoff }: { W: BuilderWords; legs: Obj[]; payoff?: Payoff }) {
  if (legs.length === 0) return <p className="bld-hint">No legs yet: pick a strategy, or edit the legs to add your own.</p>;
  const byName = Object.fromEntries(legs.map((l) => [String(l["name"] ?? ""), l]));
  const p = payoff?.stale ? null : payoff?.data;
  const landed = p?.state === "placed" ? p : null;
  const when = landed?.source?.kind === "live" ? "now" : "then";
  return (
    <ul className="bld-legs">
      {legs.map((leg, i) => {
        const sold = signedQty(leg) < 0;
        const at = landed?.legs?.find((g) => g.name === leg["name"]);
        const match = String(obj(leg["strike"])["match"] ?? "");
        const how = W.matches.price[match] ?? W.matches.value[match];
        return (
          <li key={`${String(leg["name"])}-${i}`}>
            <span className={sold ? "is-sold" : "is-bought"}>{sold ? "Sell" : "Buy"}</span>
            <b title={how ? `Takes ${how}` : undefined}>{legLine(leg, byName, legs[i - 1])}</b>
            {at && (
              <span className="num">
                {at.strike} <small>{when}</small>
              </span>
            )}
          </li>
        );
      })}
    </ul>
  );
}

/** What each event is, when it falls and its next day: the module's own words. */
function EventKey({ schema }: { schema: BuilderSchema }) {
  const about = schema.event_about;
  if (!about) return null;
  const labels = [...schema.event_labels].sort((a, b) => eventName(schema, a).localeCompare(eventName(schema, b)));
  return (
    <details className="b-more b-evkey">
      <summary>What each event is</summary>
      <table className="builder-event-key">
        <thead>
          <tr>
            <th>Event</th>
            <th>When</th>
            <th>Next</th>
          </tr>
        </thead>
        <tbody>
          {labels.map((l) => (
            <tr key={l}>
              <td>{eventName(schema, l)}</td>
              <td>{about[l]?.when}</td>
              <td className="num">{about[l]?.next ?? "—"}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </details>
  );
}

// --------------------------------------------------------------------------- 1 trade
function TradeSection({
  schema,
  W,
  spec,
  onChange,
  strategy,
  setStrategy,
  payoff,
  tips,
  said,
}: {
  schema: BuilderSchema;
  W: BuilderWords;
  spec: Spec;
  onChange: (s: Spec) => void;
  /** The strategy that names legs the form did not fill itself. */
  said: { name: string } | null;
  strategy: Strategy | null;
  setStrategy: (s: Strategy | null) => void;
  payoff: Payoff;
  tips: ReturnType<typeof useTips>;
}) {
  const specRef = useRef(spec);
  specRef.current = spec;
  const legs = list(spec["legs"]).map(obj);
  const [editing, setEditing] = useState(legs.length === 0);
  // On a phone the cards fold to the one picked; wider, they always show.
  const [choosing, setChoosing] = useState(legs.length === 0);
  const [confirm, setConfirm] = useState<string | null>(null);
  const [problem, setProblem] = useState<string | null>(null);
  const ss = schema.strategy;
  const edited = strategy !== null && JSON.stringify(spec["legs"] ?? []) !== strategy.legs;
  const name = strategy?.name ?? "custom";
  const def = ss?.strategies[name];
  const sw = W.strategies[name];

  const apply = async (k: string, settings: Record<string, string | number>, picked: boolean) => {
    const r = await builderStrategy(k, settings);
    if (r.error) return setProblem(r.error);
    if (r.problems?.length) return setProblem(r.problems.join("; "));
    setProblem(null);
    const cur = specRef.current;
    const next = withStrategy(cur, r);
    // A pick sets the expiry; a change to the strategy line rebuilds the legs and keeps the expiry line's.
    onChange(picked ? next : { ...next, expiry: cur["expiry"] });
    setStrategy({ name: k, settings, legs: JSON.stringify(r.legs ?? []) });
    setEditing(false);
    setConfirm(null);
  };
  const pick = (k: string) => {
    if (k === "custom") {
      setStrategy(null);
      setEditing(true);
      setConfirm(null);
      return;
    }
    if (!ss) return;
    if (legs.length > 0 && (strategy === null || edited) && confirm !== k) return setConfirm(k);
    void apply(k, strategyStart(ss, k), true);
  };
  const setSetting = (k: string, v: unknown) => {
    if (!strategy || !ss || v === undefined) return;
    const next = { ...strategy.settings, [k]: v as string | number };
    if (k === "place_by") next["target"] = ss.target_defaults[String(v)] ?? next["target"]!;
    void apply(strategy.name, next, false);
  };

  const symbol = (
    <Slot
      id="t-symbol"
      label="symbol"
      t={{ type: "text" }}
      value={spec["symbol"]}
      width={76}
      onChange={(v) => onChange(withKey(spec, "symbol", typeof v === "string" ? v.toUpperCase() : v))}
    />
  );
  const ex = obj(spec["expiry"]);
  const ek = String(ex["kind"] ?? Object.keys(schema.expiry)[0] ?? "dte");
  const ew = W.expiry[ek];
  const skip = obj(spec["skip_events"]);
  const skipping = list(skip["labels"]).map(String);
  const setSkip = (next: string[]) => onChange(withKey(spec, "skip_events", next.length ? { ...skip, labels: next } : undefined));
  const weekdays = list(spec["weekdays"]).map(Number);
  // Legs of your own that a strategy would write are shown as that strategy, and still edited leg by leg.
  const shown = strategy?.name ?? said?.name ?? "custom";
  const rows = strategy && !edited ? W.strategy_rows?.[name] : undefined;
  const setting = (slot: string) => (
    <Slot
      id={`t-${slot}`}
      label={slot.replaceAll("_", " ")}
      t={settingType(schema, slot)}
      w={{ sentence: "", ...sw, values: { ...W.strategy_values, ...(sw?.values ?? {}) } }}
      wordKey={slot}
      value={strategy?.settings[slot]}
      onChange={(v) => setSetting(slot, v)}
      width={60}
    />
  );

  return (
    <>
      <h4 className="bld-h">Strategy</h4>
      <div className="bld-picked">
        <StrategyShape name={shown} />
        <b>{ss?.strategies[shown]?.label ?? "Custom"}</b>
        <button type="button" className="btn" aria-expanded={choosing} onClick={() => setChoosing(!choosing)}>
          {choosing ? "Close" : "Change"}
        </button>
      </div>
      <div className={choosing ? "bld-choose is-open" : "bld-choose"}>
        <StrategyTiles
          schema={schema}
          picked={shown}
          onPick={(k) => {
            pick(k);
            setChoosing(false);
          }}
        />
      </div>
      {confirm && ss?.strategies[confirm] && (
        <div className="b-confirm" role="alert">
          <span>The legs below are your own. Replace them with {ss.strategies[confirm]!.label}?</span>
          <button
            type="button"
            className="btn btn-primary"
            onClick={() => void apply(confirm, strategyStart(ss, confirm), confirm !== strategy?.name)}
          >
            Replace them
          </button>
          <button type="button" className="btn" onClick={() => setConfirm(null)}>
            Keep my legs
          </button>
        </div>
      )}
      {strategy && edited && (
        <div className="bld-rebuild">
          <span>You changed the legs {def?.label} made.</span>
          <button type="button" className="btn" onClick={() => setConfirm(strategy.name)}>
            Rebuild from {def?.label}
          </button>
        </div>
      )}
      <Row lead="Trade on">
        {symbol}
        <Tip id="sym" open={tips.open} onToggle={tips.toggle} label="What is the underlying?" />
      </Row>
      <TipText id="sym" open={tips.open} />
      {problem && (
        <p className="error" role="alert">
          {problem}
        </p>
      )}
      <Row lead="Expires">
        <select
          className="ctl"
          aria-label="expiry rule"
          value={ek}
          onChange={(e) => {
            const k = e.currentTarget.value;
            const keys = schema.expiry[k] ?? {};
            onChange(withKey(spec, "expiry", { kind: k, ...Object.fromEntries(Object.entries(ex).filter(([x]) => x in keys)) }));
          }}
        >
          {Object.keys(schema.expiry).map((k) => (
            <option key={k} value={k}>
              {W.expiry[k]?.label ?? k}
            </option>
          ))}
        </select>
        {ew && (
          <Line
            template={without(ew.sentence, "Expiring", ew.label ?? "")}
            control={(slot) => (
              <Slot
                id={`t-exp-${slot}`}
                label={slot}
                t={schema.types?.expiry[slot]}
                w={ew}
                value={ex[slot]}
                width={56}
                onChange={(v) => onChange(withKey(spec, "expiry", withKey(ex, slot, v)))}
              />
            )}
          />
        )}
        <Tip id="exp" open={tips.open} onToggle={tips.toggle} label="What is the expiry?" />
      </Row>
      <TipText id="exp" open={tips.open} />
      {rows
        ? rows.map((r) => (
            <Row key={r.setting} lead={r.label}>
              <Line template={r.sentence} control={setting} />
            </Row>
          ))
        : strategy &&
          sw &&
          !edited && (
            <Row lead="Trade">
              <Line
                template={sw.sentence}
                control={(slot) => (slot === "symbol" ? <b>{String(spec["symbol"] ?? "")}</b> : setting(slot))}
              />
            </Row>
          )}
      <Row lead="Days">
        {schema.weekdays.map((d) => (
          <button
            key={d}
            type="button"
            className={`b-day${weekdays.includes(d) ? " is-on" : ""}`}
            aria-pressed={weekdays.includes(d)}
            onClick={() =>
              onChange(withKey(spec, "weekdays", (weekdays.includes(d) ? weekdays.filter((x) => x !== d) : [...weekdays, d]).sort()))
            }
          >
            {DAYS[d]}
          </button>
        ))}
      </Row>
      <Row lead="Skips">
        {skipping.map((l) => (
          <span key={l} className="b-tag" title={schema.event_about?.[l]?.when}>
            {eventName(schema, l)}
            <button
              type="button"
              aria-label={`Stop skipping ${eventName(schema, l)}`}
              onClick={() => setSkip(skipping.filter((x) => x !== l))}
            >
              ×
            </button>
          </span>
        ))}
        <select
          className="ctl b-add"
          aria-label="Add an event to skip"
          value=""
          onChange={(e) => e.currentTarget.value && setSkip([...skipping, e.currentTarget.value])}
        >
          <option value="">+ Add an event</option>
          {[...schema.event_labels]
            .filter((l) => !skipping.includes(l))
            .sort((a, b) => eventName(schema, a).localeCompare(eventName(schema, b)))
            .map((l) => (
              <option key={l} value={l}>
                {eventName(schema, l)}
              </option>
            ))}
        </select>
        <Tip id="ev" open={tips.open} onToggle={tips.toggle} label="Why skip an event?" />
      </Row>
      <TipText id="ev" open={tips.open} />
      <More
        title="More expiry options"
        id="t-more"
        items={Object.entries(ew?.more ?? {}).map(([k, phrase]) => ({
          key: k,
          phrase,
          t: schema.types?.expiry[k],
          w: ew,
          value: ex[k],
          set: (v: unknown) => onChange(withKey(spec, "expiry", withKey(ex, k, v))),
        }))}
        extra={
          <>
            {schema.far_expiry && (
              <div className="b-opt b-far">
                <FarExpiry schema={schema} spec={spec} onChange={onChange} />
              </div>
            )}
            <EventKey schema={schema} />
          </>
        }
      />
      <div className="bld-legs-head">
        <h4 className="bld-h">The legs it makes</h4>
        {SECTION_HELP["structure"] && <CardHelpButton cardTitle="The legs" help={SECTION_HELP["structure"]} />}
        <button type="button" className="btn" onClick={() => setEditing(!editing)}>
          {editing ? "Done" : "Edit each leg"}
        </button>
      </div>
      {editing ? (
        <div className="bld-legs-edit">
          <LegFields schema={schema} spec={spec} onChange={onChange} />
        </div>
      ) : (
        <LegList W={W} legs={legs} payoff={payoff} />
      )}
    </>
  );
}

// --------------------------------------------------------------------------- 2 entry
function EntrySection({
  schema,
  W,
  spec,
  onChange,
  preset,
  setPreset,
  tips,
  strategy,
}: {
  schema: BuilderSchema;
  W: BuilderWords;
  spec: Spec;
  onChange: (s: Spec) => void;
  preset: Preset | null;
  setPreset: (p: Preset | null) => void;
  tips: ReturnType<typeof useTips>;
  /** The strategy that filled the legs, for the presets that suit it. */
  strategy: Strategy | null;
}) {
  const specRef = useRef(spec);
  specRef.current = spec;
  const [confirm, setConfirm] = useState<string | null>(null);
  const [problem, setProblem] = useState<string | null>(null);
  const eps = schema.entry_presets;
  const entry = obj(spec["entry"]);
  const kind = String(entry["kind"] ?? "time");
  const ew = W.entry[kind];
  const et = schema.types?.entry[kind];
  const edited = preset === null ? spec["entry"] !== undefined : JSON.stringify(spec["entry"] ?? null) !== preset.entry;
  const name = edited ? "custom" : (preset?.name ?? "custom");
  const def = eps?.entries[name];
  const setEntry = (next: Obj) => onChange(withKey(spec, "entry", next));

  const apply = async (k: string) => {
    if (!eps) return;
    const r = await builderEntry(k, presetStart(eps, eps.entries[k]!), []);
    if (r.error) return setProblem(r.error);
    if (r.problems?.length) return setProblem(r.problems.join("; "));
    setProblem(null);
    const cur = specRef.current;
    const gates = withFilterGates(cur["gates"], preset?.gates ?? [], r.gates ?? []);
    onChange(withKey({ ...cur, entry: r.entry ?? cur["entry"] }, "gates", gates.length ? gates : undefined));
    setPreset({ name: k, entry: JSON.stringify(r.entry ?? null), gates: (r.gates ?? []).map((g) => JSON.stringify(g)) });
    setConfirm(null);
  };
  const pick = (k: string) => {
    if (edited && confirm !== k) return setConfirm(k);
    void apply(k);
  };

  const trig = obj(entry["trigger"]);
  const form = "at" in trig ? "at" : "signal";
  const tw = W.trigger[form];
  const sig = obj(trig["signal"]);
  const setTrig = (next: Obj) => setEntry({ ...entry, trigger: next });
  const setSig = (next: Obj) => setTrig({ ...trig, signal: next });
  const only = list(sig["only_when"]).map(obj);
  const sigW = W.signals[String(sig["kind"] ?? "")];

  const items: MoreItem[] = [];
  if (kind === "trigger" && form === "signal") {
    for (const r of schema.signal_rules.filter((x) => x !== "only_when")) {
      const rw = W.signal_rules[r];
      if (rw)
        items.push({
          key: r,
          phrase: rw.sentence,
          t: schema.types?.signals.rules[r],
          w: rw,
          value: sig[r],
          set: (v) => setSig(withKey(sig, r, v)),
        });
    }
    // A candle offers the keys its pattern takes (a star's penetration is no doji's), and any other
    // still set, left from an earlier pattern, so it can be seen and cleared rather than refused unseen.
    const takes = sig["kind"] === "candle" ? schema.candle_params?.[String(sig["pattern"] ?? "")] : undefined;
    for (const [k, phrase] of Object.entries(sigW?.more ?? {}))
      if (!(sig["kind"] === "candle" && schema.candle_params && !(takes ?? []).includes(k) && sig[k] === undefined))
        items.push({
          key: k,
          phrase,
          t: schema.types?.signals.kinds[String(sig["kind"])]?.[k],
          w: sigW,
          value: sig[k],
          set: (v) => setSig(withKey(sig, k, v)),
        });
    for (const [k, phrase] of Object.entries(tw?.more ?? {}))
      items.push({
        key: `trigger-${k}`,
        phrase,
        t: schema.types?.trigger[k],
        w: tw,
        value: trig[k],
        set: (v) => setTrig(withKey(trig, k, v)),
      });
  }
  for (const [k, phrase] of Object.entries(ew?.more ?? {}))
    items.push({ key: `entry-${k}`, phrase, t: et?.[k], w: ew, value: entry[k], set: (v) => setEntry(withKey(entry, k, v)) });

  return (
    <div className="b-split">
      {eps && (
        <nav className="b-rail" aria-label="Entry presets">
          <div className="b-rail-h">Entry preset · fills in the entry</div>
          {grouped(eps.entries).map(([g, ps]) => (
            <div key={g} role="group" aria-label={g}>
              {g !== "Custom" && <div className="b-rail-g">{g}</div>}
              {ps.map(([k, p]) => (
                <button
                  key={k}
                  type="button"
                  className={`b-rail-i${name === k ? " is-on" : ""}${k === "custom" ? " is-custom" : ""}`}
                  aria-pressed={name === k}
                  title={p.about}
                  onClick={() => pick(k)}
                >
                  {p.label}
                  {presetSuits(p, strategy) && <span className="b-fit">suits</span>}
                </button>
              ))}
            </div>
          ))}
        </nav>
      )}
      <div className="b-main">
        <div className="b-head">
          <h2>{def?.label ?? "Custom"}</h2>
          {def?.suits && <span className="chip">suits: {def.suits}</span>}
          {name !== "custom" && <span className="chip chip-warn">a starting point, not a tested edge</span>}
        </div>
        {def?.about && <p className="b-sub">{def.about}</p>}
        {confirm && eps?.entries[confirm] && (
          <div className="b-confirm" role="alert">
            <span>The entry below is your own. Replace it with {eps.entries[confirm]!.label}?</span>
            <button type="button" className="btn btn-primary" onClick={() => void apply(confirm)}>
              Replace it
            </button>
            <button type="button" className="btn" onClick={() => setConfirm(null)}>
              Keep my entry
            </button>
          </div>
        )}
        {problem && (
          <p className="error" role="alert">
            {problem}
          </p>
        )}
        <Row lead="Enter">
          <select className="ctl" aria-label="how it enters" value={kind} onChange={(e) => setEntry({ kind: e.currentTarget.value })}>
            {Object.keys(schema.entry).map((k) => (
              <option key={k} value={k}>
                {W.entry[k]?.label ?? k}
              </option>
            ))}
          </select>
          {kind === "trigger" ? (
            <FormSelect W={W} schema={schema} trig={trig} onChange={setTrig} />
          ) : (
            ew && (
              <Line
                template={without(ew.sentence, "Enter")}
                control={(slot) => (
                  <Slot
                    id={`e-${slot}`}
                    label={slot.replaceAll("_", " ")}
                    t={et?.[slot] ?? (slot === "direction" ? { type: "enum", options: schema.orb_directions } : undefined)}
                    w={ew}
                    value={entry[slot]}
                    width={60}
                    onChange={(v) => setEntry(withKey(entry, slot, v))}
                  />
                )}
              />
            )
          )}
          <Tip id="kind" open={tips.open} onToggle={tips.toggle} label="Which kind of entry?" />
        </Row>
        <TipText id="kind" open={tips.open} />
        {kind === "trigger" && <TriggerLines W={W} schema={schema} trig={trig} onChange={setTrig} id="e" />}
        {!holdsCloseSnapshot(entry) && (
          <p className="muted b-cad">
            This time misses the 15:59 chain our monthly history holds.
            <Tip id="cad" open={tips.open} onToggle={tips.toggle} label="Which entry times can be backtested?" />
          </p>
        )}
        <TipText id="cad" open={tips.open} />
        <More title="More options" id="e-more" items={items} />
        <details className="b-more">
          <summary>
            Edit as rule <span className="muted">the entry as the engine reads it</span>
          </summary>
          <textarea
            key={JSON.stringify(entry)}
            className="builder-editor-text"
            aria-label="the entry as JSON"
            spellCheck={false}
            rows={Math.min(16, JSON.stringify(entry, null, 2).split("\n").length + 1)}
            defaultValue={JSON.stringify(entry, null, 2)}
            onBlur={(e) => {
              const el = e.currentTarget;
              try {
                const v = JSON.parse(el.value) as unknown;
                if (typeof v !== "object" || v === null || Array.isArray(v)) throw new Error("an object");
                el.setCustomValidity("");
                if (JSON.stringify(v) !== JSON.stringify(entry)) setEntry(v as Obj);
              } catch {
                el.setCustomValidity("The entry is a JSON object");
                el.reportValidity();
              }
            }}
          />
        </details>
      </div>
    </div>
  );
}

// --------------------------------------------------------------------------- 5 size and limits
/** The select's text for a size's `compound` and back. Compounding is the automation's own switch: a size that does not state it is a fixed allocation, so it reads as off. */
export const compoundText = (v: unknown): string => String(v === true);
export const compoundValue = (t: string): boolean => t === "true";

function SizeSection({
  schema,
  W,
  spec,
  onChange,
  tips,
  payoff,
  closedTrades,
  groupAllocation = null,
}: {
  schema: BuilderSchema;
  W: BuilderWords;
  spec: Spec;
  onChange: (s: Spec) => void;
  tips: ReturnType<typeof useTips>;
  payoff: Payoff;
  closedTrades?: number | null;
  groupAllocation?: number | null;
}) {
  const size = obj(spec["size"]);
  const limits = obj(spec["limits"]);
  const [chosen, setChosen] = useState<string | null>(null);
  const kind = Object.keys(schema.sizes).find((k) => k in size) ?? chosen ?? "contracts";
  const sw = W.sizes[kind];
  const st = schema.types?.size;
  const setSize = (next: Obj) => onChange(withKey(spec, "size", next));
  const setLimit = (k: string, v: unknown) => onChange(withKey(spec, "limits", withKey(limits, k, v)));
  const hint = allocationHint(size, payoff.stale ? null : payoff.data?.max_loss, groupAllocation);
  // A percent of the group's allocation is offered only to an automation whose group has one, unless
  // its size already says it.
  const kinds = Object.keys(schema.sizes).filter((k) => k !== "group_allocation_pct" || k === kind || groupAllocation !== null);
  const compound = compoundNote(size, closedTrades);
  const prog = size["progression"] === undefined ? null : obj(size["progression"]);
  // Compounding changes what the size means, so it sits on the Size line, not inside "More options".
  const hasCompound = sw?.more?.["compound"] !== undefined;
  const items: MoreItem[] = Object.entries(sw?.more ?? {})
    .filter(([k]) => k !== "compound")
    .map(([k, phrase]) => ({ key: k, phrase, t: st?.[k], w: sw, value: size[k], set: (v) => setSize(withKey(size, k, v)) }));
  for (const k of ["every_days", "one_per_expiry"].filter((x) => schema.limits.includes(x))) {
    const lw = W.limits[k];
    if (lw) items.push({ key: k, phrase: lw.sentence, t: schema.types?.limits[k], w: lw, value: limits[k], set: (v) => setLimit(k, v) });
  }
  const limitLine = (k: string) => {
    const lw = W.limits[k];
    return lw ? (
      <Line
        template={lw.sentence}
        control={() => (
          <Slot
            id={`s-${k}`}
            label={k.replaceAll("_", " ")}
            t={schema.types?.limits[k]}
            value={limits[k]}
            width={52}
            onChange={(v) => setLimit(k, v)}
          />
        )}
      />
    ) : null;
  };
  const progType = (k: string): BuilderFieldType =>
    k === "after"
      ? { type: "enum", options: Object.keys(W.progression.values?.["after"] ?? {}) }
      : k === "step"
        ? { type: "int", or: ["double"] }
        : { type: "int", min: 1 };
  return (
    <>
      <Row lead="Size">
        <select
          className="ctl"
          aria-label="size by"
          value={kind}
          onChange={(e) => {
            setChosen(e.currentTarget.value);
            setSize(withKey({}, "progression", size["progression"]));
          }}
        >
          {kinds.map((k) => (
            <option key={k} value={k}>
              {W.sizes[k]?.label ?? k}
            </option>
          ))}
        </select>
        {sw && (
          <Line
            template={without(sw.sentence, "Trade")}
            control={(slot) => (
              <Slot
                id={`s-${slot}`}
                label={slot.replaceAll("_", " ")}
                t={st?.[slot]}
                value={size[slot]}
                width={72}
                onChange={(v) => setSize(withKey(size, slot, v))}
              />
            )}
          />
        )}
        <Tip id="size" open={tips.open} onToggle={tips.toggle} label="How big should it be?" />
      </Row>
      <TipText id="size" open={tips.open} />
      {hint && <p className="muted b-note">{hint}</p>}
      {hasCompound && (
        <Row lead="Compound">
          <select
            id="s-compound"
            className="ctl"
            aria-label="compound"
            value={compoundText(size["compound"])}
            onChange={(e) => setSize(withKey(size, "compound", compoundValue(e.currentTarget.value)))}
          >
            {(["true", "false"] as const).map((v) => (
              <option key={v} value={v}>
                {sw?.values?.["compound"]?.[v] ?? v}
              </option>
            ))}
          </select>
        </Row>
      )}
      {compound && <p className="muted b-note">{compound}</p>}
      <Row lead="Limits">
        {limitLine("max_open")}
        <span className="word">·</span>
        {limitLine("per_day")}
        <Tip id="lim" open={tips.open} onToggle={tips.toggle} label="Why must it state limits?" />
      </Row>
      <TipText id="lim" open={tips.open} />
      <More
        title="More options"
        id="s-more"
        items={items}
        extra={
          <div className="b-opt">
            {prog ? (
              <>
                <Line
                  template={W.progression.sentence}
                  control={(slot) => (
                    <Slot
                      id={`s-prog-${slot}`}
                      label={slot}
                      t={progType(slot)}
                      w={W.progression}
                      value={prog[slot]}
                      width={60}
                      onChange={(v) => setSize(withKey(size, "progression", withKey(prog, slot, v)))}
                    />
                  )}
                />
                <button
                  type="button"
                  className="b-x"
                  aria-label="Remove the size step"
                  onClick={() => setSize(withKey(size, "progression", undefined))}
                >
                  ×
                </button>
              </>
            ) : (
              <button
                type="button"
                className="btn btn-ghost"
                title={W.progression.about}
                onClick={() => setSize(withKey(size, "progression", {}))}
              >
                + {W.progression.label}
              </button>
            )}
          </div>
        }
      />
    </>
  );
}

// --------------------------------------------------------------------------- the form
/** The five steps with what each says now. A tick means the step was opened, and nothing more. */
function Steps({
  lines,
  labels,
  step,
  seen,
  onStep,
}: {
  lines: Record<SectionId, Seg[]>;
  labels: Record<string, BuilderBlock["state"]>;
  step: SectionId;
  seen: ReadonlySet<SectionId>;
  onStep: (id: SectionId) => void;
}) {
  return (
    <ol className="bld-steps" aria-label="Steps">
      {SECTIONS.map((s) => {
        const cur = s.id === step;
        const was = !cur && seen.has(s.id);
        const label = labels[s.blocks[0]];
        return (
          <li key={s.id} className={cur ? "is-cur" : was ? "is-seen" : undefined}>
            <button type="button" aria-current={cur ? "step" : undefined} aria-label={s.name} onClick={() => onStep(s.id)}>
              <i aria-hidden="true">{was ? "✓" : s.n}</i>
              <span>
                <b>{s.name}</b>
                <small>{plain(lines[s.id])}</small>
                {label === "changed" && <small className="is-changed">{STATE_WORDS.changed}</small>}
              </span>
            </button>
          </li>
        );
      })}
    </ol>
  );
}

export function BuilderForm({
  schema,
  spec,
  labels,
  onChange,
  step,
  onStep,
  strategy,
  setStrategy,
  preset,
  setPreset,
  payoff,
  said,
  today = null,
  closedTrades,
  groupAllocation,
}: {
  schema: BuilderSchema;
  spec: Spec;
  labels: Record<string, BuilderBlock["state"]>;
  onChange: (next: Spec) => void;
  /** The step that is open: one at a time. */
  step: SectionId;
  onStep: (next: SectionId) => void;
  strategy: Strategy | null;
  setStrategy: (s: Strategy | null) => void;
  preset: Preset | null;
  setPreset: (p: Preset | null) => void;
  payoff: Payoff;
  /** The strategy that names the legs in the steps' lines, where the form has none to edit by. */
  said?: { name: string; settings: Obj } | null;
  /** The engine's checks of this edit as it stands, for each filter's reading. */
  today?: BuilderToday | null;
  /** Closed paper trades under this name, for the note on turning compounding on. */
  closedTrades?: number | null;
  /** Its group's allocation today (`groupAllocationOf`): null offers no percent of the group's. Required,
   *  so a page that forgets it fails to compile rather than never offering the size. */
  groupAllocation: number | null;
}) {
  const tips = useTips();
  const [seen, setSeen] = useState<ReadonlySet<SectionId>>(() => new Set([step]));
  const W = schema.words;
  if (!W) return <p className="error">The automations module sends no words for the form: it is older than this page.</p>;
  // Once its legs are edited by hand the trade is no longer the strategy's, here as in the sentence.
  const named = (strategy && JSON.stringify(spec["legs"] ?? []) === strategy.legs ? strategy : said) ?? null;
  const w = automationWords(W, schema, spec, named);
  const legs = list(spec["legs"]).length;
  const trade = named
    ? (schema.strategy?.strategies[named.name]?.label ?? named.name)
    : legs === 0
      ? "No legs yet"
      : `${String(legs)} ${legs === 1 ? "leg" : "legs"}`;
  const days = dayNames(spec["weekdays"]);
  const go = (to: SectionId) => {
    setSeen(new Set([...seen, to]));
    onStep(to);
  };
  const lines: Record<SectionId, Seg[]> = {
    trade: [{ t: `${trade} on ${String(spec["symbol"] ?? "…")}, ` }, ...lower(w.expiry)],
    entry: [...w.entry, ...(days === null ? [] : [{ t: `, on ${days}` }])],
    filters: [{ t: w.filters.length === 0 ? "None" : w.filters.length === 1 ? "1 rule" : `${String(w.filters.length)} rules` }],
    exits: w.exits.length ? capital(joined(w.exits.map(lower), ", ")) : [{ t: "Held to expiry" }],
    size: [...w.size, ...(w.limits.length ? [{ t: ", " }, ...joined(w.limits, ", ")] : [])],
  };
  const props = (i: number) => {
    const s = SECTIONS[i]!;
    return { id: s.id, n: s.n, name: s.name, help: s.help, state: labels[s.blocks[0]], current: step, onStep: go };
  };
  return (
    <>
      <Steps lines={lines} labels={labels} step={step} seen={seen} onStep={go} />
      <Step
        {...props(0)}
        chips={
          strategy && (
            <WarnChip tone="plain" label="a starting point" title="A starting point">
              The strategy fills in the legs. It is not a recommendation, and every value stays yours to change.
            </WarnChip>
          )
        }
      >
        <TradeSection
          schema={schema}
          W={W}
          spec={spec}
          onChange={onChange}
          strategy={strategy}
          setStrategy={setStrategy}
          payoff={payoff}
          tips={tips}
          said={said ?? null}
        />
      </Step>
      <Step {...props(1)}>
        <EntrySection
          schema={schema}
          W={W}
          spec={spec}
          onChange={onChange}
          preset={preset}
          setPreset={setPreset}
          tips={tips}
          strategy={strategy}
        />
      </Step>
      <Step
        {...props(2)}
        chips={
          <WarnChip tone="plain" label="all must pass" title="All must pass">
            If any one says no, it does not enter that day.
          </WarnChip>
        }
      >
        <FiltersSection schema={schema} W={W} spec={spec} onChange={onChange} today={today} />
      </Step>
      <Step {...props(3)}>
        <ExitsSection schema={schema} W={W} spec={spec} onChange={onChange} kind={(payoff.data ?? payoff.last)?.entry_kind} />
      </Step>
      <Step
        {...props(4)}
        chips={
          <WarnChip tone="plain" label="fees and fills" title="Fees and fills">
            Paper fills at the middle price with the suite&apos;s slippage, and fees are the suite&apos;s own. Neither is set here, and
            P&amp;L is after both.
          </WarnChip>
        }
      >
        <SizeSection
          schema={schema}
          W={W}
          spec={spec}
          onChange={onChange}
          tips={tips}
          payoff={payoff}
          closedTrades={closedTrades}
          groupAllocation={groupAllocation}
        />
      </Step>
    </>
  );
}
