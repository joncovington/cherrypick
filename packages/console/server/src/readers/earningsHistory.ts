/**
 * A calendar name's past reports, for the earnings tab's opened row.
 *
 * `scripts/fetch_earnings_history.py` writes `technicals/earnings-calendar/history/<SYMBOL>.json` each
 * evening for every name on the calendar's window: each report's date and its source, the reaction
 * day's open, high, low and close against the close before, and the full ATM straddle. This renames the
 * fields and sums the reports that have both a straddle and a reaction; it decides nothing.
 */

import path from "node:path";
import type { EarningsHistoryPayload, EarningsHistoryReport, EarningsHistoryStats } from "@console/shared";
import type { ConsoleConfig } from "../config.js";
import { num, obj, readJson, str } from "./db.js";
import { earningsCalendarDir } from "./earningsCalendar.js";

/** A ticker as the calendar writes one (BRK.B): anything else never becomes a path. */
const SYMBOL = /^[A-Z][A-Z0-9.]{0,9}$/;

export function isHistorySymbol(s: string): boolean {
  return SYMBOL.test(s);
}

function report(v: unknown): EarningsHistoryReport | null {
  const r = obj(v);
  const date = str(r["date"]);
  if (date === null) return null;
  const timing = r["timing"] === "amc" || r["timing"] === "bmo" ? r["timing"] : null;
  return {
    date,
    timing,
    source: r["source"] === "yahoo" ? "yahoo" : "dolt",
    skipped: str(r["skipped"]),
    openPct: num(r["open_pct"]),
    highPct: num(r["high_pct"]),
    lowPct: num(r["low_pct"]),
    closePct: num(r["close_pct"]),
    straddlePct: num(r["straddle_pct"]),
    expiration: str(r["expiration"]),
  };
}

function mean(xs: number[]): number | null {
  return xs.length === 0 ? null : xs.reduce((a, b) => a + b, 0) / xs.length;
}

function median(xs: number[]): number | null {
  if (xs.length === 0) return null;
  const s = [...xs].sort((a, b) => a - b);
  const m = Math.floor(s.length / 2);
  return s.length % 2 ? (s[m] as number) : ((s[m - 1] as number) + (s[m] as number)) / 2;
}

/** The reports with a straddle and a full reaction, summed. */
export function historyStats(reports: EarningsHistoryReport[]): EarningsHistoryStats {
  const scored = reports.filter(
    (r) => r.straddlePct !== null && r.straddlePct > 0 && r.closePct !== null && r.highPct !== null && r.lowPct !== null,
  );
  const n = scored.length;
  const share = (pred: (r: EarningsHistoryReport) => boolean) => (n === 0 ? null : scored.filter(pred).length / n);
  return {
    n,
    avgStraddlePct: mean(scored.map((r) => r.straddlePct as number)),
    avgMovePct: mean(scored.map((r) => Math.abs(r.closePct as number))),
    closedInside: share((r) => Math.abs(r.closePct as number) <= (r.straddlePct as number)),
    tradedInside: share((r) => (r.highPct as number) <= (r.straddlePct as number) && (r.lowPct as number) >= -(r.straddlePct as number)),
    medianRatio: median(scored.map((r) => Math.abs(r.closePct as number) / (r.straddlePct as number))),
  };
}

export function readEarningsHistory(config: ConsoleConfig, symbol: string): EarningsHistoryPayload {
  const empty: EarningsHistoryPayload = {
    symbol,
    present: false,
    builtAt: null,
    yahoo: null,
    reports: [],
    stats: historyStats([]),
  };
  if (!isHistorySymbol(symbol)) return empty;
  const doc = readJson(path.join(earningsCalendarDir(config), "history", `${symbol}.json`));
  if (doc === null) return empty;
  const raw = Array.isArray(doc["reports"]) ? doc["reports"] : [];
  const reports = raw.map(report).filter((r): r is EarningsHistoryReport => r !== null);
  return { symbol, present: true, builtAt: str(doc["built_at"]), yahoo: str(doc["yahoo"]), reports, stats: historyStats(reports) };
}
