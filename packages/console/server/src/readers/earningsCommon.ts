/**
 * What earnings' own tabs share: which trades a pooled figure adds up, a set of trades' money, the
 * session calendar, and a report's expected and real move. One copy, so the same trades read the same on
 * every tab.
 *
 * `EARNINGS_RULES` and `exitLimits` MIRROR the module's defaults (`management.py`, `session_clock.py`,
 * `strat_test_harness.py`); `test/earnings-rules-mirror.test.ts` holds them together.
 */
import fs from "node:fs";
import path from "node:path";
import {
  EARNINGS_STRATEGY_PREFIX,
  earningsSetApartGroup,
  type EarningsReportTime,
  type EarningsTradeRow,
  type EarningsWindowMoney,
  type MarketHolidaysPayload,
} from "@console/shared";
import type { ConsoleConfig } from "../config.js";
import { registryArms } from "./armStatus.js";
import { hasColumn, num, str, type DatabaseHandle } from "./db.js";

export const EARNINGS_RULES = {
  holdDays: 3,
  overnight: ["iron_fly", "iron_condor", "directional_credit_spread", "broken_wing_butterfly"],
  exits: "09:40",
  expiryClose: "15:20",
  retired: ["atm_calendar", "double_calendar", "broken_wing_butterfly"],
  /** Trades entered from here on close, and are marked, at the middle price; older ones at the far side. */
  midFrom: "2026-10-26",
  /** Minutes wide quotes may hold a close, and the last hour's guard on a sold strike: how near, for how long. */
  spreadPatience: 30,
  pinDollars: 1,
  pinWindow: 60,
  /** The widest a leg may be quoted, as a share of its price, and the closes one check may take. */
  widestLeg: 0.35,
  perCheck: 3,
  /** Minutes before the close the loop stops checking. */
  managementTail: 20,
  scan: "15:35",
  lastEntry: "15:55",
  /** Minutes a half day closes early, and its expiry close with it. */
  halfDayShift: 180,
} as const;

export const CREDIT = new Set<string>(EARNINGS_RULES.overnight);

export const r2 = (v: number) => Math.round(v * 100) / 100;
export const sum = <T>(rows: readonly T[], f: (t: T) => number) => r2(rows.reduce((s, t) => s + f(t), 0));
/** The sum, or null where any row has none: a part is never shown as the whole. */
export const whole = <T>(rows: readonly T[], f: (t: T) => number | null): number | null =>
  rows.some((t) => f(t) === null) ? null : sum(rows, (t) => f(t)!);

export type Calendar = Pick<MarketHolidaysPayload, "available" | "holidays" | "earlyCloses">;
export type Json = Record<string, unknown>;
export const obj = (v: unknown): Json => (typeof v === "object" && v !== null && !Array.isArray(v) ? (v as Json) : {});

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

export const plusDays = (iso: string, n: number) => new Date(Date.parse(`${iso}T00:00:00Z`) + n * 86_400_000).toISOString().slice(0, 10);

export function isSession(day: string, cal: Calendar): boolean {
  const dow = new Date(`${day}T00:00:00Z`).getUTCDay();
  return dow !== 0 && dow !== 6 && !cal.holidays.includes(day);
}

export function nextSession(day: string, cal: Calendar): string {
  let d = plusDays(day, 1);
  while (!isSession(d, cal)) d = plusDays(d, 1);
  return d;
}

/** Sessions a trade opened on `from` has been held by `to` (`db_paper.session_span`): the step to the next
 *  session is spent once `from` is over, so a Friday entry reads 1 on the Saturday. */
export function sessionsBetween(from: string, to: string, cal: Calendar): number {
  let n = 0;
  for (let d = from; d < to; d = nextSession(d, cal)) n += 1;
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

/** A strategy's block laid over the shared defaults, as the module does (`scanner.merged_config`). */
export const strategySettings = (strategy: string, settings: Json): Json => ({
  ...obj(settings["strategy_defaults"]),
  ...obj(obj(settings["strategies"])[strategy]),
});

/** The sessions a strategy is held at most; null for one that runs to its expiration day. */
export const sessionCap = (strategy: string, settings: Json): number | null =>
  CREDIT.has(strategy)
    ? (num(obj(obj(settings["management"])[strategy])["hold_winners_max_days"]) ??
      num(obj(settings["management"])["hold_winners_max_days"]) ??
      EARNINGS_RULES.holdDays)
    : null;

/** Whether a strategy closes a loser on the first morning after entry (`management.POLICY_DEFAULTS`: on). */
export const closesFirstMorning = (strategy: string, settings: Json): boolean => {
  const all = obj(settings["management"]);
  const set = obj(all[strategy])["close_losers_first_morning"] ?? all["close_losers_first_morning"] ?? true;
  return (EARNINGS_RULES.overnight as readonly string[]).includes(strategy) && set !== false;
};

/** One of `management.policy_for`'s settings: the strategy's own, then the shared one, then the module's. */
export function policyOf(strategy: string, settings: Json, key: string): unknown {
  const all = obj(settings["management"]);
  return obj(all[strategy])[key] ?? all[key];
}

export function readSettings(config: ConsoleConfig): Json {
  try {
    return obj(JSON.parse(fs.readFileSync(path.join(config.paths.cherrypick, "config", "earnings.json"), "utf-8")));
  } catch {
    return {};
  }
}

export function windowMoney(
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
    costs: r2(gross - net),
    best: nets.length === 0 ? null : Math.max(...nets),
    worst: nets.length === 0 ? null : Math.min(...nets),
    atRisk: rows.length === 0 ? null : whole(rows, (t) => atRisk.get(t.orderId) ?? null),
  };
}

export interface Extras {
  atRisk: Map<string, number | null>;
  context: Map<string, Json>;
  strikes: Map<string, number[]>;
  entryCost: Map<string, number | null>;
  entrySlippage: Map<string, number | null>;
}

export const parsed = (v: unknown): unknown => {
  try {
    return JSON.parse(String(v ?? "null"));
  } catch {
    return null;
  }
};

export function readExtras(db: DatabaseHandle, ids: ReadonlySet<string>): Extras {
  const out: Extras = { atRisk: new Map(), context: new Map(), strikes: new Map(), entryCost: new Map(), entrySlippage: new Map() };
  const slip = hasColumn(db, "trades", "entry_slippage") ? "entry_slippage" : "NULL";
  const rows = db
    .prepare<[], Json>(`SELECT order_id, capital_at_risk, entry_cost, ${slip} AS entry_slippage, entry_context, legs_json FROM trades`)
    .all()
    .filter((r) => ids.has(String(r["order_id"])));
  for (const r of rows) {
    const id = String(r["order_id"]);
    out.atRisk.set(id, num(r["capital_at_risk"]));
    out.entryCost.set(id, num(r["entry_cost"]));
    out.entrySlippage.set(id, num(r["entry_slippage"]));
    out.context.set(id, obj(parsed(r["entry_context"])));
    const legs = parsed(r["legs_json"]);
    // The strike is the last eight digits of the OCC symbol, in thousandths.
    out.strikes.set(id, Array.isArray(legs) ? legs.map((l) => Number(String(obj(l)["symbol"] ?? "").slice(-8)) / 1000) : []);
  }
  return out;
}

/** What the scan reviewed for a name on a day: the price then, which is the one its expected move was a
 *  percentage of, and that move. */
export function readReviews(db: DatabaseHandle): Map<string, { price: number | null; expectedPct: number | null }> {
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

export const hasTable = (db: DatabaseHandle, name: string) =>
  db.prepare<[string], Json>("SELECT 1 FROM sqlite_master WHERE type='table' AND name = ?").get(name) !== undefined;

export const NO_EXTRAS: Extras = {
  atRisk: new Map(),
  context: new Map(),
  strikes: new Map(),
  entryCost: new Map(),
  entrySlippage: new Map(),
};

export function reportTime(timing: string | null): EarningsReportTime {
  const t = (timing ?? "").toLowerCase();
  return t.startsWith("after") ? "after" : t.startsWith("before") ? "before" : "unknown";
}

/** Which trades a pooled figure adds up: a strategy arm the registry holds, or an old row with no arm. The
 *  filtered and exit arms and the ended trials repeat trades already made, so they are set apart: a row of
 *  their own, never in a sum. */
export function poolOf(config: ConsoleConfig): { pooled: (arm: string | null) => boolean; isApart: (arm: string | null) => boolean } {
  const known = registryArms(config, "earnings");
  return {
    pooled: (arm) =>
      arm === null || arm === ""
        ? true
        : earningsSetApartGroup(arm) === null && (known === null ? arm.startsWith(EARNINGS_STRATEGY_PREFIX) : known.has(arm)),
    isApart: (arm) => arm !== null && earningsSetApartGroup(arm) !== null,
  };
}

export interface ReportMove {
  /** The session the report was read in: the one after the trades were entered. */
  session: string;
  before: number | null;
  after: number | null;
  expectedPct: number | null;
  movedPct: number | null;
}

/** A name's price when its trades were entered, which is the one the scan reviewed it at, and the move its
 *  options priced in, in percent either way. */
export function entryReader(
  db: DatabaseHandle,
  extras: Extras,
): (symbol: string, entered: string, rows: ReadonlyArray<{ orderId: string }>) => { before: number | null; expectedPct: number | null } {
  const reviews = readReviews(db);
  return (symbol, entered, rows) => {
    const review = reviews.get(`${symbol}|${entered}`);
    const saved = rows.map((r) => num((extras.context.get(r.orderId) ?? {})["expected_move_pct"])).find((v) => v !== null && v > 0);
    const share = saved ?? review?.expectedPct ?? null;
    return { before: review?.price ?? null, expectedPct: share === null || share <= 0 ? null : share * 100 };
  };
}

/**
 * How far a stock moved over its report, against what the options priced in. The price at entry is the one
 * the scan reviewed the name at; the price after is the first the loop saved in the next session, and a
 * session it saved none in reads n/r rather than a later day's price. Null while the session is not known
 * or has no price yet today.
 */
export function moveReader(
  db: DatabaseHandle,
  extras: Extras,
  cal: Calendar,
  today: string,
): (symbol: string, entered: string, rows: readonly EarningsTradeRow[]) => ReportMove | null {
  const first = hasTable(db, "position_marks")
    ? db.prepare<[string, string], Json>(
        `SELECT session_date, spot FROM position_marks
          WHERE order_id = ? AND session_date > ? AND spot IS NOT NULL ORDER BY marked_at LIMIT 1`,
      )
    : null;
  const entryOf = entryReader(db, extras);
  return (symbol, entered, rows) => {
    let found: { session: string; spot: number } | null = null;
    for (const r of rows) {
      const m = first?.get(r.orderId, entered);
      const spot = num(m?.["spot"]);
      const session = str(m?.["session_date"]);
      if (spot !== null && session !== null && (found === null || session < found.session)) found = { session, spot };
    }
    // Where the calendar is unread the next session is the next one with a saved price.
    const session = cal.available ? nextSession(entered, cal) : (found?.session ?? null);
    if (session === null || session > today) return null;
    const after = found !== null && found.session === session ? found.spot : null;
    // Before the day's first price the report has not been read yet.
    if (after === null && session === today) return null;
    const { before, expectedPct } = entryOf(symbol, entered, rows);
    return {
      session,
      before,
      after,
      expectedPct,
      movedPct: before === null || after === null ? null : (after / before - 1) * 100,
    };
  };
}
