import { describe, it, expect, beforeEach } from "vitest";
import fs from "node:fs";
import os from "node:os";
import path from "node:path";
import type { ConsoleConfig } from "../src/config.js";
import { readCreditSpreadList, readDebitSpreadList, readIncomeList, readJadeLizardList } from "../src/readers/incomeLists.js";
import { PLAN, writePlans } from "./exitPlanFixture.js";

/**
 * Our own income lists: the reader renames `technicals income-lists`' file and decides nothing.
 */

let tmp: string;
let config: ConsoleConfig;

function write(name: string, doc: unknown): void {
  const dir = path.join(tmp, "technicals", "income-lists");
  fs.mkdirSync(path.dirname(path.join(dir, name)), { recursive: true });
  fs.writeFileSync(path.join(dir, name), JSON.stringify(doc));
}

const ROW = {
  symbol: "AAA",
  type: "Stock",
  spot: 100,
  expiry: "2026-12-18",
  dte: 59,
  strike: 88,
  delta: -0.158,
  iv: 0.31,
  bid: 1.2,
  ask: 1.3,
  mid: 1.25,
  working: 1.225,
  premium: 122.5,
  return: 0.01392,
  annual: 0.0861,
  distance: -0.12,
  open_interest: 900,
  volume: 40,
  passes: true,
  quiet: false,
  earnings: "in-trade",
  earnings_date: "2026-11-05",
  earnings_estimated: false,
  ex_dividend_in_trade: null,
};

function doc(session: string, rows: unknown[]) {
  return {
    version: 1,
    session,
    built_at: "2026-10-20T19:10:00Z",
    chain_taken_at: "2026-10-20T18:45:00Z",
    chain_complete: true,
    chain_problem: null,
    rule: { short_put_delta: 0.16, covered_call_delta: 0.16 },
    names: 3,
    lists: { "short-puts": rows, "covered-calls": [{ ...ROW, strike: 110, delta: 0.161, window: "30-45" }] },
    dropped: { "short-puts": { "no chain": 1 }, "covered-calls": {} },
  };
}

beforeEach(() => {
  tmp = fs.mkdtempSync(path.join(os.tmpdir(), "console-income-lists-"));
  config = { paths: { technicalsDir: path.join(tmp, "technicals") } } as unknown as ConsoleConfig;
});

describe("readIncomeList", () => {
  it("looks each row's fit up in manage's evaluation of the session, and none without one", () => {
    write("2026-10-20.json", doc("2026-10-20", [ROW, { ...ROW, symbol: "BIG", strike: 900 }, { ...ROW, symbol: "NEW" }]));
    const manage = path.join(tmp, "manage");
    config = { paths: { technicalsDir: path.join(tmp, "technicals"), manageDir: manage } } as unknown as ConsoleConfig;
    const before = readIncomeList(config, "short-puts", null);
    expect(before.fitBasis).toBeNull();
    expect(before.rows.map((r) => r.fit)).toEqual([null, null, null]);
    fs.mkdirSync(manage, { recursive: true });
    const screen_fit = {
      AAA: { short_put: { "88": { bp: 8678, fits: false } }, covered_call: 2 },
      BIG: { short_put: { "900": { bp: 89000, fits: false } }, covered_call: 0 },
    };
    const evalDoc = {
      accounts: [{ account: "****1234", portfolio: { candidates: { account_basis: "cash", available_bp: 8051.34, screen_fit } } }],
    };
    fs.writeFileSync(path.join(manage, "eval-2026-10-20.json"), JSON.stringify(evalDoc));
    const puts = readIncomeList(config, "short-puts", null);
    expect(puts.fitBasis).toEqual({ session: "2026-10-20", availableBp: 8051.34, basis: "cash", account: "****1234" });
    // What one contract ties up is manage's figure for the account, null where it did not judge the strike.
    expect(puts.rows.map((r) => r.cashNeeded)).toEqual([8678, 89000, null]);
    expect(puts.rows.map((r) => [r.symbol, r.fit])).toEqual([
      ["AAA", false],
      ["BIG", false],
      ["NEW", null], // a name manage did not judge stays unjudged
    ]);
    const calls = readIncomeList(config, "covered-calls", null);
    expect(calls.rows.map((r) => [r.symbol, r.fit, r.cashNeeded])).toEqual([["AAA", true, null]]);
  });

  it("reads the newest session, never a trial, and renames without deciding", () => {
    write("2026-10-19.json", doc("2026-10-19", []));
    write("2026-10-20.json", doc("2026-10-20", [ROW]));
    write("2026-10-21.trial.json", doc("2026-10-21", [ROW, ROW]));
    const p = readIncomeList(config, "short-puts", null);
    expect(p.day).toBe("2026-10-20");
    expect(p.days).toEqual(["2026-10-20", "2026-10-19"]);
    expect(p.targetDelta).toBe(0.16);
    expect(p.dropped).toEqual({ "no chain": 1 });
    expect(p.rows).toHaveLength(1);
    expect(p.rows[0]).toMatchObject({
      symbol: "AAA",
      strike: 88,
      delta: -0.158,
      working: 1.225,
      premium: 122.5,
      returnFraction: 0.01392,
      annualFraction: 0.0861,
      distanceFraction: -0.12,
      openInterest: 900,
      passes: true,
      earnings: "in-trade",
      earningsDate: "2026-11-05",
    });
    expect(readIncomeList(config, "covered-calls", null).rows[0]).toMatchObject({ window: "30-45", strike: 110 });
  });

  it("passes a fund's leveraged badge through, and a list built before it reads none", () => {
    write("2026-10-20.json", doc("2026-10-20", [{ ...ROW, symbol: "TQQQ", leveraged: "leveraged" }, ROW]));
    const rows = readIncomeList(config, "short-puts", null).rows;
    expect(rows.map((r) => [r.symbol, r.leveraged])).toEqual([
      ["TQQQ", "leveraged"],
      ["AAA", null],
    ]);
  });

  it("passes the trade after its opening fee through, and a list built before it has none", () => {
    const trade = {
      fee_open: 1.14,
      net_credit: 121.36,
      net_return: 0.013791,
      max_profit: 121.36,
      breakeven: 86.7864,
      down_fraction: 0.2,
      down_price: 70.4,
      down_net: -1638.64,
      zero_net: -8678.64,
      prob_past_strike: 0.1812,
    };
    const { down_net: _gone, ...partial } = trade;
    const rows = [
      { ...ROW, trade },
      { ...ROW, symbol: "OLD" },
      { ...ROW, symbol: "PART", trade: partial },
    ];
    write("2026-10-20.json", doc("2026-10-20", rows));
    expect(readIncomeList(config, "short-puts", null).rows.map((r) => r.trade)).toEqual([
      {
        feeOpen: 1.14,
        netCredit: 121.36,
        netReturn: 0.013791,
        maxProfit: 121.36,
        breakeven: 86.7864,
        downFraction: 0.2,
        downPrice: 70.4,
        downNet: -1638.64,
        zeroNet: -8678.64,
        probPastStrike: 0.1812,
      },
      null,
      null, // a money figure missing: the trade is not shown in part
    ]);
  });

  it("an older day is reachable; an unknown day falls back to the newest", () => {
    write("2026-10-19.json", doc("2026-10-19", [{ ...ROW, symbol: "OLD" }]));
    write("2026-10-20.json", doc("2026-10-20", [ROW]));
    expect(readIncomeList(config, "short-puts", "2026-10-19").rows[0].symbol).toBe("OLD");
    expect(readIncomeList(config, "short-puts", "2026-01-01").day).toBe("2026-10-20");
  });

  it.each([
    ["puts and calls", (day: string | null) => readIncomeList(config, "short-puts", day)],
    ["credit spreads", (day: string | null) => readCreditSpreadList(config, day)],
    ["jade lizards", (day: string | null) => readJadeLizardList(config, day)],
    ["debit spreads", (day: string | null) => readDebitSpreadList(config, day)],
  ])("a list refreshed during the day is no recorded day: %s", (_name, read) => {
    write("2026-10-19.json", doc("2026-10-19", [ROW]));
    write("intraday/2026-10-20.json", doc("2026-10-20", [ROW]));
    expect(read(null)).toMatchObject({ day: "2026-10-19", days: ["2026-10-19"] });
    expect(read("2026-10-20").day).toBe("2026-10-19");
  });

  it("an earnings state it does not know is unknown, never clear", () => {
    write("2026-10-20.json", doc("2026-10-20", [{ ...ROW, earnings: "maybe" }]));
    expect(readIncomeList(config, "short-puts", null).rows[0].earnings).toBe("unknown");
  });

  it("passes a call's ex-dividend state and date through; an older list has neither, and a junk state is none", () => {
    const calls = [
      { ...ROW, symbol: "PAST", ex_dividend_in_trade: false, ex_dividend: "past", ex_dividend_date: "2026-08-17" },
      { ...ROW, symbol: "OLD", ex_dividend_in_trade: false },
      { ...ROW, symbol: "JUNK", ex_dividend_in_trade: false, ex_dividend: "clear" },
    ];
    write("2026-10-20.json", { ...doc("2026-10-20", []), lists: { "short-puts": [], "covered-calls": calls } });
    const rows = readIncomeList(config, "covered-calls", null).rows;
    expect(rows.map((r) => [r.symbol, r.exDividend, r.exDividendDate, r.exDividendInTrade])).toEqual([
      ["PAST", "past", "2026-08-17", false],
      ["OLD", null, null, false],
      ["JUNK", null, null, false],
    ]);
  });

  it("nothing built is an empty list, not an error", () => {
    expect(readIncomeList(config, "short-puts", null)).toMatchObject({ day: null, days: [], rows: [] });
  });

  it("passes the fair-value fields through; a list built before them reads null, and a junk state is null", () => {
    const fair = {
      fair_value: 120,
      fair_low: 100,
      fair_high: 140,
      fair_gap: -0.1667,
      fair_state: "valued",
      fair_flags: ["terminal_heavy"],
    };
    write(
      "2026-10-27.json",
      doc("2026-10-27", [
        { ...ROW, ...fair },
        {
          ...ROW,
          symbol: "FUND",
          fair_value: null,
          fair_low: null,
          fair_high: null,
          fair_gap: null,
          fair_state: "not-applicable",
          fair_flags: [],
        },
        { ...ROW, symbol: "OLD" },
        { ...ROW, symbol: "JUNK", fair_state: "maybe", fair_flags: "x" },
      ]),
    );
    const rows = readIncomeList(config, "short-puts", null).rows;
    expect(rows.map((r) => [r.symbol, r.fair])).toEqual([
      ["AAA", { fairValue: 120, fairLow: 100, fairHigh: 140, fairGap: -0.1667, fairState: "valued", fairFlags: ["terminal_heavy"] }],
      ["FUND", { fairValue: null, fairLow: null, fairHigh: null, fairGap: null, fairState: "not-applicable", fairFlags: [] }],
      ["OLD", null],
      ["JUNK", { fairValue: null, fairLow: null, fairHigh: null, fairGap: null, fairState: null, fairFlags: [] }],
    ]);
  });
});

describe("the exit plan of a put or call", () => {
  const PUT = { ...ROW, option: "AAA   261218P00088000" };
  const BUILT = "2026-10-20T19:10:00Z";
  beforeEach(() => {
    config = { paths: { technicalsDir: path.join(tmp, "technicals"), manageDir: path.join(tmp, "manage") } } as unknown as ConsoleConfig;
    write("2026-10-20.json", doc("2026-10-20", [PUT, { ...PUT, symbol: "BBB", option: "BBB" }]));
  });
  const read = () => readIncomeList(config, "short-puts", "2026-10-20");

  it("is handed over as manage wrote it, for its own list and option", () => {
    writePlans(path.join(tmp, "manage"), "2026-10-20", BUILT, {
      [`short-puts|${PUT.option}`]: PLAN(),
      "covered-calls|BBB": PLAN(),
    });
    const got = read();
    expect(got.rows.map((r) => r.exitPlan === null)).toEqual([false, true]);
    expect(got.rows[0]!.exitPlan).toEqual({
      kind: "credit",
      shape: "put credit spread",
      riskCap: 0.035,
      takeProfit: { price: 0.78, side: "buy", dollars: 75.44, rule: "credit.take_profit", evidence: "tested", share: 0.5, capped: false },
      stop: { price: 3.12, side: "buy", dollars: -158.56, rule: "credit.stop", evidence: "practice", basis: "credit", share: 1 },
      timeExit: { date: "2027-02-22", days: 32, rule: "days_held", count: 30, fallsOn: "2027-02-20", evidence: "ours" },
      earnings: null,
    });
    expect(got.planAccount).toEqual({ name: "****1234", netLiq: 13850 });
  });

  it("is null on a day with no plans, and for plans of another build of the list", () => {
    expect([read().rows[0]!.exitPlan, read().planAccount]).toEqual([null, null]);
    writePlans(path.join(tmp, "manage"), "2026-10-20", "2026-10-20T19:25:00Z", { [`short-puts|${PUT.option}`]: PLAN() });
    expect(read().rows[0]!.exitPlan).toBeNull();
  });

  it("is null rather than half a plan; a covered call has no stop to miss", () => {
    const at = (over: object) => {
      writePlans(path.join(tmp, "manage"), "2026-10-20", BUILT, { [`short-puts|${PUT.option}`]: { ...PLAN(), ...over } });
      return read().rows[0]!.exitPlan;
    };
    expect(at({ take_profit: null })).toBeNull();
    expect(at({ stop: { price: 3.12 } })).toBeNull();
    expect(at({ time_exit: { date: "2027-02-22" } })).toBeNull();
    expect(at({ stop: null, time_exit: null })).toMatchObject({ stop: null, timeExit: null });
  });
});
