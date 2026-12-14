/**
 * The ways a close is modelled rather than read from quotes, as `core.floortotals.KINDS` names them and
 * in its order: a far leg settled at its floor, a near leg priced on a stand-in quote, a far leg beyond
 * the stored band closed at the costly end of its range, and a replay settlement on the last stored spot.
 * Each surface reads this list, so a new kind is added here (and given its words where it is shown),
 * never as a new flag of its own. Only `floor_settled` is taken out of the "P&L without them" figure
 * (`netPriced`); every kind is counted.
 */
export const MODELLED_KINDS = ["floor_settled", "estimated", "bounded", "no_official_close", "fee_estimated"] as const;

export type ModelledKind = (typeof MODELLED_KINDS)[number];

/** A count per modelled kind, only the kinds with one (core's `modeled`). */
export type ModelledCounts = Partial<Record<ModelledKind, number>>;

/** The kinds a ledger row carries: each listed kind whose column is truthy. */
export function modelledKinds(row: Record<string, unknown>): ModelledKind[] {
  return MODELLED_KINDS.filter((k) => Boolean(row[k]));
}

/** The counts of `kinds` lists, only the kinds with one. */
export function modelledCounts(lists: ReadonlyArray<readonly ModelledKind[]>): ModelledCounts {
  const out: ModelledCounts = {};
  for (const kinds of lists) for (const k of kinds) out[k] = (out[k] ?? 0) + 1;
  return out;
}

/** A module's counts (core's `modeled`) as the console reads them: each listed kind with a count above zero. */
export function readModelledCounts(v: unknown): ModelledCounts {
  const out: ModelledCounts = {};
  if (typeof v !== "object" || v === null) return out;
  for (const k of MODELLED_KINDS) {
    const n = (v as Record<string, unknown>)[k];
    if (typeof n === "number" && n > 0) out[k] = n;
  }
  return out;
}
