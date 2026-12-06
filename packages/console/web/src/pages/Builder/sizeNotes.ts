/**
 * Two plain-words notes under the Size section, so a size is chosen knowing what it comes to: what an
 * allocation buys on this shape, and what turning compounding on does to an automation that has already
 * traded.
 */
type Size = Record<string, unknown>;

/** Plain dollars for a sentence: no sign, thousands commas, cents only when there are some. */
const money = (v: number): string =>
  `$${v.toLocaleString("en-US", { minimumFractionDigits: Number.isInteger(v) ? 0 : 2, maximumFractionDigits: 2 })}`;

const num = (v: unknown): number | null => (typeof v === "number" && Number.isFinite(v) ? v : null);

/** The allocation a percent of the group's allocation sizes from today: the whole of the arm's group's
 *  (`config.budget`'s `group_allocation`), null when it is in no group or its group sets none. */
export function groupAllocationOf(
  groups: ReadonlyArray<{ name: string; allocation?: number; budget?: { today: { allocation?: number } } }> | undefined,
  group: unknown,
): number | null {
  const g = typeof group === "string" ? groups?.find((x) => x.name === group) : undefined;
  if (g === undefined) return null;
  return (g.budget ? g.budget.today.allocation : g.allocation) ?? null;
}

/** What a share of an allocation fits on this shape: its budget against the example's worst case a
 *  contract. Null until there is a percent, an allocation and a worst case to divide by. `maxLoss` is
 *  the payoff example's: dollars a contract, a positive magnitude, the basis the engine sizes on. With
 *  compounding the allocation moves, so the count is where it starts. A percent of the group's
 *  allocation sizes from `group` (`groupAllocationOf`). */
export function allocationHint(size: Size, maxLoss: number | null | undefined, group: number | null = null): string | null {
  const ofGroup = "group_allocation_pct" in size;
  const pct = num(size[ofGroup ? "group_allocation_pct" : "allocation_pct"]);
  const allocation = ofGroup ? num(group) : num(size["allocation"]);
  const worst = num(maxLoss);
  if (pct === null || allocation === null || worst === null || worst === 0) return null;
  const share = (allocation * pct) / 100;
  const maxDollars = num(size["max_dollars"]);
  const budget = maxDollars === null ? share : Math.min(share, maxDollars);
  const risk = Math.abs(worst);
  const maxContracts = num(size["max_contracts"]);
  const room = Math.floor(budget / risk + 1e-9);
  const fits = maxContracts === null ? room : Math.min(room, maxContracts);
  const minimum = num(size["minimum"]) ?? 0;
  const capped = budget < share || fits < room ? ", held down by its caps" : "";
  const of = `${ofGroup ? "the group's " : ""}${money(allocation)}`;
  const basis = `At the example's worst case of ${money(risk)} a contract, ${pct}% of ${of} (${money(budget)})`;
  if (fits >= minimum && fits >= 1) {
    const moves = size["compound"] === true || size["progression"] !== undefined ? " to start with" : "";
    return `${basis} fits up to ${String(fits)} contract${fits === 1 ? "" : "s"}${moves}${capped}.`;
  }
  return minimum >= 1
    ? `${basis} fits ${fits >= 1 ? `only ${String(fits)}` : "none"}, but its minimum of ${String(minimum)} still enters, past the budget.`
    : `${basis} fits none, so it would not enter unless a minimum is set.`;
}

/** What compounding does to an automation that has already closed trades: it counts every one of them,
 *  those before the switch too, so the allocation is the capital the record began with. Null when it
 *  has closed none (nothing to count yet) or the size does not compound itself. */
export function compoundNote(size: Size, closedTrades: number | null | undefined): string | null {
  if (size["compound"] !== true || !closedTrades || closedTrades < 1) return null;
  return `It has already closed ${String(closedTrades)} trade${closedTrades === 1 ? "" : "s"}. Compounding counts every one of them, those before it was switched on too, so the allocation is the capital the record began with, and turning it on now changes what its results mean.`;
}
