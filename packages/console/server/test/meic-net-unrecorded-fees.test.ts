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

/** Three sessions of settled SPX condors: [day, arm, pnl, fees], fees null where never recorded. */
const D1 = "2026-11-02";
const D2 = "2026-11-03";
const D3 = "2026-11-04";
function seriesHome(rows: Array<[string, string, number, number | null]>) {
  const dir = fs.mkdtempSync(path.join(os.tmpdir(), "console-meic-series-"));
  const db = new Database(path.join(dir, "paper_trades.db"));
  db.exec(SCHEMA);
  const trade = db.prepare(
    `INSERT INTO ic_trades (ic_order_id, trade_date, arm, symbol, status, pnl, fees, net_credit, put_credit, call_credit,
       quantity, dollar_multiplier, wing_width, put_strike, call_strike, entry_time, exit_time, created_at, updated_at)
     VALUES (?, ?, ?, 'SPX', 'expired', ?, ?, 1.0, 0.5, 0.5, 1, 100, 10, 6600, 6700, ?, ?, ?, ?)`,
  );
  rows.forEach(([day, arm, pnl, fee], i) => {
    const at = `${day}T10:15:00`;
    trade.run(`s${String(i)}`, day, arm, pnl, fee, at, `${day}T16:00:00`, at, at);
  });
  db.close();
  const base = loadConfig();
  return { ...base, paths: { ...base.paths, meicDir: dir, cherrypick: dir } };
}

/** The day and cumulative series the performance and deep reads serve. */
function series(rows: Array<[string, string, number, number | null]>) {
  const config = seriesHome(rows);
  const perf = readMeicPerformance(config, "paper", "daily", null, null, "ALL");
  const deep = readMeicDeepAnalytics(config, "paper", ALL);
  return {
    equity: perf.equity.map((e) => [e.date, e.netPnl]),
    seriesFees: perf.seriesFees,
    sharpe: perf.risk.sharpe,
    periods: perf.periods.map((p) => [p.period, p.trades, p.netPnl, p.cumulative, p.winRatePct]),
    study: perf.studyArms.map((a) => [a.arm, a.points.map((p) => [p.date, p.cumulative]), a.fees]),
    calendar: deep.calendar.map((c) => [c.date, c.net]),
  };
}

/** Arm a: D1 +$100 and -$50, D2 +$80 and +$20, D3 +$30; arm b: D3 +$10 and -$5. `gap` is the fees of D2's +$20. */
const SERIES = (gap: number | null): Array<[string, string, number, number | null]> => [
  [D1, "a", 100, 3],
  [D1, "a", -50, 3],
  [D2, "a", 80, 3],
  [D2, "a", 20, gap],
  [D3, "a", 30, 3],
  [D3, "b", 10, 1],
  [D3, "b", -5, 1],
];

describe("a day holding a condor without recorded fees has no net in a series (#1835)", () => {
  it("reads every day and cumulative with the fees recorded", () => {
    const f = series(SERIES(3));
    expect(f.equity).toEqual([
      [D1, 44],
      [D2, 94],
      [D3, 30],
    ]);
    expect(f.seriesFees).toEqual({ condors: 0, from: null });
    expect(f.sharpe).toEqual(expect.any(Number));
    expect(f.periods).toEqual([
      [D1, 2, 44, 44, 50],
      [D2, 2, 94, 138, 100],
      [D3, 3, 30, 168, expect.closeTo(66.67, 2)],
    ]);
    expect(f.study).toEqual([
      [
        "a",
        [
          [D1, 44],
          [D2, 138],
          [D3, 165],
        ],
        { condors: 0, from: null },
      ],
      ["b", [[D3, 3]], { condors: 0, from: null }],
    ]);
    expect(f.calendar).toEqual([
      [D1, 44],
      [D2, 94],
      [D3, 30],
    ]);
  });

  it("stops each curve before the day, and reads that day and every cumulative after it n/r", () => {
    const f = series(SERIES(null));
    // D2 is a mixed day: its other condor's net is recorded, and still the day has none.
    expect(f.equity).toEqual([[D1, 44]]);
    expect(f.seriesFees).toEqual({ condors: 1, from: D2 });
    expect(f.sharpe).toBeNull();
    expect(f.periods).toEqual([
      [D1, 2, 44, 44, 50],
      [D2, 2, null, null, null],
      [D3, 3, 30, null, expect.closeTo(66.67, 2)],
    ]);
    // Each arm stops at its own gap: b never had one.
    expect(f.study).toEqual([
      ["a", [[D1, 44]], { condors: 1, from: D2 }],
      ["b", [[D3, 3]], { condors: 0, from: null }],
    ]);
    expect(f.calendar).toEqual([
      [D1, 44],
      [D2, null],
      [D3, 30],
    ]);
  });

  it("reads every risk ratio n/r on a gap, though the days before it alone would give them", () => {
    // Seven recorded sessions, then one whose condor's fees are `last`.
    const days = ["2026-11-02", "2026-11-03", "2026-11-04", "2026-11-05", "2026-11-06", "2026-11-09", "2026-11-10"];
    const pnls = [120, -60, 90, -150, 70, 40, -30];
    const rows = (last: number | null): Array<[string, string, number, number | null]> => [
      ...days.map((d, i): [string, string, number, number | null] => [d, "a", pnls[i]!, 3]),
      ["2026-11-11", "a", 25, last],
    ];
    const recorded = readMeicPerformance(seriesHome(rows(3)), "paper", "daily", null, null, "ALL").risk;
    expect([recorded.sharpe, recorded.sortino, recorded.calmar, recorded.recoveryFactor]).toEqual([
      expect.any(Number),
      expect.any(Number),
      expect.any(Number),
      expect.any(Number),
    ]);
    closePooledDbs();
    const gap = readMeicPerformance(seriesHome(rows(null)), "paper", "daily", null, null, "ALL");
    expect(gap.equity).toHaveLength(7);
    expect(gap.risk).toMatchObject({ sharpe: null, sortino: null, calmar: null, recoveryFactor: null, sampleSize: 7 });
  });

  it("draws no curve at all when the first day is the one", () => {
    const rows = SERIES(3).map(([day, arm, pnl, fee], i): [string, string, number, number | null] => [day, arm, pnl, i === 0 ? null : fee]);
    const f = series(rows);
    expect(f.equity).toEqual([]);
    expect(f.seriesFees).toEqual({ condors: 1, from: D1 });
    expect(f.periods.map((p) => p[3])).toEqual([null, null, null]);
    expect(f.study[0]).toEqual(["a", [], { condors: 1, from: D1 }]);
  });
});

describe("the MEIC readers build a net only through `meicNet`", () => {
  // Every net goes through `MEIC_NET` and its `FEES_MISSING` gate, the day series included
  // (`untilFeesUnrecorded`), so a new site that reads a missing fee as $0 fails here.
  const src = fs.readFileSync(path.join(__dirname, "..", "src", "readers", "meic.ts"), "utf-8").split("\n");
  it("has no SQL net that reads a missing fee as $0", () => {
    expect(src.filter((l) => /COALESCE\(fees, ?0(\.0)?\)/.test(l))).toEqual([]);
  });
  it("subtracts a coalesced fee only in the arm table, whose every net figure is gated on its own fee count", () => {
    const sites = src.filter((l) => /- Number\(r\["fees"\] \?\? 0\)/.test(l));
    expect(sites).toHaveLength(2);
  });
});
