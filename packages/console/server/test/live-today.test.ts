import { afterEach, beforeEach, describe, expect, it } from "vitest";
import fs from "node:fs";
import os from "node:os";
import path from "node:path";
import Database from "better-sqlite3";
import Fastify from "fastify";
import { resetEarningsLiveCache, setEarningsLiveCaller } from "../src/services/earningsLiveBridge.js";
import type { ConsoleConfig } from "../src/config.js";
import { registerSecurity } from "../src/security.js";
import { registerLiveRoutes } from "../src/routes/live.js";
import { pairsOf, readLiveToday } from "../src/readers/liveToday.js";
import { closePooledDbs } from "../src/readers/db.js";
import { resetMeicStatusCache, setMeicStatusCaller } from "../src/services/meicStatusBridge.js";
import { resetLadderLiveStatusCache, setLadderLiveCaller } from "../src/services/ladderLiveBridge.js";
import { resetLadderLiveMarksCache, setLadderCaller } from "../src/services/ladderBridge.js";
import { populatedLiveLedger } from "./ladderLiveFixture.js";
import type { LadderLiveSummary } from "@console/shared";

/**
 * The Live page's `today` tab composes the per-loop readers into one payload. What is pinned: each
 * loop's money obeys gross − fees − settlement = net with settlement n/r (never zero) where a row
 * never recorded it; the arm record is armed only when dated today and before the disarm time; every
 * attention item fires from its own file or ledger state and nothing fires on a quiet day; the suite
 * total sums only loops whose ledger was read, and goes n/r rather than partial when one failed; an
 * absent ledger is not a failed one.
 */

// 12:00 ET on 2026-10-15.
const NOON = new Date("2026-10-15T16:00:00Z");
const DAY = "2026-10-15";

let root: string;
let config: ConsoleConfig;

function cfg(r: string): ConsoleConfig {
  for (const d of ["state", "config", "flies", "meic", "bwb", "ladder", "gex"]) fs.mkdirSync(path.join(r, d), { recursive: true });
  fs.writeFileSync(path.join(r, "config.json"), JSON.stringify({ modules: { flies: {}, meic: {}, bwb: {} } }));
  return {
    port: 0,
    paths: {
      cherrypick: r,
      streamCacheDb: path.join(r, "nope.db"),
      watchdogLast: "",
      orchestratorConfig: path.join(r, "config.json"),
      consoleData: "",
      meicDir: path.join(r, "meic"),
      fliesDir: path.join(r, "flies"),
      earningsDir: "",
      calendarsDir: "",
      pmccDir: "",
      curveDir: "",
      bwbDir: path.join(r, "bwb"),
      ladderDir: path.join(r, "ladder"),
      gexDir: path.join(r, "gex"),
      reviewDir: "",
      manageDir: "",
      overviewDir: "",
      meicRiskConfig: "",
      fliesConfig: path.join(r, "config", "flies.json"),
      pmccConfigCandidates: [],
      calendarsConfigCandidates: [],
      curveConfigCandidates: [],
    },
  } as unknown as ConsoleConfig;
}

function writeJson(rel: string, doc: unknown): void {
  fs.writeFileSync(path.join(root, rel), JSON.stringify(doc));
}

function insert(db: Database.Database, table: string, row: Record<string, unknown>): void {
  const cols = Object.keys(row);
  db.prepare(`INSERT INTO ${table} (${cols.join(",")}) VALUES (${cols.map(() => "?").join(",")})`).run(...cols.map((c) => row[c]));
}

// --------------------------------------------------------------------------- flies
const FLIES_DDL = `
CREATE TABLE fly_positions (
  id INTEGER PRIMARY KEY AUTOINCREMENT, position_id TEXT UNIQUE, book_id TEXT, trade_date TEXT, arm TEXT,
  entry_mode TEXT, entry_window TEXT, symbol TEXT, kind TEXT, side TEXT, center REAL, wing_width REAL, far_width REAL,
  quantity INTEGER, net REAL, credit REAL, debit REAL, fees REAL, settlement_fees REAL, slippage_dollars REAL,
  expiry_payoff REAL, closed_before_expiry INTEGER, floor_dollars REAL, risk_free INTEGER, entry_time TEXT,
  completed_at TEXT, completion_latency_min REAL, pinned INTEGER, gross_pnl REAL, pnl REAL, status TEXT,
  entry_fill_status TEXT, completion_fill_status TEXT, void_reason TEXT, experiment_id TEXT);
CREATE TABLE fly_iterations (id INTEGER PRIMARY KEY, iteration_ts TEXT, trade_date TEXT, symbol TEXT, arm TEXT,
  center REAL, center_reason TEXT, underlying_price REAL);
CREATE TABLE fly_snapshots (id INTEGER PRIMARY KEY, iteration_ts TEXT, trade_date TEXT, symbol TEXT, status TEXT,
  quotes_fresh INTEGER, quotes_rejected INTEGER, underlying_price REAL);
CREATE TABLE fly_books (id INTEGER PRIMARY KEY, book_id TEXT, trade_date TEXT, arm TEXT, symbol TEXT, pnl REAL, status TEXT,
  settlement_price REAL, settlement_source TEXT);
CREATE TABLE fly_live_marks (id INTEGER PRIMARY KEY AUTOINCREMENT, iteration_ts TEXT, trade_date TEXT, position_id TEXT,
  kind TEXT, structure_mid REAL, mark_pnl REAL, spot REAL, open_margin REAL, resting_limit REAL);
`;

function fly(db: Database.Database, id: string, over: Record<string, unknown> = {}): void {
  insert(db, "fly_positions", {
    position_id: id,
    book_id: `${DAY}:control:SPX`,
    trade_date: DAY,
    arm: "control",
    entry_mode: "legged",
    symbol: "SPX",
    kind: "fly",
    side: "put",
    center: 6600,
    wing_width: 5,
    quantity: 1,
    net: 0.3,
    fees: 6.89,
    floor_dollars: 23.11,
    risk_free: 1,
    entry_time: `${DAY}T10:31:00-04:00`,
    status: "settled",
    entry_fill_status: "filled",
    ...over,
  });
}

function fliesLedger(): Database.Database {
  const db = new Database(path.join(root, "flies", "live_trades.db"));
  db.exec(FLIES_DDL);
  return db;
}

// --------------------------------------------------------------------------- meic
const MEIC_COLUMNS = [
  "id INTEGER PRIMARY KEY",
  "trade_date TEXT",
  "entry_time TEXT",
  "symbol TEXT",
  "arm TEXT",
  "status TEXT",
  "put_strike REAL",
  "call_strike REAL",
  "wing_width REAL",
  "quantity INTEGER",
  "net_credit REAL",
  "put_credit REAL",
  "call_credit REAL",
  "put_stop_cost REAL",
  "call_stop_cost REAL",
  "put_stop_fill_status TEXT",
  "call_stop_fill_status TEXT",
  "fill_confirmed_at TEXT",
  "pnl REAL",
  "fees REAL",
  "settlement_fees REAL",
  "exit_reason TEXT",
  "iv_rank_at_entry REAL",
  "dollar_multiplier REAL",
  "slippage_dollars REAL",
  "put_settle_value REAL",
  "call_settle_value REAL",
  "ic_order_id TEXT",
];

const IC = { symbol: "XSP", arm: "live", put_strike: 660, call_strike: 672, wing_width: 2, quantity: 1, dollar_multiplier: 100 };

function meicLedger(): Database.Database {
  const db = new Database(path.join(root, "meic", "meic_trades.db"));
  db.exec(`CREATE TABLE ic_trades (${MEIC_COLUMNS.join(", ")})`);
  // The live ledger tags every trade `arm = 'live'` (the account); the registry arm a trade ran is on its
  // filled entry attempt, joined by order id.
  db.exec("CREATE TABLE entry_attempts (id INTEGER PRIMARY KEY, trade_date TEXT, arm TEXT, symbol TEXT, outcome TEXT, ic_order_id TEXT)");
  return db;
}

/** A filled entry attempt: the registry arm the trade with this order id ran under. */
function attempt(db: Database.Database, orderId: string, arm: string, symbol = "XSP"): void {
  insert(db, "entry_attempts", { trade_date: DAY, arm, symbol, outcome: "filled", ic_order_id: orderId });
}

// --------------------------------------------------------------------------- bwb
const BWB_DDL = `
  CREATE TABLE bwb_positions (id INTEGER PRIMARY KEY, position_id TEXT, symbol TEXT, arm TEXT,
    entry_session TEXT, closed_session TEXT, status TEXT, exit_reason TEXT, body_strike REAL,
    near_strike REAL, far_strike REAL, expiration TEXT, entry_spot REAL, entry_credit REAL,
    entry_max_loss REAL, peak_abs_delta REAL, below_flip_seen INTEGER, armed_at TEXT,
    addon_fired_at TEXT, addon_credit REAL, addon_short_strike REAL, addon_long_strike REAL,
    gross_pnl REAL, fees REAL, quantity INTEGER, itm_settlements INTEGER, entry_slippage REAL,
    addon_slippage REAL, settlement_fees REAL, fees_source TEXT, entry_fill_status TEXT);
  CREATE TABLE bwb_marks (id INTEGER PRIMARY KEY, position_id TEXT, session_date TEXT,
    close_cost REAL, spot REAL, usable INTEGER, refusal TEXT, marked_at REAL);
  CREATE TABLE bwb_trigger_ticks (id INTEGER PRIMARY KEY, session_date TEXT, measured INTEGER,
    spot_measured INTEGER, flip_measured INTEGER, refusal TEXT);
  CREATE TABLE bwb_entry_attempts (id INTEGER PRIMARY KEY, ts TEXT, trade_date TEXT, symbol TEXT,
    arm TEXT, outcome TEXT, credit REAL);
  CREATE TABLE bwb_management_events (id INTEGER PRIMARY KEY, position_id TEXT, occurred_at REAL,
    session_date TEXT, action TEXT, reason TEXT, executed INTEGER, gate TEXT);
  CREATE TABLE bwb_loop_iterations (id INTEGER PRIMARY KEY, ran_at REAL, session_date TEXT,
    phase TEXT, status TEXT);
  CREATE TABLE measurement_breaks (id INTEGER PRIMARY KEY, break_date TEXT, key TEXT, note TEXT);
`;

function bwbLedger(): Database.Database {
  const db = new Database(path.join(root, "bwb", "live_trades.db"));
  db.exec(BWB_DDL);
  return db;
}

beforeEach(() => {
  root = fs.mkdtempSync(path.join(os.tmpdir(), "console-live-today-"));
  config = cfg(root);
});

afterEach(() => {
  closePooledDbs();
  setMeicStatusCaller();
  setLadderLiveCaller();
  setLadderCaller();
  setEarningsLiveCaller();
});

// The route asks each loop's own status; no test here may spawn the module's real command.
beforeEach(() => {
  setMeicStatusCaller(() => ({ ok: false, json: null, error: "stubbed" }));
  setLadderLiveCaller(() => ({ ok: false, json: null, error: "stubbed" }));
  setLadderCaller(async () => ({ ok: false, json: null, error: "stubbed" }));
  resetMeicStatusCache();
  resetLadderLiveStatusCache();
  resetLadderLiveMarksCache();
  setEarningsLiveCaller(() => ({ ok: false, json: null, error: "stubbed" }));
  resetEarningsLiveCache();
});

describe("readLiveToday", () => {
  it("on a machine with no live ledgers: every loop absent, nothing needs attention, an empty total", () => {
    const p = readLiveToday(config, NOON);
    expect(p.session).toBe(DAY);
    expect(p.loops.map((l) => [l.loop, l.ledger])).toEqual([
      ["flies", "absent"],
      ["meic", "absent"],
      ["bwb", "absent"],
      ["ladder", "absent"],
      ["earnings", "absent"],
    ]);
    expect(p.attention).toEqual([]);
    expect(p.halted).toBe(false);
    expect(p.suite.armed).toEqual([]);
    // Nothing read is nothing summed -- the absent loops are named, not counted as zeros.
    expect(p.suite.summed).toEqual([]);
    expect(p.suite.excluded.map((e) => e.loop)).toEqual(["flies", "meic", "bwb", "ladder", "earnings"]);
    expect(p.suite.net).toBeNull();
  });

  it("composes each loop's day, in the money layout, and totals only the realised nets", () => {
    writeJson("config/flies.json", { live: { enabled: true, arm: "control", symbol: "SPX", daily_loss_halt_dollars: 500 } });
    writeJson("config/meic.json", { enable_live_trading: true, live: { symbol: "XSP", disarm_time: "16:30" } });
    writeJson("config/bwb.json", { symbol: "SPX", live: { enabled: false, arm: "bounce", daily_loss_halt_dollars: 100 } });
    writeJson("state/flies-live-arm.json", { date: DAY, at: `${DAY}T08:00:00-04:00` });
    writeJson("state/meic-live-arm.json", { date: DAY, at: `${DAY}T08:19:00-04:00` });
    writeJson("state/bwb-live-arm.json", { date: "2026-10-14", at: "2026-10-14T08:00:00-04:00" });

    const f = fliesLedger();
    // Settled today: $5 of the $9 fee total is settlement. gross 120 − fees 4 − settlement 5 = 111.
    fly(f, "f1", { gross_pnl: 120, fees: 9, settlement_fees: 5, pnl: 111, slippage_dollars: 2 });
    // Settled today, settlement split never recorded: settlement n/r, its fees stay whole.
    fly(f, "f2", { gross_pnl: -40, fees: 7, pnl: -47 });
    // Voided: out of every money total.
    fly(f, "f3", { gross_pnl: 500, fees: 7, pnl: 493, void_reason: "test row" });
    // Open short vertical: the floor after fees is the worst case.
    fly(f, "f4", { kind: "short_vertical", net: 1.5, fees: 3, status: "open", floor_dollars: null, risk_free: 0 });
    // A working entry: not a position, not an entry.
    fly(f, "f5", { status: "open", entry_fill_status: "pending" });
    insert(f, "fly_live_marks", {
      iteration_ts: `${DAY}T11:59:00-04:00`,
      trade_date: DAY,
      position_id: "f4",
      mark_pnl: -25,
      open_margin: 400,
    });
    f.close();

    const m = meicLedger();
    // Resolved today, settlement recorded: gross 25, fees 2.6, settlement 5, net 17.4.
    insert(m, "ic_trades", {
      ...IC,
      id: 1,
      ic_order_id: "O1",
      trade_date: DAY,
      status: "expired",
      net_credit: 0.25,
      put_credit: 0.1,
      call_credit: 0.15,
      pnl: 25,
      fees: 7.6,
      settlement_fees: 5,
      exit_reason: "expired",
      put_settle_value: 0.4,
    });
    // Resolved yesterday: not today's.
    insert(m, "ic_trades", {
      ...IC,
      id: 2,
      trade_date: "2026-10-14",
      status: "stopped",
      net_credit: 0.35,
      put_credit: 0.14,
      call_credit: 0.21,
      pnl: -40,
      fees: 6.5,
      settlement_fees: 0,
      exit_reason: "stop_triggered",
    });
    // Open today, call side closing; and a working entry.
    insert(m, "ic_trades", {
      ...IC,
      id: 3,
      ic_order_id: "O3",
      trade_date: DAY,
      status: "open",
      net_credit: 0.3,
      put_credit: 0.1,
      call_credit: 0.2,
      call_stop_fill_status: "pending",
    });
    insert(m, "ic_trades", { ...IC, id: 4, trade_date: DAY, status: "pending", net_credit: 0.31 });
    attempt(m, "O1", "pm-200");
    attempt(m, "O3", "pm-200");
    m.close();

    const b = bwbLedger();
    // Closed today (7-DTE, entered last week): gross 85 − fees 4.64 = 80.36, settlement recorded 0.
    insert(b, "bwb_positions", {
      position_id: "b1",
      symbol: "SPX",
      arm: "bounce",
      entry_session: "2026-10-08",
      closed_session: DAY,
      status: "closed",
      exit_reason: "expired",
      entry_credit: 0.85,
      gross_pnl: 85,
      fees: 4.64,
      settlement_fees: 0,
      quantity: 1,
      itm_settlements: 0,
      fees_source: "modeled",
    });
    // Open, entered today: $9.20 max loss per share is $920 worst case.
    insert(b, "bwb_positions", {
      position_id: "b2",
      symbol: "SPX",
      arm: "bounce",
      entry_session: DAY,
      status: "open",
      expiration: "2026-10-22",
      entry_credit: 0.8,
      entry_max_loss: 9.2,
      fees: 2.3,
      quantity: 1,
    });
    insert(b, "bwb_marks", { position_id: "b2", session_date: DAY, close_cost: -0.5, spot: 6600, usable: 1, marked_at: 1760540000 });
    b.close();

    const p = readLiveToday(config, NOON);
    const [flies, meic, bwb] = p.loops;

    expect(flies).toMatchObject({ loop: "flies", ledger: "ok", to: "/live/flies", open: 1, working: 1, entriesToday: 3 });
    expect(flies!.arm).toMatchObject({ armed: true, stale: false, pastDisarm: false, liveEnabled: true, arm: "control", symbol: "SPX" });
    expect(flies!.today).toMatchObject({
      trades: 2,
      gross: 80,
      fees: 11,
      settlementFees: null,
      settlementRecorded: 5,
      settlementTrades: 1,
      net: 64,
    });
    // (1.5 − 5) × 100 − 3 − the assignment reserve: a loss, and at least the spread's own.
    expect(flies!.worstCase!).toBeLessThan(-353);
    expect(flies!.mark).toMatchObject({ value: -25, at: `${DAY}T11:59:00-04:00` });
    // The loop's breaker input is settled pnl, voided rows included -- its own query, mirrored.
    expect(flies!.breaker).toMatchObject({ limit: 500, figure: 557, tripped: false });

    expect(meic).toMatchObject({ loop: "meic", ledger: "ok", to: "/meic", open: 1, working: 2, entriesToday: 2, worstCase: null });
    expect(meic!.arm).toMatchObject({ armed: true, disarmTime: "16:30", pastDisarm: false, liveEnabled: true, symbol: "XSP" });
    expect(meic!.today).toMatchObject({ trades: 1, gross: 25, fees: 2.6, settlementFees: 5, net: 17.4 });
    expect(meic!.breaker).toMatchObject({ limit: null, tripped: null });
    // Read per arm and per symbol: one pair, `live` on XSP, with the day's one resolved IC and the open one.
    expect(meic!.pairs).toHaveLength(1);
    expect(meic!.pairs[0]).toMatchObject({ arm: "pm-200", symbol: "XSP", open: 1, today: { trades: 1, gross: 25, fees: 2.6, net: 17.4 } });
    // flies' and bwb's ledgers keep no per-arm rows in this payload: nothing is drawn for them.
    expect(flies!.pairs).toEqual([]);
    expect(bwb!.pairs).toEqual([]);

    expect(bwb).toMatchObject({ loop: "bwb", ledger: "ok", open: 1, working: 0, entriesToday: 1, worstCase: -920 });
    expect(bwb!.arm).toMatchObject({ armed: false, stale: true, liveEnabled: false, arm: "bounce", symbol: "SPX" });
    expect(bwb!.today).toMatchObject({ trades: 1, gross: 85, fees: 4.64, settlementFees: 0, net: 80.36 });
    // Unrealised net: (0.80 − 0.50) × 100 − fees to date 2.30.
    expect(bwb!.mark!.value).toBe(27.7);
    expect(bwb!.breaker).toMatchObject({ limit: 100, figure: 80.36, tripped: false });

    for (const l of p.loops.filter((x) => x.ledger === "ok")) {
      const t = l.today!;
      expect(Math.round((t.gross - t.fees - t.settlementRecorded) * 100) / 100).toBe(t.net);
    }

    expect(p.attention).toEqual([]);
    expect(p.suite.armed).toEqual(["flies", "meic"]);
    expect(p.suite.summed).toEqual(["flies", "meic", "bwb"]);
    expect(p.suite.net).toBe(161.76);
    expect(p.suite.gross).toBe(190);
    expect(p.suite.fees).toBe(18.24);
    // flies' settlement is n/r, so the suite's is too -- never the recorded share dressed as the whole.
    expect(p.suite.settlementFees).toBeNull();
    expect(p.suite.trades).toBe(4);
  });

  it("reads a standing ladder arm from an earlier day as armed, as live_gates.standing_arm does", () => {
    writeJson("config/ladder.json", {
      live: { enabled: true, arm: "session", symbols: ["SOXL"], disarm_at: "20:00", arm_persists: true, dry_run: false },
    });
    writeJson("state/ladder-live-arm.json", { date: "2026-10-12", at: "2026-10-12T08:10:00-04:00", persists: true, dry_run: false });
    const arm = () => readLiveToday(config, NOON).loops.find((l) => l.loop === "ladder")!.arm;
    expect(arm()).toMatchObject({ armed: true, stale: false, date: "2026-10-12" });
    // arm_persists off, or a stamp given in dry-run with the loop now live: per-day again, so stale.
    writeJson("config/ladder.json", { live: { enabled: true, arm: "session", symbols: ["SOXL"], disarm_at: "20:00", dry_run: false } });
    expect(arm()).toMatchObject({ armed: false, stale: true });
    writeJson("config/ladder.json", {
      live: { enabled: true, arm: "session", symbols: ["SOXL"], disarm_at: "20:00", arm_persists: true, dry_run: false },
    });
    writeJson("state/ladder-live-arm.json", { date: "2026-10-12", persists: true, dry_run: true });
    expect(arm()).toMatchObject({ armed: false, stale: true });
  });

  it("says a ladder disarm is under way while its record carries the module's mark", () => {
    const cfg = { enabled: true, arm: "session", symbols: ["SOXL"], disarm_at: "20:00", arm_persists: true, dry_run: false };
    writeJson("config/ladder.json", { live: cfg });
    const record = { date: "2026-10-12", persists: true, dry_run: false };
    const arm = () => readLiveToday(config, NOON).loops.find((l) => l.loop === "ladder")!.arm;
    writeJson("state/ladder-live-arm.json", record);
    expect(arm().disarming ?? null).toBeNull();
    writeJson("state/ladder-live-arm.json", { ...record, disarming: { at: "x", actor: "live-loop-disarm", reason: null } });
    expect(arm()).toMatchObject({ armed: true, disarming: { restingBuys: 0 } });
  });

  it("a standing ladder arm is never past disarm: disarm_at ends the session's buys, not the arm", () => {
    const LATE = new Date("2026-10-16T00:30:00Z"); // 20:30 ET on DAY
    const cfg = { enabled: true, arm: "session", symbols: ["SOXL"], disarm_at: "20:00", arm_persists: true, dry_run: false };
    writeJson("config/ladder.json", { live: cfg });
    writeJson("state/ladder-live-arm.json", { date: "2026-10-12", persists: true, dry_run: false });
    const read = () => readLiveToday(config, LATE);
    expect(read().loops.find((l) => l.loop === "ladder")!.arm).toMatchObject({ armed: true, pastDisarm: false, standing: true });
    expect(read().suite.armed).toContain("ladder");
    // A per-day record for today is past its disarm time, and does not stand.
    writeJson("state/ladder-live-arm.json", { date: DAY });
    expect(read().loops.find((l) => l.loop === "ladder")!.arm).toMatchObject({ armed: true, pastDisarm: true, standing: false });
    expect(read().suite.armed).not.toContain("ladder");
  });

  it("marks the ladder's held lots at the recorded bids, net of the buy fees, and n/r while any lot has none", () => {
    writeJson("config/ladder.json", { live: { enabled: true, arm: "session", symbols: ["TQQQ"], disarm_at: "20:00" } });
    populatedLiveLedger(path.join(root, "ladder")).close();
    const lot = (changeAtBid: number | null, at: string | null) => ({
      symbol: null,
      bid: null,
      at,
      source: null,
      valueAtBid: null,
      changeAtBid,
    });
    const marks = (soxl: number | null): LadderLiveSummary => ({
      ok: true,
      error: null,
      liveArm: "session",
      arms: {},
      openLots: {
        "session:TQQQ:2026-10-15:1": lot(-10, `${DAY}T11:58:00-04:00`),
        "session:SOXL:2026-09-20:1": lot(soxl, soxl === null ? null : `${DAY}T11:59:00-04:00`),
      },
    });
    const ladder = (m?: LadderLiveSummary) =>
      readLiveToday(config, NOON, {}, m === undefined ? {} : { ladder: m }).loops.find((l) => l.loop === "ladder")!;
    // -10 + 5 at the bid, gross, less the two buys' fees (0.02 + 0.01): net of fees to date, as every loop's mark.
    expect(ladder(marks(5)).mark).toMatchObject({ value: -5.03, at: `${DAY}T11:59:00-04:00` });
    const p = readLiveToday(config, NOON, {}, { ladder: marks(5) });
    expect(p.suite.unrealised.unmarked).toEqual([]);
    expect(p.suite.unrealised.summed).toContain("ladder");
    expect(ladder(marks(null)).mark).toMatchObject({ value: null });
    // No read of the marks (the module could not be asked): unmarked, never zero.
    expect(ladder().mark).toMatchObject({ value: null });
  });

  it("says when a held ladder lot is at its fund's overnight bid, names the funds still at the recorded one, and flags the suite", () => {
    writeJson("config/ladder.json", { live: { enabled: true, arm: "session", symbols: ["TQQQ"], disarm_at: "20:00" } });
    populatedLiveLedger(path.join(root, "ladder")).close();
    const night = `${DAY}T23:40:05-04:00`;
    const lot = (symbol: string, changeAtBid: number, source: "session" | "overnight", at: string) => ({
      symbol,
      bid: 1,
      at,
      source,
      valueAtBid: 1,
      changeAtBid,
    });
    const marks = (soxl: "session" | "overnight", tqqq: "session" | "overnight"): LadderLiveSummary => ({
      ok: true,
      error: null,
      liveArm: "session",
      arms: {},
      openLots: {
        "session:TQQQ:2026-10-15:1": lot("TQQQ", -10, tqqq, tqqq === "overnight" ? night : `${DAY}T19:59:00-04:00`),
        "session:SOXL:2026-09-20:1": lot("SOXL", 5, soxl, soxl === "overnight" ? night : `${DAY}T19:59:00-04:00`),
      },
    });
    const ladder = (m: LadderLiveSummary) => readLiveToday(config, NOON, {}, { ladder: m }).loops.find((l) => l.loop === "ladder")!;
    const mixed = ladder(marks("overnight", "session")).mark!;
    expect(mixed).toMatchObject({ value: -5.03, at: night, overnight: true });
    expect(mixed.basis).toContain("overnight bid");
    expect(mixed.basis).toContain("(SOXL)");
    expect(mixed.basis).toContain("TQQQ at the latest bid the paper loop recorded");
    const all = ladder(marks("overnight", "overnight")).mark!;
    expect(all.basis).toContain("(SOXL, TQQQ)");
    expect(all.basis).not.toContain("paper loop recorded");
    const none = ladder(marks("session", "session")).mark!;
    expect(none).toMatchObject({ value: -5.03, overnight: false });
    expect(none.basis).not.toContain("overnight");
    expect(readLiveToday(config, NOON, {}, { ladder: marks("overnight", "session") }).suite.unrealised.overnight).toEqual(["ladder"]);
    expect(readLiveToday(config, NOON, {}, { ladder: marks("session", "session") }).suite.unrealised.overnight).toEqual([]);
  });

  it("composes the ladder's live day: its own arm file, its lots as shares, and no mark it does not have", () => {
    writeJson("config/ladder.json", { live: { enabled: true, arm: "session", symbols: ["TQQQ"], disarm_at: "20:00" } });
    writeJson("state/ladder-live-arm.json", { date: DAY, at: `${DAY}T08:10:00-04:00` });
    writeJson("ladder/live_orphans.json", { at: `${DAY}T11:00:00-04:00`, orphans: [{ order_id: 7 }] });
    populatedLiveLedger(path.join(root, "ladder")).close();

    const p = readLiveToday(config, NOON);
    const ladder = p.loops.find((l) => l.loop === "ladder")!;
    expect(ladder).toMatchObject({ ledger: "ok", to: "/ladder/live", open: 2, working: 2, entriesToday: 1 });
    expect(ladder.arm).toMatchObject({
      armed: true,
      stale: false,
      disarmTime: "20:00",
      pastDisarm: false,
      liveEnabled: true,
      arm: "session",
      symbol: "TQQQ",
    });
    // Shares carry no stop and can go to zero: the worst case is what the open lots cost.
    expect(ladder.worstCase).toBe(-1400);
    // The lot sold today, in the money layout: -960 + 998.40 = 38.40 gross, less 0.07 of fees.
    expect(ladder.today).toMatchObject({ trades: 1, gross: 38.4, fees: 0.07, settlementFees: 0, net: 38.33 });
    expect(Math.round((ladder.today!.gross - ladder.today!.fees! - ladder.today!.settlementRecorded) * 100) / 100).toBe(ladder.today!.net);
    // The live ledger keeps no mark on a held lot, so the suite's unrealised total says so and is n/r.
    expect(ladder.mark).toMatchObject({ value: null });
    expect(p.suite.unrealised.value).toBeNull();
    expect(p.suite.unrealised.unmarked).toContainEqual({ loop: "ladder", reason: "2 open, not all marked" });
    // What it holds, in place of a worst case: the lots, their shares and what they cost.
    expect(ladder.holding).toEqual({ lots: 2, shares: 30, cost: 1400 });
    // No daily-loss limit exists for it: the breaker says so rather than reading as clear.
    expect(ladder.breaker).toMatchObject({ limit: null, tripped: null });
    expect(ladder.orphans).toEqual({ at: `${DAY}T11:00:00-04:00`, count: 1 });
    expect(p.attention.filter((a) => a.loop === "ladder").map((a) => a.kind)).toEqual(["orphaned_orders"]);
    expect(p.suite.summed).toEqual(["ladder"]);
    expect(p.suite.net).toBe(38.33);
    expect(p.suite.armed).toEqual(["ladder"]);
    // The pairs add back up to the loop: every open lot and every lot sold today sits in exactly one.
    expect(ladder.pairs.reduce((s, x) => s + x.open, 0)).toBe(ladder.open);
    expect(ladder.pairs.reduce((s, x) => s + x.today.trades, 0)).toBe(ladder.today!.trades);
    expect(ladder.pairs.length).toBeGreaterThan(0);
  });

  it("reads MEIC's day per arm and per symbol, the arm from the filled attempt, never the ledger's 'live' tag", () => {
    writeJson("config/meic.json", { enable_live_trading: true, live: { symbol: "XSP", arm: "pm-200" } });
    const m = meicLedger();
    const resolved = {
      trade_date: DAY,
      status: "expired",
      net_credit: 0.25,
      put_credit: 0.1,
      call_credit: 0.15,
      settlement_fees: 1,
      exit_reason: "expired",
    };
    insert(m, "ic_trades", { ...IC, ...resolved, id: 1, ic_order_id: "O1", symbol: "XSP", pnl: 30, fees: 3 });
    insert(m, "ic_trades", { ...IC, ...resolved, id: 2, ic_order_id: "O2", symbol: "XSP", pnl: -20, fees: 3 });
    insert(m, "ic_trades", { ...IC, ...resolved, id: 3, ic_order_id: "O3", symbol: "SPX", pnl: 10, fees: 3 });
    insert(m, "ic_trades", { ...IC, ...resolved, id: 4, symbol: "XSP", pnl: 5, fees: 3 });
    // A pair with only an open position still appears, with no resolved trade.
    insert(m, "ic_trades", {
      ...IC,
      id: 5,
      trade_date: DAY,
      status: "open",
      ic_order_id: "O5",
      symbol: "XSP",
      net_credit: 0.3,
      put_credit: 0.1,
      call_credit: 0.2,
    });
    // The ledger's own `arm` is 'live' on every row above; the arm each ran is its filled attempt's. Row 4 has none
    // (an older ledger, before attempts were journaled), so its arm is not recorded.
    attempt(m, "O1", "pm-200");
    attempt(m, "O2", "control");
    attempt(m, "O3", "pm-200", "SPX");
    attempt(m, "O5", "bp-5k");
    m.close();

    const meic = readLiveToday(config, NOON).loops.find((l) => l.loop === "meic")!;
    // No arm recorded first, then arm then symbol: stable whatever order the ledger returns.
    expect(meic.pairs.map((x) => `${x.arm ?? "top"}/${x.symbol}`)).toEqual([
      "top/XSP",
      "bp-5k/XSP",
      "control/XSP",
      "pm-200/SPX",
      "pm-200/XSP",
    ]);
    const by = (arm: string | null, symbol: string) => meic.pairs.find((x) => x.arm === arm && x.symbol === symbol)!;
    expect(by("pm-200", "XSP").today).toMatchObject({ trades: 1, gross: 30, net: 27 });
    expect(by("control", "XSP").today.net).toBe(-23);
    expect(by("bp-5k", "XSP")).toMatchObject({ open: 1, today: { trades: 0, net: 0 } });
    // The loop's day is the pairs added up, and no more: nothing is lost in the split.
    const net = meic.pairs.reduce((s, x) => s + (x.today.net ?? 0), 0);
    expect(Math.round(net * 100) / 100).toBe(meic.today!.net);
    expect(meic.pairs.reduce((s, x) => s + x.today.trades, 0)).toBe(meic.today!.trades);
  });

  it("pairsOf makes a pair's net n/r when one of its rows never recorded fees, and leaves other pairs alone", () => {
    const pairs = pairsOf(
      [
        { arm: "a", symbol: "SPX", gross: 10, fees: 2, settlementFees: 0 },
        { arm: "a", symbol: "SPX", gross: 5, fees: null, settlementFees: null },
        { arm: "b", symbol: "SPX", gross: 7, fees: 1, settlementFees: 0 },
      ],
      [],
      "basis",
    );
    expect(pairs.find((x) => x.arm === "a")!.today).toMatchObject({ trades: 2, fees: null, net: null, feesTrades: 1 });
    expect(pairs.find((x) => x.arm === "b")!.today).toMatchObject({ trades: 1, fees: 1, net: 6 });
    expect(pairsOf([], [], "basis")).toEqual([]);
  });

  it("raises every attention item from its own file or ledger state", () => {
    writeJson("config/flies.json", { live: { daily_loss_halt_dollars: 50 } });
    fs.writeFileSync(path.join(root, "state", "halt-live.flag"), "");
    const f = fliesLedger();
    fly(f, "loss", { gross_pnl: -60, fees: 6, pnl: -66 });
    // Left open from yesterday: settlement overdue.
    fly(f, "old", { trade_date: "2026-10-14", status: "open" });
    f.close();
    writeJson("flies/live_orphans.json", { at: `${DAY}T11:00:00-04:00`, orphans: [{ order_id: 7, status: "Live" }] });
    writeJson("flies/live_held.json", { unresolved: { "ext-1": {} }, unrecorded: {} });
    writeJson("flies/live_broker_health.json", { failing_since: `${DAY}T11:30:00-04:00`, failures: 4, last_error: "timeout" });

    const m = meicLedger();
    insert(m, "ic_trades", { ...IC, id: 1, trade_date: "2026-10-13", status: "pending", net_credit: 0.3 });
    m.close();
    // A bwb ledger that is not a database: a failed read, not an absent one.
    fs.writeFileSync(path.join(root, "bwb", "live_trades.db"), "not a database");

    const p = readLiveToday(config, NOON);
    expect(p.halted).toBe(true);
    expect(p.attention.map((a) => [a.loop, a.kind])).toEqual([
      ["flies", "orphaned_orders"],
      ["flies", "held_submission"],
      ["flies", "daily_loss_breaker"],
      ["flies", "overdue_settlement"],
      ["flies", "broker_failing"],
      ["meic", "overdue_settlement"],
      ["bwb", "ledger_unreadable"],
    ]);
    expect(p.loops[0]!.breaker).toMatchObject({ limit: 50, figure: -66, tripped: true });
    expect(p.loops[0]!.overdue).toEqual([{ session: "2026-10-14", positions: 1, pendingEntries: 0 }]);
    expect(p.loops[1]!.overdue).toEqual([{ session: "2026-10-13", positions: 0, pendingEntries: 1 }]);
    expect(p.loops[2]!.ledger).toBe("failed");
    // One loop unread makes the total n/r, not a total of the other two.
    expect(p.suite.net).toBeNull();
    expect(p.suite.excluded).toContainEqual({ loop: "bwb", reason: "the live ledger could not be read" });
  });

  it("marks a disabled module holding nothing as retired, and an open position brings it back", () => {
    writeJson("config.json", { modules: { flies: { enabled: false }, meic: { enabled: true } } });
    const quiet = readLiveToday(config, NOON);
    expect(quiet.loops.map((l) => [l.loop, l.moduleEnabled, l.retired])).toEqual([
      ["flies", false, true],
      ["meic", true, false],
      ["bwb", null, false], // a module the config does not name is not called off
      ["ladder", null, false],
      ["earnings", null, false],
    ]);
    const db = fliesLedger();
    fly(db, "F1", { status: "open", trade_date: DAY });
    db.close();
    closePooledDbs();
    const open = readLiveToday(config, NOON).loops[0]!;
    expect(open.open).toBeGreaterThan(0);
    expect(open.retired).toBe(false);
  });

  describe("earnings", () => {
    const at = (hhmm: string, day = DAY) => Date.parse(`${day}T${hhmm}:00-04:00`) / 1000;
    function ledger(): Database.Database {
      fs.mkdirSync(path.join(root, "data", "earnings"), { recursive: true });
      const db = new Database(path.join(root, "data", "earnings", "live_trades.db"));
      db.exec(`CREATE TABLE trades (order_id TEXT PRIMARY KEY, symbol TEXT, expiration TEXT, pnl REAL, opened_at REAL, closed_at REAL,
          capital_at_risk REAL, entry_cost REAL, exit_cost REAL, settlement_fees REAL);
        CREATE TABLE position_marks (id INTEGER PRIMARY KEY, order_id TEXT, marked_at REAL, unrealized_pnl REAL, usable INTEGER);
        CREATE TABLE live_orders (client_id TEXT PRIMARY KEY, final INTEGER);
        CREATE TABLE live_decisions (id INTEGER PRIMARY KEY, decided_at REAL, session_date TEXT, symbol TEXT, action TEXT, reason TEXT, detail_json TEXT);`);
      return db;
    }
    const read = () => readLiveToday(config, NOON).loops.find((l) => l.loop === "earnings")!;

    it("reads its own live ledger: the day's net after fees, what is held at its last usable mark, and the journal", () => {
      const db = ledger();
      const trade = { symbol: "KO", expiration: "2030-01-18", capital_at_risk: 300, entry_cost: 4 };
      insert(db, "trades", {
        ...trade,
        order_id: "a",
        pnl: 60,
        opened_at: at("15:55", "2026-10-01"),
        closed_at: at("09:45"),
        exit_cost: 5,
        settlement_fees: 2,
      });
      insert(db, "trades", { ...trade, order_id: "b", opened_at: at("10:00") });
      insert(db, "trades", { ...trade, order_id: "old", pnl: 999, opened_at: 1, closed_at: 2, exit_cost: 5 });
      insert(db, "position_marks", { order_id: "b", marked_at: at("11:00"), unrealized_pnl: 20, usable: 1 });
      insert(db, "position_marks", { order_id: "b", marked_at: at("11:30"), unrealized_pnl: -500, usable: 0 });
      insert(db, "live_orders", { client_id: "x", final: 0 });
      // As `live_tick` writes them: an accepted entry has a detail and no reason.
      const said = (action: string, reason: string | null, detail: object | null) =>
        insert(db, "live_decisions", {
          decided_at: at("11:00"),
          session_date: DAY,
          symbol: "KO",
          action,
          reason,
          detail_json: detail === null ? null : JSON.stringify(detail),
        });
      said("refused", "after_selection", null);
      said("entry", null, { price: 1.05, worst_case: 395, ok: true, validated: true });
      said("entry_refused", "broker_refused", { price: 1.05, ok: false, validated: true, error: "margin check failed" });
      said("entry", null, { price: 1.05, ok: true, validated: false });
      insert(db, "live_decisions", { decided_at: 1, session_date: "2026-01-02", symbol: "PEP", action: "dry_run", reason: "another day" });
      db.close();
      const l = read();
      expect(l).toMatchObject({ ledger: "ok", open: 1, working: 1, entriesToday: 1, worstCase: -300, overdue: [] });
      expect(l.today).toMatchObject({ trades: 1, gross: 60, fees: 7, settlementFees: 2, net: 51 });
      expect(l.mark!.value).toBe(16);
      expect(l.journal!.map((j) => [j.symbol, j.action, j.reason])).toEqual([
        ["KO", "refused", "after selection"],
        ["KO", "entry", "priced at 1.05; the broker's dry run accepted it; worst case $395.00"],
        ["KO", "entry_refused", "broker refused; priced at 1.05; the broker's dry run refused it; margin check failed"],
        ["KO", "entry", "priced at 1.05; the broker was not asked"],
      ]);
      expect(readLiveToday(config, NOON).suite).toMatchObject({ net: 51, summed: ["earnings"] });
    });

    it("an unrecorded fee, risk or mark is n/r, and a condor held past its expiry is overdue", () => {
      const db = ledger();
      insert(db, "trades", {
        order_id: "a",
        symbol: "KO",
        expiration: "2020-01-17",
        pnl: 60,
        opened_at: 1,
        closed_at: at("09:45"),
        entry_cost: 4,
      });
      insert(db, "trades", { order_id: "b", symbol: "KO", expiration: "2020-01-17", opened_at: 1 });
      db.close();
      const l = read();
      expect(l.today).toMatchObject({ gross: 60, fees: null, net: null });
      expect([l.worstCase, l.mark!.value]).toEqual([null, null]);
      expect(l.overdue).toEqual([{ session: "2020-01-17", positions: 1, pendingEntries: 0 }]);
    });

    it("a standing arm from an earlier day is armed; without arm_persists the same record is stale", () => {
      fs.mkdirSync(path.join(root, "state"), { recursive: true });
      writeJson("state/earnings-live-arm.json", { date: "2026-01-05", at: "x", persists: true, dry_run: true });
      writeJson("config/earnings.json", { live: { enabled: true, arm_persists: true, dry_run: true, disarm_at: "10:00" } });
      expect(read().arm).toMatchObject({
        armed: true,
        standing: true,
        stale: false,
        pastDisarm: false,
        liveEnabled: true,
        disarmTime: "10:00",
      });
      writeJson("config/earnings.json", { live: { enabled: true, dry_run: true, disarm_at: "10:00" } });
      expect(read().arm).toMatchObject({ armed: false, standing: false, stale: true });
    });
  });

  it("an arm record past the disarm time is not counted as armed", () => {
    writeJson("config/meic.json", { live: { disarm_time: "11:00" } });
    writeJson("state/meic-live-arm.json", { date: DAY });
    const p = readLiveToday(config, NOON);
    expect(p.loops[1]!.arm).toMatchObject({ armed: true, pastDisarm: true });
    expect(p.suite.armed).toEqual([]);
  });

  it("is served at GET /api/live/today", async () => {
    const app = Fastify();
    registerSecurity(app);
    registerLiveRoutes(app, config);
    await app.ready();
    const res = await app.inject({ method: "GET", url: "/api/live/today", headers: { host: "127.0.0.1:5070" } });
    expect(res.statusCode).toBe(200);
    expect(res.json().loops.map((l: { loop: string }) => l.loop)).toEqual(["flies", "meic", "bwb", "ladder", "earnings"]);
    await app.close();
  });

  it("marks the ladder on the page's poll from the module's summary --live, asked once over both ledgers", async () => {
    writeJson("config/ladder.json", { live: { enabled: true, arm: "session", symbols: ["TQQQ"], disarm_at: "20:00" } });
    populatedLiveLedger(path.join(root, "ladder")).close();
    const seen: string[][] = [];
    setLadderCaller(async (db, verb, extra = []) => {
      seen.push([verb, ...extra]);
      const lot = (c: number) => ({ position_id: "", bid: 1, at: `${DAY}T11:59:00-04:00`, value_at_bid: 1, change_at_bid: c });
      return {
        ok: true,
        json: {
          ok: true,
          live_arm: "session",
          arms: {},
          open_lots: [
            { ...lot(-10), position_id: "session:TQQQ:2026-10-15:1" },
            { ...lot(5), position_id: "session:SOXL:2026-09-20:1" },
          ],
        },
        error: null,
      };
    });
    const app = Fastify();
    registerSecurity(app);
    registerLiveRoutes(app, config);
    await app.ready();
    const get = async () =>
      (await app.inject({ method: "GET", url: "/api/live/today", headers: { host: "127.0.0.1:5070" } }))
        .json()
        .loops.find((l: { loop: string }) => l.loop === "ladder");
    expect((await get()).mark).toMatchObject({ value: -5.03 });
    expect((await get()).holding).toEqual({ lots: 2, shares: 30, cost: 1400 });
    await app.close();
    expect(seen).toEqual([["summary", "--live", "--live-db", path.join(root, "ladder", "live_trades.db")]]);
  });

  describe("each loop's dry-run posture", () => {
    const READY = { ready: true, blockers: [], warnings: [] };
    const gate = { name: "arm.record", ok: true, reason: "ok", blocks: "all" };
    const today = async () => {
      const app = Fastify();
      registerSecurity(app);
      registerLiveRoutes(app, config);
      await app.ready();
      const res = await app.inject({ method: "GET", url: "/api/live/today", headers: { host: "127.0.0.1:5070" } });
      await app.close();
      return Object.fromEntries((res.json().loops as Array<{ loop: string; dryRun: string | null }>).map((l) => [l.loop, l.dryRun]));
    };

    it("is each loop's own status answer: MEIC's dry_run, the ladder's mode; flies and bwb have none", async () => {
      setMeicStatusCaller(() => ({ ok: true, json: { ok: true, arm_ready: READY, dry_run: true }, error: null }));
      setLadderLiveCaller(() => ({ ok: true, json: { ok: true, ready: true, dry_run: false, gates: [gate] }, error: null }));
      setEarningsLiveCaller(() => ({ ok: true, json: { ok: true, dry_run: true, gates: [gate] }, error: null }));
      expect(await today()).toEqual({ flies: null, meic: "dry-run", bwb: null, ladder: "live", earnings: "dry-run" });
    });

    it("is unknown, never dry run, when a status cannot be read or does not say", async () => {
      expect(await today()).toEqual({ flies: null, meic: "unknown", bwb: null, ladder: "unknown", earnings: "unknown" });
      resetMeicStatusCache();
      // An older MEIC build that omits dry_run: not "false", not "true".
      setMeicStatusCaller(() => ({ ok: true, json: { ok: true, arm_ready: READY }, error: null }));
      expect((await today())["meic"]).toBe("unknown");
      // The same for the ladder: a status without dry_run is the module's default reading, not its answer.
      setLadderLiveCaller(() => ({
        ok: true,
        json: { ok: true, ready: true, gates: [{ name: "arm.record", ok: true, reason: "ok", blocks: "all" }] },
        error: null,
      }));
      resetLadderLiveStatusCache();
      expect((await today())["ladder"]).toBe("unknown");
    });

    it("a status read that throws leaves the page up, that loop unknown", async () => {
      setMeicStatusCaller(() => {
        throw new Error("spawn failed");
      });
      setLadderLiveCaller(() => {
        throw new Error("spawn failed");
      });
      expect(await today()).toEqual({ flies: null, meic: "unknown", bwb: null, ladder: "unknown", earnings: "unknown" });
    });

    it("a second login reads its own status", async () => {
      writeJson("config/meic.json", { live_accounts: { alt: { enabled: true, symbol: "XSP" } } });
      writeJson("config.json", { broker: { logins: [{ name: "alt" }] } });
      setMeicStatusCaller((login) => ({ ok: true, json: { ok: true, arm_ready: READY, dry_run: login ? false : true }, error: null }));
      const got = await today();
      expect(got["meic"]).toBe("dry-run");
      expect(got["meic.alt"]).toBe("live");
    });
  });
});
