import type { EarningsSetApartGroup } from "../setApart.js";
import type { EarningsTradeRow } from "./modules.js";
import type { EarningsReportTime, EarningsWindowMoney } from "./earningsToday.js";

/** How the history orders its reports. */
export const EARNINGS_REPORT_SORTS = ["newest", "oldest", "best", "worst"] as const;
export type EarningsReportSort = (typeof EARNINGS_REPORT_SORTS)[number];

/** A sum over some trades, computed on the server. */
export interface EarningsTally {
  trades: number;
  net: number;
}

export interface EarningsApartRow extends EarningsTally {
  arm: string;
  group: EarningsSetApartGroup;
}

/** One trade a card names, enough to say which and to open it in the list. */
export interface EarningsTradeRef {
  orderId: string;
  symbol: string;
  strategy: string;
  closedOn: string;
  net: number;
}

/**
 * Earnings' history tab in one read (`GET /api/earnings/closed`): the trades closed in a range, narrowed by
 * strategy, name and reason. Every part of it reads the same narrowed trades. Pooled figures are the
 * strategy arms' alone; a set-apart trade is a row in its report and in no sum.
 */
export interface EarningsClosed {
  today: string;
  /** The era's first day; null reads all history. */
  since: string | null;
  /** What can be picked: every strategy, name and reason with a close in the era and range. */
  options: { strategies: string[]; symbols: string[]; reasons: string[] };
  money: EarningsWindowMoney;
  perTrade: number | null;
  best: EarningsTradeRef | null;
  worst: EarningsTradeRef | null;
  /** Trades the verdict's rules call a fault, counted here; null while the rules could not be read. */
  flagged: EarningsTally | null;
  /** The retired strategies among them. */
  retired: string[];
  /** The commonest reasons first, and the rest together. A null reason was never recorded. */
  endings: Array<EarningsTally & { reason: string | null }>;
  otherEndings: (EarningsTally & { reasons: number }) | null;
  /** Each day with a close, oldest first. */
  days: Array<EarningsTally & { day: string }>;
  bestDay: number | null;
  worstDay: number | null;
  apart: EarningsApartRow[];
  /** The ended trials together. */
  trials: EarningsTally & { arms: number };
  reports: { rows: EarningsClosedReport[]; total: number; offset: number; limit: number; sort: EarningsReportSort };
}

/** One report: a name, the session its trades were entered, and those of them that closed in the range. */
export interface EarningsClosedReport {
  symbol: string;
  entered: string | null;
  when: EarningsReportTime;
  /** Percent, as on the today tab; null where never saved. */
  expectedPct: number | null;
  movedPct: number | null;
  /** The strategy arms' trades below and their net; null where only set-apart trades closed. */
  trades: number;
  net: number | null;
  /** The strategy arms' trades on it that are still open. */
  open: number;
  rows: Array<EarningsTradeRow & { apart: boolean }>;
}

export interface EarningsFilledLeg {
  action: "buy" | "sell";
  contracts: number;
  kind: "call" | "put";
  strike: number;
  expiration: string;
  /** The middle of the quote a share; null where it was not saved. */
  entryMid: number | null;
  exitMid: number | null;
}

/** One trade opened up (`GET /api/earnings/trade/:id`), held or closed. */
export interface EarningsTradeDetail {
  orderId: string;
  entered: string | null;
  /** The price a share, as filled; null while open, or never saved. */
  entryPrice: number | null;
  exitPrice: number | null;
  legs: EarningsFilledLeg[];
  /** Whether it is marked and closed at the middle of the quote; an old trade is at the far side of it. */
  atMid: boolean;
  /** What the trade stood at, before costs, at each saved price. Thinned, keeping each stretch's extremes. */
  path: Array<{ at: string; session: string; gross: number }>;
  high: number | null;
  low: number | null;
  sessionsHeld: number | null;
  /** Where its strategy's rule closes a trade by today's settings, before costs; null for a trial, which
   *  ran under settings of its own. */
  stop: number | null;
  target: number | null;
  maxLoss: number | null;
  expiration: string | null;
  contracts: number | null;
  move: { before: number | null; after: number | null; expectedPct: number | null; movedPct: number | null } | null;
  /** Implied volatility, in percent. */
  ivEntry: number | null;
  ivExit: number | null;
}
