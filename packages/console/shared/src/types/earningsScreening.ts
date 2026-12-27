import type { EarningsReportTime } from "./earningsToday.js";

/** One figure a morning reading fell short on (`symbol_watch.tier_misses`). `needs` is the strict bar. */
export interface EarningsMiss {
  criterion: string;
  kind: "fail" | "may_clear" | "near" | "missing";
  measured: number | null;
  needs: number | null;
}

/** How a name read this morning. `clears`: below a bar only on readings that can still move before the
 *  entry window. `unchecked`: a reading it is judged on is missing. */
export type EarningsMorningState = "passes" | "near" | "clears" | "fails" | "unchecked";

export interface EarningsSoon {
  symbol: string;
  date: string;
  when: EarningsReportTime;
  expectedPct: number | null;
  ivRv: number | null;
  /** Share of past reports the stock moved less than its options expected, in percent. */
  insidePct: number | null;
  state: EarningsMorningState;
  misses: EarningsMiss[];
  /** The module's own words, for a reading saved without its misses. */
  note: string | null;
}

export type EarningsStateCounts = Record<EarningsMorningState, number>;

export interface EarningsMorningScan {
  /** `late`: a session's scan is past its time and has not run, or an earlier one never finished. */
  state: "done" | "running" | "late" | "none";
  /** When the last pass finished, or the one running began. */
  at: string | null;
  done: number;
  total: number;
  /** Sessions the scan reaches past its own day. */
  reach: number;
}

export interface EarningsReviewed {
  symbol: string;
  date: string | null;
  when: EarningsReportTime;
  /** The calendar gave no report time, so it was taken as after the close. */
  assumed: boolean;
  expectedPct: number | null;
  ivRv: number | null;
  insidePct: number | null;
  /** Strategies that opened, and the commonest reason the others did not. */
  opened: string[];
  others: string | null;
}

export interface EarningsReviewGroup {
  /** `first`: refused before an option chain was read. `screen`: by a check on the chain. `passed`: every
   *  check cleared by one strategy or more, and none opened. */
  kind: "first" | "screen" | "passed";
  reason: string | null;
  names: Array<Pick<EarningsReviewed, "symbol" | "date" | "when">>;
}

/** What one session's entry scan reviewed. */
export interface EarningsReviewDay {
  day: string;
  prev: string | null;
  next: string | null;
  /** The last earlier session with names, when this one had none. */
  lastWithNames: string | null;
  /** The scan's own words for a session it found nothing on. */
  empty: string | null;
  names: number;
  opened: EarningsReviewed[];
  groups: EarningsReviewGroup[];
  assumed: number;
}

/** Earnings' screening tab (`GET /api/earnings/screening?day=&era=`): the morning scan and one session's reviews. */
export interface EarningsScreening {
  today: string;
  scan: EarningsMorningScan;
  /** When the entry scan runs, `HH:MM` ET. */
  entryAt: string;
  /** Morning criteria the entry screen is set not to judge. */
  notAtEntry: string[];
  counts: EarningsStateCounts;
  days: Array<{ day: string; names: number; counts: EarningsStateCounts }>;
  names: EarningsSoon[];
  review: EarningsReviewDay | null;
}

/** `screen_metrics.breakdown`: every count is one name, one strategy, one night. */
export interface EarningsScreenBreakdown {
  screened: number;
  accepted: number;
  opened: number;
  drops: Array<{ reason: string; count: number }>;
  unrecorded: number;
  rejected: number;
  unmeasured: number;
  first: Array<{ reason: string; total: number }>;
  chain: Array<{ reason: string; total: number; sole: number }>;
  /** `bands`: within a tenth of the limit, to a quarter, to half, further off. */
  distances: Array<{ reason: string; first: boolean; bands: [number, number, number, number] }>;
  unread: number;
}

/** The part of `GET /api/earnings/screen` the tab reads. */
export interface EarningsScreenCounts {
  ok: boolean;
  error: string | null;
  metrics: {
    since: string | null;
    funnel: { prefiltered_symbols: number };
    excluded: Array<{ kind: string; rows: number; note: string }>;
    breakdown: EarningsScreenBreakdown;
  } | null;
}
