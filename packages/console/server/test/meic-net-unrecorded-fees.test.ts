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

/** A Friday, so the weekday bucket holds a condor whatever day the test runs. */
const FRIDAY = "2026-12-04";

/** Settled SPX condors on one arm, both sides expired. Today: +$80 and -$200 on $3 of fees each, and
 *  +$50 and -$10 whose fees are `fees` (null = never recorded); on FRIDAY, +$20 on `fees` as well. */
function home(fees: number | null) {
  const dir = fs.mkdtempSync(path.join(os.tmpdir(), "console-meic-feeless-"));
  const db = new Database(path.join(dir, "paper_trades.db"));
  db.exec(SCHEMA);
  const trade = db.prepare(
    `INSERT INTO ic_trades (id, ic_order_id, trade_date, arm, symbol, status, pnl, fees, net_credit, put_credit, call_credit,
       quantity, dollar_multiplier, wing_width, put_strike, call_strike, call_delta_at_entry, entry_time, exit_time, created_at, updated_at)
     VALUES (?, ?, ?, 'bp-25k', 'SPX', 'expired', ?, ?, 1.0, 0.5, 0.5, 1, 100, 10, 6600, 6700, 0.12, ?, ?, ?, ?)`,
  );
  const leg = db.prepare("INSERT INTO ic_spread_legs (ic_order_id, side, status, created_at, updated_at) VALUES (?, ?, 'expired', ?, ?)");
  for (const [id, day, pnl, fee] of [
    [1, TODAY, 80, 3],
    [2, TODAY, 50, fees],
    [3, TODAY, -200, 3],
    [4, TODAY, -10, fees],
    [5, FRIDAY, 20, fees],
  ] as const) {
    const at = `${day}T10:15:00`;
    trade.run(id, `c${id}`, day, pnl, fee, at, `${day}T16:00:00`, at, at);
    leg.run(`c${id}`, "put", at, at);
    leg.run(`c${id}`, "call", at, at);
  }
  db.close();
  const base = loadConfig();
  return { ...base, paths: { ...base.paths, meicDir: dir, cherrypick: dir } };
}

/** Every net-built figure the MEIC readers serve, one per surface. */
function figures(fees: number | null) {
  const config = home(fees);
  const meic = readMeic(config, "paper", { ...NO_TRADE_QUERY, era: "ALL", view: "history" });
  const wins = readMeic(config, "paper", { ...NO_TRADE_QUERY, era: "ALL", view: "history", outcome: "wins" });
  const losses = readMeic(config, "paper", { ...NO_TRADE_QUERY, era: "ALL", view: "history", outcome: "losses" });
  const perf = readMeicPerformance(config, "paper", "daily", null, null, "ALL");
  const deep = readMeicDeepAnalytics(config, "paper", ALL);
  const analytics = readMeicAnalytics(config, "paper", ALL);
  const forest = readMeicForest(config, "paper", TODAY, ALL);
  const summary = readMeicSummary(config, "paper", ALL, "day", TODAY, 1);
  const allTime = readMeicSummary(config, "paper", ALL, "all", null, 1);
  return {
    sessionNet: meic.summaries[0]?.netPnl,
    sessionWin: meic.summaries[0]?.winRatePct,
    winsListed: wins.trades.rows.length,
    lossesListed: losses.trades.rows.length,
    perfArmNet: perf.arms[0]?.netPnl,
    perfArmWin: perf.arms[0]?.winRatePct,
    perfArmExpectancy: perf.arms[0]?.expectancy,
    perfArmProfitFactor: perf.arms[0]?.profitFactor,
    perfArmDrawdown: perf.arms[0]?.maxDrawdown,
    perfSessionAvg: perf.bySession[0]?.avgNet,
    deepWingAvg: deep.byWing[0]?.avgNet,
    deepWingWin: deep.byWing[0]?.winPct,
    periodNet: analytics.periods.find((p) => p.label.toLowerCase() === "today")?.net,
    periodWins: analytics.periods.find((p) => p.label.toLowerCase() === "today")?.wins,
    periodLosses: analytics.periods.find((p) => p.label.toLowerCase() === "today")?.losses,
    armNet: analytics.byArm[0]?.net,
    armWin: analytics.byArm[0]?.winPct,
    armAvg: analytics.byArm[0]?.avg,
    armProfitFactor: analytics.byArm[0]?.profitFactor,
    dragNet: analytics.feeDrag.netPnl,
    armDragNet: analytics.armFeeDrag[0]?.net,
    forestRealised: forest.asEntered[0]?.outcome?.realisedNet,
    hourNet: summary.entryTime[0]?.net,
    hourAvg: summary.entryTime[0]?.avg,
    hourWin: summary.entryTime[0]?.winPct,
    wingAvg: summary.wing[0]?.avgNet,
    daysWon: summary.hero.daysWon,
    daysLost: summary.hero.daysLost,
    summaryArmNet: summary.arms[0]?.net,
    weekdayAvg: allTime.weekday.find((d) => d.trades > 0)?.avgNet,
    entryNets: summary.entries.rows.map((r) => r.net),
    feeBar: summary.pairs.breakevenBarPct,
  };
}

afterEach(() => closePooledDbs());

describe("a settled condor without recorded fees has no net (#1829)", () => {
  it("reads every net-built figure with the fees recorded", () => {
    const f = figures(3);
    for (const [name, v] of Object.entries(f)) {
      if (name === "entryNets") expect(v).toEqual([-13, -203, 47, 77]);
      else expect([name, v]).toEqual([name, expect.any(Number)]);
    }
    expect(f.winsListed).toBe(2);
    expect(f.lossesListed).toBe(2);
  });

  it("reads each of them n/r while one condor's fees are unrecorded", () => {
    const f = figures(null);
    const { winsListed, lossesListed, entryNets, ...gated } = f;
    for (const [name, v] of Object.entries(gated)) expect([name, v]).toEqual([name, null]);
    // The row itself is n/r; the one with fees keeps its net.
    expect(entryNets).toEqual([null, -203, null, 77]);
    // A row with no net is neither a win nor a loss.
    expect(winsListed).toBe(1);
    expect(lossesListed).toBe(1);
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
