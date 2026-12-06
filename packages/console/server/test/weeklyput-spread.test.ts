import { afterAll, beforeAll, describe, expect, it } from "vitest";
import fs from "node:fs";
import os from "node:os";
import path from "node:path";
import Database from "better-sqlite3";
import type { ConsoleConfig } from "../src/config.js";
import { closePooledDbs } from "../src/readers/db.js";
import { readWeeklyput, readWeeklyputHistory } from "../src/readers/weeklyput.js";

/**
 * weeklyput's spread arm (a lower put bought with the short one) on the module's own schema
 * (`fixtures/weeklyput-ledger-schema.sql`). The money is still the module's columns: the credit is the
 * two mids' difference, so the one per-share figure is that net credit, not the short leg's mid, and
 * the position names both strikes and the capital it holds.
 */

const SCHEMA = fs.readFileSync(path.join(__dirname, "fixtures", "weeklyput-ledger-schema.sql"), "utf-8");
let config: ConsoleConfig;

beforeAll(() => {
  const tmp = fs.mkdtempSync(path.join(os.tmpdir(), "console-weeklyput-spread-"));
  const dir = path.join(tmp, "weeklyput");
  fs.mkdirSync(dir);
  const db = new Database(path.join(dir, "paper_trades.db"));
  db.exec(SCHEMA);
  const cols =
    "position_id, arm, symbol, root, settlement_style, expiration, entry_session, streamer_symbol, strike, quantity, " +
    "entry_forward, entry_mid, entry_delta, entry_value, entry_fees, entry_slippage, notional, status, settle_session, " +
    "settle_price, exit_value, exit_reason, settlement, gross_pnl, fees, slippage, net_pnl, net_bp, " +
    "long_strike, long_streamer_symbol, long_mid, long_delta, capital";
  const ins = db.prepare(
    `INSERT INTO weeklyput_positions (${cols}) VALUES (${cols
      .split(",")
      .map(() => "?")
      .join(",")})`,
  );
  // Sold the 661P at 0.71 and bought the 652P at 0.16: a 0.55 credit, 55 for one contract; capital
  // 900 - 55 = 845. Expired: 55 + 0 = 55 gross; 55 - 1.30 - 0 - 1.00 = 52.70 net.
  ins.run(
    "spread-long3:SPY:2026-11-13",
    "spread-long3",
    "SPY",
    "SPY",
    "physical",
    "2026-11-13",
    "2026-11-06",
    ".SPY261113P661",
    661,
    1,
    680,
    0.71,
    -0.099,
    55,
    1.3,
    1,
    68000,
    "closed",
    "2026-11-13",
    684.2,
    0,
    "expired",
    0,
    55,
    1.3,
    1,
    52.7,
    7.75,
    652,
    ".SPY261113P652",
    0.16,
    -0.031,
    845,
  );
  // The naked put on the same name: no long leg, no stored capital.
  ins.run(
    "unhedged:SPY:2026-11-20",
    "unhedged",
    "SPY",
    "SPY",
    "physical",
    "2026-11-20",
    "2026-11-13",
    ".SPY261120P660",
    660,
    1,
    681,
    0.7,
    -0.1,
    70,
    0.65,
    1,
    68100,
    "open",
    null,
    null,
    null,
    null,
    null,
    null,
    null,
    null,
    null,
    null,
    null,
    null,
    null,
    null,
    null,
  );
  db.close();
  config = { paths: { weeklyputDir: dir } } as unknown as ConsoleConfig;
});

afterAll(() => closePooledDbs());

describe("weeklyput's spread arm", () => {
  it("prices a settled spread at its net credit and names both strikes", () => {
    const r = readWeeklyputHistory(config, { arm: null, range: { from: null, to: null } }).rows[0]!;
    expect(r.positionId).toBe("spread-long3:SPY:2026-11-13");
    expect(r.price).toBe(0.55); // (0.71 - 0.16), never the short leg's 0.71
    expect(r.longStrike).toBe(652);
    expect(r.entryCash! + r.exitCash!).toBe(r.grossPnl);
  });

  it("carries the long leg and the capital on the position, and none on the naked put", () => {
    const positions = readWeeklyput(config).positions;
    const sp = positions.find((p) => p.arm === "spread-long3")!;
    expect([sp.strike, sp.longStrike, sp.longMid, sp.capital]).toEqual([661, 652, 0.16, 845]);
    const naked = positions.find((p) => p.arm === "unhedged")!;
    expect([naked.longStrike, naked.capital]).toEqual([null, null]);
  });
});
