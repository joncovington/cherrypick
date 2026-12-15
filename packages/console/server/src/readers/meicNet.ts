/**
 * A MEIC condor's net, as SQL over `ic_trades`, and the one rule for a figure built from it. A settled
 * row whose fee was never recorded reads the fee schedule's (`meicFeeFill`: `ic_trades` is a view on
 * every MEIC handle); one core cannot price has no net (`docs/conventions/money-layout.md`), so it is
 * NULL here, never gross less $0. SQL's SUM, AVG and `> 0` pass a NULL over silently, which would turn
 * that into a part-sum read as the whole; so every figure built on `MEIC_NET` selects `FEES_MISSING`
 * beside it, over the same rows, and goes n/r through `feesRecorded` when any row lacks its fees.
 */

import type { FeesUnrecorded } from "@console/shared";
import "./meicFeeFill.js";

/** Rows on an estimated (live) fee, selected as `fee_estimated` beside a figure that counts them. */
export const FEE_ESTIMATED = "SUM(fee_estimated) AS fee_estimated";

/** A row's net: `pnl - fees`, NULL while it is unsettled or its fees are unrecorded. */
export const MEIC_NET = "(pnl - fees)";

/** Settled rows without fees, selected as `fees_missing` beside every figure built on `MEIC_NET`. */
export const FEES_MISSING = "SUM(CASE WHEN pnl IS NOT NULL AND fees IS NULL THEN 1 ELSE 0 END) AS fees_missing";

/** True when a row selected with `FEES_MISSING` counts a settled row without fees. */
export function feesUnrecorded(r: Record<string, unknown>): boolean {
  return Number(r["fees_missing"] ?? 0) > 0;
}

/** `value`, or null (n/r) when the row selected with `FEES_MISSING` counts a settled row without fees. */
export function feesRecorded<T>(r: Record<string, unknown>, value: T): T | null {
  return feesUnrecorded(r) ? null : value;
}

/** A bucket's wins and average net over settled rows, with `FEES_MISSING`, for `bucketStats`. */
export const BUCKET_NET = `SUM(CASE WHEN ${MEIC_NET} > 0 THEN 1 ELSE 0 END) AS wins, AVG(${MEIC_NET}) AS avg_net, ${FEES_MISSING}`;

/** A bucket row selected with `BUCKET_NET` over `trades` settled rows: its win rate and average net,
 *  both n/r while a row in it lacks fees. */
export function bucketStats(r: Record<string, unknown>, trades: number): { winPct: number | null; avgNet: number | null } {
  if (feesUnrecorded(r)) return { winPct: null, avgNet: null };
  return {
    winPct: trades > 0 ? (Number(r["wins"] ?? 0) / trades) * 100 : null,
    avgNet: r["avg_net"] == null ? null : Number(r["avg_net"]),
  };
}

/** `FEES_MISSING` for one row already read: settled (`pnl` recorded) without fees. */
export function settledWithoutFees(r: Record<string, unknown>): boolean {
  return r["pnl"] != null && r["fees"] == null;
}

/**
 * A day series (rows by `trade_date`, in date order, each selected with `FEES_MISSING`) up to the
 * first day holding a settled condor without fees. A day's net there is unknown, so every cumulative
 * figure from it on is too: the series stops before it rather than read that day as gross less $0,
 * and says where and how many beside it.
 */
export function untilFeesUnrecorded<T extends Record<string, unknown>>(rows: T[]): { rows: T[]; unrecorded: FeesUnrecorded } {
  const gap = rows.findIndex(feesUnrecorded);
  const condors = rows.reduce((s, r) => s + Number(r["fees_missing"] ?? 0), 0);
  return gap === -1
    ? { rows, unrecorded: { condors, from: null } }
    : { rows: rows.slice(0, gap), unrecorded: { condors, from: String(rows[gap]!["trade_date"]) } };
}
