import { describe, it, expect, beforeEach } from "vitest";
import fs from "node:fs";
import os from "node:os";
import path from "node:path";
import type { ConsoleConfig } from "../src/config.js";
import { readDebitSpreadList } from "../src/readers/incomeLists.js";
import { PLAN, writePlans } from "./exitPlanFixture.js";

/**
 * The debit-spread list: the reader renames `technicals income-lists`' rows (`debitspreads.build_rows`,
 * file version 5), puts manage's `debit_spread_budget` beside them, and picks no width.
 */

let tmp: string;
let config: ConsoleConfig;
let manage: string;

const leg = (strike: number, delta: number) => ({ strike, option: `X${strike}`, delta, iv: 0.2, bid: 1, ask: 1.1 });
const WIDTH = {
  short: leg(110, 0.3),
  width: 5,
  debit: 2.005,
  debit_mid: 2,
  debit_natural: 2.01,
  max_profit: 2.995,
  reward_risk: 1.4938,
  breakeven: 107.005,
  max_loss: 200.5,
  max_profit_dollars: 299.5,
  passes: true,
  trade: { fee_open: 2.24, cost: 202.74, max_profit: 297.26, profit_per_dollar: 1.47, breakeven: 107.0274, move: 0.0391, prob_past: 0.28 },
};
const ROW = {
  symbol: "AAA",
  type: "Stock",
  spread: "call",
  setups: ["breakout"],
  signals: [{ setup: "breakout", date: "2026-12-28", ago: 0 }],
  conflict: false,
  spot: 103,
  expiry: "2027-02-19",
  dte: 51,
  window: "28-63",
  iv_rank: 12.5,
  iv_rank_source: "dolt",
  iv_rank_date: "2026-12-28",
  iv_index: 0.21,
  hv_30: 0.18,
  long: leg(105, 0.45),
  widths: [WIDTH, { ...WIDTH, short: leg(115, 0.25), width: 10, passes: false }],
  earnings: "in-trade",
  earnings_date: "2027-01-28",
  earnings_estimated: true,
  ex_dividend: "after",
  ex_dividend_date: "2027-03-01",
  leveraged: null,
};
const BUDGET = { cap_pct: 0.03, cap: 420, available_bp: 5000, dollars: 420 };

function write(rows: unknown[] | undefined, name = "2026-12-29.json"): void {
  const dir = path.join(tmp, "technicals", "income-lists");
  fs.mkdirSync(dir, { recursive: true });
  const doc = {
    version: rows === undefined ? 4 : 5,
    session: name.slice(0, 10),
    built_at: "2026-12-29T20:10:00Z",
    chain_taken_at: "2026-12-29T19:45:00Z",
    chain_complete: true,
    rule: {
      debit_spreads: { recent_sessions: 5, iv_rank_max: 20, long_delta: 0.45, short_delta: 0.25, min_reward: 1, tested: "item 172" },
    },
    names: 100,
    lists: { "short-puts": [], ...(rows === undefined ? {} : { "debit-spreads": rows }) },
    dropped: { "debit-spreads": { "IV rank 20 or over": 7 } },
  };
  fs.writeFileSync(path.join(dir, name), JSON.stringify(doc));
}

function evaluate(...candidates: Record<string, unknown>[]): void {
  fs.mkdirSync(manage, { recursive: true });
  const accounts = candidates.map((c, i) => ({ account: `****123${4 + i}`, portfolio: { candidates: c } }));
  fs.writeFileSync(path.join(manage, "eval-2026-12-29.json"), JSON.stringify({ accounts }));
}

beforeEach(() => {
  tmp = fs.mkdtempSync(path.join(os.tmpdir(), "ds-"));
  manage = path.join(tmp, "manage");
  config = { paths: { technicalsDir: path.join(tmp, "technicals"), manageDir: manage } } as unknown as ConsoleConfig;
});

describe("readDebitSpreadList", () => {
  it("renames the row, every width, the rule and the drops", () => {
    write([ROW]);
    const p = readDebitSpreadList(config, null);
    expect(p).toMatchObject({ built: true, day: "2026-12-29", names: 100, account: null, dropped: { "IV rank 20 or over": 7 } });
    expect(p.rule).toEqual({ recentSessions: 5, ivRankMax: 20, longDelta: 0.45, shortDelta: 0.25, minReward: 1, tested: "item 172" });
    const r = p.rows[0]!;
    expect(r).toMatchObject({ symbol: "AAA", spread: "call", setups: ["breakout"], ivRank: 12.5, ivRankSource: "dolt", window: "28-63" });
    expect(r).toMatchObject({ ivIndex: 0.21, hv30: 0.18, earnings: "in-trade", earningsEstimated: true, exDividend: "after", fair: null });
    expect(r.long).toEqual({ strike: 105, delta: 0.45, bid: 1, ask: 1.1 });
    expect(r.widths.map((w) => [w.short.strike, w.passes])).toEqual([
      [110, true],
      [115, false],
    ]);
    expect(r.widths[0]).toMatchObject({ debit: 2.005, debitMid: 2, debitNatural: 2.01, maxLoss: 200.5, maxProfitDollars: 299.5 });
  });

  it("puts the first account's budget beside the list", () => {
    write([ROW]);
    evaluate({ debit_spread_budget: BUDGET }, { debit_spread_budget: { ...BUDGET, dollars: 9999 } });
    expect(readDebitSpreadList(config, null).account).toEqual({ name: "****1234", capPct: 0.03, availableBp: 5000, dollars: 420 });
  });

  it("keeps an unknown amount unknown, and an evaluation from before the budget is no account", () => {
    write([ROW]);
    evaluate({ debit_spread_budget: { ...BUDGET, available_bp: null, dollars: null } });
    expect(readDebitSpreadList(config, null).account?.dollars).toBeNull();
    evaluate({ available_bp: 5000, screen_fit: {} });
    expect(readDebitSpreadList(config, null).account).toBeNull();
  });

  it("reads an unknown earnings spelling as unknown, and gives a put spread no ex-dividend state", () => {
    write([{ ...ROW, spread: "put", earnings: "later", ex_dividend: null }]);
    expect(readDebitSpreadList(config, null).rows[0]).toMatchObject({ spread: "put", earnings: "unknown", exDividend: null });
  });

  it("carries each setup's close, and a width's trade only whole: one from before version 9 has none", () => {
    const { trade, ...old } = WIDTH;
    write([{ ...ROW, widths: [WIDTH, old, { ...WIDTH, trade: { ...trade, cost: null } }] }]);
    const r = readDebitSpreadList(config, null).rows[0]!;
    expect(r.signals).toEqual([{ setup: "breakout", date: "2026-12-28", ago: 0 }]);
    expect(r.widths.map((w) => w.trade)).toEqual([
      { feeOpen: 2.24, cost: 202.74, maxProfit: 297.26, profitPerDollar: 1.47, breakeven: 107.0274, move: 0.0391, probPast: 0.28 },
      null,
      null,
    ]);
  });

  describe("the last session one fit", () => {
    const CLEAR = { ...ROW, earnings: "clear", widths: [WIDTH] };
    const on = (day: string, rows: unknown[] | undefined, dollars: number | null) => {
      write(rows, `${day}.json`);
      fs.mkdirSync(manage, { recursive: true });
      const doc = { accounts: [{ account: "****1234", portfolio: { candidates: { debit_spread_budget: { ...BUDGET, dollars } } } }] };
      fs.writeFileSync(path.join(manage, `eval-${day}.json`), JSON.stringify(doc));
    };
    const last = () => readDebitSpreadList(config, "2026-12-29").lastFit;

    it("is the newest earlier one, each judged by its own day's amount, and is not said while one fits", () => {
      on("2026-12-24", [CLEAR], 420);
      on("2026-12-28", [CLEAR], 100);
      on("2026-12-29", [], 420);
      on("2026-12-30", [CLEAR], 420);
      expect(last()).toBe("2026-12-24");
      on("2026-12-29", [CLEAR], 420);
      expect(last()).toBeNull();
    });

    it("counts the cost with its fee, a width that trades, and no report before expiry", () => {
      on("2026-12-29", [], 420);
      on("2026-12-28", [CLEAR], 202.74);
      expect(last()).toBe("2026-12-28");
      on("2026-12-28", [CLEAR], 202);
      expect(last()).toBeNull();
      on("2026-12-28", [{ ...CLEAR, widths: [{ ...WIDTH, passes: false }] }], 420);
      expect(last()).toBeNull();
      on("2026-12-28", [{ ...CLEAR, earnings: "in-trade" }], 420);
      expect(last()).toBeNull();
      on("2026-12-28", [{ ...CLEAR, widths: [{ ...WIDTH, trade: undefined }] }], 420);
      expect(last()).toBeNull();
      on("2026-12-28", [CLEAR], null);
      expect(last()).toBeNull();
    });

    it("stops at the first session from before the list existed", () => {
      on("2026-12-23", [CLEAR], 420);
      on("2026-12-28", undefined, 420);
      on("2026-12-29", [], 420);
      expect(last()).toBeNull();
    });
  });

  it("an older file has no list: built false, never an empty list", () => {
    write(undefined);
    expect(readDebitSpreadList(config, null)).toMatchObject({ built: false, rows: [], day: "2026-12-29" });
  });

  it("opens the session asked for, else the newest", () => {
    write([ROW], "2026-12-28.json");
    write([], "2026-12-29.json");
    expect(readDebitSpreadList(config, "2026-12-28").rows).toHaveLength(1);
    expect(readDebitSpreadList(config, "2026-01-01").day).toBe("2026-12-29");
  });
});

describe("the exit plan of a debit spread", () => {
  it("is each width's own, the option bought first", () => {
    write([ROW]);
    writePlans(manage, "2026-12-29", "2026-12-29T20:10:00Z", {
      "debit-spreads|X105|X110": PLAN(1),
      "debit-spreads|X115|X105": PLAN(2),
    });
    const got = readDebitSpreadList(config, null);
    expect(got.rows[0]!.widths.map((w) => w.exitPlan?.takeProfit?.price ?? null)).toEqual([1, null]);
    expect(got.planAccount!.netLiq).toBe(13850);
  });
});
