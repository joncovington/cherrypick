/**
 * Which width each debit spread is read by, and which spreads the filters leave. The builder prices every width
 * (`debitspreads.py`) and manage says what one may cost (`debit_spread_budget`); this picks among those figures
 * and works out no money.
 */
import type { DebitSpreadRow, DebitSpreadWidth } from "@console/shared";
import type { SortOption } from "../../components/FilterSort";

/** One row per name and side: a name can signal both. */
export const rowId = (r: DebitSpreadRow) => `${r.symbol}-${r.spread}`;

/** One contract's cost, which is the most it can lose, and the most it can make: after the opening fee where the
 *  list carries it. */
export const costOf = (w: DebitSpreadWidth): number => w.trade?.cost ?? w.maxLoss;
export const madeOf = (w: DebitSpreadWidth): number => w.trade?.maxProfit ?? w.maxProfitDollars;

export type Sizing = "fits" | "too-big" | "not-sized";

export interface Spread {
  row: DebitSpreadRow;
  width: DebitSpreadWidth;
  sizing: Sizing;
}

/** The width a row leads with: the widest within the account's amount, else the narrowest, marked too big, or not
 *  sized with no amount. Only widths that trade are read, unless the row has none. */
export function lead(row: DebitSpreadRow, dollars: number | null): Spread {
  const trades = row.widths.filter((w) => w.passes !== false);
  const pool = trades.length > 0 ? trades : row.widths;
  const narrowest = pool[0]!;
  if (dollars === null) return { row, width: narrowest, sizing: "not-sized" };
  const width = pool.filter((w) => costOf(w) <= dollars).pop();
  return width === undefined ? { row, width: narrowest, sizing: "too-big" } : { row, width, sizing: "fits" };
}

export interface DebitFilters {
  /** What one spread may cost; null is unknown, and nothing is hidden for it. */
  dollars: number | null;
  allSizes: boolean;
  allEarnings: boolean;
  hideLeveraged: boolean;
  /** Upper-cased; "" is off. */
  q: string;
}

export type HiddenBy = "cost" | "earnings" | "leveraged" | "search";

/** The spreads shown, and each hidden one under the first reason that hides it, the order the switches sit in. */
export function applyFilters(all: DebitSpreadRow[], f: DebitFilters) {
  const shown: Spread[] = [];
  const hidden: Array<Spread & { by: HiddenBy }> = [];
  for (const row of all) {
    const s = lead(row, f.dollars);
    const by: HiddenBy | null =
      !f.allSizes && s.sizing === "too-big"
        ? "cost"
        : !f.allEarnings && row.earnings === "in-trade"
          ? "earnings"
          : f.hideLeveraged && row.leveraged !== null
            ? "leveraged"
            : f.q !== "" && !row.symbol.includes(f.q)
              ? "search"
              : null;
    if (by === null) shown.push(s);
    else hidden.push({ ...s, by });
  }
  return { shown, hidden };
}

/** The sorts: name (the default), cost and expiry; never what a spread can make, or that against its cost. */
export const DEBIT_SORTS: SortOption<Spread>[] = [
  { id: "symbol", label: "A to Z", hint: "", key: (s) => s.row.symbol },
  { id: "cost", label: "Smallest cost", hint: "", key: (s) => costOf(s.width) },
  { id: "expiry", label: "Soonest expiry", hint: "", key: (s) => s.row.dte },
];
