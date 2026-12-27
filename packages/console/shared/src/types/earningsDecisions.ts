/** What held back an exit the loop had seen: exits had not started, a leg's quotes were too wide, the loop
 *  had taken its closes for that minute, or the close itself failed. */
export type EarningsBlocker = "early" | "wide" | "turn" | "other";

/** A stretch of checks that saw an exit and could not take it, in minutes after midnight ET. */
export interface EarningsHeldRun {
  kind: EarningsBlocker;
  from: number;
  to: number;
}

/** One trade the loop saw a reason to get out of, as it stood when the range ended. */
export interface EarningsExitLane {
  orderId: string;
  symbol: string;
  strategy: string;
  arm: string | null;
  /** Why it was to close, as last seen. */
  reason: string;
  /** The last session in the range an exit was seen on, which `runs` and `at` are of. */
  day: string;
  runs: EarningsHeldRun[];
  /** The close, the last check of one still waiting, or when the reason went away. */
  at: number;
  state: "closed" | "waiting" | "gone";
  /** The first check that ever saw an exit; it can be an earlier session. */
  first: { day: string; at: number };
  /** Minutes held back since then, over every session, and what held it longest; null where nothing did. */
  held: number | null;
  blocker: EarningsBlocker | null;
  /** Before costs, at the middle price: when the exit was first seen, at the close, and the difference. */
  firstGross: number | null;
  closeGross: number | null;
  change: number | null;
}

/** Closed exits under one heading. The three sums are null where any of its trades has no price. */
export interface EarningsWaitSum {
  exits: number;
  /** Minutes held: the middle one and the longest; null where nothing was held. */
  usual: number | null;
  longest: number | null;
  /** The changes of those that closed higher than when first seen, and of those that closed lower. */
  higher: number | null;
  lower: number | null;
  change: number | null;
}

export type EarningsDecisionSpan = "day" | "week" | "month" | "year" | "all";

/** Earnings' decisions tab (`GET /api/earnings/decisions?span=&day=&symbol=&era=`). */
export interface EarningsDecisions {
  today: string;
  span: EarningsDecisionSpan;
  /** The sessions read; both null for all of them. One day has the sessions either side. */
  from: string | null;
  to: string | null;
  prev: string | null;
  next: string | null;
  halfDay: boolean;
  /** The range holds a session still being checked. */
  running: boolean;
  /** When exits start, and how many closes one check may take. */
  exits: string;
  perCheck: number;
  options: { names: string[] };
  seen: {
    trades: number;
    closed: number;
    atOnce: number;
    waited: number;
    waiting: number;
    gone: number;
    reasons: Array<{ reason: string; trades: number }>;
    /** Open trades checked in the range on which no exit was seen. */
    none: number;
    /** Checks that looked at any of these trades. */
    checks: number;
  };
  lanes: EarningsExitLane[];
  /** The set-apart arms' own, in no figure. */
  apart: EarningsExitLane[];
  /** The closed trades in the range that waited; `once` is the same change on those taken at once. */
  wait: {
    exits: number;
    /** Null where one of them has no price to compare. */
    higher: number | null;
    first: number | null;
    change: number | null;
    close: number | null;
    once: number | null;
    /** Whether every one was priced between bid and ask; trades entered before that were priced at the far side. */
    atMid: boolean;
  };
  /** When no strategy's trade was judged: why, the last check of the range, and the last session before it with an
   *  exit. "entered" is trades opened on its last session alone; "unpriced" is no check with a usable price. */
  quiet: { why: "none" | "entered" | "unpriced" | "unchecked"; open: number; lastCheck: string | null; lastDay: string | null } | null;
  /** Every exit closed since the exit rules last changed (or the era began, if later), whatever the range. */
  usual: {
    since: string;
    closed: number;
    waited: EarningsWaitSum;
    once: EarningsWaitSum;
    blockers: Array<EarningsWaitSum & { kind: EarningsBlocker }>;
    /** Waits that ran past a session's end; closes taken on wide quotes; exits whose reason went away at
     *  least once; checks that found no price for a trade. */
    overnight: number;
    tookWide: number;
    went: number;
    unpriced: number;
    patience: number;
    apart: Array<EarningsWaitSum & { key: string; arm: string | null }>;
    reasons: Array<{ reason: string; closed: number; waited: number; change: number | null }>;
    all: number | null;
    /** Waited exits by minutes held: up to 10, 11 to 30, over 30. */
    lengths: [number, number, number];
  };
}

export interface EarningsDecisionStep {
  from: number;
  to: number;
  state: "hold" | "held" | "unpriced" | "closed";
  kind: EarningsBlocker | null;
  /** The exit seen; on a hold, the one that had gone away. */
  reason: string | null;
  grossFrom: number | null;
  grossTo: number | null;
}

/** One trade's session, step by step (`GET /api/earnings/decision/:id?day=`). */
export interface EarningsDecisionDetail {
  orderId: string;
  symbol: string;
  strategy: string;
  arm: string | null;
  day: string;
  state: EarningsExitLane["state"];
  reason: string;
  blocker: EarningsBlocker | null;
  /** The session is today's and the loop is still checking. */
  running: boolean;
  /** When wide quotes stop holding it, or exits start; null where neither is ahead. */
  until: { kind: "early" | "wide"; at: string } | null;
  /** The strategy's own gross figure for the reason, from the settings as they are now. */
  limit: number | null;
  firstGross: number | null;
  /** At the close, or at the session's last priced check. */
  gross: number | null;
  /** Minutes wide quotes held it that session. */
  wide: number;
  /** The widest leg at the last priced check and the most the loop accepts, in percent of its price. */
  widest: number | null;
  widestLimit: number;
  steps: EarningsDecisionStep[];
  /** Steps left out before the first one here. */
  earlier: number;
  open: boolean;
}
