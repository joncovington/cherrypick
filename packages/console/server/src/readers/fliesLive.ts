/**
 * The Live page's one payload: the flies live pilot's day, composed from readers that already
 * exist plus three reads that did not (2026-09-17).
 *
 * Composition, in the spirit of `readers/desk.ts`: the arming strip is `services/liveLock`, the
 * loop pill is `readFliesLoopStatus`, the activity feed is `readFliesJournal`, the at-risk figure
 * is `readFliesAnalytics`. New here: the period tiles (settled net, the core.ledgers flies rule
 * mirrored -- `gross_pnl - fees` over `status = 'settled'` rows -- and pinned by a test), the
 * intraday series (SPX from the gex recorder's spot trail, VIX/VIX3M from its regime history,
 * mark P&L and buying power from the live loop's own `fly_live_marks`), and the broker balance
 * through `services/brokerBridge`.
 *
 * `readOnlyDb`, not `withReadOnlyDb`, for the live ledger: on this page "no live ledger yet" and
 * "the read threw" must be distinguishable, and the payload says which.
 */
import fs from "node:fs";
import path from "node:path";
import Database from "better-sqlite3";
import type { ConsoleConfig } from "../config.js";
import type {
  LiveFeedRow,
  LiveFliesPayload,
  LiveGap,
  LiveOnRisk,
  LivePerformance,
  LivePeriod,
  LivePoint,
  LivePosition,
  LiveRiskSession,
} from "@console/shared";
import { PERFORMANCE_MODULE_SCHEMA } from "@console/shared";
import { hasColumn, readOnlyDb, withReadOnlyDb, num, str, readJson, suiteEra } from "./db.js";
import { readModuleMetricsAsync } from "../services/metricsBridge.js";
import { onPeakRiskOver, peakRiskSessions } from "./fliesPeakRisk.js";
import { readFliesAnalytics, readFliesJournal, readFliesLoopStatus, readFliesPerformance } from "./flies.js";
import { readLockStatus, sessionDateEt } from "../services/liveLock.js";
import { readBrokerAccount } from "../services/brokerBridge.js";
import { moduleIds } from "./system.js";

const ET = "America/New_York";
const RTH_OPEN_MIN = 9 * 60 + 30;
const RTH_CLOSE_MIN = 16 * 60;

// --------------------------------------------------------------------------- period bounds (ET)
function iso(y: number, m: number, d: number): string {
  return `${y}-${String(m).padStart(2, "0")}-${String(d).padStart(2, "0")}`;
}

/** `{today, week, month, year}` as inclusive `[start, end]` ISO session-date bounds. The week
 *  starts Monday. Derived from the SESSION, never the clock: until 2026-09-22 this read the wall
 *  clock's week, so a past session opened on a later Monday got an empty window and the Live
 *  page's week/month/year figures were the current period's, whatever day was being read. */
export function periodBounds(session: string): Record<"today" | "week" | "month" | "year", [string, string]> {
  const [y, m, day] = session.split("-").map(Number) as [number, number, number];
  const dow = new Date(Date.UTC(y, m - 1, day)).getUTCDay();
  const back = dow === 0 ? 6 : dow - 1; // days since Monday
  const monday = new Date(Date.UTC(y, m - 1, day - back));
  const mondayIso = iso(monday.getUTCFullYear(), monday.getUTCMonth() + 1, monday.getUTCDate());
  return {
    today: [session, session],
    week: [mondayIso, session],
    month: [iso(y, m, 1), session],
    year: [iso(y, 1, 1), session],
  };
}

// --------------------------------------------------------------------------- settled net
/** core.ledgers `_flies_closed`: closed = `status = 'settled'`, net = `(gross_pnl or 0) - (fees or 0)`,
 *  session = `trade_date`. Mirrored here rather than bridged because it is a query, not a
 *  derivation; `server/test/flies-live-reader.test.ts` pins it against fixture rows. One step
 *  past it: a voided row (still `settled`, marked only by `void_reason`) is left out, as on every
 *  other console total -- the paper control figure beside each tile once carried 2026-10-08's. */
function settledWhere(
  db: Database.Database,
  bounds: [string, string],
  arm: string | null,
  days: string[] | null,
): { sql: string; params: string[] } {
  const voidClause = hasColumn(db, "fly_positions", "void_reason") ? " AND void_reason IS NULL" : "";
  const armClause = arm !== null ? " AND arm = ?" : "";
  const dayClause = days !== null ? ` AND trade_date IN (${days.map(() => "?").join(",") || "NULL"})` : "";
  return {
    sql: `status = 'settled' AND trade_date >= ? AND trade_date <= ?${voidClause}${armClause}${dayClause}`,
    params: [bounds[0], bounds[1], ...(arm !== null ? [arm] : []), ...(days ?? [])],
  };
}

/** `days`, where given, narrows the period to those sessions: the paper side of a live tile. */
function settledNet(
  db: Database.Database,
  bounds: [string, string],
  arm: string | null,
  days: string[] | null = null,
): Omit<LivePeriod, "paperNet" | "paperSessions" | "onRisk"> {
  const w = settledWhere(db, bounds, arm, days);
  const row = db
    .prepare<string[], Record<string, unknown>>(
      `SELECT COALESCE(SUM(COALESCE(gross_pnl, 0) - COALESCE(fees, 0)), 0) AS net,
              COUNT(*) AS trades, COUNT(DISTINCT trade_date) AS sessions
         FROM fly_positions
        WHERE ${w.sql}`,
    )
    .get(...w.params);
  return {
    net: Number(row?.["net"] ?? 0),
    trades: Number(row?.["trades"] ?? 0),
    sessions: Number(row?.["sessions"] ?? 0),
  };
}

/** The sessions a settled-net figure covers -- what its paper comparison is restricted to. */
function settledDays(db: Database.Database, bounds: [string, string], arm: string | null): string[] {
  const w = settledWhere(db, bounds, arm, null);
  return db
    .prepare<string[], Record<string, unknown>>(`SELECT DISTINCT trade_date AS d FROM fly_positions WHERE ${w.sql} ORDER BY d`)
    .all(...w.params)
    .map((r) => String(r["d"]));
}

// --------------------------------------------------------------------------- which session
function hasTable(db: Database.Database, name: string): boolean {
  return db.prepare("SELECT 1 FROM sqlite_master WHERE type='table' AND name=?").get(name) !== undefined;
}

/** Has `day`'s session opened? Evidence, not a calendar: a `fly_snapshots` row dated `day` at or
 *  past 09:30 ET in either ledger (the paper loop runs every session; the live loop only when
 *  armed), or any live position dated `day`. The ONE "has the next session opened" rule for the
 *  live tab: `sessionPeakWorst` kept a second, paper-only one until 2026-10-21, and the two
 *  disagreed whenever the pilot sat out a session the paper loop ran. */
function sessionOpened(liveDb: string, paperDb: string, day: string): boolean {
  const snapshotAfterOpen = (db: Database.Database): boolean =>
    hasTable(db, "fly_snapshots") &&
    db
      .prepare<[string], Record<string, unknown>>(
        "SELECT 1 FROM fly_snapshots WHERE trade_date = ? AND substr(iteration_ts, 12, 5) >= '09:30' LIMIT 1",
      )
      .get(day) !== undefined;
  const live = withReadOnlyDb(
    liveDb,
    false,
    (db) =>
      snapshotAfterOpen(db) ||
      db.prepare<[string], unknown>("SELECT 1 FROM fly_positions WHERE trade_date = ? LIMIT 1").get(day) !== undefined,
  );
  return live || withReadOnlyDb(paperDb, false, snapshotAfterOpen);
}

/**
 * The session the page shows when none is asked for. Once today's session has opened, today. Before
 * that -- overnight, pre-open, a weekend or a holiday -- the last session the pilot settled, so the
 * page carries the numbers it just finished instead of an empty day that reads as nothing traded.
 */
export function resolveLiveSession(
  config: ConsoleConfig,
  requested: string | null,
  today: string = sessionDateEt(),
): { session: string; basis: LiveFliesPayload["sessionBasis"] } {
  if (requested !== null) return { session: requested, basis: "requested" };
  const liveDb = path.join(config.paths.fliesDir, "live_trades.db");
  const paperDb = path.join(config.paths.fliesDir, "paper_trades.db");
  if (sessionOpened(liveDb, paperDb, today)) return { session: today, basis: "today" };
  const last = withReadOnlyDb<string | null>(liveDb, null, (db) =>
    str(
      db
        .prepare<[string], Record<string, unknown>>(
          "SELECT MAX(trade_date) AS d FROM fly_positions WHERE status = 'settled' AND trade_date < ?",
        )
        .get(today)?.["d"],
    ),
  );
  return last !== null ? { session: last, basis: "last_completed" } : { session: today, basis: "today" };
}

// Return on session peak risk lives in `readers/fliesPeakRisk.ts`, shared with the flies session
// tile and the performance slide: one peak, whichever page reads it.

// --------------------------------------------------------------------------- the day's rows
/** The day's positions, open or settled. Cancelled rows (an entry that never filled) and voided ones
 *  (still `settled`, marked only by `void_reason`) are in neither the open nor the history table --
 *  the money layout -- so they are not here, nor in any count taken from here. Until 2026-10-21 only
 *  a literal `status = 'voided'` was left out, a status flies never writes. */
export function positionsFor(db: Database.Database, session: string): LivePosition[] {
  const hasMarks = db.prepare("SELECT 1 FROM sqlite_master WHERE type='table' AND name='fly_live_marks'").get() !== undefined;
  const markFor = hasMarks
    ? db.prepare<[string], Record<string, unknown>>(
        `SELECT iteration_ts, structure_mid, mark_pnl, resting_limit FROM fly_live_marks
          WHERE position_id = ? ORDER BY id DESC LIMIT 1`,
      )
    : null;
  return db
    .prepare<[string], Record<string, unknown>>(
      `SELECT position_id, kind, side, center, wing_width, quantity, net, fees, floor_dollars, risk_free,
              status, entry_time, entry_fill_status, completion_fill_status, completed_at, pnl
         FROM fly_positions
        WHERE trade_date = ? AND status NOT IN ('voided', 'cancelled')${hasColumn(db, "fly_positions", "void_reason") ? " AND void_reason IS NULL" : ""}
        ORDER BY entry_time`,
    )
    .all(session)
    .map((r) => {
      const positionId = String(r["position_id"] ?? "");
      const m = markFor?.get(positionId);
      return {
        positionId,
        kind: str(r["kind"]) ?? "",
        side: str(r["side"]) ?? "",
        center: Number(r["center"]),
        wingWidth: Number(r["wing_width"]),
        quantity: Number(r["quantity"] ?? 1),
        netCredit: Number(r["net"] ?? 0),
        fees: Number(r["fees"] ?? 0),
        floorDollars: num(r["floor_dollars"]),
        riskFree: Boolean(num(r["risk_free"])),
        status: str(r["status"]) ?? "",
        entryTime: str(r["entry_time"]),
        entryFillStatus: str(r["entry_fill_status"]),
        completionFillStatus: str(r["completion_fill_status"]),
        completedAt: str(r["completed_at"]),
        mark:
          m !== undefined && typeof m["mark_pnl"] === "number"
            ? {
                at: String(m["iteration_ts"] ?? ""),
                structureMid: Number(m["structure_mid"]),
                markPnl: Number(m["mark_pnl"]),
                restingLimit: num(m["resting_limit"]),
              }
            : null,
        pnl: num(r["pnl"]),
      };
    });
}

function minuteOf(ts: string): number {
  const hm = ts.slice(11, 16);
  return Number(hm.slice(0, 2)) * 60 + Number(hm.slice(3, 5));
}

/** The summed mark path and the open-margin path, one point per tick, plus the feed's refusals. */
export function markSeries(
  db: Database.Database,
  session: string,
): {
  markPnl: LivePoint[];
  openMargin: LivePoint[];
  latest: { at: string; total: number } | null;
} {
  const hasMarks = db.prepare("SELECT 1 FROM sqlite_master WHERE type='table' AND name='fly_live_marks'").get() !== undefined;
  if (!hasMarks) return { markPnl: [], openMargin: [], latest: null };
  const rows = db
    .prepare<[string], Record<string, unknown>>(
      `SELECT iteration_ts, SUM(mark_pnl) AS total, MAX(open_margin) AS margin
         FROM fly_live_marks WHERE trade_date = ? GROUP BY iteration_ts ORDER BY iteration_ts`,
    )
    .all(session);
  const markPnl: LivePoint[] = [];
  const openMargin: LivePoint[] = [];
  let latest: { at: string; total: number } | null = null;
  for (const r of rows) {
    const ts = String(r["iteration_ts"] ?? "");
    if (ts.length < 16) continue;
    const m = minuteOf(ts);
    const total = Number(r["total"]);
    if (Number.isFinite(total)) {
      markPnl.push({ m, v: total });
      latest = { at: ts, total };
    }
    const margin = Number(r["margin"]);
    if (Number.isFinite(margin)) openMargin.push({ m, v: margin });
  }
  return { markPnl, openMargin, latest };
}

function gapsFor(db: Database.Database, session: string): LiveGap[] {
  return db
    .prepare<[string], Record<string, unknown>>(
      `SELECT iteration_ts, status FROM fly_snapshots WHERE trade_date = ? AND status != 'ok' ORDER BY iteration_ts`,
    )
    .all(session)
    .map((r) => ({ m: minuteOf(String(r["iteration_ts"] ?? "")), reason: String(r["status"] ?? "") }))
    .filter((g) => Number.isFinite(g.m));
}

/** Peak-to-trough of a running path, as a positive dollar figure, and the peak itself. */
export function drawdownOf(points: LivePoint[]): { maxDrawdown: number | null; peak: number | null } {
  if (points.length === 0) return { maxDrawdown: null, peak: null };
  let peak = -Infinity;
  let worst = 0;
  for (const p of points) {
    if (p.v > peak) peak = p.v;
    const dd = peak - p.v;
    if (dd > worst) worst = dd;
  }
  return { maxDrawdown: worst, peak };
}

// --------------------------------------------------------------------------- market series (read-only, other packages' stores)
function etMinuteOfEpoch(ts: number): number {
  const d = new Date(ts * 1000);
  const parts = new Intl.DateTimeFormat("en-US", { timeZone: ET, hour: "2-digit", minute: "2-digit", hour12: false }).formatToParts(d);
  const h = Number(parts.find((p) => p.type === "hour")?.value ?? "0") % 24;
  const m = Number(parts.find((p) => p.type === "minute")?.value ?? "0");
  return h * 60 + m;
}

function spotTrail(config: ConsoleConfig, symbol: string, session: string): Array<{ ts: number; spot: number }> {
  const p = path.join(config.paths.gexDir, "gex_history.db");
  return withReadOnlyDb(p, [] as Array<{ ts: number; spot: number }>, (db) =>
    db
      .prepare<[string, string], Record<string, unknown>>(
        "SELECT ts, spot FROM gex_spot_history WHERE symbol = ? AND trade_date = ? ORDER BY ts",
      )
      .all(symbol, session)
      .map((r) => ({ ts: Number(r["ts"]), spot: Number(r["spot"]) }))
      .filter((r) => Number.isFinite(r.ts) && Number.isFinite(r.spot)),
  );
}

function regimeSeries(config: ConsoleConfig, reading: string, session: string): LivePoint[] {
  const p = path.join(config.paths.gexDir, "gex_history.db");
  return withReadOnlyDb(p, [] as LivePoint[], (db) => {
    const has = db.prepare("SELECT 1 FROM sqlite_master WHERE type='table' AND name='market_regime_history'").get();
    if (has === undefined) return [];
    return db
      .prepare<[string, string], Record<string, unknown>>(
        "SELECT ts, value FROM market_regime_history WHERE trade_date = ? AND reading = ? AND usable = 1 ORDER BY ts",
      )
      .all(session, reading)
      .map((r) => ({ m: etMinuteOfEpoch(Number(r["ts"])), v: Number(r["value"]) }))
      .filter((r) => Number.isFinite(r.m) && Number.isFinite(r.v) && r.m >= RTH_OPEN_MIN && r.m <= RTH_CLOSE_MIN);
  });
}

/** The prior close from the stream cache's per-session summary, the baseline a % change is honest against. */
function prevClose(config: ConsoleConfig, symbol: string, session: string): number | null {
  const p = config.paths.streamCacheDb;
  if (!fs.existsSync(p)) return null;
  let db: Database.Database | null = null;
  try {
    db = new Database(p, { readonly: true, fileMustExist: true });
    db.pragma("busy_timeout = 2000");
    const row = db
      .prepare<[string, string], Record<string, unknown>>("SELECT prev_day_close FROM stream_summary WHERE symbol = ? AND trade_date = ?")
      .get(symbol, session);
    const v = Number(row?.["prev_day_close"]);
    return Number.isFinite(v) && v > 0 ? v : null;
  } catch {
    return null;
  } finally {
    db?.close();
  }
}

// --------------------------------------------------------------------------- performance
/** The flies completion tab's live-mode read (`readFliesPerformance`) and the performance slide's
 *  calibration reading, both for the pilot's arm in their own default scopes -- the whole live
 *  record, not bounded by `?session` -- carried, not recomputed. */
async function livePerformance(config: ConsoleConfig, arm: string | null, sessions: LiveRiskSession[]): Promise<LivePerformance> {
  const p = readFliesPerformance(config, "live", "daily", { arm, date: null, symbol: null, era: null });
  const from = suiteEra(config.paths.orchestratorConfig).from;
  // Memoised in the bridge (120 s), so the page's 15 s poll does not spawn a process per poll.
  const metrics = await readModuleMetricsAsync(
    path.join(config.paths.fliesDir, "live_trades.db"),
    PERFORMANCE_MODULE_SCHEMA.flies,
    from,
    null,
  );
  const group = arm !== null ? metrics.metrics?.groups[arm] : undefined;
  return {
    arm,
    tiles: {
      trades: p.tiles.trades,
      sessions: p.tiles.sessions,
      netPnl: p.tiles.netPnl,
      winRatePct: p.tiles.winRatePct,
      profitFactor: p.tiles.profitFactor,
      feeDragPct: p.tiles.feeDragPct,
      completionRatePct: p.tiles.completionRatePct,
    },
    risk: p.risk,
    maxDrawdown: p.equity.length > 0 ? Math.max(...p.equity.map((e) => e.drawdown), 0) : null,
    equity: p.equity,
    completion: p.completion,
    completionTrend: p.completionTrend,
    liveVsPaper: p.liveVsPaper,
    onRisk: onPeakRiskOver(sessions),
    sessions,
    calibration: { reading: group?.reading ?? null, from, error: metrics.ok ? null : metrics.error },
  };
}

// --------------------------------------------------------------------------- the payload
export async function readFliesLive(config: ConsoleConfig, session: string | null = null): Promise<LiveFliesPayload> {
  const resolved = resolveLiveSession(config, session);
  const day = resolved.session;
  const liveDb = path.join(config.paths.fliesDir, "live_trades.db");
  const paperDb = path.join(config.paths.fliesDir, "paper_trades.db");
  const lock = readLockStatus(config);
  const fliesCfg = readJson(config.paths.fliesConfig) ?? {};
  const liveCfg = (fliesCfg["live"] ?? {}) as Record<string, unknown>;
  const armName = str(liveCfg["arm"]);
  const symbol = str(liveCfg["symbol"]) ?? "SPX";
  const cap = num(liveCfg["max_open_margin_dollars"]);
  const loop = readFliesLoopStatus(config, "live");
  const analytics = readFliesAnalytics(config, "live", { arm: null, date: day, symbol: null, era: null });
  const feed: LiveFeedRow[] = readFliesJournal(config, "live", day, null).rows.map((r) => ({
    mode: r.mode,
    reason: r.reason,
    accepted: r.accepted,
    firstSeen: r.firstSeen,
    lastSeen: r.lastSeen,
    occurrences: r.occurrences,
    centerLast: r.centerLast,
    detail: r.detail,
  }));
  const bounds = periodBounds(day);
  const fliesModule = lock.modules.find((m) => m.id === "flies");

  const PERIODS = ["today", "week", "month", "year"] as const;
  type PeriodKey = (typeof PERIODS)[number];
  const empty = (): Omit<LivePeriod, "paperNet" | "paperSessions" | "onRisk"> => ({ net: 0, trades: 0, sessions: 0 });
  const ledger = readOnlyDb(liveDb, (db) => ({
    risk: peakRiskSessions(db, { arm: armName }),
    periods: Object.fromEntries(PERIODS.map((k) => [k, settledNet(db, bounds[k], armName)])) as Record<PeriodKey, ReturnType<typeof empty>>,
    days: Object.fromEntries(PERIODS.map((k) => [k, settledDays(db, bounds[k], armName)])) as Record<PeriodKey, string[]>,
    positions: positionsFor(db, day),
    marks: markSeries(db, day),
    gaps: gapsFor(db, day),
  }));
  const value = ledger.status === "ok" ? ledger.value : null;
  // Like for like: the paper control over the sessions the live figure covers, never the calendar
  // period. Until 2026-10-21 the year tile set 21 live sessions beside 62 paper ones under "the same
  // period". With no live ledger there is nothing to match, so no paper figure either.
  const paper =
    value === null
      ? null
      : withReadOnlyDb(
          paperDb,
          null as null | Record<PeriodKey, { net: number; sessions: number }>,
          (db) =>
            Object.fromEntries(
              PERIODS.map((k) => {
                const s = settledNet(db, bounds[k], "control", value.days[k]);
                return [k, { net: s.net, sessions: s.sessions }];
              }),
            ) as Record<PeriodKey, { net: number; sessions: number }>,
        );

  const risk = value?.risk ?? [];
  const period = (k: PeriodKey): LivePeriod => ({
    ...(value?.periods[k] ?? empty()),
    paperNet: paper?.[k].net ?? null,
    paperSessions: paper?.[k].sessions ?? null,
    onRisk: onPeakRiskOver(risk, bounds[k]),
  });
  const performance = await livePerformance(config, armName, risk);
  const positions = value?.positions ?? [];
  const marks = value?.marks ?? { markPnl: [], openMargin: [], latest: null };
  const dd = drawdownOf(marks.markPnl);

  const trail = spotTrail(config, symbol, day);
  const baseline = prevClose(config, symbol, day);
  const base = baseline ?? (trail.length > 0 ? trail[0]!.spot : null);
  // Regular hours only. The gex recorder also samples off-hours, writing the frozen cached spot
  // -- a flat pre-open line at 0% that then ramps into the first real print. Clipped here so the
  // payload is the session, not the recorder's schedule.
  const spx: LivePoint[] =
    base !== null && base > 0
      ? trail
          .map((p) => ({ m: etMinuteOfEpoch(p.ts), v: ((p.spot - base) / base) * 100 }))
          .filter((p) => p.m >= RTH_OPEN_MIN && p.m <= RTH_CLOSE_MIN)
      : [];

  const broker = readBrokerAccount();
  const open = positions.filter((p) => p.status === "open").length;
  const pending = positions.filter((p) => p.entryFillStatus === "pending" || p.completionFillStatus === "pending").length;
  // The loop's last tick is the book just before the bell; once nothing is open or working it is
  // not exposure any more, and reading it as such put a settled book at "$890.33 / $1000 used".
  const latestMargin =
    open + pending > 0 && marks.openMargin.length > 0
      ? marks.openMargin[marks.openMargin.length - 1]!.v
      : Math.abs(analytics.today.maxPossibleLoss);
  const moduleEnabled = moduleIds(config).find((m) => m.id === "flies")?.enabled ?? null;

  return {
    generatedAt: new Date().toISOString(),
    session: day,
    sessionBasis: resolved.basis,
    moduleEnabled,
    ledger: ledger.status,
    ledgerError: ledger.status === "failed" ? ledger.error : null,
    arm: {
      armed: lock.fliesArm.armed,
      date: lock.fliesArm.date,
      stale: lock.fliesArm.stale,
      halted: lock.halted,
      liveEnabled: fliesModule?.liveEnabled ?? null,
      arm: armName,
      symbol,
    },
    loop: { state: loop.state, ageSeconds: loop.ageSeconds, lastIterationAt: loop.lastIterationAt },
    periods: { today: period("today"), week: period("week"), month: period("month"), year: period("year") },
    today: {
      positions: positions.length,
      open,
      pending,
      completionPct: analytics.today.completionPct,
      fees: analytics.today.fees,
      maxPossibleLoss: analytics.today.maxPossibleLoss,
      sessionPeakWorst: analytics.today.sessionPeakWorst,
      markPnl: marks.latest?.total ?? null,
      markedAt: marks.latest?.at ?? null,
      maxDrawdown: dd.maxDrawdown,
      peakMarkPnl: dd.peak,
    },
    buyingPower: {
      open: latestMargin,
      cap,
      account: broker.account,
      accountError: broker.ok ? null : broker.error,
    },
    positions,
    feed,
    performance,
    series: {
      spx,
      spxBaseline: base !== null ? { value: base, source: baseline !== null ? "prev_close" : "first_tick" } : null,
      vix: regimeSeries(config, "vix", day),
      vix3m: regimeSeries(config, "vix3m", day),
      markPnl: marks.markPnl,
      openMargin: marks.openMargin,
      gaps: value?.gaps ?? [],
    },
  };
}
