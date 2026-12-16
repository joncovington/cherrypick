import fs from "node:fs";
import path from "node:path";
import type { TradeReport, TradeReportMode, TradeReportPayload, TradeReportScopeEntry } from "@console/shared";
import type { ConsoleConfig } from "../config.js";

/**
 * MEIC's trade-analysis report (`python -m cherrypick.meic.trade_report --write --both`, nightly under
 * the supervisor): `data/meic/trade_report-paper.json` and `trade_report-live.json`, one file a mode,
 * never pooled. A paper file runs to megabytes (every arm's full history), so the route returns ONE
 * scope as written, picked by the header's arm (and symbol, live), plus the list of scopes the file
 * holds. It derives no figure. It reads only the asked mode's file and refuses one whose scopes name
 * the other mode, so live never shows paper. The parsed file is kept until its mtime or size changes.
 */
const FILE: Record<TradeReportMode, string> = {
  paper: "trade_report-paper.json",
  live: "trade_report-live.json",
};

/** The pooled paper scope's name, as the writer gives it. */
export const POOLED = "arms";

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

/** The scope the header asks for: paper by arm (else the pooled scope); live by arm and symbol, else
 *  the arm on any symbol, else the first. */
export function pickScope(mode: TradeReportMode, scopes: TradeReportScopeEntry[], arm: string | null, symbol: string | null): number {
  const by = (pred: (s: TradeReportScopeEntry) => boolean) => scopes.findIndex(pred);
  let i = -1;
  if (mode === "paper") {
    if (arm !== null) i = by((s) => s.name === arm);
    if (i < 0) i = by((s) => s.name === POOLED);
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
): TradeReportPayload {
  const parsed = load(path.join(config.paths.meicDir, FILE[mode]), mode);
  if (parsed === null) return empty(mode, `no ${mode} report yet: the nightly meic-trade-report job writes it after the close`);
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
  const report = doc.scopes.length === 0 ? null : (doc.scopes[pickScope(mode, scopes, arm, symbol)] ?? null);
  return {
    mode,
    as_of: typeof doc.as_of === "string" ? doc.as_of : null,
    scopes,
    report,
    reason: report === null ? `no ${mode} trades in the report yet` : null,
  };
}
