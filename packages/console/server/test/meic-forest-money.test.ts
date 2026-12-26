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
  ins.run("early", DAY, "force_closed", "force_close_fomc", 60, 7, null, 7598.42);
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
    expect(of(DAY, "settled")).toMatchObject({ ending: "settled", atSpot: -122, gross: -122 });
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
  it("names no settle where none is recorded", () => {
    const f = readMeicForest(config, "paper", "2026-07-27");
    expect(f.settle).toBeNull();
    expect(f.lastSpot).toBe(7561.67);
  });
});
