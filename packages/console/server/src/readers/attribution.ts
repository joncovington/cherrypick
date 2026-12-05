import type { AttributionArmResult, AttributionTradeResult, PerformanceModuleId, TradingMode } from "@console/shared";
import type { ConsoleConfig } from "../config.js";
import { readAttributionArm, readAttributionTrade } from "../services/attributionBridge.js";
import { eraWindow } from "./meic.js";
import { MODULE_SCHEMA, moduleLedgerPath } from "./performance.js";

/**
 * Greek P&L attribution for the console (`GET /api/attribution`, `GET /api/attribution/trade`),
 * through `services/attributionBridge.ts`. Core reads MEIC's SPX and XSP condors from the paper
 * ledger and says "not read for this module" for any other; the live ledger is not read yet, so a
 * live request is answered here, without asking core, and draws nothing.
 */

export const PAPER_ONLY = "paper only for now: the attribution is read from the paper ledger";

/** One arm's attribution over the header's era: its totals and its over-bound trades. */
export async function readArmAttribution(
  config: ConsoleConfig,
  module: PerformanceModuleId,
  arm: string,
  era: string | null,
  mode: TradingMode,
): Promise<AttributionArmResult> {
  if (mode === "live" && module === "meic") return { ok: true, read: false, paperOnly: true, reason: PAPER_ONLY, error: null, data: null };
  const dbPath = moduleLedgerPath(config, module, mode);
  if (dbPath === null) return { ok: false, read: false, reason: null, error: `${module} keeps no ${mode} ledger`, data: null };
  // Only MEIC's ledger has eras by date; another module's window is the whole ledger, which core
  // answers with "not read for this module" in any case.
  const window = module === "meic" ? eraWindow(era) : { from: null, to: null };
  return readAttributionArm(dbPath, MODULE_SCHEMA[module], arm, window);
}

/** One position's attribution, with its steps, from the ledger the calendar's or history's trade
 *  came from. */
export async function readTradeAttribution(
  config: ConsoleConfig,
  module: PerformanceModuleId,
  positionId: string,
  mode: TradingMode,
): Promise<AttributionTradeResult> {
  if (mode === "live" && module === "meic") {
    return { ok: true, read: false, paperOnly: true, attributed: false, reason: PAPER_ONLY, error: null, trade: null };
  }
  const dbPath = moduleLedgerPath(config, module, mode);
  if (dbPath === null)
    return { ok: false, read: false, attributed: false, reason: null, error: `${module} keeps no ${mode} ledger`, trade: null };
  return readAttributionTrade(dbPath, MODULE_SCHEMA[module], positionId);
}
