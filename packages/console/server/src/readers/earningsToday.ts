/**
 * Earnings' today tab in one read (`GET /api/earnings/today`). The money is `readTrades`' own rows, so a
 * figure here equals the history page's for the same trades. What is held is priced at the loop's own
 * last usable mark, never a quote of the console's.
 *
 * `EARNINGS_RULES` MIRRORS the module's defaults (`management.py`, `session_clock.py`,
 * `strat_test_harness.py`); `test/earnings-rules-mirror.test.ts` holds the two together.
 */
import fs from "node:fs";
import path from "node:path";
import {
  EARNINGS_STRATEGY_PREFIX,
  earningsSetApartGroup,
  type EarningsArmDay,
  type EarningsClock,
  type EarningsEra,
  type EarningsHeld,
  type EarningsHeldTrade,
  type EarningsMove,
  type EarningsReportTime,
  type EarningsToday,
  type EarningsTonight,
  type EarningsTradeRow,
  type EarningsWindowMoney,
  type MarketHolidaysPayload,
} from "@console/shared";
import type { ConsoleConfig } from "../config.js";
import { isoStamp, sessionDate } from "../services/report.js";
import { registryArms } from "./armStatus.js";
import { armColumnOf, hasColumn, num, str, withReadOnlyDb, type DatabaseHandle } from "./db.js";
import { inRange } from "./dateRange.js";
import { eraSince, isSettledClose, readSymbolWatch, readTrades } from "./earnings.js";
import { readEarningsLive, type EarningsOpenPosition } from "./earningsLive.js";
import { sessionNeighbours, summaryWindow } from "./summary/common.js";

export const EARNINGS_RULES = {
  holdDays: 3,
  overnight: ["iron_fly", "iron_condor", "directional_credit_spread", "broken_wing_butterfly"],
  exits: "09:40",
  expiryClose: "15:20",
  retired: ["atm_calendar", "double_calendar", "broken_wing_butterfly"],
  scan: "15:35",
  lastEntry: "15:55",
  /** Minutes a half day closes early, and its expiry close with it. */
  halfDayShift: 180,
} as const;

const CREDIT = new Set<string>(EARNINGS_RULES.overnight);
/** The closes the page lists; the history holds the rest. */
const SHOWN = 25;
const REASONS = 5;

const r2 = (v: number) => Math.round(v * 100) / 100;
const sum = <T>(rows: readonly T[], f: (t: T) => number) => r2(rows.reduce((s, t) => s + f(t), 0));
/** The sum, or null where any row has none: a part is never shown as the whole. */
const whole = <T>(rows: readonly T[], f: (t: T) => number | null): number | null =>
  rows.some((t) => f(t) === null) ? null : sum(rows, (t) => f(t)!);

type Calendar = Pick<MarketHolidaysPayload, "available" | "holidays" | "earlyCloses">;
type Json = Record<string, unknown>;
const obj = (v: unknown): Json => (typeof v === "object" && v !== null && !Array.isArray(v) ? (v as Json) : {});

/** The ET date and clock of an instant. */
export function etParts(ms: number): { date: string; time: string } {
  const p = Object.fromEntries(
    new Intl.DateTimeFormat("en-CA", {
      timeZone: "America/New_York",
      year: "numeric",
      month: "2-digit",
      day: "2-digit",
      hour: "2-digit",
      minute: "2-digit",
      hourCycle: "h23",
    })
      .formatToParts(ms)
      .map((x) => [x.type, x.value]),
  );
  return { date: `${p["year"]}-${p["month"]}-${p["day"]}`, time: `${p["hour"]}:${p["minute"]}` };
}

const plusDays = (iso: string, n: number) => new Date(Date.parse(`${iso}T00:00:00Z`) + n * 86_400_000).toISOString().slice(0, 10);

function isSession(day: string, cal: Calendar): boolean {
  const dow = new Date(`${day}T00:00:00Z`).getUTCDay();
  return dow !== 0 && dow !== 6 && !cal.holidays.includes(day);
}

function nextSession(day: string, cal: Calendar): string {
  let d = plusDays(day, 1);
  while (!isSession(d, cal)) d = plusDays(d, 1);
  return d;
}

/** Trading sessions after `from`, up to and including `to`. */
export function sessionsBetween(from: string, to: string, cal: Calendar): number {
  let n = 0;
  for (let d = plusDays(from, 1); d <= to; d = plusDays(d, 1)) if (isSession(d, cal)) n += 1;
  return n;
}

/** The gross dollars at which a strategy's own rule closes a trade (`scanner.evaluate_credit_spread_exit`,
 *  `expected_move_butterfly.evaluate_position`), from the settings file alone: a setting it does not give
 *  is null, not a guess. The butterfly has a target and no stop; the retired calendars are not read. */
export function exitLimits(
  strategy: string,
  entryCash: number | null,
  quantity: number | null,
  strikes: readonly number[],
  settings: Json,
): { stop: number | null; target: number | null } {
  const none = { stop: null, target: null };
  if (entryCash === null) return none;
  if (CREDIT.has(strategy)) {
    const credit = Math.abs(entryCash);
    const pct = num(settings["profit_target_pct"]);
    const multiple = num(settings["stop_loss_credit_multiple"]);
    return { target: pct === null ? null : r2(credit * pct), stop: multiple === null ? null : r2(-credit * (multiple - 1)) };
  }
  if (strategy === "expected_move_butterfly") {
    const frac = num(settings["take_profit_width_frac"]);
    if (frac === null || strikes.length !== 3) return none;
    const width = (Math.max(...strikes) - Math.min(...strikes)) / 2;
    return { target: r2(frac * width * 100 * (quantity ?? 1) + entryCash), stop: null };
  }
  return none;
}

function readSettings(config: ConsoleConfig): Json {
  try {
    return obj(JSON.parse(fs.readFileSync(path.join(config.paths.cherrypick, "config", "earnings.json"), "utf-8")));
  } catch {
    return {};
  }
}

function windowMoney(
  rows: Array<EarningsTradeRow & { gross: number; net: number }>,
  atRisk: Map<string, number | null>,
): EarningsWindowMoney {
  const settlement = whole(rows, (t) => t.settlementFees);
  const slippage = whole(rows, (t) => t.slippage);
  const nets = rows.map((t) => t.net);
  const gross = sum(rows, (t) => t.gross);
  const net = sum(rows, (t) => t.net);
  return {
    trades: rows.length,
    wins: nets.filter((n) => n > 0).length,
    entry: whole(rows, (t) => t.entryCash),
    exit: whole(rows, (t) => t.exitCash),
    gross,
    // The rows' own fees, and with them any split shown as n/r here, so the column still adds up.
    fees: sum(
      rows,
      (t) => (t.fees ?? 0) + (settlement === null ? (t.settlementFees ?? 0) : 0) + (slippage === null ? (t.slippage ?? 0) : 0),
    ),
    settlement,
    slippage,
    net,
    best: nets.length === 0 ? null : Math.max(...nets),
    worst: nets.length === 0 ? null : Math.min(...nets),
    atRisk: rows.length === 0 ? null : whole(rows, (t) => atRisk.get(t.orderId) ?? null),
  };
}

function countReasons(rows: readonly EarningsTradeRow[]): EarningsToday["closed"]["reasons"] {
  const n = new Map<string, number>();
  for (const t of rows) n.set(t.exitReason ?? "", (n.get(t.exitReason ?? "") ?? 0) + 1);
  return [...n.entries()]
    .map(([reason, trades]) => ({ reason: reason === "" ? null : reason, trades }))
    .sort((a, b) => b.trades - a.trades || (a.reason ?? "").localeCompare(b.reason ?? ""));
}

interface Extras {
  atRisk: Map<string, number | null>;
  context: Map<string, Json>;
  strikes: Map<string, number[]>;
  entryCost: Map<string, number | null>;
}

const parsed = (v: unknown): unknown => {
  try {
    return JSON.parse(String(v ?? "null"));
  } catch {
    return null;
  }
};

function readExtras(db: DatabaseHandle, ids: ReadonlySet<string>): Extras {
  const out: Extras = { atRisk: new Map(), context: new Map(), strikes: new Map(), entryCost: new Map() };
  const rows = db
    .prepare<[], Json>("SELECT order_id, capital_at_risk, entry_cost, entry_context, legs_json FROM trades")
    .all()
    .filter((r) => ids.has(String(r["order_id"])));
  for (const r of rows) {
    const id = String(r["order_id"]);
    out.atRisk.set(id, num(r["capital_at_risk"]));
    out.entryCost.set(id, num(r["entry_cost"]));
    out.context.set(id, obj(parsed(r["entry_context"])));
    const legs = parsed(r["legs_json"]);
    // The strike is the last eight digits of the OCC symbol, in thousandths.
    out.strikes.set(id, Array.isArray(legs) ? legs.map((l) => Number(String(obj(l)["symbol"] ?? "").slice(-8)) / 1000) : []);
  }
  return out;
}

/** What the scan reviewed for a name on a day: the price then, which is the one its expected move was a
 *  percentage of, and that move. */
function readReviews(db: DatabaseHandle): Map<string, { price: number | null; expectedPct: number | null }> {
  const has = (sql: string) => db.prepare<[], Json>(sql).get() !== undefined;
  if (!has("SELECT 1 FROM sqlite_master WHERE type='table' AND name='entry_reviews'")) return new Map();
  const pct = hasColumn(db, "entry_reviews", "expected_move_pct") ? "MAX(expected_move_pct)" : "NULL";
  return new Map(
    db
      .prepare<[], Json>(
        `SELECT symbol, scan_date, MAX(price) AS price, ${pct} AS pct FROM entry_reviews WHERE price > 0 GROUP BY symbol, scan_date`,
      )
      .all()
      .map((r) => [`${String(r["symbol"])}|${String(r["scan_date"])}`, { price: num(r["price"]), expectedPct: num(r["pct"]) }]),
  );
}

/**
 * The reports read in the window: each name with the session its trades were entered, whose next session
 * falls inside it. The price at entry is the one the scan reviewed the name at; the price after is the first
 * the loop saved in the next session.
 */
function readMoves(
  db: DatabaseHandle,
  trades: readonly EarningsTradeRow[],
  closes: ReadonlyArray<EarningsTradeRow & { net: number }>,
  extras: Extras,
  window: { from: string | null; to: string | null },
): EarningsMove[] {
  const events = new Map<string, EarningsTradeRow[]>();
  for (const t of trades) {
    const entered = sessionDate(t.openedAt);
    if (entered === null || (window.to !== null && entered >= window.to)) continue;
    // A report is read the session after entry; ten days back covers any holiday week.
    if (window.from !== null && entered < plusDays(window.from, -10)) continue;
    const key = `${t.symbol}|${entered}`;
    events.set(key, [...(events.get(key) ?? []), t]);
  }
  const first = db.prepare<[string, string], Json>(
    `SELECT session_date, spot FROM position_marks
      WHERE order_id = ? AND session_date > ? AND spot IS NOT NULL ORDER BY marked_at LIMIT 1`,
  );
  const reviews = readReviews(db);
  const netOf = (rows: readonly EarningsTradeRow[]) => {
    const ids = new Set(rows.map((r) => r.orderId));
    const mine = closes.filter((c) => ids.has(c.orderId));
    return mine.length === 0 ? null : sum(mine, (c) => c.net);
  };
  return [...events.entries()]
    .flatMap(([key, rows]): EarningsMove[] => {
      const [symbol, entered] = key.split("|") as [string, string];
      let after: { session: string; spot: number } | null = null;
      for (const r of rows) {
        const m = first.get(r.orderId, entered);
        const spot = num(m?.["spot"]);
        const session = str(m?.["session_date"]);
        if (spot !== null && session !== null && (after === null || session < after.session)) after = { session, spot };
      }
      if (after === null || !inRange(after.session, window)) return [];
      const review = reviews.get(key);
      const saved = rows.map((r) => num((extras.context.get(r.orderId) ?? {})["expected_move_pct"])).find((v) => v !== null && v > 0);
      const share = saved ?? review?.expectedPct ?? null;
      const expectedPct = share === null || share <= 0 ? null : share * 100;
      const before = review?.price ?? null;
      const movedPct = before === null ? null : (after.spot / before - 1) * 100;
      return [{ symbol, entered, expectedPct, movedPct, net: netOf(rows) }];
    })
    .sort((a, b) => Math.abs(b.net ?? 0) - Math.abs(a.net ?? 0) || a.symbol.localeCompare(b.symbol));
}

function heldTrade(p: EarningsOpenPosition, extras: Extras, settings: Json, today: string, cal: Calendar): EarningsHeldTrade {
  const entered = sessionDate(p.openedAt);
  const entryCost = extras.entryCost.get(p.orderId) ?? null;
  const closeNow = p.mark?.exitCash ?? null;
  const e = p.lastEvent;
  // The module lays each strategy's block over the shared defaults (`scanner.merged_config`).
  const own = { ...obj(settings["strategy_defaults"]), ...obj(obj(settings["strategies"])[p.strategy]) };
  return {
    orderId: p.orderId,
    symbol: p.symbol,
    strategy: p.strategy,
    entered,
    sessionsHeld: entered === null || !cal.available ? null : sessionsBetween(entered, today, cal),
    sessionCap: CREDIT.has(p.strategy)
      ? (num(obj(obj(settings["management"])[p.strategy])["hold_winners_max_days"]) ??
        num(obj(settings["management"])["hold_winners_max_days"]) ??
        EARNINGS_RULES.holdDays)
      : null,
    expiration: p.expiration,
    entryCash: p.entryCash,
    closeNow,
    entryCost,
    net: p.entryCash === null || closeNow === null || entryCost === null ? null : r2(p.entryCash + closeNow - entryCost),
    markedAt: p.mark?.markedAt ?? null,
    ...exitLimits(p.strategy, p.entryCash, p.quantity, extras.strikes.get(p.orderId) ?? [], own),
    maxLoss: p.capitalAtRisk,
    waiting: e !== null && !e.executed && e.gate !== null ? { reason: e.reason, gate: e.gate } : null,
  };
}

const minutes = (hhmm: string) => Number(hhmm.slice(0, 2)) * 60 + Number(hhmm.slice(3));
const clockOf = (m: number) => `${String(Math.floor(m / 60)).padStart(2, "0")}:${String(m % 60).padStart(2, "0")}`;
const isClock = (v: unknown): v is string => typeof v === "string" && /^\d{2}:\d{2}$/.test(v);

function expiryCloseOn(day: string, settings: Json, cal: Calendar): string {
  const set = obj(settings["management"])["expiry_close_time"];
  const at = isClock(set) ? set : EARNINGS_RULES.expiryClose;
  return cal.earlyCloses.includes(day) ? clockOf(minutes(at) - EARNINGS_RULES.halfDayShift) : at;
}

function heldOf(trades: EarningsHeldTrade[], settings: Json, cal: Calendar, loopAt: string | null): EarningsHeld {
  const marks = trades.map((t) => t.markedAt).filter((m): m is string => m !== null);
  const expiry = trades
    .map((t) => t.expiration)
    .filter((d): d is string => d !== null)
    .sort()[0];
  return {
    trades: [...trades].sort((a, b) => (b.net ?? -Infinity) - (a.net ?? -Infinity)),
    names: new Set(trades.map((t) => t.symbol)).size,
    entry: whole(trades, (t) => t.entryCash),
    closeNow: whole(trades, (t) => t.closeNow),
    entryCost: whole(trades, (t) => t.entryCost),
    net: whole(trades, (t) => t.net),
    atRisk: whole(trades, (t) => t.maxLoss),
    unmarked: trades.filter((t) => t.closeNow === null).length,
    oldestMark: marks.sort()[0] ?? null,
    nextExpiry:
      expiry === undefined
        ? null
        : { date: expiry, trades: trades.filter((t) => t.expiration === expiry).length, closeBy: expiryCloseOn(expiry, settings, cal) },
    loopAt,
  };
}

function reportTime(timing: string | null): EarningsReportTime {
  const t = (timing ?? "").toLowerCase();
  return t.startsWith("after") ? "after" : t.startsWith("before") ? "before" : "unknown";
}

/** The afternoon scan's own log for `day`: the names it looked at, those it entered, and the commonest
 *  first reason a name was turned away. Each name counts once, whatever its strategies said. */
function readScan(db: DatabaseHandle, day: string): EarningsTonight["scan"] {
  const has = db.prepare<[], Json>("SELECT 1 FROM sqlite_master WHERE type='table' AND name='scan_log'").get();
  if (has === undefined) return null;
  const rows = db.prepare<[string], Json>("SELECT symbol, outcome, reason FROM scan_log WHERE scan_date = ? ORDER BY id").all(day);
  if (rows.length === 0) return null;
  const names = new Set(rows.map((r) => String(r["symbol"])));
  const entered = [...new Set(rows.filter((r) => r["outcome"] === "opened").map((r) => String(r["symbol"])))].sort();
  const tallies = new Map<string, Map<string, number>>();
  for (const r of rows) {
    const symbol = String(r["symbol"]);
    const reason = str(r["reason"])?.split(/[;:]/)[0]?.trim() ?? "";
    if (entered.includes(symbol) || reason === "" || reason === "strategy_retired") continue;
    const tally = tallies.get(symbol) ?? new Map<string, number>();
    tally.set(reason, (tally.get(reason) ?? 0) + 1);
    tallies.set(symbol, tally);
  }
  const reasons = new Map<string, number>();
  for (const tally of tallies.values()) {
    const top = [...tally.entries()].sort((a, b) => b[1] - a[1])[0]![0];
    reasons.set(top, (reasons.get(top) ?? 0) + 1);
  }
  return {
    names: names.size,
    entered,
    reasons: [...reasons.entries()]
      .map(([reason, n]) => ({ reason, names: n }))
      .sort((a, b) => b.names - a.names || a.reason.localeCompare(b.reason))
      .slice(0, REASONS),
  };
}

const TIERS = ["recommended", "near_miss", "fail"] as const;

function readTonight(config: ConsoleConfig, entryDay: string, next: string | null, scan: EarningsTonight["scan"]): EarningsTonight {
  const w = readSymbolWatch(config);
  const order = (t: string) => (TIERS as readonly string[]).indexOf(t) + (t === "unknown" ? 4 : 0);
  return {
    entryDay,
    names: w.rows
      .map((r) => ({
        symbol: r.symbol,
        when: reportTime(r.timing),
        date: r.earningsDate,
        expectedPct: r.expectedMovePct === null ? null : r.expectedMovePct * 100,
        ivRv: r.ivRvRatio,
        tier: TIERS.find((t) => t === r.tier) ?? ("unknown" as const),
        reasons: r.tierReasons,
      }))
      // A blank time on the entry day is entered as an after-close report (`scanner.fetch_entry_window_calendar`).
      .filter((r) => (r.date === entryDay && r.when !== "before") || (next !== null && r.date === next && r.when === "before"))
      .sort((a, b) => order(a.tier) - order(b.tier) || a.symbol.localeCompare(b.symbol)),
    checkedAt: w.passCompletedAt === null ? null : isoStamp(w.passCompletedAt),
    checking: w.passStartedAt !== null && (w.passCompletedAt ?? 0) < w.passStartedAt ? { done: w.done, total: w.total } : null,
    scan,
  };
}

const mondayOf = (iso: string) => plusDays(iso, -((new Date(`${iso}T00:00:00Z`).getUTCDay() + 6) % 7));

function eraOf(
  from: string | null,
  closes: ReadonlyArray<EarningsTradeRow & { closedAt: string; net: number }>,
  apart: ReadonlyArray<EarningsTradeRow & { net: number }>,
): EarningsEra {
  const byWeek = new Map<string, { net: number; trades: number }>();
  const sessions = new Set<string>();
  for (const t of closes) {
    const day = sessionDate(t.closedAt)!;
    sessions.add(day);
    const w = byWeek.get(mondayOf(day)) ?? { net: 0, trades: 0 };
    byWeek.set(mondayOf(day), { net: w.net + t.net, trades: w.trades + 1 });
  }
  const mondays = [...byWeek.keys()].sort();
  const weeks: EarningsEra["weeks"] = [];
  for (let w = mondays[0]; w !== undefined && w <= mondays.at(-1)!; w = plusDays(w, 7)) {
    const got = byWeek.get(w);
    weeks.push({ week: w, net: r2(got?.net ?? 0), trades: got?.trades ?? 0 });
  }
  const strategies = new Set(closes.map((t) => t.strategy));
  const tags = [...new Set(apart.map((t) => t.arm ?? ""))].sort();
  return {
    from,
    net: sum(closes, (t) => t.net),
    trades: closes.length,
    wins: closes.filter((t) => t.net > 0).length,
    sessions: sessions.size,
    strategies: strategies.size,
    retired: EARNINGS_RULES.retired.filter((s) => strategies.has(s)).length,
    weeks,
    apart: tags.map((arm) => {
      const mine = apart.filter((t) => t.arm === arm);
      return { arm, group: earningsSetApartGroup(arm)!, trades: mine.length, net: sum(mine, (t) => t.net) };
    }),
  };
}

export interface EarningsTodayQuery {
  range?: string | undefined;
  /** The session read; null = today, whatever it holds. */
  day: string | null;
  era: string | null;
}

const NO_EXTRAS: Extras = { atRisk: new Map(), context: new Map(), strikes: new Map(), entryCost: new Map() };

export function readEarningsToday(config: ConsoleConfig, q: EarningsTodayQuery, cal: Calendar, nowMs: number = Date.now()): EarningsToday {
  const dbPath = path.join(config.paths.earningsDir, "paper_trades.db");
  const { date: today, time } = etParts(nowMs);
  const from = eraSince(config, q.era);
  const settings = readSettings(config);
  // The books a pooled figure adds up: a strategy arm the registry holds, or an old row with no arm.
  const books = registryArms(config, "earnings");
  const pooled = (arm: string | null) =>
    arm === null || arm === ""
      ? true
      : earningsSetApartGroup(arm) === null && (books === null ? arm.startsWith(EARNINGS_STRATEGY_PREFIX) : books.has(arm));
  const isApart = (arm: string | null) => arm !== null && earningsSetApartGroup(arm) !== null;

  const all = readTrades(dbPath, "paper", from);
  const settled = all.filter(isSettledClose);
  const closes = settled.filter((t) => pooled(t.arm));
  const apart = settled.filter((t) => isApart(t.arm));

  const day = q.day ?? today;
  const window = summaryWindow(q.range, day);
  const closeDays = closes.map((t) => sessionDate(t.closedAt)!);
  const near = sessionNeighbours([...closeDays, today], day);
  const inWindow = (t: { closedAt: string }) => inRange(t.closedAt, window);
  const here = closes.filter(inWindow);
  const apartHere = apart.filter(inWindow);
  const current = inRange(today, window);

  // Held now is not bound by the era: open is current by definition.
  const live = readEarningsLive(config, "paper");
  const armOf = withReadOnlyDb<Map<string, string>>(
    dbPath,
    new Map(),
    (db) =>
      new Map(
        db
          .prepare<[], Json>(`SELECT order_id, COALESCE(${armColumnOf(db, "trades")}, '') AS arm FROM trades WHERE closed_at IS NULL`)
          .all()
          .map((r) => [String(r["order_id"]), String(r["arm"])]),
      ),
  );
  const heldArm = (p: EarningsOpenPosition) => armOf.get(p.orderId) ?? "";
  const heldPooled = live.positions.filter((p) => pooled(heldArm(p)));

  const pooledTrades = all.filter((t) => pooled(t.arm));
  const wanted = new Set([...pooledTrades.map((t) => t.orderId), ...heldPooled.map((p) => p.orderId)]);
  const read = withReadOnlyDb<{ extras: Extras; moves: EarningsMove[]; scan: EarningsTonight["scan"] }>(
    dbPath,
    { extras: NO_EXTRAS, moves: [], scan: null },
    (db) => {
      const extras = readExtras(db, wanted);
      return { extras, moves: readMoves(db, pooledTrades, here, extras, window), scan: current ? readScan(db, today) : null };
    },
  );

  const tally = new Map<string, EarningsArmDay>();
  const row = (arm: string) => {
    const got = tally.get(arm) ?? { arm, group: earningsSetApartGroup(arm), closed: 0, open: 0, net: 0 };
    tally.set(arm, got);
    return got;
  };
  for (const t of [...here, ...apartHere]) {
    const a = row(t.arm ?? `${EARNINGS_STRATEGY_PREFIX}${t.strategy}`);
    a.closed += 1;
    a.net = r2(a.net + t.net);
  }
  if (current)
    for (const p of live.positions) {
      const arm = heldArm(p);
      if (pooled(arm) || isApart(arm)) row(arm === "" ? `${EARNINGS_STRATEGY_PREFIX}${p.strategy}` : arm).open += 1;
    }

  const halfDay = cal.available && cal.earlyCloses.includes(today);
  const tradingDay = cal.available ? isSession(today, cal) : null;
  const next = cal.available ? nextSession(today, cal) : null;
  // On a closed day the names to come are the next session's.
  const entryDay = tradingDay === false && next !== null ? next : today;
  const clockSetting = (key: string, fallback: string) => (isClock(settings[key]) ? (settings[key] as string) : fallback);
  const exits = obj(settings["management"])["exec_window_start"];
  const clock: EarningsClock | null =
    !current || tradingDay !== true
      ? null
      : {
          now: time,
          exits: isClock(exits) ? exits : EARNINGS_RULES.exits,
          expiryClose: expiryCloseOn(today, settings, cal),
          scan: halfDay ? null : clockSetting("entry_scan_at", clockSetting("entry_window_start", EARNINGS_RULES.scan)),
          lastEntry: halfDay ? null : clockSetting("entry_window_end", EARNINGS_RULES.lastEntry),
          close: halfDay ? "13:00" : "16:00",
        };

  return {
    today,
    tradingDay,
    halfDay,
    nextSession: next,
    window,
    day,
    prev: near.prev,
    next: near.next,
    sessions: [...new Set([today, ...closeDays])].sort().reverse(),
    current,
    money: windowMoney(here, read.extras.atRisk),
    lastClose:
      here.length > 0
        ? null
        : (closeDays
            .filter((d) => window.from !== null && d < window.from)
            .sort()
            .at(-1) ?? null),
    moves: read.moves,
    arms: [...tally.values()].sort(
      (a, b) => Number(a.group !== null) - Number(b.group !== null) || b.net - a.net || a.arm.localeCompare(b.arm),
    ),
    open: current
      ? heldOf(
          heldPooled.map((p) => heldTrade(p, read.extras, settings, today, cal)),
          settings,
          cal,
          live.loop?.ranAt ?? null,
        )
      : null,
    closed: {
      // Newest first, a name's trades together.
      rows: [...here]
        .sort(
          (a, b) =>
            sessionDate(b.closedAt)!.localeCompare(sessionDate(a.closedAt)!) ||
            a.symbol.localeCompare(b.symbol) ||
            a.closedAt.localeCompare(b.closedAt),
        )
        .slice(0, SHOWN),
      total: here.length,
      reasons: countReasons(here),
    },
    clock,
    tonight: current ? readTonight(config, entryDay, cal.available ? nextSession(entryDay, cal) : null, read.scan) : null,
    era: eraOf(from, closes, apart),
  };
}
