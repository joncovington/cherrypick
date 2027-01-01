import { useEffect, useState, type ReactNode } from "react";
import { Link } from "react-router-dom";
import type { AutomationReadiness, BuilderAutomation, BuilderSchema, BuilderToday, BuilderWords } from "@console/shared";
import { Card } from "../../components/DataTable";
import { Section } from "../../components/Section";
import { WarnChip } from "../../components/WarnChip";
import { builderDraft, builderToday, useAutomationsReadiness, useGroupsEdit } from "../../lib/api";
import { etToday } from "../../lib/etTime";
import { automationHref } from "../Automations/automationsModels";
import { ReadinessFor } from "../Automations/Readiness";
import { retiredNames } from "../Backtest/libraryView";
import { help, shortDay } from "../Earnings/EarningsParts";
import { StateChip, type Spec } from "./BuilderForm";
import { TodayView } from "./BuilderToday";
import { WhatItDoes } from "./WhatItDoes";
import { legLine, signedQty } from "./legWords";
import {
  capital,
  automationWords,
  dayNames,
  exitEntries,
  expirySegs,
  gateSegs,
  limitEntries,
  list,
  lower,
  obj,
  sizeSegs,
} from "./specWords";
import { plain, say, type Seg } from "./sentence";
import { usePayoff } from "./TradeShape";

/**
 * A saved automation, to read: what it does in words, money and the one graph, and beside it every rule by
 * section with the module's backtest label on each. It is never changed here, so its record stays true to its
 * rules: a change is a copy under a new name.
 */

const RULES_HELP = help("Its rules", [
  ["What these are", "Exactly what the paper loop reads, in the automations module's words."],
  ["Backtested", "The settings in that part are the ones its backtest ran."],
  ["Changed", "That part was changed since its backtest, so the result no longer describes it."],
]);

/** What a saved automation's backtest says about it as it stands now. The verdict and the labels are the
 *  module's; nothing is judged here. */
export function testedWords(
  a: Pick<BuilderAutomation, "register" | "blocks">,
  run: AutomationReadiness["run"] | undefined,
): { label: string; tone: "ok" | "warn" | "plain"; why: string } {
  if (a.register) {
    const v = a.register.verdict.replaceAll("_", " ");
    const study = `Research item ${String(a.register.item)}`;
    if (a.blocks.some((b) => b.state === "changed"))
      return { label: `${v}, then changed`, tone: "warn", why: `${study} tested it: ${v}. It was changed since, so test it again.` };
    const tone = v === "passed" ? "ok" : v === "failed" ? "warn" : "plain";
    return { label: v, tone, why: `${study} tested it: ${v}.` };
  }
  switch (run?.state) {
    case "ready":
      return { label: "run finished", tone: "plain", why: "A backtest of it as saved has finished. A run is a look, not a verdict." };
    case "study":
      return { label: "tested by a study", tone: "plain", why: "Every part is as a study backtested it." };
    case "earlier_edit":
      return { label: "older run", tone: "plain", why: "Its newest finished backtest ran an earlier version of it." };
    case "none":
      return { label: "not tested", tone: "plain", why: "No backtest of it has finished." };
    case "withheld":
      return { label: "run not shown", tone: "plain", why: "Its runs read licensed history, which is not shown here." };
    default:
      return { label: "not known", tone: "plain", why: "Its finished runs have not been read." };
  }
}

export function TestedChip({ a }: { a: BuilderAutomation }) {
  const r = useAutomationsReadiness().data?.automations[a.name];
  const t = testedWords(a, r?.run);
  return (
    <WarnChip tone={t.tone} label={t.label} title="Its backtest">
      {t.why}
    </WarnChip>
  );
}

/** Each key's own phrase for what a rule's sentence leaves out, where it is set. */
function extras(w: { more?: Record<string, string> } | undefined, o: Record<string, unknown>): string[] {
  return Object.entries(w?.more ?? {})
    .filter(([k]) => o[k] !== undefined)
    .map(([, phrase]) => plain(say(phrase, o, w as Parameters<typeof say>[2])));
}

type Row = [string, string];
const text = (segs: Seg[]) => plain(segs);

/** Every rule as rows by section, in the module's words. */
export function ruleRows(W: BuilderWords, schema: BuilderSchema, spec: Spec, structure: string | null | undefined): Record<string, Row[]> {
  const legs = list(spec["legs"]).map(obj);
  const byName = Object.fromEntries(legs.map((l) => [String(l["name"] ?? ""), l]));
  const expiry = obj(spec["expiry"]);
  const far = obj(spec["far_expiry"]);
  const entry = obj(spec["entry"]);
  const trigger = obj(entry["trigger"]);
  const signal = obj(trigger["signal"]);
  const size = obj(spec["size"]);
  const sizeKind = Object.keys(schema.sizes).find((k) => k in size) ?? "contracts";
  const limits = obj(spec["limits"]);
  const skip = obj(spec["skip_events"]);
  const when = (rule: Record<string, unknown>) =>
    [text(expirySegs(W, schema, rule)).replace(/^Expiring /, ""), ...extras(W.expiry[String(rule["kind"])], rule)].join(", ");
  const w = automationWords(W, schema, spec, null);
  const rules = Object.entries(W.signal_rules)
    .filter(([k]) => k !== "only_when" && signal[k] !== undefined)
    .map(([, r]) => text(say(r.sentence, signal, r)));
  const more = [
    ...extras(W.entry[String(entry["kind"])], entry),
    ...rules,
    ...extras(W.signals[String(signal["kind"])], signal),
    ...extras(W.trigger["at" in trigger ? "at" : "signal"], trigger),
  ].filter(Boolean);
  const progression = size["progression"] === undefined ? [] : [text(say(W.progression.sentence, obj(size["progression"]), W.progression))];
  const exits = exitEntries(W, schema, obj(spec["exit"]));
  return {
    structure: [
      ...(structure ? ([["Strategy", structure]] as Row[]) : []),
      ["Trades on", String(spec["symbol"] ?? "")],
      ["Expires", when(expiry)],
      ...(Object.keys(far).length ? ([["Far leg expires", when(far).replace(/^The far leg expires /, "")]] as Row[]) : []),
      ...legs.map((l, i): Row => [signedQty(l) < 0 ? "Sells" : "Buys", legLine(l, byName, legs[i - 1])]),
    ],
    entry: [
      ["Days", dayNames(spec["weekdays"]) ?? "Every weekday"],
      ["Enters", text(w.entry).replace(/^Enter /, "")],
      ...(more.length ? ([["Also", more.join(", ")]] as Row[]) : []),
      ["Skips", w.skip.length ? `${w.skip.join(", ")}${skip["through_expiry"] ? ", through its expiry" : ""}` : "No event"],
    ],
    gates: list(spec["gates"])
      .map(obj)
      .map((g): Row => {
        const word = W.gates[String(g["gate"])];
        return [word?.label ?? String(g["gate"]), [text(gateSegs(W, g, schema)), ...extras(word, g)].join(", ")];
      }),
    exit: exits.map(([k, segs]): Row => [
      W.exits[k]?.group ?? k,
      [text(segs), ...extras(W.exits[k], obj(obj(spec["exit"])[k]))].join(", "),
    ]),
    size: [
      [
        "Each trade",
        [text(lower(sizeSegs(W, schema, size))).replace(/^trade /, ""), ...extras(W.sizes[sizeKind], size), ...progression].join(", "),
      ],
      ...limitEntries(W, limits).map(([k, segs]): Row => [W.limits[k]?.label ?? k, text(segs)]),
    ],
  };
}

const PARTS: Array<[string, string, string]> = [
  ["structure", "Trade", ""],
  ["entry", "Entry", ""],
  ["gates", "Filters", "None: every day the entry allows is entered."],
  ["exit", "Exits", "None: it is held to expiry."],
  ["size", "Size and limits", ""],
];

export function SavedView({
  a,
  name,
  schema,
  note,
  onCopy,
}: {
  a: BuilderAutomation | null;
  name: string;
  schema: BuilderSchema;
  /** What the save that opened it did, said once. */
  note?: string | null;
  onCopy: () => void;
}) {
  const [spec, setSpec] = useState<Spec | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [code, setCode] = useState(false);
  const [today, setToday] = useState<BuilderToday | null>(null);
  const [busy, setBusy] = useState(false);
  const payoff = usePayoff(name, undefined);
  const groups = useGroupsEdit().data;
  const W = schema.words;
  useEffect(() => {
    let live = true;
    void builderDraft(name).then((r) => {
      if (!live) return;
      if (r.ok && r.automation) setSpec(r.automation);
      else setError(r.error ?? `${name} could not be read.`);
    });
    return () => {
      live = false;
    };
  }, [name]);
  const ask = async () => {
    setBusy(true);
    const r = await builderToday(name);
    setBusy(false);
    setToday(r.error ? { name, state: "not_decided", reason: r.error } : r);
  };
  const retired = retiredNames(groups).has(name);
  const group = groups?.groups.find((g) => g.name === a?.group);
  const said = a?.strategy ? { name: a.strategy.strategy, settings: a.strategy.settings } : null;
  const words = W && spec ? automationWords(W, schema, spec, said, a?.structure).paragraph : null;
  const rows = W && spec ? ruleRows(W, schema, spec, a?.structure) : null;
  const state = (b: string) => a?.blocks.find((x) => x.block === b)?.state;
  const own = Object.fromEntries(Object.entries(spec ?? {}).filter(([k]) => !["name", "register", "enabled"].includes(k)));
  return (
    <Section concept="stand" question="What does it do?" tag={null}>
      <WhatItDoes
        title={name}
        said={words}
        payoff={payoff}
        chips={
          <>
            <WarnChip
              tone={a?.enabled && !retired && group?.enabled !== false ? "ok" : "plain"}
              label={retired ? "retired" : a?.enabled ? (group?.enabled === false ? "on, group off" : "on") : "off"}
              title="Its switch"
            >
              {retired
                ? "It was retired, so it takes no new trade."
                : a?.enabled
                  ? group?.enabled === false
                    ? "Its own switch is on and its group's is off, so it does not trade on paper."
                    : "Its own switch is on, so it trades on paper from its start date."
                  : "Its own switch is off, so it does not trade on paper."}{" "}
              Switches are on the Groups tab.
            </WarnChip>
            <span className="chip">{a?.start ? `${a.start > etToday() ? "starts" : "since"} ${shortDay(a.start)}` : "no start date"}</span>
            {a && <TestedChip a={a} />}
            <ReadinessFor name={name} fold />
          </>
        }
        foot={
          <>
            <Link className="pf-more" to={automationHref(name)}>
              Its page <span aria-hidden="true">›</span>
            </Link>
            {a && !retired && (
              <Link className="pf-more" to={`/backtest/library?tab=hand-built&automation=${encodeURIComponent(name)}`}>
                Test it <span aria-hidden="true">›</span>
              </Link>
            )}
            <Link
              className="pf-more"
              to={`/automations/groups?group=${encodeURIComponent(a?.group ?? "_none")}&automation=${encodeURIComponent(name)}`}
            >
              Its group <span aria-hidden="true">›</span>
            </Link>
            <button type="button" className="pf-more" onClick={() => setCode(!code)}>
              {code ? "As words" : "As code"} <span aria-hidden="true">›</span>
            </button>
          </>
        }
      >
        {error && (
          <p className="error" role="alert">
            {error}
          </p>
        )}
        {note && (
          <p className="bld-hint" role="status">
            {note}
          </p>
        )}
        <div className="bld-act">
          <button type="button" className="btn btn-primary" disabled={spec === null} onClick={onCopy}>
            Change a copy
          </button>
          <button type="button" className="btn" disabled={busy} onClick={() => void ask()}>
            {busy ? "Reading…" : today ? "Read again" : "Would it enter now?"}
          </button>
        </div>
        {today && <TodayView t={today} />}
      </WhatItDoes>
      <Card
        title={code ? "Its rules, as code" : "Its rules"}
        collapseKey="automations-builder-rules"
        className="bld-rules"
        help={RULES_HELP}
      >
        {code ? (
          <pre className="builder-chain bld-code" tabIndex={0}>
            {JSON.stringify(own, null, 2)}
          </pre>
        ) : rows === null ? (
          <p className="bld-hint" aria-busy={error === null}>
            {error ? "Its rules could not be read." : "Reading its rules…"}
          </p>
        ) : (
          PARTS.map(([block, title, none]) => (
            <RuleSection
              key={block}
              title={title}
              none={none}
              rows={rows[block] ?? []}
              chip={state(block) && <StateChip state={state(block)!} />}
            />
          ))
        )}
      </Card>
    </Section>
  );
}

function RuleSection({ title, rows, none, chip }: { title: string; rows: Row[]; none: string; chip: ReactNode }) {
  return (
    <section className="bld-rule">
      <div className="bld-rule-head">
        <h4 className="bld-h">{title}</h4>
        {chip}
      </div>
      {rows.length === 0 ? (
        <p className="bld-hint">{none}</p>
      ) : (
        <dl>
          {rows.map(([k, v], i) => (
            <div key={`${k}-${i}`}>
              <dt>{k}</dt>
              <dd>{v ? text(capital([{ t: v }])) : "—"}</dd>
            </div>
          ))}
        </dl>
      )}
    </section>
  );
}
