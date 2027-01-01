/** What the ladder holds now (`cli held`, `cli held --live`): every open lot at its fund's bid, and the room
 *  each arm has left. Every dollar is the module's: whole position, signed, gross at the bid unless named a fee
 *  or a net. A lot with no bid has no worth and is left out of the sums, which count it in `unmarked`. */

export interface LadderHeldLot {
  position_id: string;
  symbol: string;
  shares: number;
  /** Per share, what was paid. */
  price: number;
  bought_session: string;
  bought_time: string | null;
  days: number;
  /** Held more than 18 days: the group's own mark, and nothing acts on it. */
  old: boolean;
  target: number | null;
  stage: "gain" | "breakeven" | "floor";
  /** A falling target's next lower price and the first day it is asked. */
  next_target: { price: number; from: string } | null;
  /** The lowest bid on record since it was bought. */
  low: { price: number; date: string | null; time: string | null } | null;
  cost: number;
  bid: number | null;
  worth: number | null;
  mark: number | null;
  fees: number | null;
  /** How far the bid must rise to reach the target, in percent of the bid. */
  to_go_pct: number | null;
  /** Live only: the sell working for this lot at the broker. */
  sell?: { limit: number; tif: string | null } | null;
  /** Live only: why the loop plans nothing for the lot and no limit counts it. */
  apart?: "review" | "other_arm" | null;
}

export interface LadderHeldSums {
  open: number;
  cost: number | null;
  worth: number | null;
  mark: number | null;
  /** Buying and selling the priced lots, by the fee schedule; negative. */
  fees: number | null;
  net: number | null;
  unmarked: number;
  unmarked_cost: number;
}

export interface LadderHeldBook extends LadderHeldSums {
  oldest_days: number | null;
  over_18: number;
  in_loss: number;
  nearest_pct: number | null;
}

export interface LadderHeldFund extends LadderHeldSums {
  symbol: string;
  bid: number | null;
  bid_date: string | null;
  bid_time: string | null;
  source: "session" | "overnight" | null;
  lots: LadderHeldLot[];
}

export interface LadderHeldRoom {
  lots: number;
  dollars: number | null;
  /** The lots the limits count, and the same with the buys resting. */
  open: number;
  taken: number;
  /** `taken` counts a resting buy, as the live loop does under a fund's own cap only. */
  per_fund: Array<{ symbol: string; open: number; taken: number; lots: number; lot_dollars: number }>;
  /** The counted lots' cost. Resting buys take no room under the account's limits. */
  used_dollars: number;
  resting_buys: number;
  resting_dollars: number;
  /** How many more full-size lots fit under every limit, and the limit that leaves none. */
  more: number;
  binds: "lots" | "dollars" | null;
}

export interface LadderHeldArm {
  arm: string;
  enabled: boolean;
  entry: string;
  book: LadderHeldBook;
  funds: LadderHeldFund[];
  /** Null for an arm the config no longer runs. */
  room: LadderHeldRoom | null;
}

export interface LadderHeld {
  ok: true;
  mode: "paper";
  date: string;
  twin_arm: string | null;
  arms: LadderHeldArm[];
}

export interface LadderLiveHeld {
  ok: true;
  mode: "live";
  date: string;
  arm: string;
  dry_run: boolean;
  book: LadderHeldBook;
  funds: LadderHeldFund[];
  /** Null where live's settings do not add up to a rule. */
  room: LadderHeldRoom | null;
  /** The loss limit at the paper loop's recorded bids; both null where a counted lot has none. */
  loss: { limit: number; down: number | null; past: boolean | null } | null;
}
