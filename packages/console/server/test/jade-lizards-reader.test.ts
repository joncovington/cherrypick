import { describe, it, expect, beforeEach } from "vitest";
import fs from "node:fs";
import os from "node:os";
import path from "node:path";
import type { ConsoleConfig } from "../src/config.js";
import { readJadeLizardList } from "../src/readers/incomeLists.js";
import { PLAN, writePlans } from "./exitPlanFixture.js";

/**
 * The jade lizard list: the reader renames `technicals income-lists`' lizard rows
 * (`jadelizards.build_row`, file version 4), joins manage's form for the account
 * (`candidates.lizard_fit`) by put strike, and decides nothing.
 */

let tmp: string;
let config: ConsoleConfig;
let manage: string;

function write(name: string, doc: unknown): void {
  const dir = path.join(tmp, "technicals", "income-lists");
  fs.mkdirSync(dir, { recursive: true });
  fs.writeFileSync(path.join(dir, name), JSON.stringify(doc));
}

const leg = (strike: number, right: string, qty: number) => ({ option: null, strike, right, qty, bid: 1, ask: 1.1 });
const CLASSIC = {
  put_long: null,
  put_width: null,
  call_short: 107,
  call_long: 108,
  call_width: 1,
  credit: 2.1,
  credit_mid: 2.15,
  credit_natural: 2.05,
  max_loss: 9290,
  cash_secured: 9500,
  cash_required: 9390,
  breakeven_low: 92.9,
  breakeven_high: null,
  passes: true,
  legs: [leg(95, "P", -1), leg(107, "C", -1), leg(108, "C", 1)],
};
const DEFINED = {
  ...CLASSIC,
  put_long: 90,
  put_width: 5,
  credit: 1.9,
  max_loss: 310,
  cash_secured: null,
  cash_required: null,
  breakeven_low: 93.1,
};
const ROW = {
  symbol: "AAA",
  type: "Stock",
  spot: 100,
  expiry: "2027-01-15",
  dte: 35,
  window: "30-45",
  short_put: { strike: 95, option: null, delta: -0.25, bid: 2, ask: 2 },
  classic: CLASSIC,
  defined: DEFINED,
  earnings: "clear",
  earnings_date: null,
  leveraged: null,
};

function doc(lizards: unknown[] | undefined) {
  return {
    version: lizards === undefined ? 3 : 4,
    session: "2026-12-11",
    built_at: "2026-12-11T20:10:00Z",
    chain_taken_at: "2026-12-11T19:45:00Z",
    chain_complete: true,
    rule: { jade_lizards: { put_delta: 0.25, max_loss: 350, tested: "item 140 failed" } },
    names: 400,
    lists: { "short-puts": [], ...(lizards === undefined ? {} : { "jade-lizards": lizards }) },
    dropped: { "jade-lizards": { "no call spread clears its width": 12 } },
  };
}

beforeEach(() => {
  tmp = fs.mkdtempSync(path.join(os.tmpdir(), "jl-"));
  manage = path.join(tmp, "manage");
  config = { paths: { technicalsDir: path.join(tmp, "technicals"), manageDir: manage } } as unknown as ConsoleConfig;
});

describe("readJadeLizardList", () => {
  it("renames both forms and leaves every row unjudged with no evaluation", () => {
    write("2026-12-11.json", doc([ROW, { ...ROW, symbol: "BBB", defined: null }]));
    const p = readJadeLizardList(config, null);
    expect(p.built).toBe(true);
    expect(p.account).toBeNull();
    expect(p.rule).toEqual({ putDelta: 0.25, maxLoss: 350, tested: "item 140 failed" });
    expect(p.dropped).toEqual({ "no call spread clears its width": 12 });
    const [a, b] = p.rows;
    expect(a.classic.cashSecured).toBe(9500);
    expect(a.classic.cashRequired).toBe(9390);
    expect(a.defined?.cashRequired).toBeNull();
    expect(a.defined?.putWidth).toBe(5);
    expect(a.defined?.maxLoss).toBe(310);
    expect(a.classic.legs).toHaveLength(3);
    expect(a.accountForm).toBeNull();
    expect(b.defined).toBeNull();
  });

  it("reads each form after its opening fee, whole or not at all", () => {
    const trade = {
      fee_open: 4.49,
      net_credit: 185.51,
      max_loss: 314.49,
      hold: 310,
      kept_above: 85.51,
      breakeven: 93.1449,
      breakeven_high: null,
      points: [
        [90, -314.49],
        [95, 185.51],
        [107, 185.51],
        [108, 85.51],
      ],
    };
    const put = { ...ROW.short_put, iv: 0.41, prob_past: 0.27 };
    const fair = { fair_state: "valued", fair_value: 80, fair_gap: 0.25 };
    write("2026-12-11.json", doc([{ ...ROW, ...fair, short_put: put, earnings_estimated: true, defined: { ...DEFINED, trade } }]));
    const [a] = readJadeLizardList(config, null).rows;
    expect(a.defined?.trade).toEqual({
      feeOpen: 4.49,
      netCredit: 185.51,
      maxLoss: 314.49,
      hold: 310,
      keptAbove: 85.51,
      breakeven: 93.1449,
      breakevenHigh: null,
      points: trade.points,
    });
    expect([a.shortPut.iv, a.shortPut.probPast, a.earningsEstimated]).toEqual([0.41, 0.27, true]);
    expect([a.fair?.fairState, a.fair?.fairGap]).toEqual(["valued", 0.25]);
    // An older form has only the figures before fees.
    expect([a.classic.trade, a.classic.grossCredit, a.classic.grossAbove]).toEqual([null, 210, 110]);
    write("2026-12-11.json", doc([{ ...ROW, defined: { ...DEFINED, trade: { ...trade, points: trade.points.slice(1) } } }]));
    expect(readJadeLizardList(config, null).rows[0].defined?.trade).toBeNull();
  });

  it("joins manage's form for the account by put strike", () => {
    write("2026-12-11.json", doc([ROW, { ...ROW, symbol: "NEW" }]));
    fs.mkdirSync(manage, { recursive: true });
    const screen_fit = {
      AAA: { short_put: {}, covered_call: 0, jade_lizard: { "95": { cash_secured: 9500, bp: 9290, form: "defined" } } },
    };
    const evalDoc = {
      accounts: [{ account: "****1234", portfolio: { candidates: { account_basis: "cash", available_bp: 8000, screen_fit } } }],
    };
    fs.writeFileSync(path.join(manage, "eval-2026-12-11.json"), JSON.stringify(evalDoc));
    const p = readJadeLizardList(config, null);
    expect(p.account).toEqual({ name: "****1234", basis: "cash", availableBp: 8000 });
    expect(p.rows.map((r) => [r.symbol, r.accountForm, r.accountBp])).toEqual([
      ["AAA", "defined", 9290],
      ["NEW", null, null], // a name manage did not judge stays unjudged
    ]);
  });

  it("an older file has no list: built false, never an empty list", () => {
    write("2026-12-10.json", doc(undefined));
    const p = readJadeLizardList(config, null);
    expect(p.built).toBe(false);
    expect(p.rows).toEqual([]);
  });
});

describe("the exit plan of a jade lizard", () => {
  it("is each form's own, by its options in the list's order", () => {
    const named = (form: typeof CLASSIC, ...options: string[]) => ({
      ...form,
      legs: options.map((option, i) => ({ ...form.legs[Math.min(i, 2)]!, option })),
    });
    const row = { ...ROW, classic: named(CLASSIC, "P95", "C107", "C108"), defined: named(DEFINED, "P95", "P90", "C107", "C108") };
    write("2026-12-11.json", doc([row, ROW]));
    writePlans(manage, "2026-12-11", "2026-12-11T20:10:00Z", {
      "jade-lizards|P95|C107|C108": PLAN(1),
      "jade-lizards|P95|P90|C107|C108": PLAN(2),
    });
    const got = readJadeLizardList(config, null);
    expect(got.rows[0]!.classic.exitPlan!.takeProfit!.price).toBe(1);
    expect(got.rows[0]!.defined!.exitPlan!.takeProfit!.price).toBe(2);
    expect(got.rows[1]!.classic.exitPlan).toBeNull();
    expect(got.planAccount!.netLiq).toBe(13850);
  });
});
