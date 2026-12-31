/**
 * Which time spreads the filters leave, and the one each name is read by. The scan builds and prices every
 * spread, manage sizes them; this picks among their own figures and works out no money.
 */
import type { TimeSpreadStructure, TimeSpreadTerm } from "@console/shared";
import type { SortOption } from "../../components/FilterSort";
import { structureOfRow, type Direction, type StructureKind, type TimeSpreadView } from "../../lib/timeSpreadView";

/** Where the loss limit starts, dollars for one spread. A display filter and nothing else. */
export const START_LIMIT = 300;

/** The most one spread can lose and its modelled P&L with the share unmoved: after fees where the scan has them. */
export const lossOf = (s: TimeSpreadStructure): number | null => s.trade?.maxLoss ?? (s.maxLoss === null ? null : Math.abs(s.maxLoss));
export const flatOf = (s: TimeSpreadStructure): number | null => s.trade?.flat ?? s.pnlFlat;

const right = (s: TimeSpreadStructure) => s.longLeg?.right ?? (s.kind.includes("call") ? "C" : "P");
/** "53P" for a calendar, "59/50C" for a diagonal: the strike sold, then the one bought. */
export function strikesOf(s: TimeSpreadStructure): string {
  const [sold, bought] = [s.shortLeg?.strike ?? null, s.longLeg?.strike ?? null];
  if (sold === null || bought === null) return "n/r";
  return `${sold === bought ? sold : `${sold}/${bought}`}${right(s)}`;
}
/** One spread within its name: a name's spreads all share the two expiries. */
export const spreadId = (s: TimeSpreadStructure) => strikesOf(s).replace("/", "-");

export const tooBig = (v: TimeSpreadView) => v.state === "stopped" || v.state === "stopped-unlisted";
export const losesFlat = (s: TimeSpreadStructure) => (flatOf(s) ?? 0) < 0;

export interface TimeFilters {
  /** Show a spread that can lose more than the limit. */
  allRisk: boolean;
  /** Show a spread the account's sizing stops. */
  allSizes: boolean;
  hideFlatLosers: boolean;
  hideLeveraged: boolean;
  /** The most one spread may lose, dollars; null is no limit. */
  limit: number | null;
  /** Upper-cased; "" is off. */
  q: string;
}

/** The kind and direction choose the list, so what they leave out is not counted as hidden. */
export function ofKind(all: TimeSpreadView[], kind: StructureKind | null, direction: Direction | null): TimeSpreadView[] {
  return all.filter((v) => (kind === null || structureOfRow(v.s) === kind) && (direction === null || v.s.direction === direction));
}

/**
 * The spreads shown, and why each hidden one is hidden: over the limit, too big for the account, loses with
 * the share unmoved, leveraged, then the name search. One failing several is counted once, under the first. One the
 * account has not sized, or with no figure to judge, is never hidden for it. `over` holds those the limit alone
 * hides, `big` those the account alone does.
 */
export function applyFilters(all: TimeSpreadView[], f: TimeFilters) {
  const hidden = { over: 0, big: 0, flat: 0, leveraged: 0, unmatched: 0 };
  const shown: TimeSpreadView[] = [];
  const over: TimeSpreadView[] = [];
  const big: TimeSpreadView[] = [];
  for (const v of all) {
    const loss = lossOf(v.s);
    const late: keyof typeof hidden | null =
      f.hideFlatLosers && losesFlat(v.s)
        ? "flat"
        : f.hideLeveraged && v.s.leveraged
          ? "leveraged"
          : f.q !== "" && !v.s.underlying.includes(f.q)
            ? "unmatched"
            : null;
    const rest = !f.allSizes && tooBig(v) ? "big" : late;
    if (!f.allRisk && f.limit !== null && loss !== null && loss > f.limit) {
      hidden.over += 1;
      if (rest === null) over.push(v);
    } else if (rest !== null) {
      hidden[rest] += 1;
      if (rest === "big" && late === null) big.push(v);
    } else shown.push(v);
  }
  return { shown, hidden, over, big };
}

const cheaper = (a: TimeSpreadView, b: TimeSpreadView) => (lossOf(a.s) ?? Infinity) - (lossOf(b.s) ?? Infinity);

/** A name, read by its cheapest spread among those shown. Cheapest is a size, not a pick. */
export interface NameRow {
  v: TimeSpreadView;
  /** Its other spreads that are shown. */
  more: number;
}
export function byName(shown: TimeSpreadView[]): NameRow[] {
  const out = new Map<string, NameRow>();
  for (const v of shown) {
    const at = out.get(v.s.underlying);
    if (!at) out.set(v.s.underlying, { v, more: 0 });
    else {
      at.more += 1;
      if (cheaper(v, at.v) < 0) at.v = v;
    }
  }
  return [...out.values()];
}

/** Every spread the scan built on a name, cheapest first. */
export const spreadsOf = (all: TimeSpreadView[], symbol: string) => all.filter((v) => v.s.underlying === symbol).sort(cheaper);

/** The sorts: name (the default), then size and expiry; never the volatility gap or the estimate, which no test backs. */
export const TIME_SORTS: SortOption<NameRow>[] = [
  { id: "symbol", label: "A to Z", hint: "", key: (r) => r.v.s.underlying },
  { id: "debit", label: "Cheapest", hint: "", key: (r) => lossOf(r.v.s) },
  { id: "front", label: "Soonest expiry", hint: "", key: (r) => r.v.s.front },
];

/* --- the names with no spread ------------------------------------------------------------- */

const REASONS: Array<[starts: string, long: string, short: string]> = [
  ["front/back ratio under", "Front week not priced rich enough", "not rich enough"],
  ["earnings before the back expiry", "Earnings before the back expiry", "earnings"],
  ["IV rank under", "Options cheap for this name", "options cheap"],
  ["market cap under", "Company too small", "company too small"],
  ["no front or back expiry", "No pair of expiries with a price", "no pair of expiries"],
];
const wordsFor = (why: string) => REASONS.find(([starts]) => why.startsWith(starts));
export const shortReason = (why: string) => wordsFor(why)?.[2] ?? why;

export const NO_SPREAD = "Passed, but no spread was usable";
export const outranked = (priced: number) => `Passed, but not among the ${priced} priced`;

/** Why each name read that day has no spread, each counted under the first test it did not pass. */
export function namesDropped(terms: TimeSpreadTerm[], listed: Set<string>, shortlist: string[]): Record<string, number> {
  const out: Record<string, number> = {};
  for (const t of terms) {
    if (listed.has(t.symbol)) continue;
    const why = t.passes ? (shortlist.includes(t.symbol) ? NO_SPREAD : outranked(shortlist.length)) : t.why[0];
    const words = why === undefined ? "Reason not recorded" : (wordsFor(why)?.[1] ?? why);
    out[words] = (out[words] ?? 0) + 1;
  }
  return out;
}

/** The names whose front week was priced highest against the back month, the highest first. */
export const nearestNames = (terms: TimeSpreadTerm[], n: number) =>
  terms
    .filter((t): t is TimeSpreadTerm & { ratio: number } => t.ratio !== null)
    .sort((a, b) => b.ratio - a.ratio || a.symbol.localeCompare(b.symbol))
    .slice(0, n);
