import { afterAll, beforeAll, describe, expect, it } from "vitest";
import fs from "node:fs";
import os from "node:os";
import path from "node:path";
import Database from "better-sqlite3";
import type { ConsoleConfig } from "../src/config.js";
import { closePooledDbs } from "../src/readers/db.js";
import { readLadderHistory } from "../src/readers/ladder.js";

/**
 * The ladder's history one row per lot (#1740): the arms share fills, so a lot sold by several arms at
 * the same time and price is one row with a chip per arm, and no total is summed across arms. Invented lots.
 */

const SCHEMA = fs.readFileSync(path.join(__dirname, "fixtures", "ladder-ledger-schema.sql"), "utf-8");
let config: ConsoleConfig;

const COLS = `position_id, arm, symbol, entry_rule, target_rule, quantity, buy_level, buy_price, buy_session, buy_time,
  status, sell_price, sell_session, sell_time, exit_reason, hold_days, entry_value, exit_value, gross_pnl, fees,
  settlement, slippage, net_pnl, net_pct`;

const BUY = "2026-11-24T08:15:00-05:00";

beforeAll(() => {
  const tmp = fs.mkdtempSync(path.join(os.tmpdir(), "console-ladder-lots-"));
  const dir = path.join(tmp, "ladder");
  fs.mkdirSync(dir);
  const db = new Database(path.join(dir, "paper_trades.db"));
  db.exec(SCHEMA);
  const ins = db.prepare(
    `INSERT INTO ladder_positions (${COLS}) VALUES (${COLS.split(",")
      .map(() => "?")
      .join(",")})`,
  );
  // One fill, 24 x 36.08, sold by once and decay together at 39.84; session sold the same buy later, at 40.00.
  const lot = (id: string, arm: string, sellTime: string, sellPrice: number, sellSession: string) => {
    const entry = -24 * 36.08;
    const exit = 24 * sellPrice;
    const gross = Math.round((entry + exit) * 100) / 100;
    ins.run(
      id,
      arm,
      "SOXL",
      arm,
      "fixed",
      24,
      36.08,
      36.08,
      "2026-11-24",
      BUY,
      "closed",
      sellPrice,
      sellSession,
      sellTime,
      "target_gain",
      6,
      entry,
      exit,
      gross,
      0.1,
      0,
      0,
      Math.round((gross - 0.1) * 100) / 100,
      10,
    );
  };
  lot("once:1", "once", "2026-11-30T11:52:00-05:00", 39.84, "2026-11-30");
  lot("decay:1", "decay", "2026-11-30T11:52:00-05:00", 39.84, "2026-11-30");
  lot("session:1", "session", "2026-12-01T10:00:00-05:00", 40, "2026-12-01");
  db.close();
  config = { paths: { ladderDir: dir } } as unknown as ConsoleConfig;
});

afterAll(() => closePooledDbs());

describe("the ladder's history, one row per lot", () => {
  it("folds the arms that sold one fill at one time and price into one lot, newest sale first", () => {
    const h = readLadderHistory(config, { arm: null });
    expect(h.lots.map((l) => l.holders.map((x) => x.arm))).toEqual([["session"], ["decay", "once"]]);
    expect(h.lots[1]!.holders.map((x) => x.netPnl)).toEqual([90.14, 90.14]);
    expect(h.counts).toEqual({ lots: 2, armLots: 3 });
  });

  it("draws no total across arms, and an arm's own totals when one is picked", () => {
    expect(readLadderHistory(config, { arm: null }).totals).toBeNull();
    const once = readLadderHistory(config, { arm: "once" });
    expect(once.lots.map((l) => l.holders.map((x) => x.arm))).toEqual([["once"]]);
    expect(once.totals).toEqual({ positions: 1, gross: 90.24, fees: 0.1, settlementFees: 0, slippage: 0, net: 90.14 });
  });
});
