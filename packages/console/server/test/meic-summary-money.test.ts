import { describe, it, expect, beforeAll } from "vitest";
import fs from "node:fs";
import os from "node:os";
import path from "node:path";
import Database from "better-sqlite3";
import type { ConsoleConfig } from "../src/config.js";
import { readMeicSummary, summariseExits } from "../src/readers/meic.js";

/**
 * The summary slide's money, pinned on a fixture ledger against the suite's money layout: stop
 * debits in whole-position dollars, settlement n/r rather than a partial sum, settled-only
 * populations, windows that follow the page's session, a by-arm card the arm select does not
 * narrow, gate counts per arm AND symbol, and a ledger with no attempts table still reading.
 */

let config: ConsoleConfig;
const DAY = "2026-10-14"; // a Wednesday; its week is 10-12..10-18
const ALL_ERAS = { symbol: null, profile: null, era: "ALL" };

const TRADES = `
  CREATE TABLE ic_trades (
    id INTEGER PRIMARY KEY, ic_order_id TEXT, trade_date TEXT, arm TEXT, symbol TEXT, status TEXT,
    pnl REAL, fees REAL, settlement_fees REAL, slippage_dollars REAL, net_credit REAL,
    dollar_multiplier REAL, quantity INTEGER, wing_width REAL, put_credit REAL, call_credit REAL,
    put_stop_cost REAL, call_stop_cost REAL, put_settle_value REAL, call_settle_value REAL,
    entry_time TEXT, call_delta_at_entry REAL, exit_reason TEXT
  );
  CREATE TABLE ic_spread_legs (id INTEGER PRIMARY KEY, ic_order_id TEXT, side TEXT, status TEXT);`;

function seed(db: Database.Database): void {
  const t = db.prepare(
    `INSERT INTO ic_trades (ic_order_id, trade_date, arm, symbol, status, pnl, fees, settlement_fees,
       net_credit, dollar_multiplier, quantity, wing_width, put_credit, call_credit, put_stop_cost,
       entry_time, call_delta_at_entry)
     VALUES (?, ?, ?, ?, ?, ?, ?, ?, 1.0, 100, 1, 5, 0.5, 0.5, ?, ?, 0.12)`,
  );
  const leg = db.prepare("INSERT INTO ic_spread_legs (ic_order_id, side, status) VALUES (?, ?, ?)");
  // settled bp-25k SPX, put side stopped at an exit price of 1.50 a share
  t.run("t1", DAY, "bp-25k", "SPX", "stopped", 100, 10, 2, 1.5, `${DAY}T12:10:00`);
  leg.run("t1", "put", "stopped");
  leg.run("t1", "call", "expired");
  // an OPEN bp-25k SPX condor in the same hour: no money, no leg counts, no average dilution.
  // Its entry fees are on the row already, as the ledger writes them at the fill.
  t.run("t2", DAY, "bp-25k", "SPX", "open", null, 4, null, null, `${DAY}T12:20:00`);
  leg.run("t2", "put", "open");
  leg.run("t2", "call", "open");
  // settled live-shadow XSP
  t.run("t3", DAY, "live-shadow", "XSP", "expired", 50, 5, 1, null, `${DAY}T13:05:00`);
  leg.run("t3", "put", "expired");
  leg.run("t3", "call", "expired");
  // same week, settlement split never recorded
  t.run("t4", "2026-10-13", "bp-25k", "SPX", "expired", 20, 3, null, null, "2026-10-13T12:40:00");
  // a month earlier, outside the week
  t.run("t5", "2026-09-01", "bp-25k", "SPX", "expired", 40, 4, 1, null, "2026-09-01T12:40:00");
  // a month before that, its fees never recorded
  t.run("t6", "2026-08-04", "bp-25k", "SPX", "expired", 30, null, null, null, "2026-08-04T12:40:00");
}

beforeAll(() => {
  const tmp = fs.mkdtempSync(path.join(os.tmpdir(), "console-meicsummary-money-"));
  const dir = path.join(tmp, "meic");
  fs.mkdirSync(dir, { recursive: true });

  const paper = new Database(path.join(dir, "paper_trades.db"));
  paper.exec(TRADES);
  paper.exec(`CREATE TABLE entry_attempts (
    id INTEGER PRIMARY KEY, trade_date TEXT, arm TEXT, symbol TEXT, outcome TEXT, block_detail TEXT,
    gex_net REAL, iv_rank REAL, session_quality TEXT)`);
  seed(paper);
  const a = paper.prepare("INSERT INTO entry_attempts (trade_date, arm, symbol, outcome) VALUES (?, ?, ?, ?)");
  a.run(DAY, "bp-25k", "SPX", "filled");
  a.run(DAY, "bp-25k", "SPX", "gate_blocked");
  a.run(DAY, "bp-25k", "SPX", "gate_blocked");
  for (let i = 0; i < 5; i += 1) a.run(DAY, "bp-25k", "XSP", "gate_blocked");
  a.run(DAY, "live-shadow", "XSP", "filled");
  paper.close();

  // The live ledger has no entry_attempts table at all.
  const live = new Database(path.join(dir, "meic_trades.db"));
  live.exec(TRADES);
  seed(live);
  live.close();

  config = {
    port: 0,
    paths: {
      cherrypick: tmp,
      streamCacheDb: path.join(tmp, "stream_cache.db"),
      watchdogLast: path.join(tmp, "watchdog.last.json"),
      orchestratorConfig: path.join(tmp, "config.json"),
      consoleData: path.join(tmp, "console"),
      meicDir: dir,
      fliesDir: path.join(tmp, "flies"),
      earningsDir: path.join(tmp, "earnings"),
      gexDir: path.join(tmp, "gex"),
      reviewDir: path.join(tmp, "review"),
      manageDir: path.join(tmp, "manage"),
      overviewDir: path.join(tmp, "overview"),
      technicalsDir: path.join(tmp, "technicals"),
      meicRiskConfig: path.join(tmp, "config.risk.json"),
      fliesConfig: path.join(tmp, "config", "flies.json"),
    },
  };
});

describe("the MEIC summary's money", () => {
  it("prices the stop as a whole-position debit and counts only settled condors' legs", () => {
    const s = readMeicSummary(config, "paper", ALL_ERAS, "day", DAY);
    const put = s.legs.find((l) => l.side === "put")!;
    expect(put.stopCost).toBe(150); // 1.50 a share x 100 x 1, not 1.5
    expect(put.stopped).toBe(1);
    expect(put.expired + put.stopped + put.settled + put.other).toBe(2); // t1, t3; the open t2 is out
  });

  it("states settlement when every row recorded it, and n/r with fees holding the total when one did not", () => {
    const day = readMeicSummary(config, "paper", ALL_ERAS, "day", DAY);
    expect(day.hero.settlement).toBe(3);
    expect(day.hero.fees).toBe(12); // 15 total less the 3 recorded settlement
    expect(day.hero.net).toBe(135);
    const week = readMeicSummary(config, "paper", ALL_ERAS, "week", DAY);
    expect(week.hero.settlement).toBeNull();
    expect(week.hero.fees).toBe(18); // the whole fee total, settlement unsplit inside it
    expect(week.hero.net).toBe(152);
  });

  it("counts the settled condors whose fees were never recorded, so a net is never gross less $0", () => {
    expect(readMeicSummary(config, "paper", ALL_ERAS, "day", DAY).hero.feesMissing).toBe(0);
    const aug = readMeicSummary(config, "paper", ALL_ERAS, "day", "2026-08-04");
    expect(aug.hero.trades).toBe(1);
    expect(aug.hero.feesMissing).toBe(1);
    expect(aug.hero.net).toBeNull();
    expect(aug.captureRawPct).toBeNull();
    expect(aug.returnOnRisk.capitalAtRisk).toBe(400); // the row has capital, so only the net guard nulls the ratio
    expect(aug.returnOnRisk.rorRawPct).toBeNull();
    expect(aug.returnOnRisk.rorPct).toBeNull();
    // Every figure read from the net per condor counts those fees at $0 too, so none is stated.
    expect(aug.hero.shape?.mean ?? null).toBeNull();
    expect(aug.hero.shape?.ci95 ?? null).toBeNull();
    expect(aug.hero.winPct).toBeNull();
  });

  it("widens week, month and year from the page's session, not from today", () => {
    expect(readMeicSummary(config, "paper", ALL_ERAS, "week", DAY).window).toMatchObject({ from: "2026-10-12", to: "2026-10-18" });
    expect(readMeicSummary(config, "paper", ALL_ERAS, "month", DAY).window).toMatchObject({ from: "2026-10-01", to: "2026-10-31" });
    expect(readMeicSummary(config, "paper", ALL_ERAS, "year", DAY).window).toMatchObject({ from: "2026-01-01", to: "2026-12-31" });
    expect(readMeicSummary(config, "paper", ALL_ERAS, "week", "2026-09-01").hero.trades).toBe(1); // t5's own week
  });

  it("averages an entry hour over its settled trades only", () => {
    const s = readMeicSummary(config, "paper", ALL_ERAS, "day", DAY);
    const noon = s.entryTime.find((b) => b.hour === "12")!;
    expect(noon.count).toBe(2); // t1 settled, t2 open
    expect(noon.avg).toBe(90); // t1's 100 - 10, not (90 + 0) / 2
  });

  it("keeps every arm on the by-arm card when an arm is selected, with gate counts per arm and symbol", () => {
    const s = readMeicSummary(config, "paper", { ...ALL_ERAS, profile: "bp-25k" }, "day", DAY);
    expect(s.hero.trades).toBe(1); // the hero DOES narrow to bp-25k
    const rows = s.arms.map((a) => `${a.arm}/${a.symbol}`).sort();
    expect(rows).toEqual(["bp-25k/SPX", "live-shadow/XSP"]);
    const bp = s.arms.find((a) => a.arm === "bp-25k")!;
    expect(bp.evaluated).toBe(3); // SPX only; its 5 XSP refusals belong to no row here
    expect(bp.filled).toBe(1);
  });

  it("foots the by-arm card to the hero, leaving an open condor's entry fees out of both", () => {
    for (const range of ["day", "week", "month"] as const) {
      const s = readMeicSummary(config, "paper", ALL_ERAS, range, DAY);
      const arms = s.arms.reduce((sum, a) => sum + a.net!, 0);
      expect(Math.round(arms * 100)).toBe(Math.round(s.hero.net! * 100));
    }
    // Every era takes in t6, whose fees were never recorded: its net is n/r, with nothing to foot to.
    const all = readMeicSummary(config, "paper", ALL_ERAS, "all", DAY);
    expect(all.hero.net).toBeNull();
    // An arm with a fee-less condor is n/r too, as the hero is: a sum would count t6's fees at $0.
    expect(all.arms.find((a) => a.arm === "bp-25k")!.net).toBeNull();
    // An arm whose every condor recorded its fees keeps its own sum, never plugged to a null total.
    expect(all.arms.find((a) => a.arm === "live-shadow")!.net).toBe(45);
    const bp = readMeicSummary(config, "paper", ALL_ERAS, "day", DAY).arms.find((a) => a.arm === "bp-25k")!;
    expect(bp.net).toBe(90); // t1's 100 - 10; t2's 4 of entry fees wait for it to settle
  });

  it("reads a ledger with no entry_attempts table instead of blanking the slide", () => {
    const s = readMeicSummary(config, "live", ALL_ERAS, "day", DAY);
    expect(s.hero.trades).toBe(2);
    expect(s.evaluations.evaluated).toBe(0);
    expect(s.arms.map((a) => a.arm).sort()).toEqual(["bp-25k", "live-shadow"]);
  });
});

describe("how the premium became the gross", () => {
  const row = (over: Record<string, unknown>) => ({
    pnl: 100,
    status: "expired",
    exit_reason: "expired_settlement",
    net_credit: 1.0,
    put_credit: 0.4,
    call_credit: 0.6,
    mult: 100,
    put_stop_cost: null,
    call_stop_cost: null,
    put_settle_value: 0,
    call_settle_value: 0,
    ...over,
  });
  const foots = (rows: Array<Record<string, unknown>>) => {
    const { total } = summariseExits(rows);
    const gross = rows.reduce((n, r) => n + Number(r["pnl"]), 0);
    expect(total.premium - total.stops - total.settled - total.early).toBeCloseTo(gross, 6);
    return summariseExits(rows);
  };

  it("counts a side held to the bell and settled in the money at its settle value", () => {
    const e = foots([row({}), row({ call_settle_value: 5, pnl: -400 })]);
    expect(e.total).toEqual({ premium: 200, stops: 0, settled: 500, early: 0, earlyTrades: 0 });
    expect(e.settledBySide).toEqual({ put: 0, call: 500 });
  });

  it("counts a stopped side at its stop, never also at what holding it would have cost", () => {
    const e = foots([
      row({ status: "stopped", exit_reason: "stopped+expired_settlement", put_stop_cost: 1.5, put_settle_value: 3, pnl: -50 }),
    ]);
    expect(e.total).toEqual({ premium: 100, stops: 150, settled: 0, early: 0, earlyTrades: 0 });
  });

  it("never counts a force-closed condor's settle value: what closing cost is on the early line", () => {
    const e = foots([row({ status: "force_closed", exit_reason: "force_close_fomc", call_settle_value: 5, pnl: 28 })]);
    expect(e.total).toEqual({ premium: 100, stops: 0, settled: 0, early: 72, earlyTrades: 1 });
  });

  it("counts only the stopped side of a condor whose other side is still held", () => {
    // The ledger books the stopped side alone: (0.40 − 1.50) × 100.
    const e = foots([
      row({ status: "partial", exit_reason: null, put_stop_cost: 1.5, put_settle_value: null, call_settle_value: null, pnl: -110 }),
    ]);
    expect(e.total).toEqual({ premium: 40, stops: 150, settled: 0, early: 0, earlyTrades: 0 });
    expect(e.premiumBySide).toEqual({ put: 40, call: 0 });
  });

  it("leaves a half-stopped condor's held side out of the leg outcomes", () => {
    const db = new Database(path.join(config.paths.meicDir, "paper_trades.db"));
    db.prepare(
      `INSERT INTO ic_trades (ic_order_id, trade_date, arm, symbol, status, pnl, fees, net_credit, dollar_multiplier, quantity, wing_width,
         put_credit, call_credit, put_stop_cost, entry_time)
       VALUES ('t10', '2026-06-16', 'bp-25k', 'SPX', 'partial', -110, 7, 1.0, 100, 1, 5, 0.4, 0.6, 1.5, '2026-06-16T12:00:00')`,
    ).run();
    db.prepare("INSERT INTO ic_spread_legs (ic_order_id, side, status) VALUES ('t10', 'put', 'stopped'), ('t10', 'call', 'open')").run();
    db.close();
    const s = readMeicSummary(config, "paper", ALL_ERAS, "day", "2026-06-16");
    expect(s.legs.find((l) => l.side === "put")).toMatchObject({ credit: 40, stopped: 1, other: 0, paidBack: 150 });
    expect(s.legs.find((l) => l.side === "call")).toMatchObject({ credit: 0, expired: 0, settled: 0, other: 0, paidBack: 0 });
  });

  it("foots where the rounded credit and its sides differ by a cent", () => {
    // 0.333 + 0.333 = 0.666, recorded as 0.67: the sides are what the gross was booked on.
    const e = foots([row({ net_credit: 0.67, put_credit: 0.333, call_credit: 0.333, pnl: 66.6 })]);
    expect(e.total.early).toBe(0);
  });

  it("reads a leg the ledger calls expired as settled when it finished in the money", () => {
    const db = new Database(path.join(config.paths.meicDir, "paper_trades.db"));
    db.prepare(
      `INSERT INTO ic_trades (ic_order_id, trade_date, arm, symbol, status, exit_reason, pnl, fees, settlement_fees, net_credit,
         dollar_multiplier, quantity, wing_width, put_credit, call_credit, put_settle_value, call_settle_value, entry_time)
       VALUES ('t9', '2026-07-14', 'bp-25k', 'SPX', 'expired', 'expired_settlement', -400, 7, 5, 1.0, 100, 1, 5, 0.5, 0.5, 0, 5, '2026-07-14T12:00:00')`,
    ).run();
    for (const side of ["put", "call"]) {
      db.prepare("INSERT INTO ic_spread_legs (ic_order_id, side, status) VALUES ('t9', ?, 'expired')").run(side);
    }
    db.close();
    const s = readMeicSummary(config, "paper", ALL_ERAS, "day", "2026-07-14");
    expect(s.legs.find((l) => l.side === "call")).toMatchObject({ expired: 0, settled: 1, settleCost: 500, stopCost: 0 });
    expect(s.legs.find((l) => l.side === "put")).toMatchObject({ expired: 1, settled: 0, settleCost: 0 });
    expect(s.exits).toEqual({ premium: 100, stops: 0, settled: 500, early: 0, earlyTrades: 0 });
    expect(s.hero.gross).toBe(-400);
    expect(s.pairs).toMatchObject({ trades: 1, clean: 0 }); // one side settled in the money: not a clean pair
  });
});
