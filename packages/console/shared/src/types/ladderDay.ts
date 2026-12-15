/**
 * One ladder session told as what happened: `python -m cherrypick.ladder.cli day [--date] [--live]`,
 * passed through in the module's own snake_case inside a `BridgedResult`. The folding of fills
 * across arms, every money figure and every level are the module's (`day.py`); the page words them.
 */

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
  bid: number | null;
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
  open_lots: LadderDayOpenLot[];
}

export interface LadderDayNextBuy {
  /** Null when the arm buys nothing next: a cap, `once` done for the session, no reference close. */
  price: number | null;
  basis: "prev_close" | "last_lot" | "session_step" | "once_done" | "name_cap_full" | "arm_cap_full" | "no_reference_close";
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
    armed_at: string | null;
    armed_by: string | null;
    disarmed_at: string | null;
    disarmed_by: string | null;
    disarm_reason: string | null;
  };
  intents: LadderDayIntent[];
  blocked: { symbol: string; reason: string; from: string | null; to: string | null; occurrences: number }[];
  alerts: { mode: string; symbol: string; reason: string; from: string | null; occurrences: number }[];
  orders: Record<string, unknown>[];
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
  };
  /** The lots held at the close, each with its recorded bid. Absent from an older module. */
  open_lots?: LadderDayOpenLot[];
  /** Each live fund through the session, from the paper loop's snapshots: the chart's path. */
  fund_days?: Record<string, LadderDayFund>;
  paper_lows: Record<string, { low_ask: number | null; low_at: string | null }>;
  paper_twin: { arm: string; bought: number; sold: number; net_pnl: number; marked_change?: number | null };
  checks: {
    positions?: { readable?: boolean; funds?: Record<string, { ledger: number; broker: number; status: string }> };
  } | null;
}
