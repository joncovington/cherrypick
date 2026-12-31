/** What the ladder has sold (`cli sold`, `cli sold --live`), and the bids while one lot was held (`cli
 *  sold-lot`). Every dollar is the module's: whole lot, signed cash, so the rows add up. Arms share fills and
 *  nothing here is summed across them. */
import type { LadderHeldSums } from "./ladderHeld.js";

/** The money of one lot, or of an arm's lots. Null where the ledger never recorded it. */
export interface LadderSoldMoney {
  entry: number | null;
  exit: number | null;
  gross: number | null;
  fees: number | null;
  settlement: number | null;
  slippage: number | null;
  net: number | null;
}

export interface LadderSoldLot extends LadderSoldMoney {
  position_id: string;
  arm: string;
  symbol: string;
  shares: number;
  /** The two trades that bought and sold it: the same for every arm that shared them, whatever its size. */
  fill: string;
  buy_price: number;
  bought_session: string;
  bought_time: string | null;
  sell_price: number;
  sold_session: string;
  sold_time: string | null;
  /** Calendar days from the day bought. */
  days: number | null;
  /** Null for a live lot: live records no previous close. */
  ref_close: number | null;
  buy_level: number;
  target: number | null;
  reason: string | null;
  /** Live only: each fill's own fee, and whether the broker charged it or the schedule gives it. */
  buy_fees: number | null;
  sell_fees: number | null;
  fees_source: string | null;
  net_pct: number | null;
}

/** Lots by days held: the same day, 1 to 4, 5 to 18, over 18. */
export type LadderHoldBands = [number, number, number, number];

export interface LadderSoldSums extends LadderSoldMoney {
  lots: number;
  /** The net over the lots; null with none sold or a net not on record. */
  per_lot: number | null;
  bands: LadderHoldBands;
  longest_days: number | null;
  on_schedule_fee: number;
}

export interface LadderSoldOpen extends LadderHeldSums {
  bands: LadderHoldBands;
  oldest_days: number | null;
  /** The newest overnight bid any of them is marked at; null when all are at the paper loop's own. */
  overnight: { date: string; time: string | null } | null;
}

export interface LadderSoldArm {
  arm: string;
  enabled: boolean;
  sold: LadderSoldSums;
  /** The open lots now, and sold and open together; both null for a range of days, which they do not belong to. */
  open: LadderSoldOpen | null;
  total: number | null;
}

export interface LadderSold {
  ok: true;
  mode: "paper" | "live";
  date: string;
  from: string | null;
  to: string | null;
  fund: string | null;
  twin_arm: string | null;
  /** Every fund the ledger ever held. */
  funds: string[];
  arms: LadderSoldArm[];
  /** Newest sale first. */
  lots: LadderSoldLot[];
  breaks: Array<{ break_date: string; key: string; note: string | null }>;
}

export interface LadderSoldPath {
  ok: true;
  position_id: string;
  /** The day a live lot last split while held: the path starts there. */
  split: string | null;
  points: Array<{ date: string; time: string | null; bid: number }>;
  /** `mark` is what the lot was up or down at it, before fees. */
  low: { price: number; date: string; time: string | null; mark: number } | null;
}
