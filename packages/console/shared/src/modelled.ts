/**
 * The ways a close is modelled rather than read from quotes, as the ledger and `core.floortotals`
 * name them. Each surface reads this list, so a new kind is added here (and given its words where it
 * is shown), never as a new flag of its own. Only `floor_settled` is taken out of the "P&L without
 * them" figure (`netPriced`); every kind is counted.
 */
export const MODELLED_KINDS = ["floor_settled"] as const;

export type ModelledKind = (typeof MODELLED_KINDS)[number];

/** A count per modelled kind, only the kinds with one (core's `modeled`). */
export type ModelledCounts = Partial<Record<ModelledKind, number>>;

/** The kinds a ledger row carries: each listed kind whose column is truthy. */
export function modelledKinds(row: Record<string, unknown>): ModelledKind[] {
  return MODELLED_KINDS.filter((k) => Boolean(row[k]));
}
