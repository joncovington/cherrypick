/** What a set of closed trades cost. Every dollar is the whole position's; costs are positive. */
export interface EarningsCostSum {
  trades: number;
  /** Paid or received to open, as a size. */
  premium: number | null;
  entry: number | null;
  exit: number | null;
  gross: number;
  /** The split trades' own fees, settlement fees and slippage; null where no trade here recorded that one. */
  fees: number | null;
  settlement: number | null;
  slippage: number | null;
  /** Fees and slippage of the trades that never recorded them apart, and how many those are. */
  notSplit: number;
  notSplitTrades: number;
  /** All four together: gross less this is the net. */
  cost: number;
  net: number;
  /** A trade, on average. */
  costEach: number;
  premiumEach: number | null;
  /** Percent; null with no premium to compare. */
  ofPremium: number | null;
}

/** Each cost as a percentage of the gross, to one decimal, adding up to `all`. */
export interface EarningsCostShares {
  fees: number;
  settlement: number;
  slippage: number;
  notSplit: number;
  all: number;
}

export interface EarningsCostWay {
  in: number;
  out: number;
  both: number;
}

/** Going in against coming out. */
export interface EarningsCostWays {
  fees: EarningsCostWay;
  settlement: EarningsCostWay;
  /** Trades charged slippage on both sides. */
  later: EarningsCostWay & { trades: number; inEach: number; outEach: number };
  /** Trades whose exit was priced at the far side, so its slippage is inside gross; `out` is then 0. */
  older: EarningsCostWay & { trades: number };
  notSplit: EarningsCostWay;
  all: EarningsCostWay;
}

export interface EarningsCostWeek {
  /** The Monday of it. */
  from: string;
  trades: number;
  /** A trade, on average; 0 in a week with none. */
  cost: number;
  fees: number;
  settlement: number;
  slippage: number;
  notSplit: number;
}

/** One strategy's costs, or all of them together. */
export interface EarningsCostScope {
  /** Null for all of them. */
  strategy: string | null;
  sum: EarningsCostSum;
  /** Null unless gross is above zero: a share of a loss says nothing. */
  shares: EarningsCostShares | null;
  /** The net had every fill cost as much slippage again; null where a trade's slippage was not recorded. */
  twice: number | null;
  ways: EarningsCostWays;
  /** By size of premium, `to` null for the last. */
  premiums: Array<{ from: number; to: number | null; sum: EarningsCostSum }>;
  /** By why it closed, the most first. */
  exits: Array<{ reason: string; sum: EarningsCostSum }>;
  /** By the week a trade was entered, none skipped. */
  weeks: EarningsCostWeek[];
  /** By the month a trade was entered. */
  months: Array<{ month: string; sum: EarningsCostSum }>;
  /** What a trade cost either side of `midFrom`; null with none there. */
  before: { trades: number; costEach: number } | null;
  since: { trades: number; costEach: number } | null;
}

export type EarningsCostState = "ahead" | "took" | "lost";

/** Earnings' costs tab (`GET /api/earnings/costs`). The paper ledger's closed trades only. */
export interface EarningsCosts {
  since: string | null;
  /** Trades entered from here on are charged slippage on the way out too. */
  midFrom: string;
  /** All strategies, then each by trades, retired ones last. Empty with nothing closed. */
  scopes: EarningsCostScope[];
  /** The same strategies: whether costs took what each made. */
  states: Array<{ strategy: string; retired: boolean; state: EarningsCostState }>;
  /** Copies of a strategy with a rule changed, in no total. `arm` is null where several are held together. */
  apart: Array<{ key: "filtered" | "exit" | "advised"; arm: string | null; arms: number; sum: EarningsCostSum }>;
}
