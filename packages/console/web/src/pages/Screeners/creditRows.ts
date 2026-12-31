/**
 * Which spread each credit-spread setup is read by, and which setups the filters leave. The builder prices
 * every width (`creditspreads.py`); this picks among its own figures and works out no money.
 */
import type { CreditSpreadPrice, CreditSpreadRow } from "@console/shared";
import type { SortOption } from "../../components/FilterSort";

/** The default selection: the user's original rule, which reads every row. */
export const DEFAULT_SELECTION = "credit-share";

/** One row per name and side: a name can signal both. */
export const rowId = (r: CreditSpreadRow) => `${r.symbol}-${r.spread}`;

/** One contract's credit and the most it can lose, after the opening fee where the list carries it. */
export const creditOf = (p: CreditSpreadPrice): number => p.trade?.netCredit ?? p.grossCredit;
export const lossOf = (p: CreditSpreadPrice): number => p.trade?.maxLoss ?? p.grossLoss;

/** The rows as one selection reads them: the credit rule keeps every row as built; any other keeps only
 *  the rows that selection lists, each with that selection's short and spread. The widths are measured from
 *  the row's own short, so a selection that sells another strike has none to compare. */
export function rowsFor(rows: CreditSpreadRow[], selection: string): CreditSpreadRow[] {
  if (selection === DEFAULT_SELECTION) return rows;
  return rows.flatMap((r) => {
    const s = r.selections?.[selection];
    return s ? [{ ...r, short: s.short, pick: s.price, widths: s.short.strike === r.short.strike ? r.widths : [] }] : [];
  });
}

/** Every priced spread on the row, narrowest first, each long once: the move widths often land on a strike
 *  width's long, and the rule's own pick can sit on a long no declared width names. */
export function widthsOf(r: CreditSpreadRow): CreditSpreadPrice[] {
  const byLong = new Map<number, CreditSpreadPrice>();
  for (const p of [r.pick, ...r.widths.map((w) => w.price)]) if (p !== null && !byLong.has(p.long)) byLong.set(p.long, p);
  return [...byLong.values()].sort((a, b) => a.width - b.width);
}

/** For a row with no width in the credit band, the priced one whose share comes closest to it (the narrower
 *  on a tie): the spread it would have been, never a pick. */
export function nearestWidth(r: CreditSpreadRow, share: [number, number]): CreditSpreadPrice | null {
  let best: { p: CreditSpreadPrice; miss: number } | null = null;
  for (const p of widthsOf(r)) {
    if (p.creditWidth === null) continue;
    const miss = Math.max(0, share[0] - p.creditWidth, p.creditWidth - share[1]);
    if (best === null || miss < best.miss) best = { p, miss };
  }
  return best?.p ?? null;
}

/** Where the rule's pick is over the limit: the widest narrower spread within it that is not thin and still
 *  pays the rule's smallest share. It can pay more than the rule's largest. */
export function narrowerFit(r: CreditSpreadRow, limit: number | null, share: [number, number]): CreditSpreadPrice | null {
  const pick = r.pick;
  if (pick === null || limit === null || lossOf(pick) <= limit) return null;
  const fits = widthsOf(r).filter(
    (p) => p.width < pick.width && p.passes !== false && lossOf(p) <= limit && p.creditWidth !== null && p.creditWidth >= share[0],
  );
  return fits[fits.length - 1] ?? null;
}

/** `rule`: the rule's own pick. `narrower`: one that fits the limit where the pick does not. `nearest`: no
 *  width pays the rule's share, so the closest one. */
export type Source = "rule" | "narrower" | "nearest";
export interface Setup {
  row: CreditSpreadRow;
  price: CreditSpreadPrice | null;
  source: Source;
}

export interface CreditSpreadFilters {
  allTrades: boolean;
  allEarnings: boolean;
  /** Show a setup none of whose widths pays the rule's share. */
  allWidths: boolean;
  /** Show a spread that can lose more than the limit. */
  allRisk: boolean;
  /** The most one contract may lose, dollars; null is no limit. */
  limit: number | null;
  /** Read a setup over the limit by a narrower width that fits, where it has one. */
  narrow: boolean;
  hideLeveraged: boolean;
  /** Upper-cased; "" is off. */
  q: string;
}

/**
 * The setups shown, and why each hidden one is hidden: thin, earnings, no width paying the share, over the
 * limit, leveraged, then the name search, the order the switches sit in. One failing several is counted once,
 * under the first. Thin and the limit judge the rule's spread, so a setup without one is never called either.
 * `over` holds those the limit alone hides: turning it off brings each of them back.
 */
export function applyFilters(all: CreditSpreadRow[], f: CreditSpreadFilters, share: [number, number]) {
  const hidden = { thin: 0, inTrade: 0, unpicked: 0, over: 0, leveraged: 0, unmatched: 0 };
  const shown: Setup[] = [];
  const over: Setup[] = [];
  for (const row of all) {
    const fit = f.narrow && !f.allRisk ? narrowerFit(row, f.limit, share) : null;
    const setup: Setup =
      fit !== null
        ? { row, price: fit, source: "narrower" }
        : row.pick !== null
          ? { row, price: row.pick, source: "rule" }
          : { row, price: nearestWidth(row, share), source: "nearest" };
    const leveraged = f.hideLeveraged && row.leveraged !== null;
    const unmatched = f.q !== "" && !row.symbol.includes(f.q);
    if (!f.allTrades && row.pick?.passes === false) hidden.thin += 1;
    else if (!f.allEarnings && row.earnings === "in-trade") hidden.inTrade += 1;
    else if (!f.allWidths && row.pick === null) hidden.unpicked += 1;
    else if (!f.allRisk && setup.source === "rule" && f.limit !== null && lossOf(setup.price!) > f.limit) {
      hidden.over += 1;
      if (!leveraged && !unmatched) over.push(setup);
    } else if (leveraged) hidden.leveraged += 1;
    else if (unmatched) hidden.unmatched += 1;
    else shown.push(setup);
  }
  return { shown, hidden, over };
}

/** The sorts: name (the default), then size, width and expiry; never credit or its share of the risk. */
export const CREDIT_SORTS: SortOption<Setup>[] = [
  { id: "symbol", label: "A to Z", hint: "", key: (s) => s.row.symbol },
  { id: "maxloss", label: "Largest loss", hint: "", key: (s) => (s.price === null ? null : -lossOf(s.price)) },
  { id: "width", label: "Narrowest", hint: "", key: (s) => s.price?.width ?? null },
  { id: "expiry", label: "Soonest expiry", hint: "", key: (s) => s.row.dte },
];

/** The limit slider's stops, dollars one contract can lose. 0, the last, is no limit. */
export const LOSS_STEPS: readonly number[] = [50, 100, 150, 200, 250, 300, 350, 400, 500, 750, 1000, 1500, 2500, 5000, 0];

/** The limit in force, on a stop: the address's, else the remembered one, else the list's own; null is none.
 *  A value between stops takes the one below, never a looser one, down to the lowest stop. */
export function lossLimit(param: string | null, remembered: unknown, rule: number | null): number | null {
  for (const raw of [param, remembered, rule]) {
    if (raw === null || raw === undefined || raw === "") continue;
    const v = Number(raw);
    if (!Number.isFinite(v) || v < 0) continue;
    if (v === 0) return null;
    return LOSS_STEPS.filter((s) => s > 0 && s <= v).pop() ?? LOSS_STEPS[0]!;
  }
  return null;
}
