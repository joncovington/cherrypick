import path from "node:path";
import {
  isAdvisedArm,
  isExitArm,
  isFilteredArm,
  PERFORMANCE_MODULE_SCHEMA,
  type ExitReasonRow,
  type HeldBackRow,
  type MeasurementBreak,
  type ExcursionsResult,
  type ModulePerformanceGroup,
  type ModulePerformanceResult,
  type PerformanceModuleId,
  type TradingMode,
} from "@console/shared";
import type { ConsoleConfig } from "../config.js";
import { suiteEra, withReadOnlyDb } from "./db.js";
import { readMaeNetAsync, readModuleMetricsAsync, type ModuleMetricsGroup } from "../services/metricsBridge.js";
import { readExitReasons } from "./exitReasons.js";
import { readMeasurementBreaks } from "./integrity.js";
import { readExcursions } from "../services/excursionsBridge.js";
import { onPeakRiskOver, peakRiskSessions } from "./fliesPeakRisk.js";
import { CURRENT_ERA as PMCC_CURRENT_ERA } from "./pmcc.js";
import { retiredSince, standingsFor } from "./armStatus.js";

/**
 * A module whose ledger stamps its own era on every row, and the era it counts as evidence. The
 * suite epoch alone is not that module's window: pmcc's eras are roster changes stamped at entry,
 * so a date bound would both admit earlier eras' rows and disagree with the module's own headline.
 * Scoped by the stamp, through `core.metrics read --era` (`ledgers.ERA_SCHEMAS`).
 */
export const MODULE_ERA: Partial<Record<PerformanceModuleId, string>> = { pmcc: PMCC_CURRENT_ERA };

/**
 * The shared performance read: one module's calibration reading, per profile, via
 * `services/metricsBridge.ts`. The counterpart to each module's own bespoke reader
 * (`readers/meic.ts`, `readers/curve.ts`, ...) -- this is the SUITE-WIDE half every module shares
 * (the same ~20 metrics, the same schema registry), not a replacement for a module's own richer
 * page.
 *
 * Every module here trades paper as its evidence source (`calibrate`'s own "paper only" rule --
 * live-tagged ledgers never feed a promotion reading), so the default read is that module's
 * `paper_trades.db`. `mode="live"` reads the live ledger instead, for the modules whose page has a
 * paper/live toggle: until 2026-09-30 this slide ignored the toggle and showed paper under a live
 * badge. A live reading is a measurement of the live book, never a promotion input.
 */

export const MODULE_SCHEMA = PERFORMANCE_MODULE_SCHEMA;

export type { PerformanceModuleId };

const MODULE_DIR_KEY = {
  meic: "meicDir",
  flies: "fliesDir",
  earnings: "earningsDir",
  calendars: "calendarsDir",
  pmcc: "pmccDir",
  curve: "curveDir",
  bwb: "bwbDir",
  contango: "contangoDir",
  automations: "automationsDir",
  weeklyput: "weeklyputDir",
  ladder: "ladderDir",
} as const satisfies Record<PerformanceModuleId, keyof ConsoleConfig["paths"]>;

export function performanceDbPath(config: ConsoleConfig, module: PerformanceModuleId): string {
  return path.join(config.paths[MODULE_DIR_KEY[module]], "paper_trades.db");
}

/**
 * The live ledger of each module whose page carries a paper/live toggle -- the same file that
 * module's own readers open in live mode. A module absent here has no live book to read.
 */
export const LIVE_LEDGER = {
  meic: "meic_trades.db",
  flies: "live_trades.db",
  earnings: "earnings_trades.db",
  // The narrow live pilot (2026-09-18): the same `bwb_positions` schema in its own file, which
  // `core.metrics read --schema bwb_132` reads as it reads paper.
  bwb: "live_trades.db",
  // The ladder's live path (#1337): the paper schema in its own file, read with `ladder_lot` as paper is.
  ladder: "live_trades.db",
} as const satisfies Partial<Record<PerformanceModuleId, string>>;

function hasLiveLedger(module: PerformanceModuleId): module is keyof typeof LIVE_LEDGER {
  return module in LIVE_LEDGER;
}

/** The ledger file for `mode`, or null when the module has no live book. */
export function ledgerFile(module: PerformanceModuleId, mode: TradingMode): string | null {
  if (mode === "paper") return "paper_trades.db";
  return hasLiveLedger(module) ? LIVE_LEDGER[module] : null;
}

/** The full path of `module`'s ledger for `mode`, or null when the module has no live book. Shared
 *  with `readers/analysis.ts`, so the two slides can never read different files. */
export function moduleLedgerPath(config: ConsoleConfig, module: PerformanceModuleId, mode: TradingMode): string | null {
  const file = ledgerFile(module, mode);
  return file === null ? null : path.join(config.paths[MODULE_DIR_KEY[module]], file);
}

function readBreaks(dbPath: string): MeasurementBreak[] {
  return withReadOnlyDb<MeasurementBreak[]>(dbPath, [], (db) => readMeasurementBreaks(db));
}

/**
 * `era="current"` (the default) bounds to the suite's own `data_epoch` (`suiteEra` -- the same
 * lever `calibrate` enforces), and for a module in `MODULE_ERA` also to its own stamped era
 * (`core.metrics read --era`, never a date guess that could disagree with the module's boundary).
 * The exit-reason, held-back and excursion reads take the same era, so no card on the slide answers
 * for a different window. `era="ALL"` pools every session and every era on file. MEIC's
 * advisor-era cutover is a date, not a stamp, and is not integrated here yet.
 */
export async function readModulePerformance(
  config: ConsoleConfig,
  module: PerformanceModuleId,
  era: "current" | "ALL" = "current",
  mode: TradingMode = "paper",
): Promise<ModulePerformanceResult> {
  const schema = MODULE_SCHEMA[module];
  const suite = suiteEra(config.paths.orchestratorConfig);
  const start = era === "current" ? suite.from : null;
  const moduleEra = era === "current" ? (MODULE_ERA[module] ?? null) : null;
  const file = ledgerFile(module, mode);
  if (file === null) {
    return {
      ok: false,
      module,
      mode,
      schema,
      era: { key: era, from: start, note: suite.note, moduleEra },
      nRecords: 0,
      groups: [],
      exitReasons: { unavailable: `${module} has no live ledger` },
      heldBack: [],
      breaks: [],
      excursions: { ok: false, data: null, error: `${module} has no live ledger` },
      error: `${module} has no live ledger — its performance reading is paper only`,
    };
  }
  const dbPath = path.join(config.paths[MODULE_DIR_KEY[module]], file);

  // Independent of the metrics reading -- a query straight off the ledger, not through
  // metricsBridge -- so it's read whether or not the calibration reading itself succeeds; a
  // module whose ledger schema `core.metrics` doesn't yet know should still show its exit reasons.
  const exits = readExitReasons(config, module, file, moduleEra);
  const breaks = readBreaks(dbPath);
  // Over the metrics read's own window, so each excursion is a trade the reading nets. Each
  // excursion's net is joined in core on the position id (#996); it needs only the excursions, so it
  // runs beside the metrics read rather than after it.
  const excursionsRead = readExcursions(module, dbPath, start, moduleEra);
  const retired = retiredSince(config, module);
  const [excursions, res, maeNet] = await Promise.all([
    excursionsRead,
    readModuleMetricsAsync(dbPath, schema, start, null, moduleEra, Date.now(), true, mode === "paper"),
    excursionsRead.then((x) =>
      x.ok && x.data !== null
        ? readMaeNetAsync(
            dbPath,
            schema,
            start,
            moduleEra,
            x.data.positions.map((p) => ({ id: p.id, tag: p.tag, mae: p.mae })),
          )
        : undefined,
    ),
  ]);
  if (!res.ok || res.metrics === null) {
    return {
      ok: false,
      module,
      mode,
      schema,
      era: { key: era, from: start, note: suite.note, moduleEra },
      nRecords: 0,
      groups: [],
      exitReasons: exits.exitReasons,
      heldBack: exits.heldBack,
      breaks,
      excursions,
      error: res.error,
    };
  }
  const standings = await standingsFor(config, module, Object.keys(res.metrics.groups), retired);
  const plain: ModulePerformanceGroup[] = Object.entries(res.metrics.groups).map(([tag, g]: [string, ModuleMetricsGroup]) => ({
    tag,
    reading: g.reading,
    sessionNets: g.session_nets,
    ...(g.first_unscored ? { firstUnscored: g.first_unscored } : {}),
    tradeNets: g.trade_nets,
    ...(g.money ? { money: g.money } : {}),
    ...(g.rolling ? { rolling: g.rolling } : {}),
    ...(g.tail !== undefined ? { tail: g.tail } : {}),
    ...(g.by_regime ? { byRegime: g.by_regime } : {}),
    ...(g.underwater ? { underwater: g.underwater } : {}),
    ...(g.calendar ? { calendar: g.calendar } : {}),
    ...(g.loop_log !== undefined ? { loopLog: g.loop_log } : {}),
    ...(g.marked ? { marked: g.marked } : {}),
    ...(g.modeled ? { modelled: g.modeled } : {}),
    ...(g.strip ? { strip: g.strip } : {}),
    standing: standings.get(tag)!,
    ...(isAdvisedArm(tag)
      ? { setApart: "advised" as const }
      : module === "earnings" && isFilteredArm(tag)
        ? { setApart: "filtered" as const }
        : module === "earnings" && isExitArm(tag)
          ? { setApart: "exit" as const }
          : {}),
  }));
  // Flies has no per-trade capital, so `return_on_capital` is always empty for it; return on peak
  // risk stands in, per group, over the same window the reading covers.
  const groups =
    module === "flies"
      ? withReadOnlyDb(dbPath, plain, (db) =>
          plain.map((g) => ({ ...g, peakRisk: onPeakRiskOver(peakRiskSessions(db, { arm: g.tag, start })) })),
        )
      : plain;
  return {
    ok: true,
    module,
    mode,
    schema,
    era: { key: era, from: start, note: suite.note, moduleEra },
    nRecords: res.metrics.n_records,
    groups,
    money: res.metrics.money,
    exitReasons: exits.exitReasons,
    heldBack: exits.heldBack,
    breaks,
    excursions,
    ...(maeNet ? { maeNet } : {}),
    ...(res.metrics.regime ? { regime: res.metrics.regime } : {}),
    ...(res.metrics.held ? { held: res.metrics.held } : {}),
    error: null,
  };
}
