/**
 * Earnings' today tab in one read (`GET /api/earnings/today`). The money is `readTrades`' own rows, so a
 * figure here equals the history page's for the same trades. What is held is priced at the loop's own
 * last usable mark, never a quote of the console's.
 */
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
  type EarningsToday,
  type EarningsTonight,
  type EarningsTradeRow,
  type MarketHolidaysPayload,
} from "@console/shared";
import type { ConsoleConfig } from "../config.js";
import { isoStamp, sessionDate } from "../services/report.js";
import { hasColumn, num, str, withReadOnlyDb, type DatabaseHandle } from "./db.js";
import { inRange } from "./dateRange.js";
import { eraSince, isSettledClose, readSymbolWatch, readTrades } from "./earnings.js";
import {
  CREDIT,
  EARNINGS_RULES,
  NO_EXTRAS,
  etParts,
  exitLimits,
  hasTable,
  isSession,
  moveReader,
  nextSession,
  obj,
  plusDays,
  poolOf,
  r2,
  readExtras,
  readSettings,
  reportTime,
  sessionsBetween,
  sum,
  whole,
  windowMoney,
  type Calendar,
  type Extras,
  type Json,
} from "./earningsCommon.js";
import { readEarningsLive, type EarningsOpenPosition } from "./earningsLive.js";
import { sessionNeighbours, summaryWindow } from "./summary/common.js";

/** The closes the page lists; the history holds the rest. */
const SHOWN = 25;
const REASONS = 5;

function countReasons(rows: readonly EarningsTradeRow[]): EarningsToday["closed"]["reasons"] {
  const n = new Map<string, number>();
  for (const t of rows) n.set(t.exitReason ?? "", (n.get(t.exitReason ?? "") ?? 0) + 1);
  return [...n.entries()]
    .map(([reason, trades]) => ({ reason: reason === "" ? null : reason, trades }))
    .sort((a, b) => b.trades - a.trades || (a.reason ?? "").localeCompare(b.reason ?? ""));
}

/** The reports read in the window: each name with the session its trades were entered, whose next session
 *  falls inside it. */
function readMoves(
  db: DatabaseHandle,
  trades: readonly EarningsTradeRow[],
  closes: ReadonlyArray<EarningsTradeRow & { net: number }>,
  extras: Extras,
  window: { from: string | null; to: string | null },
  cal: Calendar,
  today: string,
): EarningsMove[] {
  if (!hasTable(db, "position_marks")) return [];
  const events = new Map<string, EarningsTradeRow[]>();
  for (const t of trades) {
    const entered = sessionDate(t.openedAt);
    if (entered === null || (window.to !== null && entered >= window.to)) continue;
    // A report is read the session after entry; ten days back covers any holiday week.
    if (window.from !== null && entered < plusDays(window.from, -10)) continue;
    const key = `${t.symbol}|${entered}`;
    events.set(key, [...(events.get(key) ?? []), t]);
  }
  const moveOf = moveReader(db, extras, cal, today);
  const netOf = (rows: readonly EarningsTradeRow[]) => {
    const ids = new Set(rows.map((r) => r.orderId));
    const mine = closes.filter((c) => ids.has(c.orderId));
    return mine.length === 0 ? null : sum(mine, (c) => c.net);
  };
  return [...events.entries()]
    .flatMap(([key, rows]): EarningsMove[] => {
      const [symbol, entered] = key.split("|") as [string, string];
      const m = moveOf(symbol, entered, rows);
      if (m === null || !inRange(m.session, window)) return [];
      return [
        {
          symbol,
          entered,
          expectedPct: m.expectedPct,
          movedPct: m.movedPct,
          net: netOf(rows),
          open: rows.filter((r) => r.closedAt === null).length,
        },
      ];
    })
    .sort((a, b) => Math.abs(b.net ?? 0) - Math.abs(a.net ?? 0) || a.symbol.localeCompare(b.symbol));
}

function heldTrade(p: EarningsOpenPosition, extras: Extras, settings: Json, today: string, cal: Calendar): EarningsHeldTrade {
  const entered = sessionDate(p.openedAt);
  const entryCost = extras.entryCost.get(p.orderId) ?? null;
  const entrySlippage = extras.entrySlippage.get(p.orderId) ?? null;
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
    entrySlippage,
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

/** When a trade expiring on `day` is closed: a strategy's own time over the shared one (`policy_for`). */
function expiryCloseOn(day: string, settings: Json, cal: Calendar, strategy?: string): string {
  const management = obj(settings["management"]);
  const own = strategy === undefined ? undefined : obj(management[strategy])["expiry_close_time"];
  const set = own ?? management["expiry_close_time"];
  const at = isClock(set) ? set : EARNINGS_RULES.expiryClose;
  return cal.earlyCloses.includes(day) ? clockOf(minutes(at) - EARNINGS_RULES.halfDayShift) : at;
}

function heldOf(trades: EarningsHeldTrade[], settings: Json, cal: Calendar, loopAt: string | null): EarningsHeld {
  const marks = trades.map((t) => t.markedAt).filter((m): m is string => m !== null);
  const expiry = trades
    .map((t) => t.expiration)
    .filter((d): d is string => d !== null)
    .sort()[0];
  const first = trades.filter((t) => t.expiration === expiry);
  const entryCost = whole(trades, (t) => t.entryCost);
  const entrySlippage = whole(trades, (t) => t.entrySlippage);
  return {
    trades: [...trades].sort((a, b) => (b.net ?? -Infinity) - (a.net ?? -Infinity)),
    names: new Set(trades.map((t) => t.symbol)).size,
    entry: whole(trades, (t) => t.entryCash),
    closeNow: whole(trades, (t) => t.closeNow),
    // An unrecorded split stays inside the fees, so the column still adds up.
    entryFees: entryCost === null ? null : r2(entryCost - (entrySlippage ?? 0)),
    entrySlippage,
    net: whole(trades, (t) => t.net),
    atRisk: whole(trades, (t) => t.maxLoss),
    unmarked: trades.filter((t) => t.closeNow === null).length,
    oldestMark: marks.sort()[0] ?? null,
    nextExpiry:
      expiry === undefined
        ? null
        : { date: expiry, trades: first.length, closeBy: first.map((t) => expiryCloseOn(expiry, settings, cal, t.strategy)).sort()[0]! },
    loopAt,
  };
}

/** The afternoon scan's own log for `day`, once the loop has recorded that scan as finished: it writes the
 *  log name by name, so before then a count is only how far it has got. The names it looked at, those it entered, and the commonest
 *  first reason a name was turned away. Each name counts once, whatever its strategies said. */
function readScan(db: DatabaseHandle, day: string): Scan {
  if (!hasTable(db, "scan_log")) return NO_SCAN;
  // The log holds closes and a "reached no name" row too; neither is a name screened.
  const screened = hasColumn(db, "scan_log", "stage") ? "AND COALESCE(stage, '') NOT IN ('exit', 'session')" : "";
  const rows = db
    .prepare<[string], Json>(`SELECT symbol, outcome, reason FROM scan_log WHERE scan_date = ? ${screened} ORDER BY id`)
    .all(day);
  if (rows.length === 0) return NO_SCAN;
  const done =
    hasTable(db, "loop_iterations") &&
    db
      .prepare<[string], Json>("SELECT 1 FROM loop_iterations WHERE session_date = ? AND phase = 'entry' AND status = 'ok' LIMIT 1")
      .get(day) !== undefined;
  if (!done) return { scan: null, scanning: true };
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
    scan: {
      names: names.size,
      entered,
      reasons: [...reasons.entries()]
        .map(([reason, n]) => ({ reason, names: n }))
        .sort((a, b) => b.names - a.names || a.reason.localeCompare(b.reason))
        .slice(0, REASONS),
    },
    scanning: false,
  };
}

type Scan = Pick<EarningsTonight, "scan" | "scanning">;
const NO_SCAN: Scan = { scan: null, scanning: false };
const TIERS = ["recommended", "near_miss", "fail"] as const;

function readTonight(config: ConsoleConfig, entryDay: string, next: string | null, scan: Scan): EarningsTonight {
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
    ...scan,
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
  const trials = apart.filter((t) => earningsSetApartGroup(t.arm ?? "") === "advised");
  const tags = [...new Set(apart.map((t) => t.arm ?? ""))].sort();
  return {
    from,
    net: sum(closes, (t) => t.net),
    trades: closes.length,
    perTrade: closes.length === 0 ? null : r2(sum(closes, (t) => t.net) / closes.length),
    wins: closes.filter((t) => t.net > 0).length,
    sessions: sessions.size,
    strategies: strategies.size,
    retired: EARNINGS_RULES.retired.filter((s) => strategies.has(s)).length,
    weeks,
    trials: { arms: tags.filter((a) => earningsSetApartGroup(a) === "advised").length, net: sum(trials, (t) => t.net) },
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

export function readEarningsToday(config: ConsoleConfig, q: EarningsTodayQuery, cal: Calendar, nowMs: number = Date.now()): EarningsToday {
  const dbPath = path.join(config.paths.earningsDir, "paper_trades.db");
  const { date: today, time } = etParts(nowMs);
  const from = eraSince(config, q.era);
  const settings = readSettings(config);
  const { pooled, isApart } = poolOf(config);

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
  const heldPooled = live.positions.filter((p) => pooled(p.arm));

  const pooledTrades = all.filter((t) => pooled(t.arm));
  const wanted = new Set([...pooledTrades.map((t) => t.orderId), ...heldPooled.map((p) => p.orderId)]);
  const read = withReadOnlyDb<{ extras: Extras; moves: EarningsMove[]; scan: Scan }>(
    dbPath,
    { extras: NO_EXTRAS, moves: [], scan: NO_SCAN },
    (db) => {
      const extras = readExtras(db, wanted);
      return {
        extras,
        moves: readMoves(db, pooledTrades, here, extras, window, cal, today),
        scan: current ? readScan(db, today) : NO_SCAN,
      };
    },
  );

  const tally = new Map<string, EarningsArmDay>();
  const row = (arm: string) => {
    const got = tally.get(arm) ?? { arm, group: earningsSetApartGroup(arm), closed: 0, open: current ? 0 : null, net: 0 };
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
      if (!pooled(p.arm) && !isApart(p.arm)) continue;
      const a = row(p.arm === null || p.arm === "" ? `${EARNINGS_STRATEGY_PREFIX}${p.strategy}` : p.arm);
      a.open = (a.open ?? 0) + 1;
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
