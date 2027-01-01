/**
 * One ladder session told as what happened: `python -m cherrypick.ladder.cli day [--date] [--live]`,
 * passed through in the module's own snake_case inside a `BridgedResult`. The folding of fills
 * across arms, every money figure and every level are the module's (`day.py`); the page words them.
 */
import type { LadderFundLevels } from "./ladderArms.js";

export interface LadderDaySessions {
  all: string[];
  prev: string | null;
  next: string | null;
  latest: string | null;
}

export interface LadderDayGap {
  start: string;
  end: string;
  /** `no_quotes`: the loop ticked and read no usable quote; `no_ticks`: nothing was recorded. */
  kind: "no_quotes" | "no_ticks";
}

export interface LadderDayFund {
  ref_close: number | null;
  ticks: number;
  first_at: string | null;
  last_at: string | null;
  low_ask: number | null;
  low_at: string | null;
  high_bid: number | null;
  high_at: string | null;
  last_bid: number | null;
  /** [HH:MM, mid] per five minutes. */
  path: [string, number][];
  gaps: LadderDayGap[];
}

export interface LadderDayFillLot {
  arm: string;
  position_id: string;
  shares: number;
  level?: number;
  anchor?: number | null;
  ref_close?: number | null;
  /** A buy's level was worked from the previous close, chain's last lot, or the session's n-th step. */
  basis?: "prev_close" | "last_lot" | "session_step";
  step?: number | null;
  target?: number | null;
  bought_price?: number;
  bought_session?: string;
  hold_days?: number | null;
  gross_pnl?: number | null;
  fees?: number | null;
  net_pnl?: number | null;
  exit_reason?: string | null;
}

export interface LadderDayFill {
  side: "buy" | "sell";
  at: string;
  time: string | null;
  symbol: string;
  price: number;
  /** `gap`: the market was already through the limit; `crossed`: it moved through the resting limit. */
  how: "gap" | "crossed";
  lots: LadderDayFillLot[];
}

export interface LadderDaySkip {
  symbol: string;
  reason: string;
  from: string | null;
  to: string | null;
  level: number | null;
  held: number | null;
  /** The cap that was full: lots, or dollars for `dollar_ceiling`. */
  cap: number | null;
  /** `group_cap_full`: the correlated group that was full. */
  group?: string | null;
  /** `dollar_ceiling`: what the open lots had cost. */
  open_cost?: number | null;
  arms: string[];
  occurrences: number;
}

export interface LadderDayOpenLot {
  position_id: string;
  symbol: string;
  shares: number;
  cost: number;
  bought_session: string;
  /** HH:MM, ET. */
  bought_time: string | null;
  /** Calendar days held at the session's close. */
  days: number;
  /** Its sell price that session: a falling target is the one its age had then. */
  target: number | null;
  bid: number | null;
  /** Gross at the bid, before any fee; null with no bid. */
  mark: number | null;
}

/** What a set of lots is worth at the session's close, as the module's `equity` marks it:
 *  `sold_net` + `mark` + `open_fees` = `total`. The last three are null where a held lot has no bid. */
export interface LadderDayBook {
  /** Lots sold to date, and their net. */
  sold: number;
  sold_net: number;
  open: number;
  /** What the open lots cost, negative. */
  open_value: number;
  /** The open lots, gross at the bid. */
  mark: number | null;
  /** The buying fee paid on the open lots and what selling them would cost, negative. */
  open_fees: number | null;
  total: number | null;
  unmarked: number;
}

/** A price an arm buys at next, and what keeps it from buying there; null where nothing does. The steps
 *  before it count as bought. */
export interface LadderDayStep {
  price: number;
  shares: number;
  waits: string | null;
  /** Live only: a working buy at this price is at the broker. */
  resting?: boolean;
}

/** The most lots that can be open at once, and the dollar ceiling where there is one, as the config
 *  sets them now. */
export interface LadderDayLimits {
  lots: number;
  dollars: number | null;
}

export interface LadderDayArm {
  arm: string;
  live: boolean;
  /** Live's paper twin (the follower), from the session it joined; absent from an older module. */
  twin?: boolean;
  enabled: boolean;
  bought: number;
  sold: number;
  gross_pnl: number;
  fees: number;
  net_pnl: number;
  open_at_close: number;
  /** Null when an open lot has no mark at this close or the previous one. */
  marked_change: number | null;
  unmarked: number;
  /** What the session's buys cost, negative. */
  bought_value: number;
  open_lots: LadderDayOpenLot[];
  book: LadderDayBook;
  /** An arm that buys one lot a session has bought it, so its steps are empty. */
  once_done: boolean;
  /** Per fund, the next two prices the arm buys at. */
  steps: Record<string, LadderDayStep[]>;
  /** Null for an arm the config no longer runs. */
  limits: LadderDayLimits | null;
}

export interface LadderDayNextBuy {
  /** Null when the arm buys nothing next: a cap, `once` done for the session, no reference close. */
  price: number | null;
  basis: "prev_close" | "last_lot" | "session_step" | "once_done" | "ladder_off" | "name_cap_full" | "arm_cap_full" | "no_reference_close";
  arms: string[];
  held: number;
  anchor?: number;
  oldest_open?: number | null;
  oldest_open_session?: string | null;
  step?: number;
  cap?: number;
}

export interface LadderDay {
  ok: true;
  mode: "paper";
  date: string;
  sessions: LadderDaySessions;
  /** Today by the market's calendar, whatever session is shown. */
  today: { date: string; session: boolean };
  hours: { start: string; end: string };
  live_arm: string | null;
  /** The follower the page leads with, from the session it joined; null before it or with none. */
  twin_arm?: string | null;
  loop: { ticks: number; first_at: string | null; last_at: string | null };
  funds: Record<string, LadderDayFund>;
  fills: LadderDayFill[];
  skipped: LadderDaySkip[];
  /** Each enabled arm's drop (0.07 is 7% under), as the config sets it. */
  drops?: Record<string, number>;
  /** The enabled arms that buy and sell a fund by its own drop and gain. */
  levels?: Record<string, LadderFundLevels>;
  arms: LadderDayArm[];
  next_buys: Record<string, LadderDayNextBuy[]>;
  /** The next session's levels, from the book at this close, once its reference close (this
   *  session's posted close) is known; null until then, and absent from an older module. */
  next_session?: LadderDayNextSession | null;
}

export interface LadderDayNextSession {
  date: string;
  /** An early close: the ladder takes no new lot that day, so these levels never rest. */
  half_day: boolean;
  /** Each fund's reference close for that session; a fund whose close has not posted is absent. */
  ref_closes: Record<string, number>;
  buys: Record<string, LadderDayNextBuy[]>;
  /** By arm, then fund. */
  steps: Record<string, Record<string, LadderDayStep[]>>;
}

export interface LadderLiveDayOrder {
  client_id: string;
  side: string;
  symbol: string;
  shares: number;
  limit_price: number;
  time_in_force: string | null;
  state: string;
  filled_shares: number | null;
  fill_price: number | null;
  placed_at: string | null;
  ended_session: string | null;
  /** 1 while the broker still works it. */
  working: number;
}

export interface LadderDayIntent {
  kind: "place" | "cancel";
  side: "buy" | "sell";
  symbol: string;
  client_id: string;
  from: string | null;
  to: string | null;
  occurrences: number;
  shares: number | null;
  limit: number | null;
  tif: string | null;
  why: string | null;
  /** The broker's own dry run of the order: true accepted, false refused, null not asked. */
  validated: boolean | null;
}

export interface LadderLiveDay {
  ok: true;
  mode: "live";
  date: string;
  sessions: LadderDaySessions;
  arm: string;
  funds: string[];
  dry_run: boolean;
  /** The live loop's window: its session start and its own disarm time. Absent from an older module. */
  hours?: { start: string; end: string };
  /** Today by the market's calendar (a weekday that is not an NYSE holiday), whatever the ledger holds for it
   *  yet. Absent from an older module: the page then goes by the weekday. */
  today?: { date: string; session: boolean };
  armed: {
    /** From the suite's arm journal: the arm given for this session, or a standing one that covers it. */
    armed_at: string | null;
    /** The day it was given: a standing arm's can be long before this session. */
    armed_on: string | null;
    armed_by: string | null;
    disarmed_at: string | null;
    /** The day it was disarmed: a standing arm can end long after the session it was given on. */
    disarmed_on: string | null;
    disarmed_by: string | null;
    disarm_reason: string | null;
  };
  intents: LadderDayIntent[];
  blocked: { symbol: string; reason: string; from: string | null; to: string | null; occurrences: number }[];
  alerts: { mode: string; symbol: string; reason: string; from: string | null; occurrences: number }[];
  /** Placed or ended this session. */
  orders: LadderLiveDayOrder[];
  fills: LadderDayFill[];
  net: {
    bought: number;
    sold: number;
    gross_pnl: number;
    fees: number;
    net_pnl: number;
    open_at_close: number;
    /** The held lots' move through the session, gross, at the paper loop's recorded bids (the live loop
     *  stores none); null with `unmarked` where a held lot has none. Absent from an older module. */
    marked_change?: number | null;
    unmarked?: number;
    /** What the session's buys cost, negative. */
    bought_value: number;
  };
  /** Every live lot to date. */
  book: LadderDayBook;
  /** Per fund; empty when the live settings do not resolve. */
  steps: Record<string, LadderDayStep[]>;
  limits: LadderDayLimits | null;
  /** The next session's steps, once this one's close has posted. */
  next_session: {
    date: string;
    half_day: boolean;
    ref_closes: Record<string, number>;
    steps: Record<string, LadderDayStep[]>;
  } | null;
  /** The lots held at the close, each with its recorded bid. Absent from an older module. */
  open_lots?: LadderDayOpenLot[];
  /** Each live fund through the session, from the paper loop's snapshots: the chart's path. */
  fund_days?: Record<string, LadderDayFund>;
  paper_lows: Record<string, { low_ask: number | null; low_at: string | null }>;
  paper_twin: {
    arm: string;
    bought: number;
    sold: number;
    net_pnl: number;
    marked_change?: number | null;
    book: LadderDayBook;
    /** Whether live bought, sold and holds the same lots (fund and shares), and at the same prices. */
    same: { lots: boolean; prices: boolean };
  };
  checks: {
    positions?: { readable?: boolean; funds?: Record<string, { ledger: number; broker: number; status: string }> };
  } | null;
}
