/** Earnings' report tab: one arm's trades since the last change to what an entry or exit means. */
import type { TradeReportIdeaStatus } from "./tradeReport.js";

/** What the trades are split by, as the module names it. */
export const EARNINGS_SPLITS = [
  "iv_rv_ratio",
  "dispersion",
  "implied_vs_avg_actual",
  "capital_at_risk",
  "expected_move_method",
  "timing",
  "ending",
] as const;
export type EarningsSplitKey = (typeof EARNINGS_SPLITS)[number];

export interface EarningsReportTrade {
  symbol: string;
  /** The session it was entered; null where the file does not say. */
  entered: string | null;
  net: number;
}

export interface EarningsReportLoss extends EarningsReportTrade {
  closed: string | null;
  reason: string | null;
  /** The loss over the credit it opened for; null for a debit. */
  timesCredit: number | null;
  /** The group each reading at entry falls in; null where it was not recorded. */
  readings: Partial<Record<EarningsSplitKey, string | null>>;
}

export interface EarningsReportGroup {
  /** The module's own name for the group. */
  key: string;
  trades: number;
  sessions: number;
  /** Percent. */
  won: number | null;
  perTrade: number | null;
  net: number | null;
  /** Under the trades a group needs to be read. */
  thin: boolean;
}

export interface EarningsReportSplit {
  key: EarningsSplitKey;
  /** Known only once the trade has closed. */
  after: boolean;
  groups: EarningsReportGroup[];
  /** The trades with no such reading, or no net, so the groups and this make every trade. */
  none: { trades: number; net: number | null } | null;
}

export interface EarningsReportLead {
  split: EarningsSplitKey;
  key: string;
  why: "lost" | "best";
  trades: number;
  won: number | null;
  perTrade: number;
  status: TradeReportIdeaStatus;
  reason: string | null;
}

export interface EarningsReportArm {
  arm: string;
  /** Opens for a credit, so it has an entry and an exit in cash. */
  credit: boolean;
  trades: number;
  sessions: number;
  last: string | null;
  /** Closed trades with no net recorded: with any, no total is given. */
  noNet: number;
  money: {
    entry: number | null;
    exit: number | null;
    gross: number | null;
    fees: number | null;
    settlement: number | null;
    slippage: number | null;
    net: number | null;
  };
  perTrade: number | null;
  /** Percent. */
  won: number | null;
  avgWin: number | null;
  avgLoss: number | null;
  /** Won for each dollar lost. */
  profitFactor: number | null;
  /** The biggest fall of the running net from a high, session by session, as a positive amount. */
  fall: number | null;
  /** The three largest losses' share of all that was lost, in percent. */
  topThree: number | null;
  /** The net had every loss stopped at the credit. */
  capped: number | null;
  /** Worst first. */
  sorted: EarningsReportTrade[];
  points: Array<{ day: string | null; running: number }>;
  /** The session the line stops before, where a trade that closed in it has no net; null for a whole line. */
  stopsBefore: string | null;
  /** The three worst, then the best, by their place in `points`. */
  marks: Array<EarningsReportTrade & { at: number }>;
  losses: EarningsReportLoss[];
  /** Null under the trades an arm needs. */
  splits: EarningsReportSplit[] | null;
  leads: { rows: EarningsReportLead[]; big: number; of: number } | null;
  rules: string[];
  fills: string[];
  caveat: string | null;
}

export interface EarningsReport {
  /** Why there is no report; null with one. */
  reason: string | null;
  asOf: string | null;
  /** Trades entered from this session on. */
  start: string | null;
  /** Trades an arm needs before it is split into groups, and a group needs to be read. */
  needed: number;
  groupNeeds: number;
  /** The strategies, then the set-apart arms, each with the most trades first. */
  arms: Array<{ arm: string; apart: boolean; trades: number }>;
  own: EarningsReportArm | null;
}
