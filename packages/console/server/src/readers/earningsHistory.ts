/**
 * A calendar name's past reports, for the earnings tab's opened row.
 *
 * `scripts/fetch_earnings_history.py` writes `technicals/earnings-calendar/history/<SYMBOL>.json` each
 * evening for every name on the calendar's window: each report's date and its source, the reaction
 * day's open, high, low and close against the close before, and the full ATM straddle. This renames the
 * fields; the chart sums the reports it shows (`historyStats` in `@console/shared`). It decides nothing.
 */

import path from "node:path";
import type { EarningsHistoryPayload, EarningsHistoryReport } from "@console/shared";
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

export function readEarningsHistory(config: ConsoleConfig, symbol: string): EarningsHistoryPayload {
  const empty: EarningsHistoryPayload = {
    symbol,
    present: false,
    builtAt: null,
    yahoo: null,
    reports: [],
  };
  if (!isHistorySymbol(symbol)) return empty;
  const doc = readJson(path.join(earningsCalendarDir(config), "history", `${symbol}.json`));
  if (doc === null) return empty;
  const raw = Array.isArray(doc["reports"]) ? doc["reports"] : [];
  const reports = raw.map(report).filter((r): r is EarningsHistoryReport => r !== null);
  return { symbol, present: true, builtAt: str(doc["built_at"]), yahoo: str(doc["yahoo"]), reports };
}
