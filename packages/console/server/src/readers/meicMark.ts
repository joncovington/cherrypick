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
 *  dollars one point of the condor is worth. */
export interface MarkLegs {
  symbols: [string, string, string, string];
  scale: number;
}

export type CondorMark = NonNullable<LiveMeicOpenRow["mark"]>;

/** A ledger row's legs (`put_symbol`, `long_put_symbol`, `call_symbol`, `long_call_symbol`), or null
 *  when any is missing. */
export function markLegsOf(r: Record<string, unknown>): MarkLegs | null {
  const symbols = ["put_symbol", "long_put_symbol", "call_symbol", "long_call_symbol"].map((k) => occToStreamer(str(r[k]) ?? ""));
  if (!symbols.every((s) => s !== "")) return null;
  return { symbols: symbols as MarkLegs["symbols"], scale: (num(r["dollar_multiplier"]) ?? 100) * (num(r["quantity"]) ?? 1) };
}

/** Each condor in `legs` whose four legs all have a fresh mid (`MARK_MAX_AGE_S`), marked by its id: the
 *  cost to buy it back at the mids and that cost as whole-position cash. A condor missing a mid is absent. */
export function markCondors(config: ConsoleConfig, legs: Map<number, MarkLegs>, now: number): Map<number, CondorMark> {
  const out = new Map<number, CondorMark>();
  if (legs.size === 0) return out;
  const fresh = readFresh(config, [...new Set([...legs.values()].flatMap((l) => l.symbols))], now, MARK_MAX_AGE_S);
  if (fresh.oldest === null) return out;
  const at = new Date(fresh.oldest).toISOString();
  for (const [id, { symbols, scale }] of legs) {
    const [shortPut, longPut, shortCall, longCall] = symbols.map((s) => fresh.mids.get(s) ?? null);
    if (shortPut == null || longPut == null || shortCall == null || longCall == null) continue;
    const closeCost = Math.round((shortPut + shortCall - longPut - longCall) * 10_000) / 10_000;
    const exitCash = Math.round(-closeCost * scale * 100) / 100;
    out.set(id, { at, mids: { shortPut, longPut, shortCall, longCall }, closeCost, exitCash });
  }
  return out;
}

export const MEIC_MARK_BASIS =
  "unrealised net if bought back now at the stream cache's mid: each held condor's entry credit less its cost to close and its fees to date; " +
  "n/r when any held condor is unmarked (a side already closed, or a leg without a fresh two-sided quote) or has no fees recorded";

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

/** MEIC's loop mark (2026-11-07): the open condors' marks summed (`sumMarks`). Entries still working
 *  hold nothing and are left out. */
export function meicOpenMark(
  open: ReadonlyArray<Pick<LiveMeicOpenRow, "working" | "mark" | "entryCash" | "feesToDate">>,
): LiveTodayLoop["mark"] {
  const { value, at, basis } = sumMarks(open.filter((r) => !r.working));
  return { value, at, basis };
}
