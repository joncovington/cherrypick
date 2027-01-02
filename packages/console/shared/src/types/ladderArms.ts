/** How the ladder's arms differ, what each has made and what it waits for (`cli arms`, `cli arms --live`).
 *  The levels, the room and every dollar are the module's own today, open lots and history reads. Nothing is
 *  summed across arms, nor live with its twin. */
import type { LadderHeldLot, LadderHeldRoom } from "./ladderHeld.js";
import type { LadderSoldOpen, LadderSoldSums } from "./ladderSold.js";

/** Each fund an arm buys and sells by its own drop and gain, as fractions. */
export type LadderFundLevels = Record<string, { drop: number; gain: number }>;

export interface LadderRule {
  entry: string;
  /** How far under its starting price each level is, as a fraction. */
  drop: number;
  target: {
    rule: string;
    /** Over cost, as a fraction. */
    gain: number;
    /** A falling target only: the last day of the full gain, the last day at breakeven, then this part of cost. */
    hold_days: number | null;
    breakeven_days: number | null;
    floor: number | null;
  };
  /** Empty where every fund takes `drop` and the target's gain; absent from an older module. */
  levels?: LadderFundLevels;
  /** The funds it buys where it lists its own; null where it buys every one, absent from an older module. */
  symbols?: string[] | null;
}

export interface LadderLevel {
  price: number;
  /** Bought, or the lowest ask since the levels started was at or under it. */
  reached: boolean;
  bought_date: string | null;
  bought_time: string | null;
  /** The limit that keeps a buy from resting here, by the today tab's codes. */
  waits: string | null;
}

export interface LadderLevels {
  /** The price the levels are worked from; null when there is no close to price from. */
  start: number | null;
  from_last_lot: boolean;
  steps: LadderLevel[];
}

export interface LadderNextBuy {
  price: number;
  waits: string | null;
  /** In percent of the bid; below zero when the bid is already under it. */
  below_pct: number | null;
}

export interface LadderArmsFund {
  symbol: string;
  bid: { bid: number; date: string | null; time: string | null; source: "session" | "overnight" } | null;
  /** The lowest ask of the session whose levels are shown; null before it opens. */
  low: { price: number; date: string; time: string | null } | null;
}

export interface LadderArmsSession {
  date: string;
  half_day: boolean;
}

export interface LadderArmsRow {
  arm: string;
  enabled: boolean;
  since: string | null;
  /** Null, with no levels, for an arm the config no longer runs. */
  rule: LadderRule | null;
  /** Per fund the arm buys. */
  levels: Record<string, LadderLevels>;
  /** Null for a fund with no further buy this session. */
  next_buys: Record<string, LadderNextBuy | null>;
  next_sale: { symbol: string; price: number; to_go_pct: number } | null;
  stages: { gain: number; breakeven: number; floor: number };
  room: LadderHeldRoom | null;
  /** Open lots per fund. */
  held: Record<string, number>;
  /** Every open lot, as the open lots tab reads it. */
  lots: LadderHeldLot[];
  sold: LadderSoldSums;
  open: LadderSoldOpen | null;
  total: number | null;
}

export interface LadderArms {
  ok: true;
  mode: "paper";
  date: string;
  session: LadderArmsSession;
  hours: { start: string; end: string };
  live_arm: string | null;
  /** The funds live buys, from the arm that follows it; empty with none. */
  live_funds: string[];
  twin_arm: string | null;
  funds: LadderArmsFund[];
  arms: LadderArmsRow[];
}

/** One book over the days both live and its twin ran. */
export interface LadderBesideSide {
  since: string;
  sold: LadderSoldSums;
  open: LadderSoldOpen;
  total: number | null;
  /** What it sold before the days compared: the net, and each sale's day. */
  left_out: { net: number | null; days: string[] };
}

export interface LadderLiveArms {
  ok: true;
  mode: "live";
  date: string;
  session: LadderArmsSession;
  hours: { start: string; end: string };
  arm: string;
  dry_run: boolean;
  /** Null, with no levels, where live's settings do not add up to a rule. */
  rule: LadderRule | null;
  funds: LadderArmsFund[];
  levels: Record<string, LadderLevels>;
  next_buys: Record<string, LadderNextBuy | null>;
  lots: LadderHeldLot[];
  room: LadderHeldRoom | null;
  /** Null until live has sent an order and the twin has run. `follows`: the twin takes live's sizes. */
  beside: { twin_arm: string; follows: boolean; from: string; funds: string[]; live: LadderBesideSide; twin: LadderBesideSide } | null;
}
