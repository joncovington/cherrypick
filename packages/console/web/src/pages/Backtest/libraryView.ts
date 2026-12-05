import type { LibraryResult, LibraryRow } from "@console/shared";

/**
 * The library tab's reading of `backtest library results` (#1733), pure: each setting's facts read
 * from its automation (the structure, the days to expiry, the entry's kind, its filters, its exits),
 * the tabs, the filters and the sort. An idea shows when any of its settings matches every filter set,
 * and then shows the settings that match. Nothing here recomputes a figure: the net, the rank and the
 * random-entry answer are the backtest package's.
 */

type Obj = Record<string, unknown>;
const obj = (v: unknown): Obj => (typeof v === "object" && v !== null && !Array.isArray(v) ? (v as Obj) : {});
const list = (v: unknown): unknown[] => (Array.isArray(v) ? v : []);

/** A leg's side and direction in either spelling the module reads (`arms.py`). */
function leg(l: Obj): { right: "put" | "call" | null; sold: boolean; far: boolean } {
  const side = l["side"];
  const right = side === "put" || l["right"] === "P" ? "put" : side === "call" || l["right"] === "C" ? "call" : null;
  const sold = l["action"] === "STO" || (typeof side === "number" && side < 0);
  return { right, sold, far: l["expiry"] === "far" };
}

/** The structure in a few words, read from the legs alone; "N legs" where it is none of the named ones. */
export function structureOf(automation: Obj | null): string {
  if (automation === null) return "—";
  const legs = list(automation["legs"]).map((l) => leg(obj(l)));
  const puts = legs.filter((l) => l.right === "put");
  const calls = legs.filter((l) => l.right === "call");
  const sold = legs.filter((l) => l.sold).length;
  if (legs.some((l) => l.far)) {
    if (puts.length > 0 && calls.length > 0) return "double calendar";
    return legs.length === 2 ? "calendar" : `${legs.length}-leg calendar`;
  }
  if (legs.length === 1) return `${legs[0]!.sold ? "short" : "long"} ${legs[0]!.right ?? "option"}`;
  if (legs.length === 2 && (puts.length === 2 || calls.length === 2) && sold === 1) return `${puts.length === 2 ? "put" : "call"} spread`;
  if (legs.length === 2 && puts.length === 1 && calls.length === 1)
    return sold === 2 ? "short strangle" : sold === 0 ? "long strangle" : "risk reversal";
  if (legs.length === 4 && puts.length === 2 && calls.length === 2 && sold === 2) return "iron condor";
  if (legs.length === 3 && (puts.length === 3 || calls.length === 3)) return "butterfly";
  return `${legs.length} legs`;
}

/** The kinds of entry the filter offers, from the entry rule. */
export const SIGNAL_KINDS = ["crosses", "range", "gap", "candle pattern", "opening range", "another signal", "enters at a time"] as const;
export type SignalKind = (typeof SIGNAL_KINDS)[number];

export function signalKindOf(automation: Obj | null): SignalKind | null {
  if (automation === null) return null;
  const entry = obj(automation["entry"]);
  if (entry["kind"] === "time") return "enters at a time";
  if (entry["kind"] === "orb") return "opening range";
  const trigger = obj(entry["trigger"]);
  if (!("signal" in trigger)) return "enters at a time";
  const kind = obj(trigger["signal"])["kind"];
  if (kind === "cross") return "crosses";
  if (kind === "range") return "range";
  if (kind === "gap" || kind === "gap_fill") return "gap";
  if (kind === "candle") return "candle pattern";
  if (kind === "opening_range") return "opening range";
  return "another signal";
}

/** How many `only_when` filters the entry waits on. */
export function filterCountOf(automation: Obj | null): number {
  const signal = obj(obj(obj(obj(automation ?? {})["entry"])["trigger"])["signal"]);
  return list(signal["only_when"]).length;
}

/** The exit keys that close a trade before expiry on its P&L or a signal: a stop or a target. */
const STOPS_AND_TARGETS = [
  "profit_target_pct",
  "stop_credit_multiple",
  "stop_debit_pct",
  "profit_debit_pct",
  "stop_dollars",
  "profit_dollars",
  "trailing_stop",
  "touch",
  "signal",
];

export function hasStopOrTarget(automation: Obj | null): boolean {
  const exit = obj(obj(automation ?? {})["exit"]);
  return STOPS_AND_TARGETS.some((k) => k in exit);
}

/** The days to expiry the expiry rule reaches: [fewest, most], null where it does not say. */
export function daysOf(automation: Obj | null): [number, number] | null {
  const rule = obj(obj(automation ?? {})["expiry"]);
  const days = rule["days"];
  if (typeof days === "number") return rule["kind"] === "at_least" ? [days, Infinity] : [days, days];
  const lo = rule["min"];
  const hi = rule["max"];
  return typeof lo === "number" && typeof hi === "number" ? [lo, hi] : null;
}

export type RandomAnswer = "yes" | "no" | "too few" | "not run" | "fixed time";

/** A setting's random-entry answer: the placebo's, "not run" for a signal entry's setting it did not
 *  replay, and "fixed time" where the entry waits on no signal (a fixed time is its own placebo). */
export function randomOf(r: LibraryResult, row: LibraryRow): RandomAnswer {
  if (row.placebo !== null) return row.placebo.answer;
  return r.signal === false ? "fixed time" : "not run";
}

// ---------------------------------------------------------------------------------- tabs
export type LibraryTab = "worth" | "declared" | "out";

/** Whether an idea is on a tab. Worth a look: a setting passed that is not declared yet; declared: a
 *  setting is; screened out: none passed. An idea with a declared setting and another still to look at
 *  is on both of the first two. */
export function onTab(r: LibraryResult, tab: LibraryTab): boolean {
  if (tab === "declared") return r.declared.length > 0;
  if (tab === "out") return !r.rows.some((row) => row.passes);
  return r.rows.some((row) => row.passes && !r.declared.includes(row.id));
}

export function tabCounts(results: LibraryResult[]): Record<LibraryTab, number> {
  const count = (tab: LibraryTab) => results.filter((r) => onTab(r, tab)).length;
  return { worth: count("worth"), declared: count("declared"), out: count("out") };
}

// ---------------------------------------------------------------------------------- filters
export interface LibraryFilters {
  symbol: string | null;
  daysMin: number | null;
  daysMax: number | null;
  structure: string | null;
  signal: SignalKind | null;
  tradesMin: number | null;
  exits: "stop or target" | "held to expiry" | null;
  filters: "none" | "1" | "2 or more" | null;
  random: RandomAnswer | null;
}

export const NO_FILTERS: LibraryFilters = {
  symbol: null,
  daysMin: null,
  daysMax: null,
  structure: null,
  signal: null,
  tradesMin: null,
  exits: null,
  filters: null,
  random: null,
};

export type LibrarySort = "rank" | "net" | "trades" | "newest";

/** Whether one setting meets every filter set. A setting whose automation could not be read meets only
 *  the filters that read no automation (symbol, trades, the random-entry answer). */
export function rowMatches(r: LibraryResult, row: LibraryRow, f: LibraryFilters): boolean {
  const a = row.automation;
  if (f.symbol !== null && r.symbol !== f.symbol) return false;
  if (f.tradesMin !== null && row.trades < f.tradesMin) return false;
  if (f.random !== null && randomOf(r, row) !== f.random) return false;
  const needsAutomation =
    f.daysMin !== null || f.daysMax !== null || f.structure !== null || f.signal !== null || f.exits !== null || f.filters !== null;
  if (!needsAutomation) return true;
  if (a === null) return false;
  if (f.daysMin !== null || f.daysMax !== null) {
    const d = daysOf(a);
    if (d === null) return false;
    if (f.daysMin !== null && d[1] < f.daysMin) return false;
    if (f.daysMax !== null && d[0] > f.daysMax) return false;
  }
  if (f.structure !== null && structureOf(a) !== f.structure) return false;
  if (f.signal !== null && signalKindOf(a) !== f.signal) return false;
  if (f.exits !== null && hasStopOrTarget(a) !== (f.exits === "stop or target")) return false;
  if (f.filters !== null) {
    const n = filterCountOf(a);
    if (f.filters === "none" ? n !== 0 : f.filters === "1" ? n !== 1 : n < 2) return false;
  }
  return true;
}

export function filtersSet(f: LibraryFilters): number {
  return Object.values(f).filter((v) => v !== null).length;
}

export interface ShownIdea {
  result: LibraryResult;
  /** The settings that match, the candidate as published first. */
  rows: LibraryRow[];
}

const rankOf = (row: LibraryRow): number => row.rank.dsr ?? -Infinity;
const bestBy = (rows: LibraryRow[], by: (row: LibraryRow) => number): number => Math.max(...rows.map(by));

/** The ideas on one tab that match the filters, each with its matching settings, sorted. */
export function shownIdeas(results: LibraryResult[], tab: LibraryTab, f: LibraryFilters, sort: LibrarySort): ShownIdea[] {
  const shown = results
    .filter((r) => onTab(r, tab))
    .map((r) => ({ result: r, rows: r.rows.filter((row) => rowMatches(r, row, f)) }))
    .filter((idea) => idea.rows.length > 0)
    .map((idea) => ({
      ...idea,
      rows: [...idea.rows].sort((a, b) => (a.id === "base" ? -1 : b.id === "base" ? 1 : rankOf(b) - rankOf(a))),
    }));
  const key: Record<LibrarySort, (i: ShownIdea) => number | string> = {
    rank: (i) => bestBy(i.rows, rankOf),
    net: (i) => bestBy(i.rows, (row) => row.net),
    trades: (i) => bestBy(i.rows, (row) => row.trades),
    newest: (i) => i.result.generated_at ?? "",
  };
  return shown.sort((a, b) => {
    const x = key[sort](a);
    const y = key[sort](b);
    return x === y ? a.result.name.localeCompare(b.result.name) : x < y ? 1 : -1;
  });
}

/** "2nd of 61 ranked": a ranked point's place among every ranked point in the library. */
export function placeOf(ranking: { result: string; point: string }[], result: string, point: string): string | null {
  const i = ranking.findIndex((p) => p.result === result && p.point === point);
  if (i < 0) return null;
  const n = i + 1;
  const suffix = n % 100 >= 11 && n % 100 <= 13 ? "th" : (["th", "st", "nd", "rd"][n % 10] ?? "th");
  return `${n}${suffix} of ${ranking.length} ranked`;
}
