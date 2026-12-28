/**
 * MEIC's costs tab in words and sums: what a condor cost, the steps from the credit to the net, and what
 * each group and refusal is called. Pure, so the rules are pinned without a DOM.
 */
import type { MeicCostSplitKey, MeicCostSum, MeicEntrySessions } from "@console/shared";
import { groupWord } from "./meicReport";

export type CostPart = "fees" | "settlement" | "slippage";
export const PARTS: ReadonlyArray<readonly [part: CostPart, name: string]> = [
  ["fees", "trading fees"],
  ["settlement", "settlement"],
  ["slippage", "slippage, already in gross"],
];

/** The averages and shares of a scope, over the condors that recorded every cost; null with none. */
export interface Costs {
  /** Every cost as a share of the credit, 0 to 100; null where nothing was collected. */
  drag: number | null;
  /** Each part as a share of the credit, 0 to 100. */
  share: Record<CostPart, number> | null;
  /** Dollars a condor. */
  each: Record<CostPart, number>;
  cost: number;
  credit: number;
  /** What it made a condor with no cost at all: the slippage inside gross is put back. */
  before: number;
  net: number;
  /** The net per condor had every fill conceded as much again. */
  twice: number;
}

export function costsOf(c: MeicCostSum): Costs | null {
  const k = c.costed;
  if (k === null) return null;
  const spent = k.fees + k.settlement + k.slippage;
  const per = (v: number) => v / k.condors;
  const of = (v: number) => (v / k.credit) * 100;
  const net = k.gross - k.fees - k.settlement;
  return {
    drag: k.credit > 0 ? of(spent) : null,
    share: k.credit > 0 ? { fees: of(k.fees), settlement: of(k.settlement), slippage: of(k.slippage) } : null,
    each: { fees: per(k.fees), settlement: per(k.settlement), slippage: per(k.slippage) },
    cost: per(spent),
    credit: per(k.credit),
    before: per(k.gross + k.slippage),
    net: per(net),
    twice: per(net - k.slippage),
  };
}

/** No condor of it split its settlement from its fees, so there is none to state. */
export const noSplit = (c: MeicCostSum) => c.condors > 0 && c.unsplit === c.condors;
/** Condors left out of the shares and averages. */
export const uncosted = (c: MeicCostSum) => c.condors - (c.costed?.condors ?? 0);

export interface Step {
  key: "credit" | "back" | "gross" | "fees" | "settlement" | "net";
  name: string;
  /** What is shown: signed cash, null where it was not recorded. */
  value: number | null;
  /** Where the bar stands, in dollars. */
  from: number;
  to: number;
  total: boolean;
}

/** Credit, less what the losers gave back, is gross; gross less the fees is the net. Null while a part of it is not recorded. */
export function stepsOf(c: MeicCostSum): Step[] | null {
  if (c.credit === null || c.fees === null || c.net === null) return null;
  const { credit, gross, fees, net } = c;
  return [
    { key: "credit", name: "Credit collected", value: credit, from: 0, to: credit, total: false },
    { key: "back", name: "Given back on losses", value: gross - credit, from: gross, to: credit, total: false },
    { key: "gross", name: "Gross", value: gross, from: 0, to: gross, total: true },
    { key: "fees", name: "Trading fees", value: -fees, from: gross - fees, to: gross, total: false },
    {
      key: "settlement",
      name: "Settlement",
      value: c.settlement === null ? null : -c.settlement,
      from: net,
      to: gross - fees,
      total: false,
    },
    { key: "net", name: "Net", value: net, from: 0, to: net, total: true },
  ];
}

export const COST_SPLIT: Record<MeicCostSplitKey, string> = {
  credit: "Credit taken",
  ending: "How it ended",
  symbol: "Symbol",
  width: "Wing width",
  entry: "Entry time",
};
const CREDIT: Record<string, string> = {
  "50": "under $50",
  "100": "$50 to $100",
  "150": "$100 to $150",
  "200": "$150 to $200",
  over: "$200 and over",
};
export function costGroupWord(split: MeicCostSplitKey, key: string): string {
  if (key === "none") return "not recorded";
  if (split === "symbol") return key;
  return split === "credit" ? (CREDIT[key] ?? key) : groupWord(split, key);
}

/** "8 to 26%": the lowest and highest cost drag among a split's groups. */
export function dragSpan(groups: readonly MeicCostSum[]): string {
  const drags = groups.flatMap((g) => costsOf(g)?.drag ?? []);
  if (drags.length === 0) return "n/r";
  const [lo, hi] = [Math.min(...drags).toFixed(0), Math.max(...drags).toFixed(0)];
  return lo === hi ? `${lo}%` : `${lo} to ${hi}%`;
}

/** A round axis from zero that holds every figure given. */
export function axisFrom(values: readonly number[]): number {
  const most = Math.max(0, ...values) || 1;
  const step = 10 ** Math.floor(Math.log10(most));
  return ([1, 1.5, 2, 3, 4, 6, 8, 10].find((m) => m * step >= most) ?? 10) * step;
}

const REFUSED: Record<string, string> = {
  window_blocked: "outside its hours",
  cadence_blocked: "too soon after an entry",
  sign_rule_blocked: "strike already held",
  duplicate_blocked: "already held",
  gate_blocked: "a gate",
  no_candidate: "nothing to sell",
  no_fill: "not filled",
};
export const refusalsSaid = (refusals: MeicEntrySessions["refusals"]) =>
  refusals.map((r) => `${REFUSED[r.outcome] ?? r.outcome.replace(/_/g, " ")} ${String(r.sessions)}`).join(", ");
