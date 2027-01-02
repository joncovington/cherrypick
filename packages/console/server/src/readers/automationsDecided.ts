/**
 * The automations' decisions tab. What each automation decided on each session, and the few words it is counted by,
 * are the module's (`python -m cherrypick.automations.cli decided`, `decided-one` and `decided-rule`; `decided.py`).
 * This file narrows them to a range, an automation and a symbol, and counts.
 */
import type {
  AutomationDecidedCell,
  AutomationDecidedKind,
  AutomationDecidedOne,
  AutomationDecidedReason,
  AutomationDecidedRow,
  AutomationDecidedRule,
  AutomationDecisionKind,
  AutomationEnded,
  AutomationsDecided,
} from "@console/shared";
import { AsyncMemo, keepGood } from "../services/asyncMemo.js";
import { spawnModuleCliAsync, type SpawnedJson } from "../services/moduleCli.js";
import { camelize } from "./automationsDay.js";
import { inRange, type DateRange } from "./dateRange.js";
import { str } from "./db.js";
import { etParts, r2 } from "./earningsCommon.js";

const UNAVAILABLE = "the decisions could not be read — the automations package must be installed (pip install -e packages/automations)";
const TTL_MS = 30_000;

type Caller = (argv: string[]) => SpawnedJson | Promise<SpawnedJson>;
const spawnCli: Caller = (argv) => spawnModuleCliAsync(["-m", "cherrypick.automations.cli", ...argv], UNAVAILABLE);
let caller: Caller = spawnCli;
const memo = new AsyncMemo<SpawnedJson>();

/** Swap the subprocess out in tests. Pass nothing to restore the real one. */
export function setAutomationsDecidedCaller(fn?: Caller): void {
  caller = fn ?? spawnCli;
  memo.clear();
}

/** The module's answer with its keys in camelCase, or why there is none. */
async function ask(argv: string[], now: number): Promise<{ doc: Record<string, unknown>; error: null } | { doc: null; error: string }> {
  const res = await keepGood(memo, argv.join(" "), TTL_MS, now, () => caller(argv));
  if (!res.ok || res.json === null) return { doc: null, error: (res.ok ? null : res.error) ?? "the module gave nothing" };
  if (res.json["ok"] !== true) return { doc: null, error: str(res.json["error"]) ?? "the read failed" };
  return { doc: camelize(res.json) as Record<string, unknown>, error: null };
}

/** `cli decided`, as the module gives it. */
interface Everything {
  absent?: boolean;
  today: string;
  automations: Array<{ name: string; symbol: string; structure: string | null; on: boolean; opens: number | null }>;
  decisions: Array<{
    name: string;
    symbol: string;
    session: string;
    kind: AutomationDecisionKind;
    out: string | null;
    brief: string | null;
    minute: number | null;
    tries: number;
  }>;
  ended: AutomationEnded[];
  rolled: Array<{ name: string; symbol: string; session: string }>;
  unrecorded: string[];
}

export interface AutomationsDecidedQuery {
  range: DateRange;
  automation: string | null;
  symbol: string | null;
}

const sorted = (values: Iterable<string>) => [...new Set(values)].sort();
const none = (): Record<AutomationDecidedKind, number> => ({ entered: 0, full: 0, rule: 0, unplaced: 0, no_data: 0 });

function nothing(error: string | null, now: number): AutomationsDecided {
  return {
    ok: error === null,
    error,
    absent: false,
    today: etParts(now).date,
    options: { automations: [], symbols: [] },
    sessions: [],
    unrecorded: [],
    decided: 0,
    counts: none(),
    pending: 0,
    automations: 0,
    sessionsDecided: 0,
    sessionsEntered: 0,
    rolledInto: 0,
    trades: 0,
    reasons: [],
    rows: [],
    ends: [],
  };
}

export async function readAutomationsDecided(q: AutomationsDecidedQuery, now: number = Date.now()): Promise<AutomationsDecided> {
  const { doc, error } = await ask(["decided"], now);
  if (doc === null) return nothing(error, now);
  if (doc["absent"] === true) return { ...nothing(null, now), absent: true };
  return narrow(doc as unknown as Everything, q);
}

/** The decisions of a range, an automation and a symbol, and what they add up to. */
function narrow(all: Everything, q: AutomationsDecidedQuery): AutomationsDecided {
  const dated = <T extends { session: string }>(xs: T[]) => xs.filter((x) => inRange(x.session, q.range));
  const [decisions, ended, rolled] = [dated(all.decisions), dated(all.ended), dated(all.rolled)];
  const everything = [...decisions, ...ended, ...rolled];
  const asked = <T extends { name: string; symbol: string }>(xs: T[]) =>
    xs.filter((x) => (q.automation === null || x.name === q.automation) && (q.symbol === null || x.symbol === q.symbol));
  const here = { decisions: asked(decisions), ended: asked(ended), rolled: asked(rolled) };
  const made = here.decisions.filter((d): d is typeof d & { kind: AutomationDecidedKind } => d.kind !== "pending");

  const counts = none();
  const reasons = new Map<string, AutomationDecidedReason>();
  for (const d of made) {
    counts[d.kind] += 1;
    if (d.out === null) continue;
    const at = reasons.get(`${d.kind} ${d.out}`) ?? { out: d.out, kind: d.kind, count: 0, names: [] };
    at.count += 1;
    if (!at.names.includes(d.name)) at.names.push(d.name);
    reasons.set(`${d.kind} ${d.out}`, at);
  }

  const ends = sorted(here.ended.map((e) => e.session)).map((session) => {
    const trades = here.ended.filter((e) => e.session === session);
    const nets = trades.flatMap((e) => (e.net === null ? [] : [e.net]));
    return { session, trades, noNet: trades.length - nets.length, net: nets.length === 0 ? null : r2(nets.reduce((a, b) => a + b, 0)) };
  });

  const sessions = sorted(everything.map((x) => x.session));
  return {
    ok: true,
    error: null,
    absent: false,
    today: all.today,
    options: { automations: sorted(everything.map((x) => x.name)), symbols: sorted(everything.map((x) => x.symbol)) },
    sessions,
    unrecorded: all.unrecorded.filter((s) => made.some((d) => d.session === s)),
    decided: made.length,
    counts,
    pending: here.decisions.length - made.length,
    automations: new Set(made.map((d) => d.name)).size,
    sessionsDecided: new Set(made.map((d) => d.session)).size,
    sessionsEntered: new Set(made.filter((d) => d.kind === "entered").map((d) => d.session)).size,
    rolledInto: here.rolled.length,
    trades: here.ended.length,
    reasons: [...reasons.values()].sort((a, b) => b.count - a.count || a.out.localeCompare(b.out)),
    rows: rowsOf(all, here),
    ends,
  };
}

/** One row per automation with anything in the range: the ones switched on first, by when they decide. */
function rowsOf(all: Everything, here: { decisions: Everything["decisions"]; ended: AutomationEnded[]; rolled: Everything["rolled"] }) {
  const has = new Set([...here.decisions, ...here.ended, ...here.rolled].map((x) => x.name));
  return all.automations
    .filter((a) => has.has(a.name))
    .sort((a, b) => Number(b.on) - Number(a.on) || (a.opens ?? 9999) - (b.opens ?? 9999) || a.name.localeCompare(b.name))
    .map(({ opens: _, ...a }): AutomationDecidedRow => {
      const mine = here.decisions.filter((d) => d.name === a.name);
      const over = here.ended.filter((e) => e.name === a.name);
      const cells = sorted([...mine, ...over].map((x) => x.session)).map((session): AutomationDecidedCell => {
        const d = mine.find((x) => x.session === session);
        const done = over.filter((e) => e.session === session);
        return {
          session,
          kind: d?.kind ?? null,
          out: d?.out ?? null,
          brief: d?.brief ?? null,
          minute: d?.minute ?? null,
          tries: d?.tries ?? 0,
          ended: done.length,
          rolled: done.filter((e) => e.reason === "roll").length,
        };
      });
      const made = mine.filter((d) => d.kind !== "pending");
      return { ...a, decided: made.length, entered: made.filter((d) => d.kind === "entered").length, cells };
    });
}

/* --- one decision opened -------------------------------------------------------------------- */

export async function readAutomationDecidedOne(name: string, session: string, now: number = Date.now()): Promise<AutomationDecidedOne> {
  const blank: AutomationDecidedOne = {
    ok: true,
    error: null,
    name,
    session,
    kind: "not_due",
    out: null,
    words: null,
    recorded: false,
    window: null,
    maxOpen: null,
    turnedOn: null,
    tries: [],
    rules: [],
    later: false,
    opened: null,
    times: {},
  };
  const { doc, error } = await ask(["decided-one", "--name", name, "--date", session], now);
  if (doc === null) return { ...blank, ok: false, error };
  return { ...blank, ...(doc as Partial<AutomationDecidedOne>) };
}

export async function readAutomationDecidedRule(
  name: string,
  session: string,
  range: DateRange,
  now: number = Date.now(),
): Promise<AutomationDecidedRule> {
  const blank: AutomationDecidedRule = {
    ok: true,
    error: null,
    found: false,
    label: "",
    needs: null,
    bounds: [],
    scale: null,
    points: [],
    due: 0,
    leftOut: 0,
    reached: 0,
    passed: 0,
    closest: null,
    changed: false,
  };
  const within = [...(range.from === null ? [] : ["--from", range.from]), ...(range.to === null ? [] : ["--to", range.to])];
  const { doc, error } = await ask(["decided-rule", "--name", name, "--date", session, ...within], now);
  if (doc === null) return { ...blank, ok: false, error };
  const { name: _n, session: _s, ...got } = doc;
  return { ...blank, ...(got as Partial<AutomationDecidedRule>) };
}
