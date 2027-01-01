/** The fair-value tab's rules, apart from its drawing: which group a name is in, the order, and what a row says.
 *  The group is the builder's `reach`, and every figure is the builder's; this only names and places them. */
import type { ValuationBridge, ValuationRow } from "@console/shared";

/** What the price needs, by the builder's `reach`. `unread` is an estimate with no reach; `none` has no estimate. */
export type Group = "under" | "done" | "beyond" | "unread" | "none";

export const GROUPS: readonly Group[] = ["under", "done", "beyond", "unread", "none"];

export const GROUP_NAME: Record<Group, string> = {
  under: "Under the estimate",
  done: "It has done this before",
  beyond: "More than its best of five years",
  unread: "Not compared",
  none: "No estimate",
};

export const GROUP_WHY: Record<Group, string> = {
  under: "The price is at or under the model’s estimate, so it needs no more than the model already expects.",
  done: "In one of its last five years it had the profit margin the price needs, or the sales growth. Either one is enough.",
  beyond:
    "In none of its last five years, or fewer for a newer company, did it have the profit margin or the sales growth the price needs.",
  unread: "The file has an estimate but does not say what the price needs.",
  none: "The model has no value for these. Pick one to see why.",
};

export function groupOf(r: ValuationRow): Group {
  if (r.state !== "valued") return "none";
  if (r.reach === "below value") return "under";
  if (r.reach === "within history") return "done";
  return r.reach === "beyond history" ? "beyond" : "unread";
}

/** No profit margin is enough. Said only where the builder compared the margin and found none; a missing one with no
 *  such word, or under the estimate, is not recorded. */
export const noMarginIsEnough = (r: ValuationRow): boolean =>
  r.impliedMargin === null && (r.reach === "within history" || r.reach === "beyond history");

/** The margin the price needs over the company's best year: 0.8 is 80% of it. Infinity when no margin gets there,
 *  null with no estimate or no positive best to measure against. */
export function ask(r: ValuationRow): number | null {
  if (r.state !== "valued" || r.bestMargin === null || r.bestMargin <= 0) return null;
  if (r.impliedMargin === null) return noMarginIsEnough(r) ? Number.POSITIVE_INFINITY : null;
  return r.impliedMargin / r.bestMargin;
}

/** The orders. None is by the gap between the price and the estimate: cheap names did no better. */
export const VALUE_SORTS = [
  { id: "least", label: "Least asked first" },
  { id: "most", label: "Most asked first" },
  { id: "symbol", label: "A to Z" },
] as const;
export type ValueSort = (typeof VALUE_SORTS)[number]["id"];

/** The groups in order, each with its names in order. The names with no estimate are always last, A to Z. */
export function grouped(rows: readonly ValuationRow[], sort: ValueSort): Array<{ group: Group; rows: ValuationRow[] }> {
  const compared: Group[] = ["under", "done", "beyond"];
  const order: Group[] = [...(sort === "most" ? compared.reverse() : compared), "unread", "none"];
  const way = sort === "most" ? -1 : 1;
  const byAsk = (a: ValuationRow, b: ValuationRow) => {
    const [x, y] = [ask(a), ask(b)];
    if (sort === "symbol" || x === y) return 0;
    if (x === null) return 1;
    if (y === null) return -1;
    return x < y ? -way : way;
  };
  return order
    .map((group) => ({
      group,
      rows: rows.filter((r) => groupOf(r) === group).sort((a, b) => byAsk(a, b) || a.symbol.localeCompare(b.symbol)),
    }))
    .filter((g) => g.rows.length > 0);
}

/** Enough by growth alone: the builder says the company has done it, and no margin it has had is enough. */
export const byGrowthOnly = (r: ValuationRow): boolean =>
  r.reach === "within history" && (r.impliedMargin === null || (r.bestMargin !== null && r.impliedMargin > r.bestMargin));

/* --- words -------------------------------------------------------------------------------- */

export const pct = (v: number, digits = 0): string => `${(v * 100).toFixed(digits)}%`.replace(/^-(0(?:\.0+)?%)$/, "$1");

/** A figure and the best it is measured against, with a decimal when whole percents would call two figures equal. */
export function pair(need: number | null, best: number | null): { need: string | null; best: string | null } {
  const digits = need !== null && best !== null && need !== best && pct(need) === pct(best) ? 1 : 0;
  return { need: need === null ? null : pct(need, digits), best: best === null ? null : pct(best, digits) };
}

/** Whole-company dollars, short: $1.38T, $393B, $10.8B, $950M. */
export function big(v: number): string {
  const a = Math.abs(v);
  const sign = v < 0 ? "-" : "";
  if (a >= 1e12) return `${sign}$${(a / 1e12).toFixed(2)}T`;
  if (a >= 1e11) return `${sign}$${(a / 1e9).toFixed(0)}B`;
  if (a >= 1e9) return `${sign}$${(a / 1e9).toFixed(1)}B`;
  if (a >= 1e6) return `${sign}$${(a / 1e6).toFixed(0)}M`;
  return `${sign}$${a.toFixed(0)}`;
}

/** The year a fiscal year covers. One that ends in the first days of January is the year before's. */
export const fiscalYear = (end: string): number => new Date(Date.parse(`${end}T12:00:00Z`) - 10 * 86_400_000).getUTCFullYear();

/** The first forecast year, by name: the one after the last yearly report, which may already be over. */
export const firstYear = (r: ValuationRow): string =>
  r.fiscalYearEnd === null ? "the year after its last report" : `fiscal ${fiscalYear(r.fiscalYearEnd) + 1}`;

const COUNTS = ["no", "one", "two", "three", "four", "five"];
/** How many yearly reports the estimate has, in words; null when the file does not hold them. */
export function yearsSaid(r: ValuationRow): string | null {
  const n = r.model?.history.length ?? 0;
  return n === 0 ? null : (COUNTS[n] ?? String(n));
}

/** Why there is no estimate: the card's line, the row's few words, and the reason in full. */
const NO_ESTIMATE: Array<{ reasons: string[]; label: string; short: string; why: string }> = [
  {
    reasons: ["fund"],
    label: "Funds",
    short: "A fund",
    why: "A fund only holds other investments, so it has no cash flow of its own to value.",
  },
  {
    reasons: ["a bank", "a lender", "an insurer", "a broker or exchange", "a trust or holding company", "financials"],
    label: "Banks, insurers and other finance",
    short: "A financial company",
    why: "A financial company makes its money in ways this model does not describe.",
  },
  {
    reasons: ["captive_finance"],
    label: "Lends to its own buyers",
    short: "Lends to its own buyers",
    why: "It makes things and also runs a large lending arm, and this model cannot tell the two apart.",
  },
  {
    reasons: ["real estate"],
    label: "Property companies",
    short: "A property company",
    why: "They are valued on the buildings they own, which this model does not describe.",
  },
  {
    reasons: ["foreign_filer"],
    label: "Files abroad",
    short: "Files abroad",
    why: "It reports under foreign rules or in another currency, which the model does not read.",
  },
  {
    reasons: ["no_operating_profit"],
    label: "No operating profit",
    short: "No operating profit",
    why: "There is no profit to forecast from.",
  },
  {
    reasons: ["no_beta"],
    label: "Too little price history",
    short: "Too little price history",
    why: "The model cannot work out how much the share moves with the market.",
  },
  {
    reasons: ["non_positive_ev", "negative_terminal_fcf"],
    label: "Expected cash is not positive",
    short: "Expected cash is not positive",
    why: "On the model’s forecast the business uses up more cash than it makes.",
  },
  {
    reasons: ["negative_equity"],
    label: "Owes more than it is worth",
    short: "Owes more than it is worth",
    why: "On the model’s forecast nothing is left for the shareholders once the debt is paid.",
  },
  {
    reasons: ["debt_dominated"],
    label: "Too much debt",
    short: "Too much debt",
    why: "Its profit barely covers its interest and debt is over half its capital, so the model shows no value rather than a wrong one.",
  },
  {
    reasons: ["no annual statements published by the session", "too_few_years"],
    label: "Too few yearly reports",
    short: "Too few yearly reports",
    why: "The model needs at least three full yearly reports.",
  },
  {
    reasons: ["stale_results"],
    label: "Reports out of date",
    short: "Reports out of date",
    why: "Its newest results are too old to forecast from.",
  },
  {
    reasons: ["no_revenue", "no_growth_read", "no_shares"],
    label: "A figure is missing",
    short: "A figure is missing",
    why: "Its reports do not give the sales, the sales growth or the share count the model needs.",
  },
  {
    reasons: ["wacc_near_growth", "no_rating_table"],
    label: "No usable discount rate",
    short: "No usable discount rate",
    why: "The model could not set a discount rate that gives a sensible answer for it.",
  },
  { reasons: ["no_price"], label: "No share price", short: "No share price", why: "There was no closing price by that day." },
];

/** A reason with no words here shows as the file wrote it. */
export function noEstimate({ reason, type }: Pick<ValuationRow, "reason" | "type">): { label: string; short: string; why: string } {
  // The builder writes "fund" for everything that is not an ordinary share.
  if (reason === "fund" && type !== null && type !== "Fund" && !type.startsWith("Exchange Traded"))
    return {
      label: "Not ordinary shares",
      short: type === "Depository Receipt" ? "An ADR" : "Not ordinary shares",
      why: "The model values ordinary US shares only. This is another kind, such as a receipt for a foreign company’s shares.",
    };
  const known = NO_ESTIMATE.find((n) => reason !== null && n.reasons.includes(reason));
  if (known !== undefined) return known;
  const said = reason === null ? "Reason not recorded" : reason.replace(/_/g, " ").replace(/^./, (c) => c.toUpperCase());
  return { label: said, short: said, why: "The model has no value for it." };
}

/** What the builder flagged. One with a `chip` could change the answer, so its row says so; the rest are in the
 *  picked name only. */
const NOTES: Record<string, { chip?: string; words: string }> = {
  shares_stale: {
    chip: "share count?",
    words: "Price times shares is over 10% off the broker’s market value, so the share count may be old.",
  },
  consensus_dip: {
    chip: "weak year ahead",
    words: "Analysts expect sales to grow less than the model’s long-run rate. If that is a one-off, the estimate is too low.",
  },
  terminal_heavy: {
    chip: "rests on far years",
    words: "Over 85% of the estimate comes from after year 10, so it rests on the long-run guess.",
  },
  negative_early_fcf: {
    chip: "cash short at first",
    words: "The model expects the business to use up cash in at least one of its first three years.",
  },
  negative_base_fcf: { chip: "cash short at first", words: "The model expects the business to use up cash in its first year." },
  beta_disagrees: {
    chip: "risk unclear",
    words: "The broker’s measure of how the share moves with the market is well off ours, so the discount rate could be too.",
  },
  beta_bounded: { words: "How the share moves with the market was outside the model’s limits, so the limit was used." },
  wacc_floored: { words: "The discount rate came out under the model’s lowest, so the lowest was used." },
  split_adjusted: { words: "The stock split after its last yearly report. The share count was adjusted for it." },
  filing_disagrees: {
    words: "A figure in the company’s filing differs from our other source by over 10%. The estimate uses the filing.",
  },
  wc_floored: { words: "Customers and suppliers fund part of the business. The model counts no extra cash from that as sales grow." },
  erp_fallback: { words: "The usual file for the market’s extra return was missing, so a set figure was used." },
};

export const noteWords = (flag: string): string =>
  NOTES[flag]?.words ?? `${flag.replace(/_/g, " ").replace(/^./, (c) => c.toUpperCase())}.`;

export function rowNotes(r: ValuationRow): Array<{ chip: string; words: string }> {
  const out: Array<{ chip: string; words: string }> = [];
  for (const f of r.flags) {
    const n = NOTES[f];
    if (n?.chip !== undefined && !out.some((o) => o.chip === n.chip)) out.push({ chip: n.chip, words: n.words });
  }
  return out;
}

/* --- the sum ------------------------------------------------------------------------------ */

/** The lines from the business's cash to what the shareholders own, in one unit and rounded so the lines shown
 *  add to the total shown: each is within one of its last digit. */
export function addUp(b: ValuationBridge): { lines: Array<{ id: string; label: string; value: string }>; equity: string } {
  const lines: Array<[string, string, number, boolean]> = [
    ["years", "Cash flow, next 10 years, in today’s money", b.pvForecast, false],
    ["after", "Cash flow after that", b.pvTerminal, false],
    ["cash", "Cash it holds", b.cash, true],
    ["debt", "Debt", -b.debt, true],
  ];
  if (b.financeLease !== 0) lines.push(["leases", "Leases that count as debt", -b.financeLease, true]);
  if (b.preferred !== 0) lines.push(["preferred", "Preferred shares", -b.preferred, true]);
  if (b.nci !== 0) lines.push(["others", "Other owners’ share of its units", -b.nci, true]);
  const billions = Math.max(...lines.map((l) => Math.abs(l[2]))) >= 1e9;
  const unit = billions ? 1e8 : 1e6;
  const said = (n: number, signed: boolean) => {
    const a = (Math.abs(n) / (billions ? 10 : 1)).toLocaleString("en-US", {
      minimumFractionDigits: billions ? 1 : 0,
      maximumFractionDigits: billions ? 1 : 0,
    });
    return `${n < 0 ? "-" : signed && n > 0 ? "+" : ""}$${a}${billions ? "B" : "M"}`;
  };
  const total = Math.round(b.equity / unit);
  const exact = lines.map((l) => l[2] / unit);
  const shown = exact.map(Math.floor);
  const short = total - shown.reduce((a, n) => a + n, 0);
  // Only rounding is shared out. Lines that truly do not add up are shown as they are.
  if (short >= 0 && short <= lines.length) {
    const most = exact.map((v, i) => ({ i, left: v - Math.floor(v) })).sort((a, c) => c.left - a.left);
    for (const { i } of most.slice(0, short)) shown[i]! += 1;
  } else exact.forEach((v, i) => (shown[i] = Math.round(v)));
  return { lines: lines.map(([id, label, , signed], i) => ({ id, label, value: said(shown[i]!, signed) })), equity: said(total, false) };
}
