/** Words and scales for earnings' costs tab. Every dollar arrives computed; nothing here makes one. */
import type { EarningsCostScope, EarningsCostState, EarningsCostSum, EarningsCosts } from "@console/shared";

export type CostKind = "fees" | "notSplit" | "settlement" | "slippage";
/** The order the costs are drawn in, with the words for each. */
export const KINDS: ReadonlyArray<readonly [kind: CostKind, name: string, cls: string]> = [
  ["fees", "fees", "ec-fees"],
  ["notSplit", "fees and slippage, not split", "ec-unsplit"],
  ["settlement", "settlement fees", "ec-settlement"],
  ["slippage", "slippage", "ec-slippage"],
];
/** The kinds a set of trades has something to say about: the unsplit one only where a trade was not split. */
export const kindsOf = (notSplitTrades: number) => KINDS.filter(([k]) => k !== "notSplit" || notSplitTrades > 0);

export const pct1 = (v: number | null): string => (v === null ? "n/r" : `${v.toFixed(1)}%`);
export const dollars = (v: number | null): string =>
  v === null ? "n/r" : `${v < 0 ? "-" : ""}$${Math.abs(v).toLocaleString("en-US", { minimumFractionDigits: 2, maximumFractionDigits: 2 })}`;

export interface WaterStep {
  name: string;
  /** Signed cash; null where it was never recorded. */
  value: number | null;
  from: number;
  to: number;
  cls: string;
  total: boolean;
}
/** From gross down to net, each cost starting where the last one ended. */
export function stepsOf(s: EarningsCostSum): WaterStep[] {
  const names: Record<CostKind, string> = {
    fees: "Fees",
    notSplit: "Fees and slippage, not split",
    settlement: "Settlement fees",
    slippage: "Slippage",
  };
  const side = (v: number) => (v < 0 ? "is-loss" : "is-gain");
  let at = s.gross;
  const costs = kindsOf(s.notSplitTrades).map(([k, , cls]) => {
    const v = s[k];
    const cost = v ?? 0;
    const step = { name: names[k], value: v === null ? null : cost === 0 ? 0 : -cost, from: at - cost, to: at, cls, total: false };
    at -= cost;
    return step;
  });
  return [
    { name: "Gross", value: s.gross, from: 0, to: s.gross, cls: side(s.gross), total: true },
    ...costs,
    { name: "Net", value: s.net, from: 0, to: s.net, cls: side(s.net), total: true },
  ];
}

/** Each cost's share of the gross, the largest first and named as such, then all of them. */
export function shareRows(x: EarningsCostScope): Array<[name: string, value: string, total?: boolean]> {
  if (x.shares === null) return [];
  const { shares } = x;
  const unsplit = x.sum.notSplitTrades > 0;
  const names: Record<CostKind, string> = {
    fees: unsplit ? "Fees, where split" : "Fees",
    notSplit: "Not split",
    settlement: "Settlement fees",
    slippage: unsplit ? "Slippage, where recorded" : "Slippage",
  };
  const rows = kindsOf(x.sum.notSplitTrades)
    .map(([k]) => k)
    .sort((a, b) => shares[b] - shares[a])
    .map((k, i): [string, string] => [
      `${names[k]}${i === 0 && !unsplit ? ", the biggest" : ""}`,
      pct1(x.sum[k] === null ? null : shares[k]),
    ]);
  return [...rows, ["All costs", pct1(shares.all), true]];
}

/** The strategies by what costs take of their premium, the dearest first. */
export const byPremium = (scopes: readonly EarningsCostScope[]): EarningsCostScope[] =>
  scopes
    .filter((s) => s.strategy !== null)
    .sort((a, b) => (b.sum.ofPremium ?? -1) - (a.sum.ofPremium ?? -1) || a.strategy!.localeCompare(b.strategy!));
export const byNet = (scopes: readonly EarningsCostScope[]): EarningsCostScope[] =>
  scopes.filter((s) => s.strategy !== null).sort((a, b) => b.sum.net - a.sum.net || a.strategy!.localeCompare(b.strategy!));

export const STATE_WORDS: Record<EarningsCostState, string> = {
  ahead: "ahead after costs",
  took: "costs took the gain",
  lost: "lost before costs",
};

/** What became of the strategies that are not ahead. */
export function carryWords(states: EarningsCosts["states"]): string {
  const n = (s: EarningsCostState) => states.filter((x) => x.state === s).length;
  const [took, lost] = [n("took"), n("lost")];
  const parts = [took > 0 ? `${took} made money until costs` : "", lost > 0 ? `${lost} lost before them` : ""].filter((p) => p !== "");
  return parts.length === 0 ? "none lost its gain to costs" : parts.join(", ");
}

export const premiumWords = (b: { from: number; to: number | null }): string =>
  b.to === null ? `$${b.from} and over` : b.from === 0 ? `under $${b.to}` : `$${b.from} to $${b.to}`;

const MONTHS = "January February March April May June July August September October November December".split(" ");
/** "2026-10" → "October", with its year where the months shown span two of one name or start in another year. */
export const monthWords = (month: string, all: readonly string[]): string => {
  const [y, m] = [month.slice(0, 4), Number(month.slice(5))];
  const twice = all.filter((x) => x.slice(5) === month.slice(5)).length > 1;
  return `${MONTHS[m - 1]!}${twice ? ` ${y}` : ""}`;
};
