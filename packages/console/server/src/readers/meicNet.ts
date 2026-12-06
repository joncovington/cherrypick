/**
 * A MEIC condor's net, as SQL over `ic_trades`, and the one rule for a figure built from it: a settled
 * row whose fees were never recorded has no net (`docs/conventions/money-layout.md`), so it is NULL
 * here, never gross less $0. SQL's SUM, AVG and `> 0` pass a NULL over silently, which would turn
 * that into a part-sum read as the whole; so every figure built on `MEIC_NET` selects `FEES_MISSING`
 * beside it, over the same rows, and goes n/r through `feesRecorded` when any row lacks its fees.
 */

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
