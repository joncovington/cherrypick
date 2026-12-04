import type { AttributionMoney, AttributionStep } from "@console/shared";
import { etMinuteOfDay, parseSuiteTs } from "./etTime";

/**
 * The pure parts of the Greek attribution view (components/attribution/): money in the suite's
 * signed layout, the ladder's rows, a trade's steps summed into quarter hours and into cumulative
 * lines. Core rounds every figure to the cent so a row adds up; every sum here is of those cents,
 * done in whole cents, so a window's row and the trade's row cannot differ by a float.
 */

export type FactorKey = "theta" | "vega" | "delta" | "gamma" | "vannaCharm" | "residual";

/** The ladder's six rows in the order the split is read, with what each one means. */
export const FACTORS: ReadonlyArray<{ key: FactorKey; label: string; note: string; colour: string }> = [
  { key: "theta", label: "theta", note: "time passing", colour: "var(--accent)" },
  { key: "vega", label: "vega", note: "implied vol moving", colour: "var(--amber-line)" },
  { key: "delta", label: "delta", note: "the spot move, first order", colour: "var(--pos)" },
  { key: "gamma", label: "gamma", note: "its curvature", colour: "var(--chart-orange)" },
  { key: "vannaCharm", label: "vanna + charm", note: "time and vol changing the spot move's value", colour: "var(--chart-special)" },
  { key: "residual", label: "residual", note: "model error plus rounding", colour: "var(--text-muted)" },
];

/** Whole cents, so sums of cents are exact. */
export const cents = (v: number): number => Math.round(v * 100);

/** A signed cash figure in whole dollars with thousands grouped: `+$1,234.56`, `-$7.00`, `$0.00`. */
export function fmtCashGrouped(v: number | null): string {
  if (v === null) return "n/r";
  if (v === 0) return "$0.00";
  const body = Math.abs(v).toLocaleString("en-US", { minimumFractionDigits: 2, maximumFractionDigits: 2 });
  return `${v > 0 ? "+" : "-"}$${body}`;
}

/** A cost the ledger records positive (fees, settlement), as the signed cash flow it is: `-$8.33`. */
export const asCost = (v: number | null): number | null => (v === null ? null : v === 0 ? 0 : -v);

export const toneOf = (v: number | null): string => (v === null || v === 0 ? "" : v > 0 ? "pnl-pos" : "pnl-neg");

/** A total over `trades`, per trade, to the cent. Null with no trade: never a division by zero. */
export function perTrade(total: number | null, trades: number): number | null {
  return total === null || trades <= 0 ? null : Math.round((total / trades) * 100) / 100;
}

/** `n` of `of` as a whole percent; `<1%` where it is some but under one, never a rounded-down zero. */
export function pct(n: number, of: number): string {
  const share = (100 * n) / of;
  return share > 0 && share < 1 ? "<1%" : `${String(Math.round(share))}%`;
}

/** The marked path's six rows added in cents: factors plus residual. */
/** Tile tone for a signed figure: none for null or zero. */
export const tileTone = (v: number | null): "pos" | "neg" | undefined => (v === null || v === 0 ? undefined : v > 0 ? "pos" : "neg");

export function factorsSum(m: Pick<AttributionMoney, FactorKey>): number {
  return FACTORS.reduce((a, f) => a + cents(m[f.key]), 0) / 100;
}

/** The identities a row of the ladder rests on, each true to the cent: factors + residual = marked,
 *  marked + off the path = gross, gross - fees - settlement = net. A settlement the ledger does not
 *  record is not subtracted (the fee total holds it). Null where a figure is not recorded. */
export function ladderAddsUp(m: AttributionMoney): { marked: boolean; gross: boolean; net: boolean | null } {
  const net =
    m.fees === null || m.net === null ? null : cents(m.gross) - cents(m.fees) - cents(m.settlement ?? 0) === cents(m.net);
  return {
    marked: cents(factorsSum(m)) === cents(m.marked),
    gross: cents(m.marked) + cents(m.unmarked) === cents(m.gross),
    net,
  };
}

/** The `HH:MM:SS` of an ISO stamp in ET. */
export function clockOf(ts: string | null): string {
  const min = etMinuteOfDay(ts);
  if (min === null) return "—";
  const total = Math.round(min * 60);
  const pad = (n: number) => String(n).padStart(2, "0");
  return `${pad(Math.floor(total / 3600))}:${pad(Math.floor((total % 3600) / 60))}:${pad(total % 60)}`;
}

export const hhmm = (ts: string | null): string => clockOf(ts).slice(0, 5);

/** A span of minutes in words: `9 minutes`, `6 hours 14 minutes`. */
export function durationWords(minutes: number): string {
  const m = Math.max(0, Math.round(minutes));
  const h = Math.floor(m / 60);
  const r = m % 60;
  const plural = (n: number, w: string) => `${String(n)} ${w}${n === 1 ? "" : "s"}`;
  if (h === 0) return plural(r, "minute");
  return r === 0 ? plural(h, "hour") : `${plural(h, "hour")} ${plural(r, "minute")}`;
}

const minutesBetween = (a: string, b: string): number | null => {
  const x = parseSuiteTs(a);
  const y = parseSuiteTs(b);
  return x === null || y === null ? null : (y - x) / 60_000;
};

/** What the recorded quotes cover of a trade, in words: `9 minutes of 6 hours 14 minutes`. */
export function coverageWords(t: { entryTime: string; exitTime: string; firstMark: string; lastMark: string }): string | null {
  const marked = minutesBetween(t.firstMark, t.lastMark);
  const held = minutesBetween(t.entryTime, t.exitTime);
  return marked === null || held === null ? null : `${durationWords(marked)} of ${durationWords(held)}`;
}

/** One quarter hour of a trade's steps, summed in cents. */
export interface QuarterRow {
  /** The quarter hour it starts, `14:15`. */
  from: string;
  steps: number;
  theta: number;
  vega: number;
  delta: number;
  gamma: number;
  vannaCharm: number;
  residual: number;
  /** The marked change: the sum of the steps' nets. */
  net: number;
}

const KEYS: readonly (FactorKey | "net")[] = ["theta", "vega", "delta", "gamma", "vannaCharm", "residual", "net"];

/** Each step lands in the quarter hour its end falls in, and the rows are sums of the steps' own
 *  cents; the sum of the rows is the trade's. */
export function quarterRows(steps: readonly AttributionStep[]): { rows: QuarterRow[]; total: QuarterRow } {
  const acc = new Map<string, Record<string, number>>();
  const total: Record<string, number> = { steps: 0 };
  for (const k of KEYS) total[k] = 0;
  for (const s of steps) {
    const min = etMinuteOfDay(s.t1);
    if (min === null) continue;
    const q = Math.floor(min / 15) * 15;
    const label = `${String(Math.floor(q / 60)).padStart(2, "0")}:${String(q % 60).padStart(2, "0")}`;
    const row = acc.get(label) ?? Object.fromEntries([["steps", 0], ...KEYS.map((k) => [k, 0])]);
    row["steps"] = (row["steps"] ?? 0) + 1;
    total["steps"] = (total["steps"] ?? 0) + 1;
    for (const k of KEYS) {
      row[k] = (row[k] ?? 0) + cents(s[k]);
      total[k] = (total[k] ?? 0) + cents(s[k]);
    }
    acc.set(label, row);
  }
  const shape = (from: string, r: Record<string, number>): QuarterRow => ({
    from,
    steps: r["steps"] ?? 0,
    theta: (r["theta"] ?? 0) / 100,
    vega: (r["vega"] ?? 0) / 100,
    delta: (r["delta"] ?? 0) / 100,
    gamma: (r["gamma"] ?? 0) / 100,
    vannaCharm: (r["vannaCharm"] ?? 0) / 100,
    residual: (r["residual"] ?? 0) / 100,
    net: (r["net"] ?? 0) / 100,
  });
  return { rows: [...acc.entries()].sort(([a], [b]) => a.localeCompare(b)).map(([k, r]) => shape(k, r)), total: shape("trade", total) };
}

/** A quarter-hour row is whole when its factors and residual make its net, to the cent. */
export const rowAddsUp = (r: QuarterRow): boolean =>
  cents(r.theta) + cents(r.vega) + cents(r.delta) + cents(r.gamma) + cents(r.vannaCharm) + cents(r.residual) === cents(r.net);

export interface Cumulative {
  /** Seconds from the first time given, one per point. */
  at: number[];
  /** Each factor's running total in dollars, from 0 at the first point. */
  series: Record<FactorKey, number[]>;
}

/** Each factor's running total, one point at the start of the path and one at the end of every step. */
export function cumulative(steps: readonly AttributionStep[]): Cumulative | null {
  if (steps.length === 0) return null;
  const t0 = parseSuiteTs(steps[0]!.t0);
  if (t0 === null) return null;
  const at = [0];
  const run = Object.fromEntries(FACTORS.map((f) => [f.key, 0])) as Record<FactorKey, number>;
  const series = Object.fromEntries(FACTORS.map((f) => [f.key, [0]])) as Record<FactorKey, number[]>;
  for (const s of steps) {
    const t = parseSuiteTs(s.t1);
    if (t === null) continue;
    at.push((t - t0) / 1000);
    for (const f of FACTORS) {
      run[f.key] += cents(s[f.key]);
      series[f.key].push(run[f.key] / 100);
    }
  }
  return { at, series };
}

/** Seconds of `ts` after `origin`, or null. */
export function secondsAfter(origin: string, ts: string): number | null {
  const m = minutesBetween(origin, ts);
  return m === null ? null : m * 60;
}

/** Which of core's residual reasons is shown with the disagreement of spot and quote: a leg whose mid
 *  sat at or under its intrinsic value. */
export function causeWords(reason: string | null, reasons: Record<string, string>): string {
  const core = reason === null ? null : (reasons[reason] ?? null);
  const base = core ?? "the model could not reach a recorded mid";
  return reason === "at_intrinsic" ? `${base}: spot and quote disagree at that moment, and the page does not say which is wrong` : base;
}

/** A side's exit as a chip: `put side stopped 14:56`, `call side closed early 15:30`; null for one that
 *  simply ran to the close. */
export function exitChip(e: { side: string; time: string; reason: string | null }): string | null {
  if (e.reason === "per_side_stop") return `${e.side} side stopped ${hhmm(e.time)}`;
  if (e.reason !== null && e.reason.startsWith("force_close")) return `${e.side} side closed early ${hhmm(e.time)}`;
  return null;
}
