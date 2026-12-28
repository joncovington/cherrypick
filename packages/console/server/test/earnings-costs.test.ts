import { afterEach, beforeEach, describe, expect, it } from "vitest";
import path from "node:path";
import Database from "better-sqlite3";
import type { ConsoleConfig } from "../src/config.js";
import { closePooledDbs } from "../src/readers/db.js";
import { readEarningsCosts, sharesOf } from "../src/readers/earningsCosts.js";
import { madeUpEarnings } from "./fixtures/earningsLedger.js";

/** Earnings' costs tab over a made-up ledger. */
let config: ConsoleConfig;
let done: () => void;
let db: Database.Database;
beforeEach(() => {
  ({ config, done } = madeUpEarnings());
  db = new Database(path.join(config.paths.earningsDir, "paper_trades.db"));
  db.exec("DELETE FROM trades");
});
afterEach(() => {
  if (db.open) db.close();
  done();
});

interface T {
  strategy?: string;
  arm?: string | null;
  opened?: string;
  closed?: boolean;
  credit?: number;
  gross?: number;
  /** Fees and slippage, in and out; a null slippage was never recorded. */
  fees?: [number, number];
  slip?: [number | null, number | null];
  settlement?: number | null;
  reason?: string | null;
}
let n = 0;
function trade(t: T = {}) {
  const strategy = t.strategy ?? "iron_condor";
  const day = t.opened ?? "2027-01-12";
  // 3:35 in New York: four hours behind UTC until Nov 1, five after.
  const at = Date.parse(`${day}T${day >= "2026-11-01" ? "20" : "19"}:35:00Z`) / 1000;
  const [f0, f1] = t.fees ?? [5, 1];
  const [s0, s1] = t.slip ?? [7, 8];
  const settlement = t.settlement === undefined ? 0 : t.settlement;
  const closed = t.closed ?? true;
  db.prepare(
    `INSERT INTO trades (order_id, strategy, symbol, expiration, entry_credit, pnl, opened_at, closed_at, hold_days, quantity, entry_cost, exit_cost,
       entry_slippage, exit_slippage, settlement_fees, status, arm, exit_reason, capital_at_risk)
     VALUES (?, ?, 'ZZA', '2027-01-22', ?, ?, ?, ?, 1, 1, ?, ?, ?, ?, ?, ?, ?, ?, 400)`,
  ).run(
    `t${(n += 1)}`,
    strategy,
    t.credit ?? 1.5,
    closed ? (t.gross ?? 60) : null,
    at,
    closed ? at + 64_800 : null,
    f0 + (s0 ?? 0),
    closed ? f1 + (s1 ?? 0) + (settlement ?? 0) : null,
    s0,
    closed ? s1 : null,
    settlement,
    closed ? "closed" : "open",
    t.arm === undefined ? `strat_test:${strategy}` : t.arm,
    t.reason === undefined ? "profit_target" : t.reason,
  );
}
const read = (era: string | null = null) => {
  closePooledDbs();
  return readEarningsCosts(config, era);
};
const all = (era: string | null = null) => read(era).scopes[0]!;

describe("what costs took", () => {
  it("takes gross to net, each cost counted once", () => {
    trade({ gross: 100, settlement: 5, credit: 1.2 });
    trade({ gross: -40 });
    expect(all().sum).toEqual({
      trades: 2,
      premium: 270,
      entry: 270,
      exit: -210,
      gross: 60,
      fees: 12,
      settlement: 5,
      slippage: 30,
      notSplit: 0,
      notSplitTrades: 0,
      cost: 47,
      net: 13,
      costEach: 23.5,
      premiumEach: 135,
      ofPremium: (47 / 270) * 100,
    });
  });

  it("reads the premium as a size, paid or received", () => {
    trade({ credit: 1 });
    trade({ credit: -2, strategy: "expected_move_butterfly" });
    expect(all().sum).toMatchObject({ premium: 300, entry: -100, premiumEach: 150 });
  });

  it("keeps a trade that never recorded its slippage on a line of its own, in the total", () => {
    trade({ gross: 100 });
    trade({ gross: 50, slip: [null, 0], fees: [20, 3], settlement: 5 });
    trade({ gross: 50, slip: [4, null], fees: [6, 1] });
    const { sum, twice, ways } = all();
    expect(sum).toMatchObject({ fees: 6, slippage: 15, notSplit: 34, notSplitTrades: 2, settlement: 5, cost: 60, net: 140 });
    expect(sum.gross - sum.fees! - sum.slippage! - sum.notSplit - sum.settlement!).toBe(sum.net);
    expect(twice).toBeNull();
    expect(ways.notSplit).toEqual({ in: 30, out: 4, both: 34 });
  });

  it("does not call a settlement fee recorded where it was not", () => {
    trade({ settlement: null });
    expect(all().sum).toMatchObject({ notSplit: 21, notSplitTrades: 1, settlement: null });
  });

  it("reads null, not zero, for a cost no trade on the line recorded", () => {
    trade({ slip: [null, null], settlement: 2 });
    const s = all();
    expect(s.sum).toMatchObject({ fees: null, slippage: null, settlement: 2 });
    expect(s.months[0]!.sum).toMatchObject({ fees: null, slippage: null });
    trade({ slip: [null, null], settlement: null });
    expect(all().sum.settlement).toBe(2);
    trade({});
    expect(all().sum).toMatchObject({ fees: 6, slippage: 15 });
  });

  it("reads the net at twice the slippage", () => {
    trade({ gross: 40 });
    expect(all()).toMatchObject({ sum: { net: 19 }, twice: 4 });
  });

  it("shares out the gross so the parts add up to the whole", () => {
    const s = sharesOf({ gross: 300, cost: 101, fees: 34, settlement: 33.5, slippage: 33.5, notSplit: 0 })!;
    expect(s).toEqual({ fees: 11.3, settlement: 11.2, slippage: 11.2, notSplit: 0, all: 33.7 });
    expect(sharesOf({ gross: 0, cost: 10, fees: 10, settlement: 0, slippage: 0, notSplit: 0 })).toBeNull();
    expect(sharesOf({ gross: 10, cost: 25, fees: 5, settlement: 0, slippage: 20, notSplit: 0 })!.all).toBe(250);
  });

  it("reads closed trades alone, of the era or of everything", () => {
    trade();
    trade({ closed: false });
    trade({ opened: "2026-09-08" });
    expect([all().sum.trades, all("ALL").sum.trades]).toEqual([1, 2]);
    expect([read().since, read("ALL").since]).toEqual(["2026-10-01", null]);
  });

  it("has nothing to show before the first close", () => {
    trade({ closed: false });
    expect(read()).toMatchObject({ scopes: [], states: [], apart: [] });
  });
});

describe("the strategies", () => {
  it("lists them by trades, retired ones last, after all of them together", () => {
    for (const s of ["atm_calendar", "atm_calendar", "atm_calendar", "iron_fly", "iron_condor", "iron_condor"])
      trade({ strategy: s, arm: "" });
    const x = read();
    expect(x.scopes.map((s) => [s.strategy, s.sum.trades])).toEqual([
      [null, 6],
      ["iron_condor", 2],
      ["iron_fly", 1],
      ["atm_calendar", 3],
    ]);
    expect(x.states.map((s) => s.retired)).toEqual([false, false, true]);
    expect(x.scopes.slice(1).reduce((a, s) => a + s.sum.net, 0)).toBe(x.scopes[0]!.sum.net);
  });

  it("tells costs that took a gain from a loss before them", () => {
    trade({ gross: 22 });
    trade({ gross: 21, strategy: "iron_fly" });
    trade({ gross: 0, strategy: "expected_move_butterfly" });
    expect(Object.fromEntries(read().states.map((s) => [s.strategy, s.state]))).toEqual({
      iron_condor: "ahead",
      iron_fly: "took",
      expected_move_butterfly: "lost",
    });
  });

  it("keeps set-apart arms in no total: filtered together, exit arms each, ended trials together", () => {
    trade();
    for (const arm of [
      "filtered:iron_condor",
      "filtered:iron_fly",
      "exit:hold-3:expected_move_butterfly",
      "exit:protect-breakeven:iron_condor",
      "advised:a:iron_condor",
      "advised:b:iron_condor",
    ])
      trade({ arm, strategy: arm.split(":").at(-1)! });
    trade({ arm: "advised:b:iron_condor" });
    const x = read();
    expect(x.scopes[0]!.sum.trades).toBe(1);
    expect(x.apart.map((a) => [a.key, a.arm, a.arms, a.sum.trades])).toEqual([
      ["filtered", null, 2, 2],
      ["exit", "exit:protect-breakeven:iron_condor", 1, 1],
      ["exit", "exit:hold-3:expected_move_butterfly", 1, 1],
      ["advised", null, 2, 3],
    ]);
  });
});

describe("going in against coming out", () => {
  it("compares only trades charged slippage both ways", () => {
    trade({ opened: "2026-10-23", slip: [10, 0] });
    trade({ opened: "2026-10-26", slip: [4, 6], settlement: 5 });
    trade({ opened: "2026-10-27", slip: [6, 8] });
    const { ways, sum } = all();
    expect(ways.later).toEqual({ trades: 2, in: 10, out: 14, both: 24, inEach: 10, outEach: 10.5 });
    expect(ways.older).toEqual({ trades: 1, in: 10, out: 0, both: 10 });
    expect(ways.settlement).toEqual({ in: 0, out: 5, both: 5 });
    expect(ways.fees).toEqual({ in: 15, out: 3, both: 18 });
    expect(ways.all).toEqual({ in: 35, out: 22, both: sum.cost });
    // One that recorded no slippage cannot be compared, whenever it was entered.
    trade({ opened: "2026-10-28", slip: [null, null], fees: [30, 9] });
    expect(all().ways.later).toEqual(ways.later);
  });
});

describe("the groups", () => {
  it("puts every trade in one size and one exit", () => {
    for (const credit of [0.99, 1, 1.99, -2, 4]) trade({ credit });
    trade({ reason: "stop_loss" });
    trade({ reason: null });
    const { premiums, exits } = all();
    expect(premiums.map((b) => [b.from, b.to, b.sum.trades])).toEqual([
      [0, 100, 1],
      [100, 200, 4],
      [200, 400, 1],
      [400, null, 1],
    ]);
    expect(exits.map((e) => [e.reason, e.sum.trades])).toEqual([
      ["profit_target", 5],
      ["none", 1],
      ["stop_loss", 1],
    ]);
  });
});

describe("over time", () => {
  it("averages each week a trade was entered, and leaves none out", () => {
    trade({ opened: "2026-10-23", slip: [10, 0] });
    trade({ opened: "2026-11-02" });
    trade({ opened: "2026-11-06", fees: [7, 1], settlement: 5 });
    const { weeks, months, before, since } = all();
    expect(weeks).toEqual([
      { from: "2026-10-19", trades: 1, cost: 16, fees: 6, settlement: 0, slippage: 10, notSplit: 0 },
      { from: "2026-10-26", trades: 0, cost: 0, fees: 0, settlement: 0, slippage: 0, notSplit: 0 },
      { from: "2026-11-02", trades: 2, cost: 24.5, fees: 7, settlement: 2.5, slippage: 15, notSplit: 0 },
    ]);
    expect(months.map((m) => [m.month, m.sum.trades])).toEqual([
      ["2026-10", 1],
      ["2026-11", 2],
    ]);
    expect([before, since]).toEqual([
      { trades: 1, costEach: 16 },
      { trades: 2, costEach: 24.5 },
    ]);
  });

  it("has no before when every trade came after the change", () => {
    trade();
    expect(all()).toMatchObject({ before: null, since: { trades: 1 } });
  });
});
