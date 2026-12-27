/**
 * A held MEIC condor marked at the stream cache's mids, for the Live page's meic tab and the MEIC page's
 * today tab alike, so the two cannot disagree about what a held condor is worth now. Its four legs as
 * the ledger records them, read with Live > positions' two-minute rule (`manageLive.readFresh`): nothing
 * is marked from a stale or one-sided quote. Nothing here reads a ledger.
 */
import type { LiveMeicOpenRow, LiveTodayLoop } from "@console/shared";
import type { ConsoleConfig } from "../config.js";
import { num, str } from "./db.js";
import { occToStreamer, readFresh } from "./manageLive.js";

export const MARK_MAX_AGE_S = 120;

/** An open condor's legs as the cache keys them (short put, long put, short call, long call), and the
 *  dollars one point of the condor is worth. `stopped` is what each side's stop paid, a share, or null
 *  while the side is held. */
export interface MarkLegs {
  symbols: [string, string, string, string];
  scale: number;
  stopped: { put: number | null; call: number | null };
}

export type CondorMark = NonNullable<LiveMeicOpenRow["mark"]>;

/** A ledger row's legs (`put_symbol`, `long_put_symbol`, `call_symbol`, `long_call_symbol`), or null
 *  when any is missing. The row carries `put_stop_cost` and `call_stop_cost`. */
export function markLegsOf(r: Record<string, unknown>): MarkLegs | null {
  const symbols = ["put_symbol", "long_put_symbol", "call_symbol", "long_call_symbol"].map((k) => occToStreamer(str(r[k]) ?? ""));
  if (!symbols.every((s) => s !== "")) return null;
  return {
    symbols: symbols as MarkLegs["symbols"],
    scale: (num(r["dollar_multiplier"]) ?? 100) * (num(r["quantity"]) ?? 1),
    stopped: { put: num(r["put_stop_cost"]), call: num(r["call_stop_cost"]) },
  };
}

/** The symbols of the legs still on: a stopped side's quotes are nobody's concern. */
const heldSymbols = ({ symbols, stopped }: MarkLegs): string[] => [
  ...(stopped.put === null ? symbols.slice(0, 2) : []),
  ...(stopped.call === null ? symbols.slice(2) : []),
];

/**
 * Each condor in `legs` whose held legs all have a fresh mid (`MARK_MAX_AGE_S`), marked by its id: the cost to
 * buy back what is held at the mids, and with what a stopped side already paid, as whole-position cash. A
 * condor missing a mid is absent, and so is one with nothing left on.
 */
export function markCondors(config: ConsoleConfig, legs: Map<number, MarkLegs>, now: number): Map<number, CondorMark> {
  const out = new Map<number, CondorMark>();
  if (legs.size === 0) return out;
  const fresh = readFresh(config, [...new Set([...legs.values()].flatMap(heldSymbols))], now, MARK_MAX_AGE_S);
  if (fresh.oldest === null) return out;
  const at = new Date(fresh.oldest).toISOString();
  for (const [id, l] of legs) {
    const held = heldSymbols(l);
    if (held.length === 0 || held.some((s) => !fresh.mids.has(s))) continue;
    const [shortPut, longPut, shortCall, longCall] = l.symbols.map((s) => (held.includes(s) ? fresh.mids.get(s)! : null)) as [
      number | null,
      number | null,
      number | null,
      number | null,
    ];
    const closeCost = Math.round(((shortPut ?? 0) + (shortCall ?? 0) - (longPut ?? 0) - (longCall ?? 0)) * 10_000) / 10_000;
    const paid = (l.stopped.put ?? 0) + (l.stopped.call ?? 0);
    const exitCash = Math.round(-(closeCost + paid) * l.scale * 100) / 100;
    out.set(id, { at, mids: { shortPut, longPut, shortCall, longCall }, closeCost, exitCash });
  }
  return out;
}

export const MEIC_MARK_BASIS =
  "unrealised net if bought back now at the stream cache's mid: each held condor's entry credit less its cost to close, what a stopped side paid and its fees to date; " +
  "n/r when any held condor is unmarked (a leg without a fresh two-sided quote) or has no fees recorded";

export interface HeldMarks {
  value: number | null;
  at: string | null;
  basis: string;
  /** Held condors without a mark, or without their entry credit or fees to date. */
  unmarked: number;
}

/**
 * Held condors' marks summed as whole-position cash: entry credit plus the close at the mark, less each
 * condor's fees to date (so it reads as flies' and bwb's marks do, and the suite can total them). Nothing
 * held is no mark; one held condor without a mark makes the sum n/r rather than a part-sum that reads as
 * the whole book, and is counted. `at` is the oldest quote behind the sum.
 */
export function sumMarks(held: ReadonlyArray<{ mark: CondorMark | null; entryCash: number | null; feesToDate: number | null }>): HeldMarks {
  const marked = held.flatMap((r) =>
    r.mark !== null && r.entryCash !== null && r.feesToDate !== null
      ? [{ cash: r.entryCash + r.mark.exitCash - r.feesToDate, at: r.mark.at }]
      : [],
  );
  const unmarked = held.length - marked.length;
  if (held.length === 0 || unmarked > 0) return { value: null, at: null, basis: MEIC_MARK_BASIS, unmarked };
  const value = Math.round(marked.reduce((t, m) => t + m.cash, 0) * 100) / 100;
  const at = marked.map((m) => m.at).sort()[0] ?? null;
  return { value, at, basis: MEIC_MARK_BASIS, unmarked };
}

/** MEIC's loop mark (2026-11-07): the open condors' marks summed (`sumMarks`). An entry still working, or a
 *  condor with both sides stopped, holds nothing and is left out. */
export function meicOpenMark(
  open: ReadonlyArray<Pick<LiveMeicOpenRow, "working" | "putHeld" | "callHeld" | "mark" | "entryCash" | "feesToDate">>,
): LiveTodayLoop["mark"] {
  const { value, at, basis } = sumMarks(open.filter((r) => !r.working && (r.putHeld || r.callHeld)));
  return { value, at, basis };
}
