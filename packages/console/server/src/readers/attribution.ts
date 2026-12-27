import type { AttributionArmResult, AttributionTradeResult, PerformanceModuleId, TradingMode } from "@console/shared";
import type { ConsoleConfig } from "../config.js";
import { readAttributionArm, readAttributionTrade } from "../services/attributionBridge.js";
import { eraWindow } from "./meic.js";
import { MODULE_SCHEMA, moduleLedgerPath } from "./performance.js";

/**
 * Greek P&L attribution for the console (`GET /api/attribution`, `GET /api/attribution/trade`),
 * through `services/attributionBridge.ts`, from the ledger the header's mode names: MEIC's paper
 * ledger or its live one. Core reads MEIC's SPX and XSP condors and says "not read for this module"
 * for any other. A live close is read under the arm that took it (its `live_arm`); one with no arm
 * recorded reads under `live`, the account tag.
 */

/** One arm's attribution over the header's era and symbol: its totals and its over-bound trades. */
export async function readArmAttribution(
  config: ConsoleConfig,
  module: PerformanceModuleId,
  arm: string,
  era: string | null,
  mode: TradingMode,
  symbol: string | null = null,
): Promise<AttributionArmResult> {
  const dbPath = moduleLedgerPath(config, module, mode);
  if (dbPath === null) return { ok: false, read: false, reason: null, error: `${module} keeps no ${mode} ledger`, data: null };
  // Only MEIC's ledger has eras by date; another module's window is the whole ledger, which core
  // answers with "not read for this module" in any case.
  const window = module === "meic" ? eraWindow(era) : { from: null, to: null };
  return readAttributionArm(dbPath, MODULE_SCHEMA[module], arm, { ...window, symbol });
}

/** One position's attribution, with its steps, from the ledger the calendar's or history's trade
 *  came from. */
export async function readTradeAttribution(
  config: ConsoleConfig,
  module: PerformanceModuleId,
  positionId: string,
  mode: TradingMode,
): Promise<AttributionTradeResult> {
  const dbPath = moduleLedgerPath(config, module, mode);
  if (dbPath === null)
    return { ok: false, read: false, attributed: false, reason: null, error: `${module} keeps no ${mode} ledger`, trade: null };
  return readAttributionTrade(dbPath, MODULE_SCHEMA[module], positionId);
}
