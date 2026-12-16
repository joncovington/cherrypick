import fs from "node:fs";
import path from "node:path";
import type { TradeReport, TradeReportMode, TradeReportPayload } from "@console/shared";
import type { ConsoleConfig } from "../config.js";

/**
 * MEIC's trade-analysis report (`python -m cherrypick.meic.trade_report --write --both`, nightly under
 * the supervisor): `data/meic/trade_report-paper.json` and `trade_report-live.json`, one file a mode,
 * never pooled. Returned as written; this reader derives no figure. It reads only the asked mode's
 * file and refuses one whose scopes name the other mode, so live never shows paper.
 */
const FILE: Record<TradeReportMode, string> = {
  paper: "trade_report-paper.json",
  live: "trade_report-live.json",
};

function empty(mode: TradeReportMode, reason: string): TradeReportPayload {
  return { mode, as_of: null, scopes: [], reason };
}

export function readTradeReport(config: ConsoleConfig, mode: TradeReportMode): TradeReportPayload {
  const file = path.join(config.paths.meicDir, FILE[mode]);
  let raw: string;
  try {
    raw = fs.readFileSync(file, "utf8");
  } catch {
    return empty(mode, `no ${mode} report yet: the nightly meic-trade-report job writes it after the close`);
  }
  let doc: { mode?: unknown; as_of?: unknown; scopes?: unknown };
  try {
    doc = JSON.parse(raw) as typeof doc;
  } catch {
    return empty(mode, `the ${mode} report cannot be read; the next nightly run rewrites it`);
  }
  const scopes = Array.isArray(doc.scopes) ? (doc.scopes as TradeReport[]) : [];
  if (doc.mode !== mode || scopes.some((s) => s?.scope?.mode !== mode)) {
    return empty(mode, `the file holds a report that is not ${mode}; it is not shown`);
  }
  return { mode, as_of: typeof doc.as_of === "string" ? doc.as_of : null, scopes, reason: null };
}
