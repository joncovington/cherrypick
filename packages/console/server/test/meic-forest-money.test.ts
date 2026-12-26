import { describe, it, expect, beforeAll } from "vitest";
import fs from "node:fs";
import os from "node:os";
import path from "node:path";
import Database from "better-sqlite3";
import type { ConsoleConfig } from "../src/config.js";
import { readMeicForest } from "../src/readers/meic.js";

/**
 * The forest gives each condor its own money, so the tab's rows add up: the payoff at the price drawn, the
 * gross, trading fees with settlement taken out, and settlement. The settle is named only where the ledger
 * recorded one.
 */

let config: ConsoleConfig;
const DAY = "2026-10-30";

beforeAll(() => {
  const tmp = fs.mkdtempSync(path.join(os.tmpdir(), "console-meicmoney-"));
  const dir = path.join(tmp, "meic");
  fs.mkdirSync(dir, { recursive: true });
  const db = new Database(path.join(dir, "paper_trades.db"));
  db.exec(`
    CREATE TABLE ic_trades (
      id INTEGER PRIMARY KEY, ic_order_id TEXT, trade_date TEXT, arm TEXT, symbol TEXT,
      put_strike REAL, call_strike REAL, wing_width REAL, net_credit REAL, quantity INTEGER,
      put_credit REAL, call_credit REAL, put_stop_cost REAL, call_stop_cost REAL, settle_underlying REAL,
      put_settle_value REAL, call_settle_value REAL, settlement_fees REAL,
      status TEXT, underlying_price_entry REAL, pnl REAL, fees REAL, entry_time TEXT, exit_reason TEXT
    );
  `);
  const ins = db.prepare(
    `INSERT INTO ic_trades (ic_order_id, trade_date, arm, symbol, put_strike, call_strike, wing_width, net_credit,
                            quantity, status, underlying_price_entry, exit_reason, pnl, fees, settlement_fees, settle_underlying)
     VALUES (?, ?, 'a', 'SPX', 7530, 7595, 10, 2.2, 1, ?, 7561.67, ?, ?, ?, ?, ?)`,
  );
  // Settled at 7598.42, between two strikes of the grid.
  ins.run("settled", DAY, "expired", "expired_settlement", -122, 12, 5, 7598.42);
  ins.run("early", DAY, "force_closed", "force_close_fomc", 60, 7, null, 7570);
  ins.run("fomc", "2026-10-28", "force_closed", "force_close_fomc", 60, 7, null, 7734.04);
  // Its two sides stopped at different times: partial in the ledger until the close.
  ins.run("both", "2026-10-29", "partial", null, -400, 9, null, null);
  ins.run("half", "2026-10-29", "partial", null, -150, 9, null, null);
  ins.run("turned", "2026-10-30", "expired", "stopped+expired_settlement", -550, 14, 5, 7598.42);
  db.exec("UPDATE ic_trades SET put_stop_cost = 3 WHERE ic_order_id = 'turned'");
  db.exec("UPDATE ic_trades SET put_credit = 1.1, call_credit = 1.1");
  db.exec("UPDATE ic_trades SET put_stop_cost = 3 WHERE ic_order_id IN ('both', 'half')");
  db.exec("UPDATE ic_trades SET call_stop_cost = 3 WHERE ic_order_id = 'both'");
  ins.run("unsplit", DAY, "stopped", "stopped+expired_settlement", -80, 9, null, 7598.42);
  ins.run("waiting", DAY, "pending", null, null, null, null, null);
  ins.run("old", "2026-07-27", "expired", "expired_settlement", 220, 7, 0, null);
  db.close();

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

const of = (day: string, id: string) =>
  readMeicForest(config, "paper", day)
    .asEntered.flatMap((a) => a.positions)
    .find((p) => p.icOrderId === id)!;

describe("a condor's money in the forest", () => {
  it("is priced at the settle itself, not at the nearest strike", () => {
    expect(readMeicForest(config, "paper", DAY).settle).toBe(7598.42);
    expect(of(DAY, "settled")).toMatchObject({ ending: "settled", gross: -122 });
    expect(of(DAY, "settled").atSpot).toBeCloseTo(-122, 6);
  });
  it("takes settlement out of the ledger's fees once", () => {
    expect(of(DAY, "settled")).toMatchObject({ fees: 7, settlementFees: 5 });
  });
  it("reads a blank settlement as none for an early close, and as unknown for a stop", () => {
    expect(of(DAY, "early")).toMatchObject({ ending: "early", fees: 7, settlementFees: 0 });
    expect(of(DAY, "unsplit")).toMatchObject({ ending: "stopped", fees: 9, settlementFees: null });
  });
  it("leaves out an entry order that has not filled", () => {
    expect(of(DAY, "waiting")).toBeUndefined();
  });
  it("does not call the price of an early close the settle", () => {
    const f = readMeicForest(config, "paper", "2026-10-28");
    expect(f.settle).toBeNull();
    expect(f.lastSpot).toBe(7734.04);
  });
  it("marks a stop on a condor whose other side settled in the money", () => {
    expect(of("2026-10-30", "turned")).toMatchObject({ ending: "settled", stopped: true });
    expect(of(DAY, "settled").stopped).toBe(false);
  });
  it("holds nothing of a condor whose two sides both stopped", () => {
    const f = readMeicForest(config, "paper", "2026-10-29");
    expect(f.arms[0]!.positions.map((p) => p.icOrderId)).toEqual(["half"]);
    expect(of("2026-10-29", "both")).toMatchObject({ ending: "stopped", stopped: true, gross: -400, fees: 9, settlementFees: 0 });
    expect(f.session[0]).toMatchObject({ stopped: 1, open: 1 });
  });
  it("prices a book settled today at the settle, however fresh the cached price", () => {
    const today = new Date().toLocaleDateString("en-CA", { timeZone: "America/New_York" });
    const db = new Database(path.join(config.paths.meicDir, "paper_trades.db"));
    db.prepare(
      `INSERT INTO ic_trades (ic_order_id, trade_date, arm, symbol, put_strike, call_strike, wing_width, net_credit, quantity,
                              status, exit_reason, pnl, fees, settlement_fees, settle_underlying)
       VALUES ('now', ?, 'a', 'SPX', 7530, 7595, 10, 2.2, 1, 'expired', 'expired_settlement', 220, 7, 0, 7580)`,
    ).run(today);
    db.close();
    const cache = new Database(config.paths.streamCacheDb);
    cache.exec(
      "CREATE TABLE stream_quotes (symbol TEXT PRIMARY KEY, bid REAL, ask REAL, updated_at REAL); CREATE TABLE stream_trades (symbol TEXT PRIMARY KEY, last REAL, updated_at REAL)",
    );
    cache.prepare("INSERT INTO stream_trades VALUES ('SPX', 7601, ?)").run(Date.now() / 1000);
    cache.close();
    expect(readMeicForest(config, "paper", today).lastSpot).toBe(7580);
    expect(of(today, "now").atSpot).toBeCloseTo(220, 6);
  });
  it("names no settle where none is recorded", () => {
    const f = readMeicForest(config, "paper", "2026-07-27");
    expect(f.settle).toBeNull();
    expect(f.lastSpot).toBe(7561.67);
  });
});
