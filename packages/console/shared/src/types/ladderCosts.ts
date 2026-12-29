/** What fees took, and whether paper fills like live (`cli costs`, `cli costs --live`). Every dollar is the
 *  module's: signed cash, whole lot, and an arm's sums are the history tab's. Nothing is summed across arms, nor
 *  live with its twin. */
import type { LadderSoldArm, LadderSoldOpen, LadderSoldSums } from "./ladderSold.js";

export interface LadderCostsArm extends LadderSoldArm {
  since: string | null;
  /** Fees as a percent of gross: null where the gross is zero or a loss. */
  share_pct: number | null;
  open: LadderSoldOpen;
}

/** The narrowest and widest quote at the fills, per share; null when none is on record. */
export interface LadderWidth {
  low: number;
  high: number;
}

/** One side's lot. The sale's fields are null while it is open. */
export interface LadderFillSide {
  shares: number;
  buy_price: number;
  bought_time: string | null;
  sell_price: number | null;
  sold_session: string | null;
  sold_time: string | null;
}

/** The paper loop's quote, per share, at the tick each fill was made; null where it recorded none. */
interface LadderFillWidths {
  buy_width: number | null;
  sell_width: number | null;
}

export interface LadderQuoteLot extends LadderFillSide, LadderFillWidths {
  symbol: string;
  bought_session: string;
  /** The day's first lot in the fund is 1. */
  step: number;
}

export interface LadderCosts {
  ok: true;
  mode: "paper";
  date: string;
  twin_arm: string | null;
  since: string | null;
  /** The largest share of gross any arm's fees took, and the arms at it. */
  highest: { share_pct: number; arms: string[] } | null;
  arms: LadderCostsArm[];
  quotes: { arm: string; width: LadderWidth | null; lots: LadderQuoteLot[] };
  breaks: Array<{ break_date: string; key: string; note: string | null }>;
}

/** Fees by side. The sales are the recorded fee less the buys, so the two always make it. */
export interface LadderFeeSides {
  buys: number | null;
  sales: number | null;
  both: number | null;
}

/** Live's price less the twin's per share, and what that was worth to live: its cash less its shares at the twin's price. */
export interface LadderFillGap {
  gap: number;
  worth: number;
}

export interface LadderFillPair extends LadderFillWidths {
  symbol: string;
  bought_session: string;
  step: number;
  live: LadderFillSide | null;
  twin: LadderFillSide | null;
  /** Live restated the lot for a split, so its prices are not on the twin's terms. */
  split: boolean;
  /** Null where there is nothing to compare. */
  buy: LadderFillGap | null;
  sale: LadderFillGap | null;
  worth: number | null;
}

export interface LadderFills {
  twin_arm: string;
  follows: boolean;
  from: string;
  /** Buys and sales both sides made, and how many were at the same price. */
  compared: number;
  same: number;
  buys: number;
  sales: number;
  worth: number;
  width: LadderWidth | null;
  live_only: number;
  twin_only: number;
  /** Bought by both and sold by one: the buys compare. Split lots are not among them. */
  one_sold: number;
  split: number;
  /** Lots bought before the first day both ran. */
  earlier: { live: number; twin: number };
  lots: LadderFillPair[];
}

export interface LadderLiveCosts {
  ok: true;
  mode: "live";
  date: string;
  arm: string;
  since: string | null;
  sold: LadderSoldSums;
  open: LadderSoldOpen;
  total: number | null;
  share_pct: number | null;
  fees: {
    sources: Array<LadderFeeSides & { source: "broker" | "schedule" | null; lots: number }>;
    all: LadderFeeSides & { lots: number };
    /** The average for one lot, to a tenth of a cent. */
    each: { buys: number; sales: number; both: number } | null;
  };
  /** Null until live has sent an order and the twin has run. */
  fills: LadderFills | null;
  breaks: LadderCosts["breaks"];
}
