/** A price as the ladder's pages write it; the page computes no level, no target and no P&L. */
export function price(v: number | null): string {
  return v === null ? "—" : v.toFixed(2);
}
