/** MEIC's positions tab: what one session holds now, and the buying power each arm had open through the day. */
import type { TradingMode } from "./status.js";

/** One side of an open condor. Prices are per share. */
export interface MeicOpenSide {
  strike: number | null;
  wing: number | null;
  credit: number | null;
  held: boolean;
  /** What a stopped side's stop paid, else what buying the held side back costs at the mids; null unmarked. */
  cost: number | null;
  /** That cost as whole-position signed cash. The two sides add up to the condor's `close`. */
  cash: number | null;
  /** When its stop was recorded; null while held, or where the ledger has no time for it. */
  stoppedAt: string | null;
  /** The most it has cost to close so far. */
  maxCost: number | null;
  /** When the index first reached its short strike, or null for never. */
  touchedAt: string | null;
}

/** A condor still holding a leg. Money is whole-position signed cash; `entry` + `close` − `fees` = `net`. */
export interface MeicOpenCondor {
  id: string;
  arm: string;
  symbol: string;
  enteredAt: string | null;
  /** Its entry order has filled only in part, so it is never marked. */
  partFilled: boolean;
  put: MeicOpenSide;
  call: MeicOpenSide;
  quantity: number | null;
  /** The entry credit, a share. */
  credit: number | null;
  buyingPower: number | null;
  /** What one side may cost before the arm closes it, a share; null for an arm that holds to settlement. */
  stopAt: number | null;
  ivRank: number | null;
  entry: number | null;
  /** Buying back what is held at the mids, with what a stopped side paid; null unmarked. */
  close: number | null;
  /** Fees to date, a cost: closing would add more. */
  fees: number | null;
  net: number | null;
}

/** The stretch one condor counted against its arm's limit: from its entry until it stopped counting. */
export interface MeicOpenSpan {
  arm: string;
  symbol: string;
  from: string | null;
  /** Null while it is still counted. */
  to: string | null;
  buyingPower: number;
  /** An entry order not filled yet: it counts against the limit and holds nothing. */
  working: boolean;
}

export interface MeicOpenArm {
  arm: string;
  symbol: string;
  /** The most buying power it may have open, or null for no limit. */
  limit: number | null;
}

export interface MeicOpenBook {
  mode: TradingMode;
  tradeDate: string | null;
  /** The session is today's, so its condors can be marked. */
  today: boolean;
  condors: MeicOpenCondor[];
  /** The condors summed; a figure is null while any condor is without it. `at` is the oldest quote used. */
  total: { entry: number | null; close: number | null; fees: number | null; net: number | null; unmarked: number; at: string | null };
  /** Every condor of the session, over or not. */
  spans: MeicOpenSpan[];
  /** Every arm that held a condor or checked for an entry this session, by symbol. */
  arms: MeicOpenArm[];
  /** Each symbol's price now. */
  spots: Record<string, number | null>;
  /** The control and past advisor arms' condors this session, left out of everything above. */
  apart: number;
}
