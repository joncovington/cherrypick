import { describe, it, expect, afterEach } from "vitest";
import fs from "node:fs";
import os from "node:os";
import path from "node:path";
import Database from "better-sqlite3";
import { loadConfig } from "../src/config.js";
import { closePooledDbs } from "../src/readers/db.js";
import {
  NO_TRADE_QUERY,
  readMeic,
  readMeicAnalytics,
  readMeicDeepAnalytics,
  readMeicForest,
  readMeicPerformance,
  readMeicSummary,
} from "../src/readers/meic.js";

/**
 * #1829: a settled condor whose fees were never recorded has no net, so every MEIC figure built on
 * a net reads n/r (null) while its window holds one, never gross less $0. The same ledger with the
 * fees recorded reads every figure, so a null here is the rule and not an empty read.
 */

const SCHEMA = fs.readFileSync(path.join(__dirname, "fixtures", "meic-ledger-schema.sql"), "utf-8");
const ALL = { symbol: null, profile: null, era: "ALL" };
const TODAY = new Date().toLocaleDateString("en-CA", { timeZone: "America/New_York" });

/** Two settled SPX condors today on one arm, both sides expired: +$80 on $3 of fees, and +$50 whose
 *  fees are `secondFees` (null = never recorded). */
function home(secondFees: number | null) {
  const dir = fs.mkdtempSync(path.join(os.tmpdir(), "console-meic-feeless-"));
  const db = new Database(path.join(dir, "paper_trades.db"));
  db.exec(SCHEMA);
  const trade = db.prepare(
    `INSERT INTO ic_trades (id, ic_order_id, trade_date, arm, symbol, status, pnl, fees, net_credit, put_credit, call_credit,
       quantity, dollar_multiplier, wing_width, put_strike, call_strike, call_delta_at_entry, entry_time, exit_time, created_at, updated_at)
     VALUES (?, ?, ?, 'bp-25k', 'SPX', 'expired', ?, ?, 1.0, 0.5, 0.5, 1, 100, 10, 6600, 6700, 0.12, ?, ?, ?, ?)`,
  );
  const leg = db.prepare("INSERT INTO ic_spread_legs (ic_order_id, side, status, created_at, updated_at) VALUES (?, ?, 'expired', ?, ?)");
  for (const [id, pnl, fees] of [
    [1, 80, 3],
    [2, 50, secondFees],
  ] as const) {
    const at = `${TODAY}T10:15:00`;
    trade.run(id, `c${id}`, TODAY, pnl, fees, at, `${TODAY}T16:00:00`, at, at);
    leg.run(`c${id}`, "put", at, at);
    leg.run(`c${id}`, "call", at, at);
  }
  db.close();
  const base = loadConfig();
  return { ...base, paths: { ...base.paths, meicDir: dir, cherrypick: dir } };
}

/** Every net-built figure the MEIC readers serve, one per surface. */
function figures(secondFees: number | null) {
  const config = home(secondFees);
  const meic = readMeic(config, "paper", { ...NO_TRADE_QUERY, era: "ALL", view: "history" });
  const wins = readMeic(config, "paper", { ...NO_TRADE_QUERY, era: "ALL", view: "history", outcome: "wins" });
  const perf = readMeicPerformance(config, "paper", "daily", null, null, "ALL");
  const deep = readMeicDeepAnalytics(config, "paper", ALL);
  const analytics = readMeicAnalytics(config, "paper", ALL);
  const forest = readMeicForest(config, "paper", TODAY, ALL);
  const summary = readMeicSummary(config, "paper", ALL, "day", TODAY, 1);
  return {
    sessionNet: meic.summaries[0]?.netPnl,
    sessionWin: meic.summaries[0]?.winRatePct,
    winsListed: wins.trades.rows.length,
    perfArmNet: perf.arms[0]?.netPnl,
    perfArmWin: perf.arms[0]?.winRatePct,
    perfArmExpectancy: perf.arms[0]?.expectancy,
    perfSessionAvg: perf.bySession[0]?.avgNet,
    deepWingAvg: deep.byWing[0]?.avgNet,
    deepWingWin: deep.byWing[0]?.winPct,
    periodNet: analytics.periods.find((p) => p.label.toLowerCase() === "today")?.net,
    periodWins: analytics.periods.find((p) => p.label.toLowerCase() === "today")?.wins,
    armNet: analytics.byArm[0]?.net,
    armWin: analytics.byArm[0]?.winPct,
    dragNet: analytics.feeDrag.netPnl,
    armDragNet: analytics.armFeeDrag[0]?.net,
    forestRealised: forest.asEntered[0]?.outcome?.realisedNet,
    hourNet: summary.entryTime[0]?.net,
    hourAvg: summary.entryTime[0]?.avg,
    hourWin: summary.entryTime[0]?.winPct,
    wingAvg: summary.wing[0]?.avgNet,
    daysWon: summary.hero.daysWon,
    entryNets: summary.entries.rows.map((r) => r.net),
    feeBar: summary.pairs.breakevenBarPct,
  };
}

afterEach(() => closePooledDbs());

describe("a settled condor without recorded fees has no net (#1829)", () => {
  it("reads every net-built figure with the fees recorded", () => {
    const f = figures(3);
    for (const [name, v] of Object.entries(f)) {
      if (name === "entryNets") expect(v).toEqual([47, 77]);
      else expect([name, v]).toEqual([name, expect.any(Number)]);
    }
    expect(f.winsListed).toBe(2);
  });

  it("reads each of them n/r while one condor's fees are unrecorded", () => {
    const f = figures(null);
    const { winsListed, entryNets, ...gated } = f;
    for (const [name, v] of Object.entries(gated)) expect([name, v]).toEqual([name, null]);
    // The row itself is n/r; the one with fees keeps its net.
    expect(entryNets).toEqual([null, 77]);
    // A row with no net is neither a win nor a loss.
    expect(winsListed).toBe(1);
  });
});

describe("the MEIC readers build a net only through `meicNet`", () => {
  // The day and cumulative series (equity, drawdown, per-period bars, study-arm lines, the deep
  // calendar) still read a missing fee as $0: a curve has no n/r yet. Every other net goes through
  // `MEIC_NET` and its `FEES_MISSING` gate, so a new site that coalesces fees fails here.
  const CURVE_SITES = 3;
  it("has no net that reads a missing fee as $0 outside the day series", () => {
    const src = fs.readFileSync(path.join(__dirname, "..", "src", "readers", "meic.ts"), "utf-8");
    const coalesced = src.split("\n").filter((l) => /COALESCE\(fees, ?0(\.0)?\)/.test(l));
    expect(coalesced).toHaveLength(CURVE_SITES);
    expect(coalesced.every((l) => /trade_date/.test(l))).toBe(true);
  });
});
