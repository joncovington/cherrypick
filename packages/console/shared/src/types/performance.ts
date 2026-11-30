// ------------------------------------------------------------------- module performance (shared)
// The suite-wide performance read every module shares: one calibration reading per arm tag,
// via `server/src/readers/performance.ts::readModulePerformance` / `GET /api/performance/:module`.
// Field names inside `reading` stay snake_case, matching `core.metrics`' own `calibration_reading`
// JSON verbatim, rather than a ~20-key hand mapping to camelCase.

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
}

export interface ModulePerformanceGroup {
  tag: string;
  reading: Record<string, unknown>;
  /** Absent from an older core. */
  money?: GroupMoney;
  sessionNets: Array<[string, number]>;
  tradeNets: number[];
  /**
   * Flies only: return on peak risk, standing in for `return_on_capital`, which flies cannot have
   * (its ledger carries no per-trade capital -- a legged book's risk depends on completion).
   * Absent for every other module.
   */
  peakRisk?: OnPeakRisk;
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

export interface ExcursionPosition {
  id: string;
  tag: string;
  symbol: string;
  mae: number;
  mfe: number;
  n: number | null;
}

export interface ExcursionsDistribution {
  median: number | null;
  n: number;
}

export interface ExcursionsData {
  positions: ExcursionPosition[];
  maeDistribution: ExcursionsDistribution;
  mfeDistribution: ExcursionsDistribution;
}

export interface ExcursionsResult {
  ok: boolean;
  data: ExcursionsData | null;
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
  /** MAE/MFE per closed position -- `services/excursionsBridge.ts`. `ok: false` for a module with
   * no Python excursions support (meic/flies/bwb), never a fabricated empty result. */
  excursions: ExcursionsResult;
  error: string | null;
}
