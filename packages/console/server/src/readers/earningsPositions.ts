/**
 * Earnings' positions tab (`GET /api/earnings/positions`) and one open trade opened up
 * (`GET /api/earnings/position/:id`). Each trade is the today tab's own (`heldTrade`), priced at the loop's
 * last usable mark, so the same trade reads the same on both. Nothing here quotes a price.
 */
import path from "node:path";
import type {
  EarningsCopy,
  EarningsDatedEnd,
  EarningsHeldEvent,
  EarningsLegAt,
  EarningsLoopSays,
  EarningsPosition,
  EarningsPositionDetail,
  EarningsPositions,
  EarningsRiskRow,
  EarningsTradeRow,
} from "@console/shared";
import type { ConsoleConfig } from "../config.js";
import { sessionDate } from "../services/report.js";
import { num, str, withReadOnlyDb, type DatabaseHandle } from "./db.js";
import { isSettledClose, readTrades } from "./earnings.js";
import { legOf, thin } from "./earningsClosed.js";
import {
  CREDIT,
  EARNINGS_RULES,
  NO_EXTRAS,
  closesFirstMorning,
  entryReader,
  etParts,
  hasTable,
  isSession,
  nextSession,
  obj,
  parsed,
  policyOf,
  poolOf,
  r2,
  readExtras,
  readSettings,
  whole,
  type Calendar,
  type Json,
} from "./earningsCommon.js";
import { readEarningsLive, type EarningsEvent, type EarningsOpenPosition } from "./earningsLive.js";
import { clockOf, expiryCloseOn, heldOf, heldTrade, isClock, minutes } from "./earningsToday.js";

/** Closes listed while nothing is held. */
const LAST = 8;
/** Points a path is drawn from, and stretches of the loop's log shown. */
const POINTS = 400;
const LOG = 6;

type Raw = Pick<EarningsEvent, "action" | "reason" | "gate" | "executed">;

/** What one recorded pass decided. */
function saysOf(e: Raw | null, waited: EarningsLoopSays["waited"]): EarningsLoopSays {
  if (e === null) return { state: "unchecked", reason: null, gate: null, waited: null };
  const base = { reason: e.reason, gate: e.gate, waited: null };
  if (e.reason === "entry_session") return { ...base, state: "entry" };
  if (e.gate === "unusable_mark" || e.reason === "unpriceable") return { ...base, state: "unpriced" };
  if (!e.executed && e.gate !== null) return { ...base, state: "held", waited: e.gate === "spread_too_wide" ? waited : null };
  return { ...base, state: "holding" };
}

/** Minutes wide quotes have held an exit by `now`, from the first time in one session's events (stamps in
 *  seconds; `management.spread_patience_spent`); null where they never did. */
export function patienceMinutes(events: ReadonlyArray<{ at: number; gate: string | null }>, now: number): number | null {
  const held = events.filter((e) => e.gate === "spread_too_wide").map((e) => e.at);
  return held.length === 0 ? null : Math.floor((now - Math.min(...held)) / 60);
}

/** The wait so far, counted in the session of the trade's last pass and to that pass. */
function waitReader(db: DatabaseHandle, settings: Json): (p: EarningsOpenPosition) => EarningsLoopSays["waited"] {
  if (!hasTable(db, "management_events")) return () => null;
  const q = db.prepare<[string, string], { at: number; gate: string | null }>(
    "SELECT occurred_at AS at, gate FROM management_events WHERE order_id = ? AND session_date = ?",
  );
  return (p) => {
    const day = sessionDate(p.lastEvent?.occurredAt ?? null);
    const events = day === null ? [] : q.all(p.orderId, day);
    const waited = patienceMinutes(events, Math.max(...events.map((e) => e.at)));
    if (waited === null) return null;
    const of = num(policyOf(p.strategy, settings, "spread_gate_patience_minutes")) ?? EARNINGS_RULES.spreadPatience;
    return { minutes: waited, of };
  };
}

function legsReader(db: DatabaseHandle): (orderId: string) => Array<EarningsLegAt & { mid: number | null }> {
  const q = db.prepare<[string], Json>("SELECT legs_json FROM trades WHERE order_id = ?");
  return (orderId) => {
    const raw = parsed(q.get(orderId)?.["legs_json"]);
    return (Array.isArray(raw) ? raw : [])
      .map((l) => legOf(l, new Map()))
      .filter((l) => l !== null)
      .map((l) => ({ action: l.action, contracts: l.contracts, kind: l.kind, strike: l.strike, mid: l.entryMid }));
  };
}

function nearestOf(strategy: string, legs: readonly EarningsLegAt[], spot: number | null): EarningsPosition["nearest"] {
  if (spot === null || spot <= 0) return null;
  const each = legs
    .filter((l) => l.action === "sell")
    .map((l) => {
      const above = l.strike > spot;
      if (!CREDIT.has(strategy)) return { kind: "middle" as const, awayPct: (Math.abs(l.strike - spot) / spot) * 100, above };
      return { kind: l.kind, awayPct: ((l.kind === "call" ? l.strike - spot : spot - l.strike) / spot) * 100, above };
    });
  return each.sort((a, b) => a.awayPct - b.awayPct)[0] ?? null;
}

/** The session the holding limit closes a trade on; null where it has none or the calendar is unread. */
function capDay(t: { entered: string | null; sessionCap: number | null }, cal: Calendar): string | null {
  if (t.entered === null || t.sessionCap === null || !cal.available) return null;
  let day = t.entered;
  for (let i = 0; i < t.sessionCap; i += 1) day = nextSession(day, cal);
  return day;
}

const exitsAt = (strategy: string, settings: Json): string => {
  const v = policyOf(strategy, settings, "exec_window_start");
  return isClock(v) ? v : EARNINGS_RULES.exits;
};
const setTime = (v: unknown, fallback: string): string => (isClock(v) ? v : fallback);
const closeAt = (day: string, cal: Calendar) => (cal.earlyCloses.includes(day) ? "13:00" : "16:00");

type Dated = Pick<EarningsPosition, "strategy" | "entered" | "sessionCap" | "expiration">;

/** Whether the holding limit closes a trade before its expiration day's own rules can: that day counts, since
 *  the limit acts when exits start. */
const cappedFirst = (t: Dated, cal: Calendar): boolean => {
  const day = capDay(t, cal);
  return day !== null && t.expiration !== null && day <= t.expiration;
};

/** The closes only the clock makes, each at its own time. A trade that expires before its holding limit has no
 *  day for the limit; one the limit closes first has no expiry and no pin window. */
export function endsOf(t: Dated, settings: Json, cal: Calendar): EarningsPositionDetail["ends"] {
  const day = capDay(t, cal);
  const x = cappedFirst(t, cal) ? null : t.expiration;
  const dollars = num(policyOf(t.strategy, settings, "pin_guard_dollars")) ?? EARNINGS_RULES.pinDollars;
  const window = num(policyOf(t.strategy, settings, "pin_guard_window_minutes")) ?? EARNINGS_RULES.pinWindow;
  return {
    sessions: t.sessionCap === null ? null : { cap: t.sessionCap, day: day !== null && x !== null && day > x ? null : day },
    pin: x === null ? null : { day: x, time: clockOf(minutes(closeAt(x, cal)) - window), dollars },
    expiry: x === null ? null : { day: x, time: expiryCloseOn(x, settings, cal, t.strategy) },
  };
}

function calendarOf(
  trades: readonly EarningsPosition[],
  lastPass: ReadonlyMap<string, string | null>,
  settings: Json,
  cal: Calendar,
  now: { today: string; time: string },
): EarningsDatedEnd[] {
  // The wait starts over each session, and nothing is checked after management ends.
  const lastCheck = clockOf(minutes(closeAt(now.today, cal)) - EARNINGS_RULES.managementTail);
  const out = new Map<string, EarningsDatedEnd>();
  const add = (t: EarningsPosition, kind: EarningsDatedEnd["kind"], day: string, time: string) => {
    const key = `${day}|${time}|${kind}`;
    const got = out.get(key) ?? { day, time, kind, trades: [] };
    got.trades.push({ orderId: t.orderId, symbol: t.symbol, strategy: t.strategy });
    out.set(key, got);
  };
  for (const t of trades) {
    const e = endsOf(t, settings, cal);
    const w = t.loop.waited;
    const pass = lastPass.get(t.orderId) ?? null;
    if (w !== null && pass !== null) {
      const at = etParts(Date.parse(pass) + Math.max(0, w.of - w.minutes) * 60_000);
      if (at.date === now.today && at.time >= now.time && at.time < lastCheck) add(t, "patience", at.date, at.time);
    }
    const capped = e.sessions?.day ?? null;
    if (capped !== null) add(t, "sessions", capped, exitsAt(t.strategy, settings));
    if (e.pin !== null && t.legs.some((l) => l.action === "sell")) add(t, "pin", e.pin.day, e.pin.time);
    if (e.expiry !== null) add(t, "expiry", e.expiry.day, e.expiry.time);
  }
  return [...out.values()].sort((a, b) => a.day.localeCompare(b.day) || a.time.localeCompare(b.time));
}

function riskRows(trades: readonly EarningsPosition[], key: (t: EarningsPosition) => string): EarningsRiskRow[] {
  return [...new Set(trades.map(key))].map((k) => {
    const mine = trades.filter((t) => key(t) === k);
    return { key: k, trades: mine.length, atRisk: whole(mine, (t) => t.maxLoss), net: whole(mine, (t) => t.net) };
  });
}

/** Whether a price since entry has switched the breakeven copy's rule on: half its target, at a price it
 *  could act on (`exit_arm.trail_state`, over `exit_arm.executable` marks). */
export function breakevenArmed(
  marks: ReadonlyArray<{ session: string; time: string; gross: number }>,
  entered: string,
  target: number | null,
  from: string,
): boolean | null {
  return target === null ? null : marks.some((m) => m.session !== entered && m.time >= from && m.gross >= target / 2);
}

export interface EarningsPositionsQuery {
  symbol: string | null;
  strategy: string | null;
}

export function readEarningsPositions(
  config: ConsoleConfig,
  q: EarningsPositionsQuery,
  cal: Calendar,
  nowMs: number = Date.now(),
): EarningsPositions {
  const dbPath = path.join(config.paths.earningsDir, "paper_trades.db");
  const { date: today, time } = etParts(nowMs);
  const settings = readSettings(config);
  const { pooled, isApart } = poolOf(config);
  const live = readEarningsLive(config, "paper");
  const named = (t: { symbol: string; strategy: string }) =>
    (q.symbol === null || t.symbol === q.symbol) && (q.strategy === null || t.strategy === q.strategy);
  const all = live.positions.filter((p) => pooled(p.arm) || isApart(p.arm));
  const here = all.filter(named);
  const mine = here.filter((p) => pooled(p.arm));
  const twins = here.filter((p) => isApart(p.arm));
  const rows = readTrades(dbPath, "paper", null);
  const eventKey = (symbol: string, openedAt: string | null) => `${symbol}|${sessionDate(openedAt) ?? ""}`;

  const read = withReadOnlyDb<{ trades: EarningsPosition[]; events: EarningsHeldEvent[]; copies: EarningsCopy[] }>(
    dbPath,
    { trades: [], events: [], copies: [] },
    (db) => {
      const extras = here.length === 0 ? NO_EXTRAS : readExtras(db, new Set(here.map((p) => p.orderId)));
      const legsFor = legsReader(db);
      const waitFor = waitReader(db, settings);
      const spot = new Map(here.map((p) => [p.orderId, p.mark?.spot ?? null]));
      const trades = mine.map((p): EarningsPosition => {
        const held = heldTrade(p, extras, settings, today, cal);
        const legs = legsFor(p.orderId).map(({ mid: _, ...l }) => l);
        return {
          ...held,
          gross: held.entryCash === null || held.closeNow === null ? null : r2(held.entryCash + held.closeNow),
          entryFees: held.entryCost === null ? null : r2(held.entryCost - (held.entrySlippage ?? 0)),
          legs,
          nearest: nearestOf(p.strategy, legs, spot.get(p.orderId) ?? null),
          loop: saysOf(p.lastEvent, waitFor(p)),
        };
      });
      const entryOf = entryReader(db, extras);
      const events = [...new Set(mine.map((p) => eventKey(p.symbol, p.openedAt)))].map((key): EarningsHeldEvent => {
        const [symbol, entered] = key.split("|") as [string, string];
        const own = trades.filter((t) => `${t.symbol}|${t.entered ?? ""}` === key);
        const newest = mine
          .filter((p) => eventKey(p.symbol, p.openedAt) === key && p.mark?.spot != null)
          .sort((a, b) => (b.mark!.markedAt ?? "").localeCompare(a.mark!.markedAt ?? ""))[0];
        const { before, expectedPct } = entryOf(symbol, entered, own);
        const now = newest?.mark?.spot ?? null;
        const span = [
          ...own.flatMap((t) => t.legs.map((l) => l.strike)),
          ...[before, now].filter((v) => v !== null),
          ...(before === null || expectedPct === null ? [] : [before * (1 - expectedPct / 100), before * (1 + expectedPct / 100)]),
        ];
        const [lo, hi] = [Math.min(...span), Math.max(...span)];
        return {
          symbol,
          entered: entered === "" ? null : entered,
          priceEntry: before,
          priceNow: now,
          movedPct: before === null || now === null ? null : (now / before - 1) * 100,
          expectedPct,
          scale: span.length < 2 || hi <= lo ? null : { lo: lo - (hi - lo) * 0.05, hi: hi + (hi - lo) * 0.05 },
          trades: own,
        };
      });
      const marks = marksReader(db);
      const copies = twins.map((p): EarningsCopy => {
        const t = heldTrade(p, extras, settings, today, cal);
        const original = rows.find(
          (r) => pooled(r.arm) && r.strategy === p.strategy && eventKey(r.symbol, r.openedAt) === eventKey(p.symbol, p.openedAt),
        );
        const open = trades.find((x) => x.orderId === original?.orderId);
        return {
          orderId: p.orderId,
          arm: p.arm!,
          symbol: p.symbol,
          strategy: p.strategy,
          loop: saysOf(p.lastEvent, waitFor(p)),
          entered: t.entered,
          sessionsHeld: t.sessionsHeld,
          sessionCap: t.sessionCap,
          markedAt: t.markedAt,
          armed:
            /^exit:protect-breakeven:/.test(p.arm!) && t.entered !== null
              ? breakevenArmed(marks(p.orderId), t.entered, t.target, exitsAt(p.strategy, settings))
              : null,
          net: t.net,
          original: original === undefined ? null : { net: open?.net ?? original.net, closedAt: original.closedAt },
        };
      });
      return { trades, events, copies };
    },
  );

  const { trades } = read;
  const lastPass = new Map(mine.map((p) => [p.orderId, p.lastEvent?.occurredAt ?? null]));
  const calendar = calendarOf(trades, lastPass, settings, cal, { today, time });
  const held = heldOf(trades, settings, cal, live.loop?.ranAt ?? null);
  const dated = calendar.find((e) => e.kind !== "patience" && e.kind !== "pin");
  const byRisk = (a: EarningsRiskRow, b: EarningsRiskRow) => (b.atRisk ?? 0) - (a.atRisk ?? 0) || a.key.localeCompare(b.key);
  const byName = riskRows(trades, (t) => t.symbol).sort(byRisk);
  const rank = new Map(byName.map((r, i) => [r.key, i]));
  const waiting = (e: EarningsHeldEvent) => Number(e.trades.some((t) => t.loop.state === "held"));
  const tradingDay = cal.available ? isSession(today, cal) : null;
  const halfDay = cal.earlyCloses.includes(today);
  const scan = isClock(settings["entry_scan_at"]) ? settings["entry_scan_at"] : EARNINGS_RULES.scan;
  return {
    today,
    tradingDay,
    halfDay,
    options: { names: [...new Set(all.map((p) => p.symbol))].sort(), strategies: [...new Set(all.map((p) => p.strategy))].sort() },
    held: {
      ...held,
      gross: whole(trades, (t) => t.gross),
      blocked: trades.filter((t) => t.loop.state === "held").length,
      firstEnd: dated === undefined ? null : { day: dated.day, time: dated.time },
    },
    byName,
    byExpiry: riskRows(trades, (t) => t.expiration ?? "")
      .map((r) => {
        const own = trades.filter((t) => (t.expiration ?? "") === r.key);
        return { ...r, capped: own.every((t) => cappedFirst(t, cal)) };
      })
      .sort((a, b) => a.key.localeCompare(b.key)),
    // A report with an exit waiting comes first, then the most at risk.
    events: read.events.sort(
      (a, b) => waiting(b) - waiting(a) || rank.get(a.symbol)! - rank.get(b.symbol)! || (a.entered ?? "").localeCompare(b.entered ?? ""),
    ),
    calendar,
    copies: read.copies.sort((a, b) => a.arm.localeCompare(b.arm) || a.symbol.localeCompare(b.symbol)),
    idle:
      trades.length > 0
        ? null
        : idleOf(
            rows.filter((t) => pooled(t.arm) && named(t)),
            today,
            time,
            scan,
            cal,
          ),
    clock: {
      now: time,
      exits: setTime(obj(settings["management"])["exec_window_start"], EARNINGS_RULES.exits),
      expiryClose: expiryCloseOn(today, settings, cal),
      scan: halfDay ? null : scan,
      lastEntry: halfDay ? null : setTime(settings["entry_window_end"], EARNINGS_RULES.lastEntry),
      close: closeAt(today, cal),
    },
  };
}

function idleOf(rows: EarningsTradeRow[], today: string, time: string, scan: string, cal: Calendar): EarningsPositions["idle"] {
  const closed = rows.filter(isSettledClose).sort((a, b) => b.closedAt.localeCompare(a.closedAt) || a.orderId.localeCompare(b.orderId));
  const day = sessionDate(closed[0]?.closedAt ?? null);
  // Nothing is entered on a half day.
  const enters = (d: string) => isSession(d, cal) && !cal.earlyCloses.includes(d);
  let next = today;
  if (!enters(next) || time > scan)
    do next = nextSession(next, cal);
    while (!enters(next));
  return {
    day,
    rows: closed.filter((t) => sessionDate(t.closedAt) === day).slice(0, LAST),
    nextEntry: cal.available ? next : null,
  };
}

interface Mark {
  session: string;
  time: string;
  spot: number | null;
  gross: number;
}

function marksReader(db: DatabaseHandle): (orderId: string) => Mark[] {
  if (!hasTable(db, "position_marks")) return () => [];
  const q = db.prepare<[string], Json>(
    `SELECT marked_at, session_date, spot, unrealized_pnl FROM position_marks
      WHERE order_id = ? AND usable = 1 AND unrealized_pnl IS NOT NULL ORDER BY marked_at`,
  );
  return (orderId) =>
    q.all(orderId).map((m) => ({
      session: String(m["session_date"]),
      time: etParts(num(m["marked_at"])! * 1000).time,
      spot: num(m["spot"]),
      gross: r2(num(m["unrealized_pnl"])!),
    }));
}

export function readEarningsPosition(
  config: ConsoleConfig,
  orderId: string,
  cal: Calendar,
  nowMs: number = Date.now(),
): EarningsPositionDetail | null {
  const dbPath = path.join(config.paths.earningsDir, "paper_trades.db");
  const p = readEarningsLive(config, "paper").positions.find((x) => x.orderId === orderId);
  if (p === undefined) return null;
  const { date: today, time } = etParts(nowMs);
  const settings = readSettings(config);
  return withReadOnlyDb<EarningsPositionDetail | null>(dbPath, null, (db) => {
    const extras = readExtras(db, new Set([orderId]));
    const t = heldTrade(p, extras, settings, today, cal);
    const cost = t.entryCost;
    const marks = cost === null ? [] : marksReader(db)(orderId);
    const netOf = (gross: number) => r2(gross - cost!);
    const point = (m: Mark | undefined) => (m === undefined ? null : { day: m.session, time: m.time, net: netOf(m.gross) });
    const sorted = [...marks].sort((a, b) => a.gross - b.gross);
    const legs = legsReader(db)(orderId).map(({ mid, ...l }) => ({
      ...l,
      cash: mid === null ? null : r2((l.action === "sell" ? 1 : -1) * l.contracts * mid * 100),
    }));
    const paid = legs.length === 0 ? null : whole(legs, (l) => l.cash);
    const sessions: EarningsPositionDetail["sessions"] = [];
    if (t.entered !== null) for (let d = t.entered; d <= today; d = nextSession(d, cal)) sessions.push({ day: d, close: closeAt(d, cal) });
    const first = t.entered === null || !cal.available ? null : nextSession(t.entered, cal);
    const from = exitsAt(p.strategy, settings);
    const after = (limit: number | null) => (limit === null || cost === null ? null : r2(limit - cost));
    return {
      orderId,
      sessions,
      enteredAt: p.openedAt === null ? null : etParts(Date.parse(p.openedAt)).time,
      priceEntry: t.entered === null ? null : entryReader(db, extras)(p.symbol, t.entered, [p]).before,
      path: thin(marks, POINTS).map((m) => ({ day: m.session, time: m.time, spot: m.spot, net: netOf(m.gross) })),
      best: point(sorted.at(-1)),
      worst: point(sorted[0]),
      target: after(t.target),
      stop: after(t.stop),
      start: cost === null ? null : r2(-cost),
      sold: [
        ...new Map(
          legs.filter((l) => l.action === "sell").map((l) => [`${l.kind}${l.strike}`, { kind: l.kind, strike: l.strike }]),
        ).values(),
      ],
      legs,
      difference: paid === null || t.entryCash === null ? null : r2(t.entryCash - paid),
      firstCheck:
        first === null || !closesFirstMorning(p.strategy, settings)
          ? null
          : {
              day: first,
              time: from,
              state:
                today < first || (today === first && time < from)
                  ? "ahead"
                  : today === first && firstCheckOwed(db, orderId, today, from)
                    ? "owed"
                    : "done",
            },
      ends: endsOf(t, settings, cal),
      assignment: policyOf(p.strategy, settings, "assignment_guard") !== false,
      log: readLog(db, orderId, waitLimit(p.strategy, settings)),
    };
  });
}

// Events that decided nothing (`management._NOT_A_CHECK`).
const NOT_A_CHECK = ["unpriceable", "unknown_strategy", "entry_session"];
/** Whether a trade is still owed its first check of the day: no pass since exits started could act
 *  (`management.first_check_pending`). */
export const checkOwed = (events: ReadonlyArray<{ time: string; gate: string | null; reason: string | null }>, from: string): boolean =>
  !events.some((e) => e.time >= from && e.gate === null && !NOT_A_CHECK.includes(e.reason ?? ""));

function firstCheckOwed(db: DatabaseHandle, orderId: string, day: string, from: string): boolean {
  if (!hasTable(db, "management_events")) return true;
  const rows = db
    .prepare<[string, string], Json>("SELECT occurred_at, gate, reason FROM management_events WHERE order_id = ? AND session_date = ?")
    .all(orderId, day);
  return checkOwed(
    rows.map((e) => ({ time: etParts(num(e["occurred_at"])! * 1000).time, gate: str(e["gate"]), reason: str(e["reason"]) })),
    from,
  );
}

const waitLimit = (strategy: string, settings: Json) =>
  num(policyOf(strategy, settings, "spread_gate_patience_minutes")) ?? EARNINGS_RULES.spreadPatience;

/** The loop's passes over a trade as stretches of one decision, each at the time it began, newest first. The
 *  minutes held are counted to the stretch's own last pass. */
function readLog(db: DatabaseHandle, orderId: string, of: number): EarningsPositionDetail["log"] {
  if (!hasTable(db, "management_events")) return [];
  const rows = db
    .prepare<[string], Json>(
      "SELECT occurred_at, session_date, action, reason, executed, gate FROM management_events WHERE order_id = ? ORDER BY occurred_at",
    )
    .all(orderId);
  const out: Array<EarningsPositionDetail["log"][number] & { key: string }> = [];
  let held = { day: "", from: 0 };
  for (const r of rows) {
    const at = num(r["occurred_at"])!;
    const day = String(r["session_date"]);
    const e: Raw = { action: String(r["action"]), reason: String(r["reason"]), gate: str(r["gate"]), executed: num(r["executed"]) === 1 };
    if (e.gate === "spread_too_wide" && held.day !== day) held = { day, from: at };
    const waited = held.day === day ? { minutes: Math.floor((at - held.from) / 60), of } : null;
    const loop = saysOf(e, waited);
    const key = `${day}|${loop.state}|${loop.state === "holding" ? "" : e.reason}|${e.gate ?? ""}`;
    const last = out.at(-1);
    if (last?.key === key) last.loop = loop;
    else out.push({ key, day, time: etParts(at * 1000).time, loop });
  }
  return out
    .slice(-LOG)
    .reverse()
    .map(({ key: _, ...l }) => l);
}
