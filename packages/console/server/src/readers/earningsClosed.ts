/**
 * Earnings' history tab (`GET /api/earnings/closed`) and one trade opened up (`GET /api/earnings/trade/:id`).
 * The money is `readTrades`' own rows and the pooled rule is `poolOf`'s, so the same trades read the same
 * here as on the today tab.
 */
import path from "node:path";
import {
  earningsSetApartGroup,
  type EarningsClosed,
  type EarningsClosedReport,
  type EarningsReportSort,
  type EarningsTally,
  type EarningsTradeDetail,
  type EarningsFilledLeg,
  type EarningsTradeRef,
  type EarningsTradeRow,
} from "@console/shared";
import type { ConsoleConfig } from "../config.js";
import { isoStamp, sessionDate } from "../services/report.js";
import { readVerdict } from "../services/verdictBridge.js";
import { hasColumn, num, str, withReadOnlyDb, type DatabaseHandle } from "./db.js";
import { inRange, type DateRange } from "./dateRange.js";
import { eraSince, isSettledClose, readTrades } from "./earnings.js";
import {
  EARNINGS_RULES,
  NO_EXTRAS,
  etParts,
  exitLimits,
  hasTable,
  moveReader,
  obj,
  parsed,
  poolOf,
  r2,
  readExtras,
  readSettings,
  reportTime,
  sessionsBetween,
  sum,
  windowMoney,
  type Calendar,
  type Json,
  type ReportMove,
} from "./earningsCommon.js";

/** The reasons the card names; the rest are one line. */
const ENDINGS = 5;
/** Reports a page. */
const PAGE = 8;
const MAX_PAGE = 50;
/** Points a price path is drawn from. */
const POINTS = 240;

type Closed = EarningsTradeRow & { closedAt: string; gross: number; net: number };

export interface EarningsClosedQuery {
  era: string | null;
  range: DateRange;
  strategy: string | null;
  symbol: string | null;
  /** A stored reason; "" is a trade that recorded none. */
  reason: string | null;
  sort: EarningsReportSort;
  offset: number;
  limit?: number | undefined;
  /** An order whose page to give, whatever `offset` says. */
  at: string | null;
}

const tally = (rows: ReadonlyArray<{ net: number }>): EarningsTally => ({ trades: rows.length, net: sum(rows, (t) => t.net) });

function groupBy<T>(rows: readonly T[], key: (t: T) => string): Map<string, T[]> {
  const out = new Map<string, T[]>();
  for (const r of rows) {
    const k = key(r);
    const got = out.get(k);
    if (got === undefined) out.set(k, [r]);
    else got.push(r);
  }
  return out;
}

/** A report is a name and the session its trades were entered; a trade with no entry stamp has no session. */
const eventOf = (t: EarningsTradeRow) => `${t.symbol}|${sessionDate(t.openedAt) ?? ""}`;

const refOf = (t: Closed | undefined): EarningsTradeRef | null =>
  t === undefined ? null : { orderId: t.orderId, symbol: t.symbol, strategy: t.strategy, closedOn: sessionDate(t.closedAt)!, net: t.net };

/** When each name's report was due, by name and the day it was screened. A time the scan had to assume is not one. */
function readTimes(db: DatabaseHandle): Map<string, string> {
  if (!hasTable(db, "entry_reviews")) return new Map();
  const known = hasColumn(db, "entry_reviews", "timing_assumed") ? "CASE WHEN timing_assumed = 1 THEN NULL ELSE timing END" : "timing";
  return new Map(
    db
      .prepare<[], Json>(`SELECT symbol, scan_date, MAX(${known}) AS timing FROM entry_reviews GROUP BY symbol, scan_date`)
      .all()
      .map((r) => [`${String(r["symbol"])}|${String(r["scan_date"])}`, str(r["timing"]) ?? ""]),
  );
}

interface Event {
  key: string;
  rows: Array<Closed & { apart: boolean }>;
  own: EarningsTally;
}

const ORDER: Record<EarningsReportSort, (a: Event, b: Event) => number> = {
  newest: (a, b) => entry(b).localeCompare(entry(a)) || a.key.localeCompare(b.key),
  oldest: (a, b) => entry(a).localeCompare(entry(b)) || a.key.localeCompare(b.key),
  best: (a, b) => rank(b, -1) - rank(a, -1) || a.key.localeCompare(b.key),
  worst: (a, b) => rank(a, 1) - rank(b, 1) || a.key.localeCompare(b.key),
};
const entry = (e: Event) => e.key.split("|")[1]!;
/** A report with only set-apart trades has no net of its own, so it sorts last either way. */
const rank = (e: Event, last: 1 | -1) => (e.own.trades === 0 ? last * Number.MAX_VALUE : e.own.net);

export async function readEarningsClosed(
  config: ConsoleConfig,
  q: EarningsClosedQuery,
  cal: Calendar,
  nowMs: number = Date.now(),
): Promise<EarningsClosed> {
  const dbPath = path.join(config.paths.earningsDir, "paper_trades.db");
  const today = etParts(nowMs).date;
  const since = eraSince(config, q.era);
  const { pooled, isApart } = poolOf(config);
  // Null where the module's rules could not be asked: that is not the same as none flagged.
  const { verdict } = await readVerdict(null, false);
  const flags = verdict === null ? null : new Map(verdict.flagged.map((f) => [f.order_id, f.rule]));

  const all = readTrades(dbPath, "paper", since).filter((t) => pooled(t.arm) || isApart(t.arm));
  const inScope = all.filter((t): t is Closed => isSettledClose(t) && inRange(t.closedAt, q.range));
  const named = (t: EarningsTradeRow) => (q.strategy === null || t.strategy === q.strategy) && (q.symbol === null || t.symbol === q.symbol);
  const here = inScope
    .filter((t) => named(t) && (q.reason === null || (t.exitReason ?? "") === q.reason))
    .map((t) => ({ ...t, flag: flags?.get(t.orderId) ?? null }));
  const own = here.filter((t) => pooled(t.arm));
  const apart = here.filter((t) => isApart(t.arm));

  const byNet = [...own].sort((a, b) => b.net - a.net || a.orderId.localeCompare(b.orderId));
  const reasons = [...groupBy(own, (t) => t.exitReason ?? "").entries()]
    .map(([reason, rows]) => ({ reason: reason === "" ? null : reason, ...tally(rows), rows }))
    .sort((a, b) => b.trades - a.trades || (a.reason ?? "").localeCompare(b.reason ?? ""));
  // One reason more than fits is shown rather than called "1 other".
  const shown = reasons.length <= ENDINGS + 1 ? reasons.length : ENDINGS;
  const rest = reasons.slice(shown);
  const days = [...groupBy(own, (t) => sessionDate(t.closedAt)!).entries()]
    .map(([day, rows]) => ({ day, ...tally(rows) }))
    .sort((a, b) => a.day.localeCompare(b.day));
  const arms = [...groupBy(apart, (t) => t.arm!).entries()]
    .map(([arm, rows]) => ({ arm, group: earningsSetApartGroup(arm)!, ...tally(rows) }))
    .sort((a, b) => a.arm.localeCompare(b.arm));
  const trials = arms.filter((a) => a.group === "advised");

  const events: Event[] = [...groupBy(here, eventOf).entries()]
    .map(([key, rows]) => ({
      key,
      // The strategies' trades first, each in the order they closed.
      rows: rows
        .map((t) => ({ ...t, apart: isApart(t.arm) }))
        .sort((a, b) => Number(a.apart) - Number(b.apart) || a.closedAt.localeCompare(b.closedAt) || a.orderId.localeCompare(b.orderId)),
      own: tally(rows.filter((t) => pooled(t.arm))),
    }))
    .sort(ORDER[q.sort]);
  const limit = Math.max(1, Math.min(MAX_PAGE, q.limit ?? PAGE));
  const asked = q.at === null ? -1 : events.findIndex((e) => e.rows.some((t) => t.orderId === q.at));
  const from = asked >= 0 ? asked : Math.min(Math.max(0, q.offset), Math.max(0, events.length - 1));
  const offset = Math.floor(from / limit) * limit;
  const page = events.slice(offset, offset + limit);

  const byEvent = groupBy(all, eventOf);
  // The strategies' own trades say what a report did, as on the today tab; its copies only where it has none.
  const rowsOf = (key: string) => {
    const every = byEvent.get(key) ?? [];
    const mine = every.filter((t) => pooled(t.arm));
    return mine.length > 0 ? mine : every;
  };
  const ids = new Set(page.flatMap((e) => rowsOf(e.key).map((t) => t.orderId)));
  const read = withReadOnlyDb<{ moves: Map<string, ReportMove | null>; times: Map<string, string> }>(
    dbPath,
    { moves: new Map(), times: new Map() },
    (db) => {
      const moveOf = moveReader(db, readExtras(db, ids), cal, today);
      return {
        times: readTimes(db),
        moves: new Map(
          page.map((e) => {
            const [symbol, entered] = e.key.split("|") as [string, string];
            return [e.key, entered === "" ? null : moveOf(symbol, entered, rowsOf(e.key))];
          }),
        ),
      };
    },
  );

  return {
    today,
    since,
    options: {
      strategies: [...new Set(inScope.map((t) => t.strategy))].sort(),
      symbols: [...new Set(inScope.map((t) => t.symbol))].sort(),
      reasons: [...new Set(inScope.map((t) => t.exitReason ?? ""))].sort(),
    },
    money: windowMoney(own, NO_EXTRAS.atRisk),
    perTrade: own.length === 0 ? null : r2(sum(own, (t) => t.net) / own.length),
    best: refOf(byNet[0]),
    worst: refOf(byNet.at(-1)),
    flagged: flags === null ? null : tally(own.filter((t) => t.flag !== null)),
    retired: EARNINGS_RULES.retired.filter((s) => own.some((t) => t.strategy === s)),
    endings: reasons.slice(0, shown).map(({ rows: _, ...r }) => r),
    otherEndings: rest.length === 0 ? null : { reasons: rest.length, ...tally(rest.flatMap((r) => r.rows)) },
    days,
    bestDay: days.length === 0 ? null : Math.max(...days.map((d) => d.net)),
    worstDay: days.length === 0 ? null : Math.min(...days.map((d) => d.net)),
    apart: arms,
    trials: { arms: trials.length, trades: trials.reduce((n, a) => n + a.trades, 0), net: sum(trials, (a) => a.net) },
    reports: {
      rows: page.map((e): EarningsClosedReport => {
        const [symbol, entered] = e.key.split("|") as [string, string];
        const m = read.moves.get(e.key) ?? null;
        return {
          symbol,
          entered: entered === "" ? null : entered,
          when: reportTime(read.times.get(e.key) ?? null),
          expectedPct: m?.expectedPct ?? null,
          movedPct: m?.movedPct ?? null,
          trades: e.own.trades,
          net: e.own.trades === 0 ? null : e.own.net,
          open: (byEvent.get(e.key) ?? []).filter((t) => t.closedAt === null && pooled(t.arm) && named(t)).length,
          rows: e.rows,
        };
      }),
      total: events.length,
      offset,
      limit,
      sort: q.sort,
    },
  };
}

/** A leg from its OCC symbol: the root, yymmdd, C or P, and the strike in thousandths. */
export function legOf(raw: unknown, exits: Map<string, Json>): EarningsFilledLeg | null {
  const l = obj(raw);
  const symbol = String(l["symbol"] ?? "");
  const m = /(\d{2})(\d{2})(\d{2})([CP])(\d{8})$/.exec(symbol);
  if (m === null) return null;
  const mid = (bid: unknown, ask: unknown) => {
    const [b, a] = [num(bid), num(ask)];
    return b === null || a === null ? null : Math.round(((b + a) / 2) * 10_000) / 10_000;
  };
  const out = exits.get(symbol);
  return {
    action: /^sell/i.test(String(l["action"] ?? "")) ? "sell" : "buy",
    contracts: num(l["quantity"]) ?? 1,
    kind: m[4] === "C" ? "call" : "put",
    strike: Number(m[5]) / 1000,
    expiration: `20${m[1]}-${m[2]}-${m[3]}`,
    entryMid: mid(l["entry_bid"], l["entry_ask"]),
    exitMid: out === undefined ? null : mid(out["bid"], out["ask"]),
  };
}

type Point = EarningsTradeDetail["path"][number];

/** At most about `max` points: each stretch gives its lowest and highest, in the order they came, and the
 *  first and last points stay. */
export function thin<P extends { gross: number }>(points: readonly P[], max: number = POINTS): P[] {
  if (points.length <= max) return [...points];
  const size = Math.ceil((points.length / max) * 2);
  const keep = new Set([0, points.length - 1]);
  for (let i = 0; i < points.length; i += size) {
    let [lo, hi] = [i, i];
    for (let k = i; k < Math.min(points.length, i + size); k += 1) {
      if (points[k]!.gross < points[lo]!.gross) lo = k;
      if (points[k]!.gross > points[hi]!.gross) hi = k;
    }
    keep.add(lo).add(hi);
  }
  return [...keep].sort((a, b) => a - b).map((i) => points[i]!);
}

export function readEarningsTrade(
  config: ConsoleConfig,
  orderId: string,
  cal: Calendar,
  nowMs: number = Date.now(),
): EarningsTradeDetail | null {
  const dbPath = path.join(config.paths.earningsDir, "paper_trades.db");
  const trades = readTrades(dbPath, "paper", null);
  const t = trades.find((x) => x.orderId === orderId);
  if (t === undefined) return null;
  const today = etParts(nowMs).date;
  const settings = readSettings(config);
  const entered = sessionDate(t.openedAt);
  return withReadOnlyDb<EarningsTradeDetail | null>(dbPath, null, (db) => {
    const { pooled } = poolOf(config);
    const event = trades.filter((x) => eventOf(x) === eventOf(t));
    const mine = event.filter((x) => pooled(x.arm));
    const rows = mine.length > 0 ? mine : event;
    const extras = readExtras(db, new Set([orderId, ...rows.map((x) => x.orderId)]));
    const col = (name: string) => (hasColumn(db, "trades", name) ? name : "NULL");
    const raw = obj(
      db
        .prepare<[string], Json>(
          `SELECT legs_json, ${col("exit_legs_json")} AS exits, ${col("entry_iv")} AS iv0, ${col("exit_iv")} AS iv1
             FROM trades WHERE order_id = ?`,
        )
        .get(orderId),
    );
    const list = (v: unknown) => (Array.isArray(v) ? v : []);
    const exits = new Map(list(parsed(raw["exits"])).map((x) => [String(obj(x)["symbol"] ?? ""), obj(x)]));
    const points = hasTable(db, "position_marks")
      ? db
          .prepare<[string], Json>(
            `SELECT marked_at, session_date, unrealized_pnl FROM position_marks
              WHERE order_id = ? AND usable = 1 AND unrealized_pnl IS NOT NULL ORDER BY marked_at`,
          )
          .all(orderId)
          .map((m): Point => ({ at: isoStamp(m["marked_at"])!, session: String(m["session_date"]), gross: r2(num(m["unrealized_pnl"])!) }))
      : [];
    const gross = points.map((p) => p.gross);
    const trial = earningsSetApartGroup(t.arm ?? "") === "advised";
    const policy = { ...obj(settings["strategy_defaults"]), ...obj(obj(settings["strategies"])[t.strategy]) };
    const limits = trial
      ? { stop: null, target: null }
      : exitLimits(t.strategy, t.entryCash, t.quantity, extras.strikes.get(orderId) ?? [], policy);
    const until = t.closedAt === null ? today : sessionDate(t.closedAt);
    const m = entered === null ? null : moveReader(db, extras, cal, today)(t.symbol, entered, rows);
    const qty = t.quantity ?? 1;
    const pct = (v: unknown) => (num(v) === null ? null : num(v)! * 100);
    return {
      orderId,
      entered,
      entryPrice: t.entryCredit === null ? null : Math.abs(t.entryCredit),
      exitPrice: t.exitCash === null || qty <= 0 ? null : Math.round((Math.abs(t.exitCash) / 100 / qty) * 10_000) / 10_000,
      legs: list(parsed(raw["legs_json"]))
        .map((l) => legOf(l, exits))
        .filter((l): l is EarningsFilledLeg => l !== null),
      atMid: entered !== null && entered >= EARNINGS_RULES.midFrom,
      path: thin(points),
      high: gross.length === 0 ? null : Math.max(...gross),
      low: gross.length === 0 ? null : Math.min(...gross),
      sessionsHeld: entered === null || until === null || !cal.available ? null : sessionsBetween(entered, until, cal),
      ...limits,
      maxLoss: extras.atRisk.get(orderId) ?? null,
      expiration: t.expiration,
      contracts: t.quantity,
      move: m === null ? null : { before: m.before, after: m.after, expectedPct: m.expectedPct, movedPct: m.movedPct },
      ivEntry: pct(raw["iv0"]),
      ivExit: pct(raw["iv1"]),
    };
  });
}
