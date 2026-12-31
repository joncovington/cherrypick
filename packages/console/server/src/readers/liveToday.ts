/**
 * The Live page's `today` tab (2026-10-15): every live loop's day on one payload -- flies, MEIC, bwb,
 * the ladder and earnings -- composed from the readers that already serve them. Nothing here is a new money rule:
 *
 * - **flies**: the arm record and halt flag are `services/liveLock`, the loop pill
 *   `readFliesLoopStatus`, today's positions and mark `fliesLive.ts`'s `positionsFor` /
 *   `markSeries`, the worst case `readFliesAnalytics` (each open position's floor after fees), and
 *   today's money the settled trade log (`readFliesTradeLog`, the flies trade standard's columns).
 * - **meic**: `readMeicLive` whole, today's money its own `totalsOf` over today's resolved rows.
 * - **bwb**: `readBwb` / `readBwbHistory` in live mode (the bwb trade standard), with
 *   `readers/liveBooks.ts`'s bwb read for the ledger's present / absent / failed status, since
 *   `readBwb` falls back silently.
 * - the orphan, hold and broker-health files beside each live ledger are `core.execution`'s three
 *   files in every loop, read by `meicLive.ts`'s readers.
 *
 * Three small mirrors are new, each a module's own status query (`live_loop.py`), named where it
 * sits: flies' and MEIC's `daily_loss_tripped`, and flies' `overdue_settlement`. bwb's breaker
 * input IS today's settled net (`db.settled_net_for_session`), so it is read off the composed
 * money rather than queried again. The breakers do not all sum the same figure: flies' and bwb's
 * are net, MEIC's sums `ic_trades.pnl`, which is GROSS (before fees) on that ledger, so its figure
 * says so (`figureKind`). That is the loop's rule, mirrored, not restated here.
 *
 * The suite line totals each loop's realised net for today: every live loop in every real account, and
 * never a paper pair's (`furtherLiveAccounts` leaves those out). All of them state it the same way --
 * resolved positions at the broker's fills, less trading fees and settlement, slippage never
 * charged again -- so those sum. Since 2026-11-07 the marks sum too (`suite.unrealised`): each
 * loop's is unrealised net of fees to date (a fly's `mark_pnl`, a BWB's unrealised net, MEIC's
 * condors at mid less their fees). The worst case stays each loop's own measure and is never
 * totalled. A loop whose ledger read failed makes either total n/r: a total missing one loop reads
 * as the whole suite's.
 *
 * The hand row (2026-11-03, `liveHand.ts`) is today's 0DTE trades placed by hand, read from
 * packages/manage's evaluation. It sits beside the loops, not among them, and its net is never in
 * the suite total.
 *
 * Read-only, files and SQLite only; nothing here touches an order or spawns a process.
 */
import fs from "node:fs";
import path from "node:path";
import type Database from "better-sqlite3";
import { sumIfAllRecorded } from "@console/shared";
import type {
  LadderLiveSummary,
  LadderLiveStatus,
  LiveAttentionItem,
  LiveDryRun,
  LiveLoopId,
  LiveMeicBrokerHealth,
  LiveMeicOpenRow,
  LiveMeicReadiness,
  LiveTodayArm,
  LiveTodayDecision,
  LadderLivePayload,
  LiveTodayLoop,
  LiveTodayMoney,
  LiveTodayOverdue,
  LiveTodayPair,
  LiveTodayPayload,
  LiveTodaySuite,
} from "@console/shared";
import type { ConsoleConfig } from "../config.js";
import { hasTable, num, readJson, readOnlyDb, str } from "./db.js";
import { NO_TRADE_LOG_QUERY, readFliesAnalytics, readFliesLoopStatus, readFliesTradeLog } from "./flies.js";
import { markSeries, positionsFor } from "./fliesLive.js";
import {
  DEFAULT_DISARM,
  etParts,
  meicLiveAccounts,
  meicLiveBlock,
  meicLiveDbPath,
  minutesOf,
  readBrokerHealth,
  readHeld,
  readMeicLive,
  readOrphans,
  totalsOf,
} from "./meicLive.js";
import { meicOpenMark } from "./meicMark.js";
import { readBwb, readBwbHistory } from "./bwb.js";
import { ladderLiveAccounts, ladderLiveBlock, ladderLiveDir, readLadderLive, redactAccounts } from "./ladderLive.js";
import { readLiveHandAll } from "./liveHand.js";
import { jobLoopState, meicLoopState } from "./meic.js";
import { LIVE_BOOKS } from "./liveBooks.js";
import { armStands, readLockStatus, readModuleGate } from "../services/liveLock.js";
import { isoStamp } from "../services/report.js";
import { MAX_PAGE } from "./paging.js";
import { moduleIds } from "./system.js";

/** One loop as its own reader builds it; `readLiveToday` adds the module switch and `retired`. */
type LoopRead = Omit<LiveTodayLoop, "moduleEnabled" | "retired">;

function round2(v: number): number {
  return Math.round(v * 100) / 100;
}

function liveBlock(doc: Record<string, unknown> | null): Record<string, unknown> {
  const live = doc?.["live"];
  return typeof live === "object" && live !== null && !Array.isArray(live) ? (live as Record<string, unknown>) : {};
}

/**
 * The session's arm that has ended, from the suite's arm journal (`core.live.arm_events`: one JSON
 * object a line, an `arm` row with `armed_for`, a `disarm` row with `record_date`). The arm record
 * is deleted at the disarm, so after it only the journal says the session was armed. ET times are
 * the rows' own (`at` is written with its offset). Null with no disarm for the session.
 */
export function endedArm(config: ConsoleConfig, module: string, session: string): LiveTodayArm["endedToday"] {
  let text: string;
  try {
    text = fs.readFileSync(path.join(config.paths.cherrypick, "data", "live", "arm_events.jsonl"), "utf-8");
  } catch {
    return null;
  }
  let armedAt: string | null = null;
  let ended: { endedAt: string; reason: string | null } | null = null;
  for (const line of text.split("\n")) {
    let row: Record<string, unknown>;
    try {
      row = JSON.parse(line) as Record<string, unknown>;
    } catch {
      continue;
    }
    if (row["module"] !== module) continue;
    const at = str(row["at"]);
    const hm = at !== null && at.length >= 16 ? at.slice(11, 16) : null;
    if (row["event"] === "arm" && row["armed_for"] === session && armedAt === null) armedAt = hm;
    if (row["event"] === "disarm" && row["record_date"] === session && hm !== null) ended = { endedAt: hm, reason: str(row["reason"]) };
  }
  return ended === null ? null : { armedAt, ...ended };
}

const INTENT = /^would place (buy|sell) (\S+) /;

/** The ladder's session beside its money: lots bought and sold, and each buy a dry-run loop would rest
 *  (the journal's `dry_run` rows, their terms as the module wrote them). */
export function ladderDayLines(
  journal: LadderLivePayload["journal"],
  session: string,
  bought: number,
  sold: number,
): { label: string; value: string }[] {
  const lines = [
    { label: "Bought", value: String(bought) },
    { label: "Sold", value: String(sold) },
  ];
  for (const r of journal) {
    if (r.tradeDate !== session || r.mode !== "dry_run") continue;
    const m = INTENT.exec(r.reason);
    if (m === null || m[1] !== "buy") continue;
    let d: Record<string, unknown> = {};
    try {
      d = JSON.parse(r.detail ?? "{}") as Record<string, unknown>;
    } catch {
      d = {};
    }
    const limit = num(d["limit"]);
    lines.push({
      label: "Would have rested",
      value: `buy ${String(num(d["shares"]) ?? "?")} ${m[2]!} at ${limit === null ? "?" : limit.toFixed(2)}`,
    });
  }
  return lines;
}

/** The arm record's own fields, measured against `session` / `minute` (the composer's clock, not the wall's). */
function armFrom(
  record: Record<string, unknown> | null,
  session: string,
  minute: number,
  live: Record<string, unknown>,
  liveEnabled: boolean | null,
  symbol: string | null,
): LiveTodayArm {
  const date = str(record?.["date"]);
  const disarmTime = str(live["disarm_time"]) ?? DEFAULT_DISARM;
  const disarmMin = minutesOf(disarmTime);
  return {
    armed: date === session,
    date,
    at: str(record?.["at"]),
    stale: date !== null && date !== session,
    disarmTime,
    pastDisarm: disarmMin !== null && minute >= disarmMin,
    liveEnabled,
    arm: str(live["arm"]),
    symbol,
  };
}

function heldCount(dir: string): number {
  const h = readHeld(dir);
  return h.unresolved.length + h.unrecorded.length;
}

function moneyOf(rows: Array<{ gross: number | null; fees: number | null; settlementFees: number | null }>, basis: string): LiveTodayMoney {
  let gross = 0;
  let fees = 0;
  let feesTrades = 0;
  let settlement = 0;
  let settlementTrades = 0;
  let netRecorded = 0;
  for (const r of rows) {
    gross += r.gross ?? 0;
    if (r.settlementFees !== null) {
      settlement += r.settlementFees;
      settlementTrades += 1;
    }
    // A row that never recorded its fees has no known net; it stays out of the recorded share, and
    // makes the day's fees and net n/r rather than charging it $0.
    if (r.fees !== null) {
      fees += r.fees;
      feesTrades += 1;
      netRecorded += (r.gross ?? 0) - r.fees - (r.settlementFees ?? 0);
    }
  }
  const all = feesTrades === rows.length;
  return {
    trades: rows.length,
    gross: round2(gross),
    fees: all ? round2(fees) : null,
    settlementFees: sumIfAllRecorded(round2(settlement), settlementTrades, rows.length),
    settlementRecorded: round2(settlement),
    settlementTrades,
    // gross − trading fees − settlement: the ledger's own `gross_pnl - fees`, since trading fees
    // are the fee total less the settlement recorded apart (and the whole total where it was not).
    net: all ? round2(gross - fees - settlement) : null,
    feesTrades,
    netRecorded: round2(netRecorded),
    basis,
  };
}

/**
 * Today by (arm, symbol): live results are read per arm and per symbol, never pooled, because a loop
 * may run a different arm from one day to the next and a figure over two arms describes neither.
 * `resolved` are the rows resolved today; `open` the positions holding risk now. A pair with only an
 * open position still appears (zero trades). Pairs sort the rows with no recorded arm first, then by arm and
 * symbol, so the order never depends on which row the ledger happened to return first.
 */
export function pairsOf(
  resolved: Array<{ arm: string | null; symbol: string; gross: number | null; fees: number | null; settlementFees: number | null }>,
  open: Array<{ arm: string | null; symbol: string }>,
  basis: string,
): LiveTodayPair[] {
  type Group = { arm: string | null; symbol: string; rows: typeof resolved; open: number };
  const groups = new Map<string, Group>();
  const slot = (arm: string | null, symbol: string): Group => {
    const key = `${arm ?? ""}\u0000${symbol}`;
    let g = groups.get(key);
    if (g === undefined) {
      g = { arm, symbol, rows: [], open: 0 };
      groups.set(key, g);
    }
    return g;
  };
  for (const r of resolved) slot(r.arm, r.symbol).rows.push(r);
  for (const r of open) slot(r.arm, r.symbol).open += 1;
  return [...groups.values()]
    .sort((a, b) => (a.arm ?? "").localeCompare(b.arm ?? "") || a.symbol.localeCompare(b.symbol))
    .map((g) => ({ arm: g.arm, symbol: g.symbol, open: g.open, today: moneyOf(g.rows, basis) }));
}

function breakerOf(
  limit: number | null,
  figure: number | null,
  basis: string,
  figureKind: "net" | "gross" = "net",
): LiveTodayLoop["breaker"] {
  if (!limit) return { limit: null, figure, figureKind, tripped: null, basis };
  return { limit, figure, figureKind, tripped: figure === null ? null : figure <= -Math.abs(limit), basis };
}

// --------------------------------------------------------------------------- flies
/** flies `live_loop.daily_loss_tripped`'s input: settled `pnl` for the day, every arm. */
function fliesBreakerFigure(db: Database.Database, session: string): number {
  const r = db
    .prepare<[string], { v: number | null }>(
      "SELECT COALESCE(SUM(pnl), 0) AS v FROM fly_positions WHERE trade_date = ? AND status = 'settled'",
    )
    .get(session);
  return Number(r?.v ?? 0);
}

/** flies `live_loop.overdue_settlement`: past sessions the live ledger still holds open. */
function fliesOverdue(db: Database.Database, session: string): LiveTodayOverdue[] {
  return db
    .prepare<[string], Record<string, unknown>>(
      "SELECT trade_date, COUNT(*) AS n, SUM(entry_fill_status = 'pending') AS pend FROM fly_positions " +
        "WHERE status = 'open' AND trade_date < ? GROUP BY trade_date ORDER BY trade_date",
    )
    .all(session)
    .map((r) => ({ session: str(r["trade_date"]) ?? "", positions: Number(r["n"] ?? 0), pendingEntries: Number(r["pend"] ?? 0) }));
}

function readFliesToday(config: ConsoleConfig, session: string, minute: number): LoopRead {
  const dbPath = path.join(config.paths.fliesDir, "live_trades.db");
  const dir = path.dirname(dbPath);
  const fliesCfg = readJson(config.paths.fliesConfig);
  const live = liveBlock(fliesCfg);
  // The record `services/liveLock` reads, measured against this payload's clock rather than the wall's.
  const record = readJson(path.join(config.paths.cherrypick, "state", "flies-live-arm.json"));
  const arm = armFrom(record, session, minute, live, readModuleGate(config, "flies").liveEnabled, str(live["symbol"]) ?? "SPX");

  const read = readOnlyDb(dbPath, (db) => {
    if (!hasTable(db, "fly_positions")) {
      return { positions: [], marks: { markPnl: [], openMargin: [], latest: null }, breaker: 0, overdue: [] as LiveTodayOverdue[] };
    }
    return {
      positions: positionsFor(db, session),
      marks: markSeries(db, session),
      breaker: fliesBreakerFigure(db, session),
      overdue: fliesOverdue(db, session),
    };
  });
  const loopStatus = readFliesLoopStatus(config, "live");
  const base = {
    loop: "flies" as const,
    to: "/live/flies",
    ledger: read.status,
    ledgerError: read.status === "failed" ? read.error : null,
    arm,
    loopState: { state: loopStatus.state, lastAt: loopStatus.lastIterationAt, ageSeconds: loopStatus.ageSeconds },
    workingBasis: "entry and completion orders working",
    worstCaseBasis: "each open fly's floor after fees, summed (the flies analytics' max possible loss)",
    orphans: (() => {
      const o = readOrphans(dir);
      return { at: o.at, count: o.orders.length };
    })(),
    held: heldCount(dir),
    brokerHealth: readBrokerHealth(dir),
  };
  const limit = num(live["daily_loss_halt_dollars"]);
  const breakerBasis = "settled pnl today, every arm (live_loop.daily_loss_tripped)";
  if (read.status !== "ok") {
    return {
      ...base,
      open: 0,
      working: 0,
      worstCase: null,
      pairs: [],
      entriesToday: 0,
      today: null,
      mark: null,
      breaker: breakerOf(limit, null, breakerBasis),
      overdue: [],
    };
  }
  const v = read.value;
  const positions = v.positions.filter((p) => p.status !== "cancelled");
  const pendingEntries = positions.filter((p) => p.entryFillStatus === "pending").length;
  const openNow =
    positions.filter((p) => p.status === "open" && p.entryFillStatus !== "pending").length +
    v.overdue.reduce((s, o) => s + o.positions - o.pendingEntries, 0);
  const working = positions.filter(
    (p) => p.status === "open" && (p.entryFillStatus === "pending" || p.completionFillStatus === "pending"),
  ).length;
  // The analytics' position count leaves voided and cancelled rows out (as `positionsFor` does
  // since 2026-10-21); less the entries still working, it is today's fills.
  const analytics = readFliesAnalytics(config, "live", { arm: null, date: session, symbol: null, era: "ALL" });
  const log = readFliesTradeLog(config, "live", {
    ...NO_TRADE_LOG_QUERY,
    era: "ALL",
    from: session,
    to: session,
    limit: MAX_PAGE,
  });
  const money = moneyOf(log.rows, "positions settled today, voided rows out (the flies trade log)");
  return {
    ...base,
    open: openNow,
    working,
    worstCase: round2(analytics.today.maxPossibleLoss),
    pairs: [],
    entriesToday: Math.max(0, analytics.today.positions - pendingEntries),
    // A day of more fills than one page holds cannot be summed off the page; say so rather than undercount.
    today: log.total > log.rows.length ? null : money,
    mark: {
      value: v.marks.latest?.total ?? null,
      at: v.marks.latest?.at ?? null,
      basis: "the loop's own mark at mid over today's positions (fly_live_marks), not a fill",
    },
    breaker: breakerOf(limit, round2(v.breaker), breakerBasis),
    overdue: v.overdue,
  };
}

// --------------------------------------------------------------------------- meic
// `meicLoopState` lives in meic.ts (2026-10-23), where the session page's loop chip reads it too;
// re-exported here for the callers that knew it from this file.
export { meicLoopState };

/** MEIC `live_loop.daily_loss_tripped`'s input: today's `pnl` over every status, open ICs included. */
function meicBreakerFigure(dbPath: string, session: string): number | null {
  const r = readOnlyDb(dbPath, (db) =>
    hasTable(db, "ic_trades")
      ? Number(
          db.prepare<[string], { v: number | null }>("SELECT COALESCE(SUM(pnl), 0) AS v FROM ic_trades WHERE trade_date = ?").get(session)
            ?.v ?? 0,
        )
      : null,
  );
  return r.status === "ok" ? r.value : null;
}

function readMeicToday(config: ConsoleConfig, now: Date, login: string | null = null): LoopRead {
  // One row per MEIC live account: `meic` (the main login), `meic.<login>` for another's.
  const extra = login && login !== "main" ? login : null;
  const p = readMeicLive(config, now, extra);
  const session = p.session;
  const meicCfg = readJson(path.join(config.paths.cherrypick, "config", "meic.json"));
  const live = extra ? (meicLiveBlock(meicCfg ?? {}, extra) ?? {}) : liveBlock(meicCfg);
  const dbPath = meicLiveDbPath(config, extra);
  const arm: LiveTodayArm = {
    armed: p.arm.armed,
    date: p.arm.date,
    at: p.arm.at,
    stale: p.arm.stale,
    disarmTime: p.arm.disarmTime,
    pastDisarm: p.arm.pastDisarm,
    liveEnabled: p.arm.liveEnabled,
    arm: str(live["arm"]),
    symbol: p.arm.symbol,
  };
  const todays = p.history.filter((r) => r.tradeDate === session);
  const t = totalsOf(todays);
  const today: LiveTodayMoney | null =
    p.ledger === "ok"
      ? {
          trades: t.trades,
          gross: t.gross,
          fees: t.fees,
          settlementFees: t.settlementFees,
          settlementRecorded: t.settlementRecorded,
          settlementTrades: t.settlementTrades,
          net: t.net,
          feesTrades: t.feesTrades,
          netRecorded: t.netRecorded,
          basis: "iron condors resolved today (stopped, expired, force-closed); an IC still open with one side stopped is not in it",
        }
      : null;
  const overdueBySession = new Map<string, LiveTodayOverdue>();
  for (const r of p.open.filter((o) => o.overdue)) {
    const o = overdueBySession.get(r.tradeDate) ?? { session: r.tradeDate, positions: 0, pendingEntries: 0 };
    if (r.working) o.pendingEntries += 1;
    else o.positions += 1;
    overdueBySession.set(r.tradeDate, o);
  }
  const limit = num(live["daily_loss_halt_dollars"]);
  return {
    loop: extra ? `meic.${extra}` : "meic",
    to: "/meic",
    ledger: p.ledger,
    ledgerError: p.ledgerError,
    arm,
    loopState: meicLoopState(config, now, extra),
    open: p.open.filter((r) => !r.working).length,
    working:
      p.open.filter((r) => r.working).length + p.open.filter((r) => r.putClosing).length + p.open.filter((r) => r.callClosing).length,
    workingBasis: "entry orders working, plus each side with a close order working",
    worstCase: null,
    worstCaseBasis: "the MEIC live reader records no worst case per IC",
    entriesToday: p.open.filter((r) => r.tradeDate === session && !r.working).length + todays.length,
    today,
    pairs:
      p.ledger === "ok"
        ? pairsOf(
            todays,
            p.open.filter((r) => !r.working),
            "iron condors of this arm and symbol resolved today (stopped, expired, force-closed)",
          )
        : [],
    mark: meicOpenMark(p.open),
    breaker: breakerOf(
      limit,
      limit ? meicBreakerFigure(dbPath, session) : null,
      "GROSS: today's ledger pnl (before fees) over every status, open ICs included -- " +
        "live_loop.daily_loss_tripped sums ic_trades.pnl, which is gross on this ledger, so the breaker trips on gross, not net",
      "gross",
    ),
    orphans: { at: p.orphans.at, count: p.orphans.orders.length },
    held: p.held.unresolved.length + p.held.unrecorded.length,
    brokerHealth: p.brokerHealth,
    overdue: [...overdueBySession.values()].sort((a, b) => a.session.localeCompare(b.session)),
  };
}

// --------------------------------------------------------------------------- bwb
function readBwbToday(config: ConsoleConfig, session: string, minute: number): LoopRead {
  const dbPath = path.join(config.paths.bwbDir, "live_trades.db");
  const dir = path.dirname(dbPath);
  const bwbCfg = readJson(path.join(config.paths.cherrypick, "config", "bwb.json"));
  const live = liveBlock(bwbCfg);
  const record = readJson(path.join(config.paths.cherrypick, "state", "bwb-live-arm.json"));
  const symbol = (str(bwbCfg?.["symbol"]) ?? "SPX").trim().toUpperCase();
  const arm = armFrom(record, session, minute, live, readModuleGate(config, "bwb").liveEnabled, symbol);
  // The Overview's own bwb read, for the status `readBwb` cannot report (it falls back silently).
  const spec = LIVE_BOOKS.find((b) => b.module === "bwb")!;
  const status = readOnlyDb(dbPath, spec.read);
  const limit = num(live["daily_loss_halt_dollars"]);
  const breakerBasis = "settled net today, gross − fees over positions closed today (db.settled_net_for_session)";
  const base = {
    loop: "bwb" as const,
    to: "/bwb/livegap",
    ledger: status.status,
    ledgerError: status.status === "failed" ? status.error : null,
    arm,
    workingBasis: "entry orders working",
    worstCaseBasis: "each open position's entry max loss × 100 × quantity, before fees (bwb's margin-cap figure)",
    orphans: (() => {
      const o = readOrphans(dir);
      return { at: o.at, count: o.orders.length };
    })(),
    held: heldCount(dir),
    brokerHealth: readBrokerHealth(dir),
  };
  if (status.status !== "ok") {
    return {
      ...base,
      loopState: null,
      open: 0,
      working: 0,
      worstCase: null,
      pairs: [],
      entriesToday: 0,
      today: null,
      mark: null,
      breaker: breakerOf(limit, null, breakerBasis),
      overdue: [],
    };
  }
  const b = readBwb(config, "live");
  const hist = readBwbHistory(
    config,
    { arm: null, symbol: null, range: { from: session, to: session } },
    { limit: MAX_PAGE, offset: 0 },
    "live",
  );
  const held = b.openPositions.filter((p) => p.status !== "pending");
  const pending = b.openPositions.filter((p) => p.status === "pending");
  const worstParts = held.map((p) => (p.entryMaxLoss === null ? null : p.entryMaxLoss * 100 * (p.quantity ?? 1)));
  const markParts = held.map((p) => p.unrealisedNet);
  const overdue = new Map<string, LiveTodayOverdue>();
  for (const p of held) {
    const exp = (p.expiration ?? "").slice(0, 10);
    if (exp !== "" && exp < session && (p.status === "open" || p.status === "short_settled")) {
      const o = overdue.get(exp) ?? { session: exp, positions: 0, pendingEntries: 0 };
      o.positions += 1;
      overdue.set(exp, o);
    }
  }
  for (const p of pending) {
    if (p.entrySession !== "" && p.entrySession < session) {
      const o = overdue.get(p.entrySession) ?? { session: p.entrySession, positions: 0, pendingEntries: 0 };
      o.pendingEntries += 1;
      overdue.set(p.entrySession, o);
    }
  }
  const money = moneyOf(
    hist.rows.map((r) => ({ gross: r.grossPnl, fees: r.fees, settlementFees: r.settlementFees })),
    "positions closed today (by close session), gross − fees, the bwb trade standard",
  );
  const iteration = b.today.lastIteration;
  return {
    ...base,
    loopState:
      iteration === null
        ? { state: "no-data", lastAt: null, ageSeconds: null }
        : {
            state: iteration.ageSeconds < 120 ? "live" : "idle",
            lastAt: new Date(iteration.ranAt * 1000).toISOString(),
            ageSeconds: iteration.ageSeconds,
          },
    open: held.length,
    working: pending.length,
    worstCase:
      held.length === 0 ? 0 : worstParts.some((w) => w === null) ? null : -round2(worstParts.reduce<number>((s, w) => s + (w ?? 0), 0)),
    pairs: [],
    entriesToday: held.filter((p) => p.entrySession === session).length + hist.rows.filter((r) => r.entrySession === session).length,
    today: hist.total > hist.rows.length ? null : money,
    mark: {
      value:
        held.length === 0 ? null : markParts.some((m) => m === null) ? null : round2(markParts.reduce<number>((s, m) => s + (m ?? 0), 0)),
      at: null,
      basis: "unrealised net over the open positions: the latest usable mark at mid, less costs to date; n/r when any is unmarked",
    },
    // bwb's breaker input is exactly today's settled net, which `money` already is.
    breaker: breakerOf(limit, money.net, breakerBasis),
    overdue: [...overdue.values()].sort((a, c) => a.session.localeCompare(c.session)),
  };
}

// --------------------------------------------------------------------------- ladder
/** `live_gates.DEFAULT_DISARM_AT`: the ladder's own end of day, in ET, when `live.disarm_at` is unset. */
const LADDER_DISARM_AT = "20:00";
/** The ladder's live loop ticks about once a minute inside its hours; a few minutes without one is idle. */
const LADDER_LIVE_WITHIN_SECONDS = 180;

/**
 * The ladder's live day, from its own live reader (`readLadderLive`: files and SQLite, no process).
 * Its figures differ from the options loops' in three honest ways, each said in its basis: a lot is
 * shares, so the worst case is the whole cost of what is held (no stop, and a fund can go to zero); the
 * ladder's breaker is a drawdown on the open lots' mark that blocks new buys, not a daily-loss limit, so
 * no limit is stated here and the live tab shows the module's own gates; and the live ledger keeps no mark
 * on a held lot, so what it holds is unmarked and the suite's unrealised total says so rather than part-summing.
 */
/** The ladder's held lots at mark, net of fees to date as every loop's mark: each lot's change at the
 *  paper loop's recorded bid (the module's `summary --live`; the live loop stores no quote), or off the
 *  loop's session at its fund's overnight bid when fresher, less its buy's fees. `overnight` and the
 *  basis say when any lot is at an overnight bid, and name the funds still at the recorded one; `at` is
 *  the newest mark's time. Null while any lot has no bid or no recorded fee, or the marks could not be read. */
export function ladderOpenMark(
  lots: ReadonlyArray<{ positionId: string; buyFees: number | null }>,
  marks: LadderLiveSummary | undefined,
): { value: number | null; at: string | null; basis: string; overnight: boolean } {
  const basis =
    "each held lot at the latest bid the paper loop recorded for its fund (the live loop stores none), gross, less its buy's fees";
  if (lots.length === 0) return { value: 0, at: null, basis, overnight: false };
  if (marks === undefined || !marks.ok) return { value: null, at: null, basis: `${basis}; the marks could not be read`, overnight: false };
  let sum = 0;
  let at: string | null = null;
  const overnightFunds = new Set<string>();
  const sessionFunds = new Set<string>();
  for (const l of lots) {
    const m = marks.openLots[l.positionId];
    if (m === undefined || m.changeAtBid === null || l.buyFees === null)
      return { value: null, at: null, basis: `${basis}; a held lot has no recorded bid or fee`, overnight: false };
    sum += m.changeAtBid - l.buyFees;
    if (m.at !== null && (at === null || Date.parse(m.at) > Date.parse(at))) at = m.at;
    (m.source === "overnight" ? overnightFunds : sessionFunds).add(m.symbol ?? "?");
  }
  if (overnightFunds.size === 0) return { value: round2(sum), at, basis, overnight: false };
  const names = (s: Set<string>) => [...s].sort().join(", ");
  const rest = sessionFunds.size === 0 ? "" : `; ${names(sessionFunds)} at the latest bid the paper loop recorded`;
  return {
    value: round2(sum),
    at,
    basis: `each held lot at its fund's overnight bid from the stream cache (${names(overnightFunds)})${rest}, gross, less its buy's fees`,
    overnight: true,
  };
}

function readLadderToday(
  config: ConsoleConfig,
  now: Date,
  session: string,
  minute: number,
  marks?: LadderLiveSummary,
  login: string | null = null,
): LoopRead {
  // One row per real account: `ladder` (the main login), `ladder.<login>` for another's.
  const loop = login === null ? ("ladder" as const) : (`ladder.${login}` as const);
  const dir = ladderLiveDir(config, login);
  const p = readLadderLive(config, now, login);
  const ladderCfg = readJson(path.join(config.paths.cherrypick, "config", "ladder.json"));
  const live = ladderLiveBlock(ladderCfg, login);
  const record = readJson(path.join(config.paths.cherrypick, "state", `${loop}-live-arm.json`));
  const symbols = Array.isArray(live["symbols"]) ? (live["symbols"] as unknown[]).filter((s): s is string => typeof s === "string") : [];
  const arm = armFrom(
    record,
    session,
    minute,
    { ...live, disarm_time: str(live["disarm_at"]) ?? LADDER_DISARM_AT },
    login === null ? readModuleGate(config, "ladder").liveEnabled : ladderCfg === null ? null : live["enabled"] === true,
    symbols.length === 0 ? null : symbols.join("/"),
  );
  arm.standing = armStands("ladder", live, record);
  if (arm.standing) {
    // A standing arm holds every trading day until a person disarms it: never stale on its date, and
    // never past disarm (`disarm_at` cancels the session's buys and keeps the record).
    arm.armed = true;
    arm.stale = false;
    arm.pastDisarm = false;
  }
  arm.endedToday = endedArm(config, loop, session);
  // `live_loop --disarm` marks the record and the next tick ends it; any mark counts, as in the module.
  if (arm.armed && record?.["disarming"]) {
    arm.disarming = {
      restingBuys: p.ledger === "failed" ? null : p.orders.filter((o) => !o.final && o.side === "buy").length,
    };
  }
  const base = {
    loop,
    to: login === null ? "/ladder/live" : `/ladder/live?login=${encodeURIComponent(login)}`,
    ledger: p.ledger,
    ledgerError: p.ledgerError,
    arm,
    workingBasis: "orders resting at the broker: buys at their levels, and a sell on each held lot",
    worstCaseBasis: "the whole cost of the open lots: shares carry no stop and a fund can go to zero",
    orphans: p.orphans,
    held: heldCount(dir),
    brokerHealth: readBrokerHealth(dir),
    breaker: breakerOf(
      null,
      null,
      "no daily-loss limit: the ladder's breaker is a drawdown on the open lots' mark that stops new buys (the live tab shows its gates)",
    ),
    overdue: [],
  };
  if (p.ledger !== "ok") {
    return { ...base, loopState: null, open: 0, working: 0, worstCase: null, entriesToday: 0, today: null, pairs: [], mark: null };
  }
  const todays = p.closedLots.filter((r) => r.sellSession === session);
  const money = moneyOf(
    todays.map((r) => ({ gross: r.grossPnl, fees: r.fees, settlementFees: r.settlementFees })),
    "lots sold today (by sale session), gross − fees, at the broker's fills; the fees are the schedule's until the broker's own rows are read",
  );
  const iteration = p.lastIteration;
  return {
    ...base,
    loopState:
      iteration === null
        ? { state: "no-data", lastAt: null, ageSeconds: null }
        : {
            state: iteration.ageSeconds < LADDER_LIVE_WITHIN_SECONDS ? "live" : "idle",
            lastAt: new Date(iteration.ranAt * 1000).toISOString(),
            ageSeconds: iteration.ageSeconds,
          },
    open: p.openLots.length,
    working: p.orders.filter((o) => !o.final).length,
    worstCase: p.openLots.length === 0 ? 0 : round2(p.openLots.reduce((s, l) => s + l.entryValue, 0)),
    holding: {
      lots: p.openLots.length,
      shares: p.openLots.reduce((s, l) => s + l.quantity, 0),
      cost: round2(-p.openLots.reduce((s, l) => s + l.entryValue, 0)),
    },
    entriesToday: p.openLots.filter((l) => l.buySession === session).length + p.closedLots.filter((r) => r.buySession === session).length,
    today: money,
    dayLines: ladderDayLines(
      p.journal,
      session,
      p.openLots.filter((l) => l.buySession === session).length + p.closedLots.filter((r) => r.buySession === session).length,
      todays.length,
    ),
    pairs: pairsOf(
      todays.map((r) => ({ arm: r.arm, symbol: r.symbol, gross: r.grossPnl, fees: r.fees, settlementFees: r.settlementFees })),
      p.openLots,
      "lots of this arm and fund sold today (by sale session), gross − fees",
    ),
    mark: ladderOpenMark(p.openLots, marks),
  };
}

// --------------------------------------------------------------------------- earnings
/** `live_gates`' `disarm_at` as the example config ships it: a missing one fails the module's own gate. */
const EARNINGS_DISARM_AT = "16:00";
/** The paper arm the live loop picks its condors from (`live_loop`'s docstring). */
const EARNINGS_PICKED_FROM = "filtered:iron_condor";

interface EarningsLedger {
  open: Array<{ risk: number | null; entryFees: number | null; mark: { value: number; at: string | null } | null; overdue: string | null }>;
  openedToday: number;
  working: number;
  closedToday: Array<{ gross: number | null; fees: number | null; settlementFees: number | null }>;
  journal: LiveTodayDecision[];
}

/** Why, in words: the module's reason, then what the broker's dry run of an order said (`live_tick.submit`:
 *  `ok`, `validated`, `error`, `problems`), which the module keeps in the row's detail and not in its reason. */
function decisionWhy(reason: string | null, raw: unknown): string | null {
  let d: Record<string, unknown> = {};
  try {
    const v = JSON.parse(str(raw) ?? "{}") as unknown;
    if (typeof v === "object" && v !== null && !Array.isArray(v)) d = v as Record<string, unknown>;
  } catch {
    // A detail that does not read leaves the reason to stand alone.
  }
  const out = reason === null ? [] : [/^[a-z_]+$/.test(reason) ? reason.replace(/_/g, " ") : reason];
  if (typeof d["validated"] === "boolean") {
    const price = num(d["price"]);
    if (price !== null) out.push(`priced at ${price.toFixed(2)}`);
    out.push(
      !d["validated"]
        ? "the broker was not asked"
        : d["ok"] === true
          ? "the broker's dry run accepted it"
          : "the broker's dry run refused it",
    );
    const said = [d["error"], ...(Array.isArray(d["problems"]) ? (d["problems"] as unknown[]) : [])];
    for (const s of new Set(said.map((x) => (typeof x === "string" || x === undefined ? x : JSON.stringify(x))))) if (s) out.push(s);
  }
  const worst = num(d["worst_case"]);
  if (worst !== null) out.push(`worst case $${Math.abs(worst).toFixed(2)}`);
  return out.length === 0 ? null : redactAccounts(out.join("; "));
}

/** An epoch stamp's ET day: a UTC date would move an evening close into tomorrow. */
function etDay(v: unknown): string | null {
  const iso = isoStamp(v);
  return iso === null ? null : etParts(new Date(iso)).session;
}

/**
 * Earnings' live day, from its own live ledger (`live_db`: `data/earnings/live_trades.db`, never the
 * `earnings_trades.db` of the old hand orders). The version that ships sends no order, so the ledger may
 * not exist, and what a day holds is its journal: the picks, the refusals and the broker's dry runs.
 * `pnl` is gross and the fees are `entry_cost` and `exit_cost`, whole-position dollars. No daily-loss
 * limit: its kill criterion is a drawdown over the arm's life, which the module's own gates read.
 */
function readEarningsToday(config: ConsoleConfig, now: Date, session: string, minute: number): LoopRead {
  // `live_db.ledger_path` pins this folder and ignores EARNINGS_DATA_DIR, so the console's override does not move it either.
  const dir = path.join(config.paths.cherrypick, "data", "earnings");
  const live = liveBlock(readJson(path.join(config.paths.cherrypick, "config", "earnings.json")));
  const record = readJson(path.join(config.paths.cherrypick, "state", "earnings-live-arm.json"));
  const arm = armFrom(
    record,
    session,
    minute,
    { arm: EARNINGS_PICKED_FROM, disarm_time: str(live["disarm_at"]) ?? EARNINGS_DISARM_AT },
    readModuleGate(config, "earnings").liveEnabled,
    null,
  );
  arm.standing = armStands("earnings", live, record);
  if (arm.standing) {
    arm.armed = true;
    arm.stale = false;
    arm.pastDisarm = false;
  }
  arm.endedToday = endedArm(config, "earnings", session);
  const orphans = readOrphans(dir);
  const base = {
    loop: "earnings" as const,
    to: "/earnings",
    arm,
    loopState: jobLoopState(config, now, "earnings-live"),
    workingBasis: "entry and closing orders working at the broker",
    worstCaseBasis: "each open condor's largest loss at expiry, summed, before fees",
    orphans: { at: orphans.at, count: orphans.orders.length },
    held: heldCount(dir),
    brokerHealth: readBrokerHealth(dir),
    breaker: breakerOf(
      null,
      null,
      "no daily-loss limit: the earnings kill criterion is a drawdown over the arm's life that stops new entries (`live.kill`)",
    ),
    pairs: [],
  };
  const r = readOnlyDb(path.join(dir, "live_trades.db"), (db): EarningsLedger => {
    const all = <T>(table: string, sql: string, ...args: string[]): T[] =>
      hasTable(db, table) ? (db.prepare(sql).all(...args) as T[]) : [];
    type Row = Record<string, unknown>;
    const trades = all<Row>("trades", "SELECT * FROM trades");
    const markOf = hasTable(db, "position_marks")
      ? db.prepare<[string], Row>(
          "SELECT marked_at, unrealized_pnl FROM position_marks WHERE order_id = ? AND usable = 1 ORDER BY marked_at DESC LIMIT 1",
        )
      : null;
    const isOpen = (t: Row) => t["closed_at"] === null;
    return {
      open: trades.filter(isOpen).map((t) => {
        const m = markOf?.get(String(t["order_id"]));
        const value = num(m?.["unrealized_pnl"]);
        const expiration = str(t["expiration"]);
        return {
          risk: num(t["capital_at_risk"]),
          entryFees: num(t["entry_cost"]),
          mark: value === null ? null : { value, at: isoStamp(m?.["marked_at"]) },
          overdue: expiration !== null && expiration < session ? expiration : null,
        };
      }),
      openedToday: trades.filter((t) => etDay(t["opened_at"]) === session).length,
      working: all("live_orders", "SELECT client_id FROM live_orders WHERE final = 0").length,
      closedToday: trades
        .filter((t) => !isOpen(t) && etDay(t["closed_at"]) === session)
        .map((t) => {
          const paid = [num(t["entry_cost"]), num(t["exit_cost"])];
          // `exit_cost` already holds the settlement part (the module's rule), so it comes out of the fees.
          const settled = num(t["settlement_fees"]) ?? 0;
          return {
            gross: num(t["pnl"]),
            fees: paid.includes(null) ? null : round2(paid[0]! + paid[1]! - settled),
            settlementFees: settled,
          };
        }),
      journal: all<Row>(
        "live_decisions",
        "SELECT decided_at, symbol, action, reason, detail_json FROM live_decisions WHERE session_date = ? ORDER BY id",
        session,
      ).map((d) => ({
        at: isoStamp(d["decided_at"]),
        symbol: str(d["symbol"]),
        action: str(d["action"]) ?? "?",
        reason: decisionWhy(str(d["reason"]), d["detail_json"]),
      })),
    };
  });
  if (r.status !== "ok") {
    return {
      ...base,
      ledger: r.status,
      ledgerError: r.status === "failed" ? r.error : null,
      open: 0,
      working: 0,
      worstCase: null,
      entriesToday: 0,
      today: null,
      mark: null,
      overdue: [],
    };
  }
  const b = r.value;
  const overdue = new Map<string, LiveTodayOverdue>();
  for (const o of b.open) {
    if (o.overdue === null) continue;
    const row = overdue.get(o.overdue) ?? { session: o.overdue, positions: 0, pendingEntries: 0 };
    row.positions += 1;
    overdue.set(o.overdue, row);
  }
  const marks = b.open.map((o) => (o.mark === null || o.entryFees === null ? null : o.mark.value - o.entryFees));
  const risks = b.open.map((o) => o.risk);
  const ats = b.open.flatMap((o) => (o.mark?.at ? [o.mark.at] : [])).sort();
  return {
    ...base,
    ledger: "ok",
    ledgerError: null,
    open: b.open.length,
    working: b.working,
    worstCase: risks.includes(null) ? null : round2(0 - risks.reduce<number>((s, v) => s + v!, 0)),
    entriesToday: b.openedToday,
    today: moneyOf(b.closedToday, "condors closed today, gross − fees, at the broker's fills"),
    journal: b.journal,
    mark: {
      value: marks.includes(null) ? null : round2(marks.reduce<number>((s, v) => s + v!, 0)),
      at: ats[0] ?? null,
      basis: "each held condor at the loop's latest usable mark, less its entry's fees; n/r while any has no mark or no recorded fee",
    },
    overdue: [...overdue.values()].sort((a, c) => a.session.localeCompare(c.session)),
  };
}

// --------------------------------------------------------------------------- attention and suite
function attentionFor(l: LiveTodayLoop): LiveAttentionItem[] {
  const out: LiveAttentionItem[] = [];
  const add = (kind: LiveAttentionItem["kind"], detail: string) => out.push({ loop: l.loop, kind, detail, to: l.to });
  if (l.ledger === "failed") add("ledger_unreadable", `the live ledger could not be read: ${l.ledgerError ?? "unknown error"}`);
  if (l.orphans.count > 0)
    add(
      "orphaned_orders",
      `${l.orphans.count} working broker order${l.orphans.count === 1 ? "" : "s"} no live ledger knows (sweep ${l.orphans.at ?? "time unknown"})`,
    );
  if (l.held > 0)
    add("held_submission", `${l.held} held submission${l.held === 1 ? "" : "s"}: no broker answer, or a fill the ledger never recorded`);
  if (l.breaker.tripped === true)
    add(
      "daily_loss_breaker",
      `daily-loss breaker tripped: ${l.breaker.figure ?? "?"} against a ${l.breaker.limit ?? "?"} limit; no new entries today`,
    );
  for (const o of l.overdue) {
    const parts = [
      o.positions > 0 ? `${o.positions} position${o.positions === 1 ? "" : "s"} still open` : null,
      o.pendingEntries > 0 ? `${o.pendingEntries} entr${o.pendingEntries === 1 ? "y" : "ies"} still pending` : null,
    ].filter((s) => s !== null);
    add("overdue_settlement", `${o.session}: ${parts.join(", ")} -- settlement overdue`);
  }
  const h: LiveMeicBrokerHealth | null = l.brokerHealth;
  if (h !== null && h.failingSince !== null)
    add("broker_failing", `broker calls failing since ${h.failingSince} (×${h.failures})${h.lastError !== null ? `: ${h.lastError}` : ""}`);
  return out;
}

/**
 * What the loops hold, at mark, net of fees to date: each loop's `mark` summed. A loop holding nothing
 * adds nothing, whatever its last mark said; one holding something it cannot mark, or whose ledger
 * could not be read, makes the total n/r and is named. An absent ledger holds nothing here.
 */
export function unrealisedOf(loops: LiveTodayLoop[]): LiveTodaySuite["unrealised"] {
  const summed: LiveLoopId[] = [];
  const overnight: LiveLoopId[] = [];
  const unmarked: LiveTodaySuite["unrealised"]["unmarked"] = [];
  let total = 0;
  const ats: string[] = [];
  for (const l of loops) {
    if (l.ledger === "failed") {
      unmarked.push({ loop: l.loop, reason: "the live ledger could not be read" });
      continue;
    }
    if (l.ledger !== "ok" || l.open === 0) continue;
    const v = l.mark?.value ?? null;
    if (v === null) {
      unmarked.push({ loop: l.loop, reason: `${l.open} open, not all marked` });
      continue;
    }
    summed.push(l.loop);
    if (l.mark?.overnight === true) overnight.push(l.loop);
    total += v;
    if (l.mark?.at) ats.push(l.mark.at);
  }
  return {
    value: unmarked.length > 0 ? null : round2(total),
    at: ats.length === 0 ? null : ats.sort()[0]!,
    summed,
    overnight,
    unmarked,
  };
}

export function suiteOf(loops: LiveTodayLoop[]): LiveTodaySuite {
  const excluded: LiveTodaySuite["excluded"] = [];
  const summed: LiveLoopId[] = [];
  let failed = false;
  for (const l of loops) {
    if (l.ledger === "absent") excluded.push({ loop: l.loop, reason: "no live ledger on this machine" });
    else if (l.ledger === "failed" || l.today === null) {
      failed = true;
      excluded.push({
        loop: l.loop,
        reason: l.ledger === "failed" ? "the live ledger could not be read" : "today's rows could not all be read",
      });
    } else summed.push(l.loop);
  }
  const armed = loops.filter((l) => l.arm.armed && !l.arm.pastDisarm).map((l) => l.loop);
  // A loop unread makes the total n/r; so does nothing read at all -- no ledger anywhere is not a flat day.
  if (failed || summed.length === 0)
    return {
      loops: loops.filter((l) => !l.retired).length,
      armed,
      net: null,
      gross: null,
      fees: null,
      settlementFees: null,
      trades: null,
      summed: [],
      excluded,
      feesUnrecorded: [],
      unrealised: unrealisedOf(loops),
    };
  const read = loops.filter((l) => summed.includes(l.loop));
  const money = read.map((l) => l.today!);
  const sum = (f: (m: LiveTodayMoney) => number) => round2(money.reduce((s, m) => s + f(m), 0));
  // A loop whose fees are n/r today makes the suite's fees and net n/r too: a total missing one
  // trade's fees is a partial sum. Gross and the count still sum.
  const feesUnrecorded = read.filter((l) => l.today!.net === null || l.today!.fees === null).map((l) => l.loop);
  const whole = feesUnrecorded.length === 0;
  return {
    loops: loops.filter((l) => !l.retired).length,
    armed,
    net: whole ? sum((m) => m.net ?? 0) : null,
    gross: sum((m) => m.gross),
    fees: whole ? sum((m) => m.fees ?? 0) : null,
    settlementFees: money.some((m) => m.settlementFees === null) ? null : sum((m) => m.settlementFees ?? 0),
    trades: money.reduce((s, m) => s + m.trades, 0),
    summed,
    excluded,
    feesUnrecorded,
    unrealised: unrealisedOf(loops),
  };
}

/** Whether a loop is off and holds nothing, so the tab can fold it to one line (`LiveTodayLoop.retired`).
 *  An unreadable ledger is never folded: a loop that cannot say it holds nothing is not shown as off. */
export function isRetired(l: Omit<LiveTodayLoop, "retired">): boolean {
  return (
    l.moduleEnabled === false &&
    l.ledger !== "failed" &&
    !l.arm.armed &&
    l.open === 0 &&
    l.working === 0 &&
    l.held === 0 &&
    l.orphans.count === 0 &&
    l.overdue.length === 0
  );
}

/** MEIC's `--status` `dry_run`, as the chip shows it: only the status's own boolean counts, anything else is unknown. */
export function dryRunOfMeic(r: LiveMeicReadiness): LiveDryRun {
  if (!r.ok || typeof r.dryRun !== "boolean") return "unknown";
  return r.dryRun ? "dry-run" : "live";
}

/** The ladder's `--status` mode (already `live` only on an explicit `live.dry_run: false`); an unreadable status is unknown. */
export function dryRunOfLadder(s: Pick<LadderLiveStatus, "ok" | "mode" | "dryRunStated">): LiveDryRun {
  // A status that does not carry a boolean `dry_run` has said nothing: its `mode` is only the default reading.
  return s.ok && s.mode !== null && s.dryRunStated === true ? s.mode : "unknown";
}

/** `dryRuns` is each loop's posture from its own status, keyed by loop id (the route reads them). A loop that
 *  has a dry-run setting but no answer here is `unknown`; flies and bwb have none. `ladderMarks` is keyed the
 *  same way, one per ladder account, and `accounts` holds each loop's masked account where the route names one. */
export function readLiveToday(
  config: ConsoleConfig,
  now: Date = new Date(),
  dryRuns: Readonly<Record<string, LiveDryRun>> = {},
  ladderMarks: Readonly<Record<string, LadderLiveSummary>> = {},
  accounts: Readonly<Record<string, string>> = {},
): LiveTodayPayload {
  const { session, minute } = etParts(now);
  const enabled = new Map(moduleIds(config).map((m) => [m.id, m.enabled]));
  const loops = [
    readFliesToday(config, session, minute),
    readMeicToday(config, now),
    ...meicLiveAccounts(config).map((login) => readMeicToday(config, now, login)),
    readBwbToday(config, session, minute),
    readLadderToday(config, now, session, minute, ladderMarks["ladder"]),
    ...ladderLiveAccounts(config).map((login) => readLadderToday(config, now, session, minute, ladderMarks[`ladder.${login}`], login)),
    readEarningsToday(config, now, session, minute),
  ].map((l): LiveTodayLoop => {
    // A live account on another login is its module's: the module's switch is its switch.
    const withSwitch = { ...l, moduleEnabled: enabled.get(l.loop.split(".")[0]!) ?? null };
    const hasDryRun = ["meic", "ladder", "earnings"].includes(l.loop.split(".")[0]!);
    const account = accounts[l.loop];
    return {
      ...withSwitch,
      retired: isRetired(withSwitch),
      dryRun: hasDryRun ? (dryRuns[l.loop] ?? "unknown") : null,
      ...(account === undefined ? {} : { account }),
    };
  });
  // One hand view per account that carries one (another broker login's accounts after the first).
  const hands = readLiveHandAll(config, session);
  return {
    generatedAt: now.toISOString(),
    session,
    halted: readLockStatus(config).halted,
    loops,
    attention: loops.flatMap(attentionFor),
    suite: suiteOf(loops),
    // Beside the loops, never in `loops`: it has no arm, gate or breaker, and its net stays out of the suite total.
    hand: hands[0]!,
    handOthers: hands.slice(1),
  };
}
