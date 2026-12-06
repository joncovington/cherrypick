import { describe, it, expect, afterEach } from "vitest";
import fs from "node:fs";
import os from "node:os";
import path from "node:path";
import Database from "better-sqlite3";
import { loadConfig } from "../src/config.js";
import { closePooledDbs } from "../src/readers/db.js";
import { readMeicPerformance } from "../src/readers/meic.js";

/**
 * #1763: the MEIC performance tab with no arm picked. Its curve, periods, ratios and breakdowns add
 * arms together, so they are the arms' own and leave out the sampling arm `control` and the past
 * advisor arms (#1738). The per-arm table and the study lines keep every arm, each on its own row
 * or line, and a picked set-apart arm reads alone.
 */

const SCHEMA = fs.readFileSync(path.join(__dirname, "fixtures", "meic-ledger-schema.sql"), "utf-8");
const DAYS = ["2026-12-03", "2026-12-04"];

function ledger() {
  const dir = fs.mkdtempSync(path.join(os.tmpdir(), "console-meic-perf-apart-"));
  const db = new Database(path.join(dir, "paper_trades.db"));
  db.exec(SCHEMA);
  const base = loadConfig();
  return { db, config: { ...base, paths: { ...base.paths, meicDir: dir } } };
}

let n = 0;
/** One settled condor on `day`; `arm` null is a trade whose arm was never recorded. */
function trade(db: Database.Database, day: string, arm: string | null, pnl: number): void {
  n += 1;
  db.prepare(
    `INSERT INTO ic_trades (ic_order_id, trade_date, arm, symbol, status, pnl, fees, net_credit, quantity,
       wing_width, entry_time, call_delta_at_entry, created_at, updated_at)
     VALUES (?, ?, ?, 'SPX', 'expired', ?, 1, 1.0, 1, 5, ?, 0.1, ?, ?)`,
  ).run(`p${n}`, day, arm, pnl, `${day}T12:00:00`, `${day}T12:00:00`, `${day}T16:00:00`);
}

function seed(db: Database.Database): void {
  for (const day of DAYS) {
    trade(db, day, "bp-25k", 11); // net 10
    trade(db, day, null, 6); // net 5: an unrecorded arm stays with the arms
    trade(db, day, "control", 1001); // net 1000
    trade(db, day, "advised:entry-window-1330", -499); // net -500
  }
}

afterEach(() => closePooledDbs());

describe("the MEIC performance tab with no arm picked", () => {
  it("draws the curve, the periods and the breakdowns over the arms alone", () => {
    const { db, config } = ledger();
    seed(db);
    const p = readMeicPerformance(config, "paper", "daily", null, null, "ALL");
    expect(p.equity.map((e) => e.netPnl)).toEqual([15, 15]);
    expect(p.periods.map((x) => [x.period, x.trades, x.netPnl])).toEqual([
      ["2026-12-03", 2, 15],
      ["2026-12-04", 2, 15],
    ]);
    // The breakdowns read the same scope: four of the eight trades are the arms'.
    expect(p.regimeCoverage.map((r) => r.tagged + r.untagged)).toEqual(p.regimeCoverage.map(() => 4));
    expect(p.regimeCoverage.length).toBeGreaterThan(0);
    expect(p.bySession.reduce((sum, r) => sum + r.trades, 0)).toBe(4);
    db.close();
  });

  it("keeps every arm in the per-arm table and the study lines", () => {
    const { db, config } = ledger();
    seed(db);
    const p = readMeicPerformance(config, "paper", "daily", null, null, "ALL");
    expect(p.arms.map((a) => a.arm).sort()).toEqual(["advised:entry-window-1330", "bp-25k", "control"]);
    expect(p.studyArms.map((a) => a.arm).sort()).toEqual(["advised:entry-window-1330", "bp-25k", "control"]);
    db.close();
  });

  it("reads a picked set-apart arm alone", () => {
    const { db, config } = ledger();
    seed(db);
    const p = readMeicPerformance(config, "paper", "daily", null, "control", "ALL");
    expect(p.equity.map((e) => e.netPnl)).toEqual([1000, 1000]);
    db.close();
  });
});
