/**
 * The suite's cross-module paper P&L rollup, summed from the review's per-session fact sets
 * (`packages/review`, which applies `cherrypick.core.ledgers`' per-schema net rules once). No net
 * rule lives here. Sessions keyed by trade date; suite stats = net, trades, wins/losses, win rate,
 * average. Read by the Overview desk (`readers/desk.ts`).
 */

import fs from "node:fs";
import path from "node:path";
import type { ConsoleConfig } from "../config.js";
import { suiteEra, withReadOnlyDb } from "../readers/db.js";
import { grouping, listSessions } from "../readers/review.js";
import { MODULE_SCHEMA, performanceDbPath } from "../readers/performance.js";
import { readMeasurementBreaks } from "../readers/integrity.js";
import type { MeasurementBreak, PerformanceModuleId } from "@console/shared";

/**
 * Earnings timestamps are stored as epoch-seconds floats in some columns and
 * ISO strings in others — normalize either to a full ISO stamp. Reading one as
 * the other is not a formatting slip: a float read as a string is null, and a
 * null closed_at means "still open".
 */
export function isoStamp(v: unknown): string | null {
  if (typeof v === "number" && Number.isFinite(v)) return new Date(v * 1000).toISOString();
  const s = String(v ?? "");
  if (/^\d{4}-\d{2}-\d{2}/.test(s)) return s;
  const n = Number.parseFloat(s);
  if (Number.isFinite(n) && n > 1e9) return new Date(n * 1000).toISOString();
  return null;
}

/** The same value narrowed to its session, YYYY-MM-DD. */
export function sessionDate(closedAt: unknown): string | null {
  return isoStamp(closedAt)?.slice(0, 10) ?? null;
}

export interface FactModule {
  /** Null when the module's results carry no net: unrecorded, never a $0 session. */
  net: number | null;
  closed: number;
  wins: number;
  losses: number;
}

/** One session's per-module results, or null if the artifact is missing or unreadable. A module
 *  whose results carry no readable net keeps a null net rather than reading as a flat day. A module
 *  that sets arms apart (MEIC, #1738) counts its pooled arms alone, as the review's row does (#1779). */
export function readFactSet(config: ConsoleConfig, session: string): Record<string, FactModule> | null {
  let parsed: Record<string, unknown>;
  try {
    parsed = JSON.parse(fs.readFileSync(path.join(config.paths.reviewDir, `eod-${session}.json`), "utf-8"));
  } catch {
    return null;
  }
  const modules = parsed["modules"];
  if (!modules || typeof modules !== "object") return null;
  const out: Record<string, FactModule> = {};
  for (const [name, raw] of Object.entries(modules as Record<string, unknown>)) {
    const m = (raw ?? {}) as Record<string, unknown>;
    if (m["ok"] !== true) continue;
    const r = (grouping(name, m)?.pooled ?? m["results"] ?? {}) as Record<string, unknown>;
    const finite = (v: unknown) => (typeof v === "number" && Number.isFinite(v) ? v : null);
    const n = (v: unknown) => finite(v) ?? 0;
    out[name] = { net: finite(r["net"]), closed: n(r["closed"]), wins: n(r["wins"]), losses: n(r["losses"]) };
  }
  return out;
}

export interface SuiteReport {
  /** The declared era these totals cover (data_epoch). Null from = no era declared = everything. */
  era: { from: string | null; note: string | null };
  suite: { net: number; trades: number; wins: number; losses: number; winRatePct: number | null; avg: number | null };
  /** Sessions ascending; cumulative suite equity plus per-module cumulative lines. */
  daily: Array<{ session: string; net: number; cumulative: number; byModule: Record<string, number> }>;
  modules: Record<string, { net: number; trades: number; wins: number; losses: number }>;
  /** Each module's journaled measurement breaks inside the curve's range, newest first -- where a
   *  line stops being one experiment. A module whose ledger records none (or has no ledger) is absent. */
  breaks: Record<string, MeasurementBreak[]>;
}

/**
 * A fingerprint of the review's fact sets — how many there are, the newest write among them, and
 * their combined size.
 *
 * Deliberately not the review directory's own mtime. A directory's timestamp moves when an entry is
 * added or removed, not when an existing file's contents change, and the most important change here
 * is exactly that: `review-provisional` writes `eod-<session>.json` after the close and
 * `review-final` REWRITES the same path the next morning. Keying on the directory would serve the
 * provisional numbers as though they were final, which is the one distinction that artifact exists
 * to make.
 *
 * Size rides along because mtime has limited resolution: two writes inside the same millisecond are
 * indistinguishable by time alone. The suite's own two writers are a scheduled evening job and a
 * scheduled morning one, so that gap is hours wide in practice.
 */
function factSetStamp(config: ConsoleConfig): string {
  let newest = 0;
  let bytes = 0;
  let count = 0;
  for (const session of listSessions(config)) {
    count += 1;
    try {
      const st = fs.statSync(path.join(config.paths.reviewDir, `eod-${session}.json`));
      if (st.mtimeMs > newest) newest = st.mtimeMs;
      bytes += st.size;
    } catch {
      /* a file listed then unreadable simply doesn't advance the stamp */
    }
  }
  return `${count}:${newest}:${bytes}`;
}

let suiteReportCache: { stamp: string; report: SuiteReport } | null = null;

export function buildSuiteReportUncached(config: ConsoleConfig): SuiteReport {
  // Reads the review's fact sets, NOT the ledgers.
  //
  // The per-schema net rules used to be implemented here, hand-copied from the orchestrator's
  // Python and flagged in this file's own docstring as "copied exactly" — and they had already
  // drifted: the orchestrator reads flies from `fly_positions`, this port read `fly_books`. Two
  // implementations of a rule that must not differ is one too many, so the rule now lives in
  // `cherrypick.core.ledgers`, `packages/review` applies it once per session, and this function
  // sums the resulting artifacts.
  //
  // The interface is unchanged, so nothing downstream had to move. What changed is depth: this is
  // now exactly the sessions that have been built (2026-07-10 onward), not everything the ledgers
  // hold. The review page states its own coverage; a caller wanting all-of-history from the raw
  // ledgers should ask the orchestrator's `report`, which is the surface that still does that.
  const sessions = new Map<string, { net: number; byModule: Record<string, number> }>();
  const modules: SuiteReport["modules"] = {};
  let net = 0;
  let trades = 0;
  let wins = 0;
  let losses = 0;

  // Bounded to the declared era (data_epoch): the Overview's suite totals and equity curve are
  // era totals now, not all-of-history — pooling across the 2026-08-21 advisor-era boundary reads
  // as one experiment when it is really two incomparable ones.
  const era = suiteEra(config.paths.orchestratorConfig);
  for (const session of listSessions(config)) {
    if (era.from !== null && session < era.from) continue;
    const facts = readFactSet(config, session);
    if (facts === null) continue;
    for (const [mod, fact] of Object.entries(facts)) {
      // A module with no readable net is left out of the session whole, counts included, as an
      // unreadable module is: summing it as zero would draw a flat day it never recorded.
      if (fact.net === null) continue;
      const raw = { ...fact, net: fact.net };
      const m = (modules[mod] ??= { net: 0, trades: 0, wins: 0, losses: 0 });
      m.net += raw.net;
      m.trades += raw.closed;
      m.wins += raw.wins;
      m.losses += raw.losses;
      net += raw.net;
      trades += raw.closed;
      wins += raw.wins;
      losses += raw.losses;

      let s = sessions.get(session);
      if (s === undefined) {
        s = { net: 0, byModule: {} };
        sessions.set(session, s);
      }
      s.net += raw.net;
      s.byModule[mod] = (s.byModule[mod] ?? 0) + raw.net;
    }
  }

  let cumulative = 0;
  const daily = [...sessions.entries()]
    .sort((a, b) => a[0].localeCompare(b[0]))
    .map(([session, s]) => {
      cumulative += s.net;
      return { session, net: s.net, cumulative, byModule: s.byModule };
    });

  const resolved = wins + losses;
  return {
    era,
    suite: {
      net,
      trades,
      wins,
      losses,
      winRatePct: resolved > 0 ? (wins / resolved) * 100 : null,
      avg: trades > 0 ? net / trades : null,
    },
    daily,
    modules,
    breaks: {},
  };
}

/**
 * The measurement breaks of each named module, from its own ledger (both shapes), newest first,
 * bounded below by `from` (null: no bound) and above by today. A break journaled ahead of its date
 * (flies schedules its entry_rules boundaries) has not happened yet, so it is never returned.
 */
export function readModuleBreaks(
  config: ConsoleConfig,
  modules: string[],
  from: string | null,
  today: string = new Date().toLocaleDateString("en-CA", { timeZone: "America/New_York" }),
): Record<string, MeasurementBreak[]> {
  const out: Record<string, MeasurementBreak[]> = {};
  for (const mod of modules) {
    if (!(mod in MODULE_SCHEMA)) continue;
    const rows = withReadOnlyDb<MeasurementBreak[]>(performanceDbPath(config, mod as PerformanceModuleId), [], (db) =>
      readMeasurementBreaks(db),
    ).filter((b) => b.date !== "" && (from === null || b.date >= from) && b.date <= today);
    if (rows.length > 0) out[mod] = rows;
  }
  return out;
}

/** The breaks on the curve: every module in the report, from the curve's first session. Read on every
 *  request rather than cached with the fact sets: a module journals a break when it lands one. */
export function readSuiteBreaks(config: ConsoleConfig, report: SuiteReport, today?: string): Record<string, MeasurementBreak[]> {
  return readModuleBreaks(config, Object.keys(report.modules), report.daily[0]?.session ?? null, today);
}

/**
 * The suite report, rebuilt only when the fact sets have actually moved.
 *
 * Every call used to read and parse every session's artifact, on an endpoint the page polls — work
 * that grows with the suite's history and repeats an answer that changes twice a day.
 */
export function buildSuiteReport(config: ConsoleConfig): SuiteReport {
  const stamp = factSetStamp(config);
  let report: SuiteReport;
  if (suiteReportCache !== null && suiteReportCache.stamp === stamp) {
    report = suiteReportCache.report;
  } else {
    report = buildSuiteReportUncached(config);
    suiteReportCache = { stamp, report };
  }
  return { ...report, breaks: readSuiteBreaks(config, report) };
}
