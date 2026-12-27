/**
 * MEIC's report tab: the condors of one scope sorted by their net, what the worst of them shared, and the
 * same condors split by what they were entered into. The rows are the performance tab's own
 * (`meicRecord.rowsKept`), so the two pages cannot read a filter differently.
 */
import fs from "node:fs";
import path from "node:path";
import {
  meicSetApartGroup,
  type MeicGroup,
  type MeicReport,
  type MeicReportRules,
  type MeicReportStudies,
  type MeicReportTrend,
  type MeicSplit,
  type MeicSplitKey,
  type TradingMode,
} from "@console/shared";
import type { ConsoleConfig } from "../config.js";
import { readStudies } from "../services/studiesBridge.js";
import { retiredSince, standingsFor } from "./armStatus.js";
import { memoReadOnlyDb } from "./db.js";
import { MEIC_ENDINGS, type MeicScopeFilter } from "./meic.js";
import { TRENDS, changesFor, cutOf, inPool, ledgerOf, picked, rowsKept, trendRead, type CondorRow } from "./meicRecord.js";
import { readTradeReport } from "./tradeReport.js";

const round2 = (v: number) => Math.round(v * 100) / 100;
const sum = (vs: readonly number[]) => vs.reduce((t, v) => t + v, 0);

/** `core.tradereport.MIN_TRADES`: under it the nightly report withholds its groups too. */
export const MIN_CONDORS = 50;
const LARGEST = 8;
const CURVE_POINTS = 240;

/** `core.volindex.MEIC_BANDS`, the bands MEIC's own delta target steps by; `meic-report.test.ts` holds the two together. */
export const VIX_BANDS: ReadonlyArray<readonly [name: string, top: number]> = [
  ["low", 18],
  ["elevated", 25],
  ["high", 35],
  ["crisis", Number.POSITIVE_INFINITY],
];

const NONE = "none";
/** The bucket a reading falls in: below the first edge it does not reach, as `core.tradereport` reads them. */
const under = (edges: readonly number[]) => (v: number | null) => (v === null ? NONE : String(edges.find((e) => v < e) ?? "over"));
const IV_EDGES = [0.25, 0.5, 0.75];
const DELTA_EDGES = [0.05, 0.1, 0.15, 0.2];

interface SplitRule {
  key: MeicSplitKey;
  after: boolean;
  of: (r: CondorRow) => string;
  /** The groups' order; a split without one is in number order. */
  order?: readonly string[];
}

const RULES: SplitRule[] = [
  { key: "entry", after: false, of: (r) => (r.hour === null ? NONE : String(r.hour)) },
  { key: "gamma", after: false, of: (r) => r.gamma ?? NONE, order: ["positive", "negative"] },
  { key: "iv", after: false, of: (r) => under(IV_EDGES)(r.ivPct), order: [...IV_EDGES.map(String), "over"] },
  { key: "delta", after: false, of: (r) => under(DELTA_EDGES)(r.delta), order: [...DELTA_EDGES.map(String), "over"] },
  { key: "width", after: false, of: (r) => (r.width === null ? NONE : String(r.width)) },
  { key: "ending", after: true, of: (r) => r.ending ?? NONE, order: MEIC_ENDINGS },
];

/** The worst tenth, at least one: empty while a condor has no net and so no place in the order. */
function sortedOf(rows: readonly CondorRow[]): Array<CondorRow & { net: number }> {
  const known = rows.flatMap((r) => (r.net === null ? [] : [{ ...r, net: r.net }]));
  return known.length < rows.length ? [] : known.sort((a, b) => a.net - b.net || a.id.localeCompare(b.id));
}
const worstOf = <T>(sorted: readonly T[]): T[] => sorted.slice(0, sorted.length === 0 ? 0 : Math.max(1, Math.floor(sorted.length / 10)));

export function splitBy(rows: readonly CondorRow[], { key, after, of, order }: SplitRule): MeicSplit {
  const worst = new Set(worstOf(sortedOf(rows)).map((r) => r.id));
  const by = new Map<string, CondorRow[]>();
  for (const r of rows) {
    const k = of(r);
    const list = by.get(k);
    if (list === undefined) by.set(k, [r]);
    else list.push(r);
  }
  // What was never recorded comes last.
  const place = (k: string) => (k === NONE ? Number.POSITIVE_INFINITY : order === undefined ? Number(k) : order.indexOf(k));
  const groups: MeicGroup[] = [...by]
    .sort(([a], [b]) => place(a) - place(b))
    .map(([k, some]) => ({ key: k, ...cutOf(some), inWorst: some.filter((r) => worst.has(r.id)).length }));
  return { key, after, error: null, groups };
}

const vixFile = (config: ConsoleConfig) => path.join(config.paths.cherrypick, "data", "market-files", "cboe", "VIX.csv");
let vixKept: { stamp: string; days: Array<[day: string, close: number]> } | null = null;

/** VIX's daily closes, oldest first, from the file `core.volindex` reads; null where there is none. */
function vixCloses(config: ConsoleConfig): { stamp: string; days: Array<[day: string, close: number]> } | null {
  const file = vixFile(config);
  try {
    const st = fs.statSync(file);
    const stamp = `${file}:${String(st.mtimeMs)}:${String(st.size)}`;
    if (vixKept?.stamp === stamp) return vixKept;
    const [head, ...lines] = fs.readFileSync(file, "utf-8").split(/\r?\n/);
    const cols = (head ?? "").replace(/^\uFEFF/, "").split(",");
    const [d, c] = [cols.indexOf("DATE"), cols.indexOf("CLOSE")];
    const days = lines.flatMap((line): Array<[string, number]> => {
      const cells = line.split(",");
      const on = /^(\d{2})\/(\d{2})\/(\d{4})$/.exec((cells[d] ?? "").trim());
      const close = Number.parseFloat(cells[c] ?? "");
      return on === null || !Number.isFinite(close) ? [] : [[`${on[3]!}-${on[1]!}-${on[2]!}`, close]];
    });
    if (days.length === 0) return null;
    vixKept = { stamp, days: days.sort(([a], [b]) => a.localeCompare(b)) };
    return vixKept;
  } catch {
    return null;
  }
}

/** The band of the last close before each session: what was known when it opened. */
function vixRule(days: ReadonlyArray<readonly [string, number]>): SplitRule {
  const seen = new Map<string, string>();
  const bandOf = (session: string) => {
    const before = days.filter(([day]) => day < session);
    const last = before[before.length - 1]?.[1];
    return last === undefined ? NONE : VIX_BANDS.find(([, top]) => last <= top)![0];
  };
  return {
    key: "vix",
    after: false,
    order: VIX_BANDS.map(([name]) => name),
    of: (r) => {
      const hit = seen.get(r.day) ?? bandOf(r.day);
      seen.set(r.day, hit);
      return hit;
    },
  };
}

/** A few hundred places along the order, with both ends and where the losses stop among them. */
function curveOf(nets: readonly number[], losses: number): Array<[number, number]> {
  const n = nets.length;
  const step = Math.max(1, (n - 1) / (CURVE_POINTS - 1));
  const at = new Set([n - 1, Math.min(losses, n - 1)]);
  for (let i = 0; i < n; i += step) at.add(Math.round(i));
  return [...at].sort((a, b) => a - b).map((i) => [i, nets[i]!]);
}

function sortedPart(rows: readonly CondorRow[]): MeicReport["own"]["sorted"] {
  const s = sortedOf(rows);
  if (s.length === 0) return null;
  const nets = s.map((r) => r.net);
  const losers = s.filter((r) => r.net <= 0);
  const lost = sum(losers.map((r) => r.net));
  const share = (v: number) => (lost < 0 ? v / lost : null);
  const worst = worstOf(s);
  const inWorst = sum(worst.map((r) => r.net));
  return {
    won: { condors: s.length - losers.length, net: round2(sum(nets) - lost) },
    lost: { condors: losers.length, net: round2(lost) },
    topThree: share(sum(losers.slice(0, 3).map((r) => r.net))),
    capped: losers.some((r) => r.credit === null) ? null : round2(sum(nets) - lost + sum(losers.map((r) => Math.max(r.net, -r.credit!)))),
    worst: {
      condors: worst.length,
      net: round2(inWorst),
      // Of the losses alone: a scope that rarely loses has winners in its worst tenth.
      share: share(sum(worst.filter((r) => r.net <= 0).map((r) => r.net))),
      sessions: new Set(worst.map((r) => r.day)).size,
    },
    curve: curveOf(nets, losers.length),
    largest: losers.slice(0, LARGEST).map((r) => ({
      id: r.id,
      arm: r.arm,
      symbol: r.symbol,
      day: r.day,
      entryTime: r.entryTime,
      ending: r.ending,
      net: round2(r.net),
      timesCredit: r.credit === null || r.credit <= 0 ? null : -r.net / r.credit,
    })),
  };
}

type Read = Omit<MeicReport, "mode" | "arms"> & { arms: Array<Omit<MeicReport["arms"][number], "retired">> };

export async function readMeicReport(config: ConsoleConfig, mode: TradingMode, scope: MeicScopeFilter): Promise<MeicReport> {
  const dbPath = ledgerOf(config, mode);
  const vix = vixCloses(config);
  const empty: Read = {
    arms: [],
    pooled: 0,
    needed: MIN_CONDORS,
    own: { ...cutOf([]), first: null, last: null, changes: [], sorted: null },
    splits: [],
  };
  const key = `meic-report:${dbPath}:${vix?.stamp ?? ""}:${JSON.stringify([scope.symbol, scope.profile, scope.era])}`;
  const read = memoReadOnlyDb<Read>(dbPath, key, empty, (db) => {
    const all = rowsKept(config, mode, scope);
    const own = picked(all, scope);
    // Live is read one arm at a time and never set beside another.
    const listed = mode === "live" ? own : all;
    const counts = new Map<string, number>();
    for (const r of listed) counts.set(r.arm, (counts.get(r.arm) ?? 0) + 1);
    const days = own.map((r) => r.day).sort((a, b) => a.localeCompare(b));
    const [first, last] = [days[0], days[days.length - 1]];
    const [entry, ...rest] = RULES.map((rule) => splitBy(own, rule));
    const byVix: MeicSplit =
      vix === null ? { key: "vix", after: false, error: "no file of VIX closes here", groups: [] } : splitBy(own, vixRule(vix.days));
    return {
      arms: [...counts].map(([arm, condors]) => ({ arm, group: meicSetApartGroup(arm), condors })),
      pooled: listed.filter(inPool).length,
      needed: MIN_CONDORS,
      own: {
        ...cutOf(own),
        first: first ?? null,
        last: last ?? null,
        changes: changesFor(db, scope.profile, first, last),
        sorted: sortedPart(own),
      },
      splits: own.length < MIN_CONDORS ? [] : [entry!, byVix, ...rest],
    };
  });
  // Outside the memo, which only the ledger moves: the config says which arms still trade.
  const standing = await standingsFor(
    config,
    "meic",
    read.arms.map((a) => a.arm),
    retiredSince(config, "meic"),
  );
  return {
    ...read,
    mode,
    arms: read.arms
      .map((a) => ({ ...a, retired: a.group === null && (standing.get(a.arm)?.kind ?? "trading") !== "trading" }))
      .sort((a, b) => b.condors - a.condors || a.arm.localeCompare(b.arm)),
  };
}

export async function readMeicReportTrend(config: ConsoleConfig, mode: TradingMode, scope: MeicScopeFilter): Promise<MeicReportTrend> {
  const rows = picked(rowsKept(config, mode, scope), scope);
  const trend = await trendRead(config, mode);
  const rule: SplitRule = { key: "trend", after: false, of: trend.of, order: TRENDS };
  return { mode, split: trend.error === null ? splitBy(rows, rule) : { key: "trend", after: false, error: trend.error, groups: [] } };
}

/** The studies that tried a rule on the reading a split is made of. Their verdicts are the register's, read
 *  when asked, so none is written here. A split no study tried is absent. */
export const STUDIED: Partial<Record<MeicSplitKey, readonly number[]>> = {
  entry: [24],
  iv: [169],
  delta: [23],
  width: [43, 50, 173],
};

export async function readMeicReportStudies(resultsOn: boolean): Promise<MeicReportStudies> {
  const board = await readStudies(resultsOn);
  if (!board.ok || board.data === null) return { error: board.error ?? "the register could not be read", studies: [] };
  const { rows } = board.data;
  return {
    error: null,
    studies: (Object.entries(STUDIED) as Array<[MeicSplitKey, readonly number[]]>).flatMap(([split, ids]) =>
      rows.filter((r) => ids.includes(r.id)).map(({ id, title, status }) => ({ split, id, title, status })),
    ),
  };
}

export function readMeicReportRules(config: ConsoleConfig, mode: TradingMode): MeicReportRules {
  const { report, reason } = readTradeReport(config, mode);
  return {
    mode,
    rules: report?.rules ?? [],
    fills: report?.fill_and_cost.text ?? [],
    caveat: report?.fill_and_cost.caveat ?? null,
    reason,
  };
}
