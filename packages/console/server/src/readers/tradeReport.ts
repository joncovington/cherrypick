import fs from "node:fs";
import path from "node:path";
import type { TradeReport, TradeReportMode, TradeReportPayload, TradeReportScopeEntry } from "@console/shared";
import type { ConsoleConfig } from "../config.js";

/**
 * A module's trade-analysis report, nightly under the supervisor (MEIC's tab takes only its rules and fills
 * from here; its figures are `meicReport.ts`'s). MEIC's
 * (`python -m cherrypick.meic.trade_report --write --both`) is `data/meic/trade_report-paper.json` and
 * `trade_report-live.json`, one file a mode, never pooled; earnings' (`python -m
 * cherrypick.earnings.trade_report --write`) is `data/earnings/trade_report-paper.json` only, one scope
 * per arm and no pooled scope. Each module's route reads its own directory and never another's. A paper file runs to megabytes (every arm's full history), so the route returns ONE
 * scope as written, picked by the header's arm (and symbol, live), plus the list of scopes the file
 * holds. It derives no figure. It reads only the asked mode's file and refuses one whose scopes name
 * the other mode, so live never shows paper. The parsed file is kept until its mtime or size changes.
 */
const FILE: Record<TradeReportMode, string> = {
  paper: "trade_report-paper.json",
  live: "trade_report-live.json",
};

/** The pooled paper scope's name, as MEIC's writer gives it. */
export const POOLED = "arms";

/** Where a module's report lives, whether its paper file has a pooled scope, and the job that writes it. */
export interface TradeReportSource {
  dir: (config: ConsoleConfig) => string;
  pooled: string | null;
  job: string;
}

export const MEIC_REPORT: TradeReportSource = { dir: (c) => c.paths.meicDir, pooled: POOLED, job: "meic-trade-report" };
export const EARNINGS_REPORT: TradeReportSource = { dir: (c) => c.paths.earningsDir, pooled: null, job: "earnings-trade-report" };

interface Parsed {
  stamp: string;
  doc: { mode: unknown; as_of: unknown; scopes: TradeReport[] } | null;
  error: string | null;
}

const cache = new Map<string, Parsed>();

function load(file: string, mode: TradeReportMode): Parsed | null {
  let st: fs.Stats;
  try {
    st = fs.statSync(file);
  } catch {
    return null;
  }
  const stamp = `${st.mtimeMs}:${st.size}`;
  const hit = cache.get(file);
  if (hit?.stamp === stamp) return hit;
  let parsed: Parsed;
  try {
    const doc = JSON.parse(fs.readFileSync(file, "utf8")) as { mode?: unknown; as_of?: unknown; scopes?: unknown };
    parsed = {
      stamp,
      doc: { mode: doc.mode, as_of: doc.as_of, scopes: Array.isArray(doc.scopes) ? (doc.scopes as TradeReport[]) : [] },
      error: null,
    };
  } catch {
    parsed = { stamp, doc: null, error: `the ${mode} report cannot be read; the next nightly run rewrites it` };
  }
  cache.set(file, parsed);
  return parsed;
}

function empty(mode: TradeReportMode, reason: string): TradeReportPayload {
  return { mode, as_of: null, scopes: [], report: null, reason };
}

/** The scope the header asks for: paper by arm (else the pooled scope, where the module has one); live by
 *  arm and symbol, else the arm on any symbol, else the first. */
export function pickScope(
  mode: TradeReportMode,
  scopes: TradeReportScopeEntry[],
  arm: string | null,
  symbol: string | null,
  pooled: string | null = POOLED,
): number {
  const by = (pred: (s: TradeReportScopeEntry) => boolean) => scopes.findIndex(pred);
  let i = -1;
  if (mode === "paper") {
    if (arm !== null) i = by((s) => s.name === arm);
    if (i < 0 && pooled !== null) i = by((s) => s.name === pooled);
  } else if (arm !== null) {
    if (symbol !== null) i = by((s) => s.arm === arm && s.symbol === symbol);
    if (i < 0) i = by((s) => s.arm === arm);
  }
  return i < 0 ? 0 : i;
}

export function readTradeReport(
  config: ConsoleConfig,
  mode: TradeReportMode,
  arm: string | null = null,
  symbol: string | null = null,
  source: TradeReportSource = MEIC_REPORT,
): TradeReportPayload {
  const parsed = load(path.join(source.dir(config), FILE[mode]), mode);
  if (parsed === null) return empty(mode, `no ${mode} report yet: the nightly ${source.job} job writes it after the close`);
  if (parsed.doc === null) return empty(mode, parsed.error ?? "unreadable");
  const { doc } = parsed;
  if (doc.mode !== mode || doc.scopes.some((s) => s?.scope?.mode !== mode)) {
    return empty(mode, `the file holds a report that is not ${mode}; it is not shown`);
  }
  const scopes: TradeReportScopeEntry[] = doc.scopes.map((s) => ({
    name: s.scope.name,
    arm: s.scope.arm ?? null,
    symbol: s.scope.symbol ?? null,
    trades: s.footnote?.trades ?? 0,
  }));
  const report = doc.scopes.length === 0 ? null : (doc.scopes[pickScope(mode, scopes, arm, symbol, source.pooled)] ?? null);
  return {
    mode,
    as_of: typeof doc.as_of === "string" ? doc.as_of : null,
    scopes,
    report,
    reason: report === null ? `no ${mode} trades in the report yet` : null,
  };
}
