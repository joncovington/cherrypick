import type { ModelledCounts } from "../modelled.js";
// ------------------------------------------------------------------- module performance (shared)
// The suite-wide performance read every module shares: one calibration reading per arm tag,
// via `server/src/readers/performance.ts::readModulePerformance` / `GET /api/performance/:module`.
// Field names inside `reading` stay snake_case, matching `core.metrics`' own `calibration_reading`
// JSON verbatim, rather than a ~20-key hand mapping to camelCase.

import type { ArmStanding } from "./armStatus.js";
import type { MeasurementBreak } from "./modules.js";
import type { TradingMode } from "./status.js";

export const PERFORMANCE_MODULE_SCHEMA = {
  meic: "meic_ic",
  flies: "fly_book",
  earnings: "earnings",
  calendars: "dc_week",
  pmcc: "pmcc",
  curve: "curve_vx",
  bwb: "bwb_132",
  contango: "contango_etf",
  automations: "automations_trade",
  weeklyput: "weeklyput_put",
  ladder: "ladder_lot",
} as const;

export type PerformanceModuleId = keyof typeof PERFORMANCE_MODULE_SCHEMA;

/** A group's money laid out to add up (`core.metrics.money`): gross - fees - settlement - slippage = net
 *  over the trades that record every part; `unrecorded` are left out of the sums, never zeroed.
 *  `slippage` is null where the module concedes it inside the fill (MEIC, flies). */
export interface GroupMoney {
  trades: number;
  unrecorded: number;
  gross: number;
  fees: number;
  settlement: number;
  slippage: number | null;
  net: number;
  slippage_inside_fill: boolean;
  /** The premium at entry over the trades that record one (earnings so far); null where none does.
   *  Absent from an older core. */
  premium?: number | null;
  premium_trades?: number;
  /** Those trades' total cost ÷ that premium × 100; null without a premium. */
  cost_drag_pct?: number | null;
}

/** The earliest session holding a trade with no recorded net, and how many such trades the group
 *  holds (`core.metrics.first_unscored`, the reading's `unscored`). A running total over
 *  `sessionNets` has no net from that session on. `session` is null when every trade has a net. */
export interface FirstUnscored {
  session: string | null;
  records: number;
}

export interface ModulePerformanceGroup {
  tag: string;
  reading: Record<string, unknown>;
  /** Absent from an older core. */
  money?: GroupMoney;
  sessionNets: Array<[string, number]>;
  /** Where `sessionNets` stops being whole (`core.metrics.first_unscored`); the cumulative line, the
   *  drawdown chart and the regime card's running net stop there. Absent from an older core. */
  firstUnscored?: FirstUnscored;
  tradeNets: number[];
  /**
   * Flies only: return on peak risk, standing in for `return_on_capital`, which flies cannot have
   * (its ledger carries no per-trade capital -- a legged book's risk depends on completion).
   * Absent for every other module.
   */
  peakRisk?: OnPeakRisk;
  /** #996 part 3, each computed in core (`core.metrics`): the rolling window restarting at each era,
   *  the sessions the CVaR averages, and net by the market's trend. Absent from an older core. */
  rolling?: RollingEra[];
  tail?: CvarTail | null;
  byRegime?: Record<string, RegimeNet>;
  /** The fall from the highest net so far, per session (`core.analysis.underwater`). Absent from an
   *  older core. */
  underwater?: Underwater;
  /** Each weekday from the arm's first entry (`core.analysis.session_calendar`). Absent from an older core. */
  calendar?: SessionDay[];
  /** Whether the module keeps a log of its loop's runs: without one a day with no close is unknown,
   *  never quiet or partial. Absent from an older core. */
  loopLog?: boolean;
  /** The arm marked whole (`core.excursions.armmarked`), where its module marks its arms. */
  marked?: ArmMarked;
  /** Closes modelled rather than measured, by kind (`core.analysis.modeled_counts`); absent where none. */
  modelled?: ModelledCounts;
  /** Which strip leads the arm's page (`core.metrics read`): marked where the arm is marked whole, by
   *  session where its module holds nothing past the close; absent where it holds positions it does
   *  not yet mark whole, which draws none. */
  strip?: "marked" | "by_session";
  /** Where the arm stands: trading, retired or history (`readers/armStatus.ts`). */
  standing?: ArmStanding;
  /** Set on an advisor arm (`isAdvisedArm`), earnings' filtered arm (`isFilteredArm`, #2110) or its exit arm (`isExitArm`): a
   *  twin of a strategy's own book that no pooled figure adds in. The reader splits it once, so a page
   *  shows it apart without its own rule. */
  setApart?: "advised" | "filtered" | "exit";
}

/** An arm marked whole: closed net, each held position at its mark (`basis`), the two together, and
 *  the deepest the two fell below their high (null when never below it), from one replay. */
export interface ArmMarked {
  basis: string;
  /** What an open position is marked at, in a footer: "bid". */
  at: string;
  closed: number;
  open: number | null;
  open_n: number;
  marked: number | null;
  as_of: string | null;
  ticks: number;
  deepest: { depth: number; at: string; high: number; high_at: string | null } | null;
  /** Positions with no usable mark while held, which add nothing to the fall until they close
   *  (modules that record each position's own mark); absent for ladder. */
  unmarked?: number;
}

/** Where a MEIC day series stops for unrecorded fees: how many settled condors in its window lack
 *  fees, and the first day holding one (null with none). From that day the series has no net. */
export interface FeesUnrecorded {
  condors: number;
  from: string | null;
}

/** A weekday of an arm's calendar. `net` where it closed something, 0 with `quiet` where the loop ran
 *  and closed nothing; no `net` where nothing is known of it. `partial` where the loop made no pass
 *  for over half an hour of the regular session (`core.analysis.loop_gap`), the gap's ET from and to,
 *  with or without a net, never quiet. Display only: metrics count closes. */
export interface SessionDay {
  date: string;
  net?: number;
  quiet?: boolean;
  partial?: { from: string; to: string };
  holiday?: boolean;
  early_close?: boolean;
  /** Positions held at the session's close (`ledgers.held_by_session`), where any were: a day that
   *  closed nothing but carried risk. Absent from an older core and in a module that holds nothing overnight. */
  held?: number;
  /** The console's own: a session that closed a condor whose fees are not recorded, so it has no net (n/r). */
  unrecorded?: boolean;
}

/** `core.analysis.underwater`: each session's depth below the running high (zero or below), the last
 *  and lowest of them, the median episode's depth, and the mean calendar days from a high to the
 *  session that regained it over the `closed` episodes (null with none closed). */
export interface Underwater {
  series: Array<[string, number]>;
  current: number;
  max: number;
  typical: number;
  recovery_days: number | null;
  episodes: number;
  closed: number;
}

/** One era of the rolling window (`core.metrics.rolling_eras`): a point [session, mean, sharpe] from
 *  its 20th session; an era shorter than the window has none. */
export interface RollingEra {
  start: string;
  end: string;
  sessions: number;
  points: Array<[string, number, number | null]>;
}

/** The sessions `cvar` averages (`core.metrics.cvar_tail`): how many of how many, and the best of them. */
export interface CvarTail {
  count: number;
  of: number;
  cut: number;
  quantile: number;
}

/** Session nets under one market-trend label (`core.metrics.net_by_label`). */
export interface RegimeNet {
  sessions: number;
  net: number;
  mean: number;
}

/** Each session's market trend (`core.marketregime`, SPX daily bars before the session). */
export interface SessionRegime {
  ok: boolean;
  labels: Record<string, string | null>;
  error?: string;
}

/** A position's MAE beside its net (`core.metrics mae-net`), and the quartiles of MAE. */
export interface MaePair {
  id: string;
  tag: string;
  mae: number;
  net: number;
}

export interface MaeQuartiles {
  positions: number;
  worst: { positions: number; closed_above: number; mae_at_most: number };
  best: { positions: number; closed_above: number; mae_at_least: number };
}

export interface MaeNetResult {
  ok: boolean;
  pairs: MaePair[];
  /** Positions with no trade of that id: counted, never given a net. */
  unmatched: number;
  quartiles: MaeQuartiles | null;
  byTag: Record<string, MaeQuartiles | null>;
  /** The module's arms hold the same lots (`core.ledgers.arms_share_lots`): only `byTag` means anything
   *  then. Absent from an older server and from a failed read. */
  armsShareLots?: boolean;
  error: string | null;
}

/** Σ settled net / Σ session peak risk over the finished sessions that have a peak. */
export interface OnPeakRisk {
  net: number;
  peakRisk: number;
  ratio: number | null;
  /** Sessions the ratio covers, out of `of` settled sessions in scope. */
  sessions: number;
  of: number;
  /** How many of `sessions` had their peak replayed from positions by this console. */
  replayed: number;
  /** How many took flies' own figure off the settled book (`fly_books.peak_risk`); the rest of
   *  `sessions` beyond `booked + replayed` were the live loop's tick record. */
  booked: number;
}

export interface ExitReasonRow {
  tag: string;
  reason: string;
  n: number;
  /** Trades in the row whose net was above zero, so the row's win rate is `wins / n`. */
  wins: number;
  net: number | null;
  avgNet: number | null;
}

export interface HeldBackRow {
  tag: string;
  action: string;
  reason: string;
  gate: string | null;
  n: number;
}

/** One closed position's excursion (`core.excursions list`): the record's own id and arm. */
export interface ExcursionPosition {
  id: string;
  tag: string;
  symbol: string;
  /** The worst point from entry to close, at most 0. */
  mae: number;
  /** The best point from entry to close, at least 0. */
  mfe: number;
  /** Usable marks between entry and close. */
  n: number;
  /** The basis the module's marks are in (`gross_as_recorded`, `gross_at_mid`, ...). */
  basis: string;
}

export interface ExcursionsDistribution {
  median: number | null;
  n: number;
}

/** Each arm's MAE and MFE medians over its own positions, by arm. */
export type ArmDistributions = Record<string, { mae: ExcursionsDistribution; mfe: ExcursionsDistribution }>;

export interface ExcursionsData {
  positions: ExcursionPosition[];
  maeDistribution: ExcursionsDistribution;
  mfeDistribution: ExcursionsDistribution;
  /** Positions core could not price, counted under its reason: never shown as a 0. */
  notPriced: Record<string, number>;
  /** The same counts by arm, so an arm's page states its own and not the module's. Absent from a
   *  server older than the split. */
  notPricedByTag?: Record<string, Record<string, number>>;
  /** Each arm's MAE and MFE medians over its own positions, so an arm's page and a module whose arms
   *  hold the same lots (ladder) never read a median pooled across arms. Absent from an older server. */
  distributionByTag?: ArmDistributions;
  /** The module's arms hold the same lots (`core.ledgers.arms_share_lots`: ladder): a figure pooled across
   *  arms counts such a lot once per arm, so the tab reads its excursions per arm. Absent from an older server. */
  armsShareLots?: boolean;
  /** On an answer narrowed to one arm, whose `positions` are that arm's alone: every arm's tag, sorted, and
   *  the other arms' `[mae, mfe]` points, in the read's own order, for the layer drawn behind it. */
  backdrop?: { tags: string[]; points: Array<[number, number]> };
}

export interface ExcursionsResult {
  ok: boolean;
  data: ExcursionsData | null;
  error: string | null;
}

/** One module's excursions over the performance read's own window (`GET /api/performance/:module/excursions`). */
export interface ModuleExcursionsResult {
  /** MAE/MFE per closed position -- `services/excursionsBridge.ts`. `ok: false` where core refused, never
   * a fabricated empty result. */
  excursions: ExcursionsResult;
  /** Each excursion's net from this ledger (#996 part 3); absent where there are no excursions. */
  maeNet?: MaeNetResult;
}

/** Each arm's standing by tag, over every arm the module's all-time reading groups
 *  (`GET /api/performance/:module/standings`); empty with the reason where that reading failed. */
export interface ArmStandingsResult {
  standings: Record<string, ArmStanding>;
  error: string | null;
}

export interface ModulePerformanceResult {
  ok: boolean;
  module: PerformanceModuleId;
  /** Which ledger this reads: paper (the promotion evidence) or the module's live book. */
  mode: TradingMode;
  schema: string;
  /** `moduleEra`: the module's own stamped era the reading is also scoped to (pmcc's
   * `CURRENT_ERA`), or null where the module has none or `key` is ALL. */
  era: { key: "current" | "ALL"; from: string | null; note: string | null; moduleEra: string | null };
  nRecords: number;
  groups: ModulePerformanceGroup[];
  /** Every group together (`core.metrics.money`), so a costs tab totals nothing itself. */
  money?: GroupMoney | null;
  /** Realized exit reasons per tag, or `{unavailable}` for a module with no single exit-reason
   * concept (flies) -- `readers/exitReasons.ts`, read directly (a query, not `metricsBridge`). */
  exitReasons: ExitReasonRow[] | { unavailable: string };
  /** What an execution gate held back before a verdict could act. Always an array, including
   * empty -- a module with no management-events table (MEIC) has a real "nothing held back," not
   * an unavailable read the way `exitReasons` can be. */
  heldBack: HeldBackRow[];
  /** Dates results either side must never be pooled -- `readers/integrity.ts::readMeasurementBreaks`
   * against this module's own `paper_trades.db`, the same table every module's own reader already
   * surfaces (`readers/meic.ts`, ...). Empty when the ledger has none recorded, not unavailable --
   * a module with a clean history is a real state. */
  breaks: MeasurementBreak[];
  /** Each session's market trend, the labels `byRegime` splits by; absent from an older core. */
  regime?: SessionRegime;
  /** Arms holding positions that closed nothing in the read, each marked at its holdings alone
   *  (`core.metrics read`'s `held`), kept apart from `groups`, which are closed records' readings.
   *  Absent where none is held or the module does not mark its arms. */
  held?: Record<string, ArmMarked>;
  error: string | null;
}
