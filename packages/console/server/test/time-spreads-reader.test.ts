import { describe, it, expect, beforeEach } from "vitest";
import fs from "node:fs";
import os from "node:os";
import path from "node:path";
import type { ConsoleConfig } from "../src/config.js";
import { manageTimeSpreads, readTimeSpreads } from "../src/readers/timeSpreads.js";
import { PLAN, writePlans } from "./exitPlanFixture.js";

/**
 * The time-spread scanner's file and the account's rows: the reader renames the producers' fields and
 * decides nothing (made-up names and figures).
 */

let tmp: string;
let config: ConsoleConfig;

const STRUCTURE = {
  underlying: "XYZ",
  kind: "put calendar",
  direction: "neutral",
  label: "put calendar 2026-11-13/2026-12-18 100/100P",
  front: "2026-11-13",
  back: "2026-12-18",
  spot: 100.5,
  ratio: 1.3,
  iv_rank: 0.5,
  sector: "Tech",
  debit_mid: 2.56,
  debit_natural: 2.7,
  gap: null,
  debit_share_of_gap: null,
  front_iv: 0.6,
  back_iv: 0.45,
  net_delta: 1.2,
  theta_day: 9.5,
  pnl_flat: 120.0,
  pnl_up_5: -40.0,
  pnl_down_10: -150.0,
  loses_unchanged: false,
  breakeven: [94.1, 106.2],
  price_stop: [91.0, null],
  take_profit: 3.2,
  value_stop: 1.28,
  roll_by: "2026-11-10",
  max_loss: 256.0,
  earnings_date: "2026-12-01",
  long: { strike: 100, right: "P", option: "XYZ   261218P00100000" },
  short: { strike: 100, right: "P", option: "XYZ   261113P00100000" },
  entry_quotes: [
    [4.1, 4.3],
    [1.6, 1.7],
  ],
  modelled: true,
};

function writeEval(day: string, doc: unknown): void {
  const dir = path.join(tmp, "manage");
  fs.mkdirSync(dir, { recursive: true });
  fs.writeFileSync(path.join(dir, `eval-${day}.json`), JSON.stringify(doc));
}

function write(day: string, doc: unknown): void {
  const dir = path.join(tmp, "time-spreads");
  fs.mkdirSync(dir, { recursive: true });
  fs.writeFileSync(path.join(dir, `${day}.json`), JSON.stringify(doc));
}

beforeEach(() => {
  tmp = fs.mkdtempSync(path.join(os.tmpdir(), "console-time-spreads-"));
  config = { paths: { manageDir: path.join(tmp, "manage") } } as unknown as ConsoleConfig;
});

describe("readTimeSpreads", () => {
  it("says there is no scan yet", () => {
    const got = readTimeSpreads(config, null);
    expect(got.error).toMatch(/no time-spread scan yet/);
    expect(got.structures).toEqual([]);
  });

  it("reads the newest day, passing names first by ratio, then the rest by name", () => {
    write("2026-11-05", { rows: [], structures: [] });
    write("2026-11-06", {
      taken_at: "2026-11-06T15:30:00+00:00",
      complete: true,
      order: "ordered by the front/back IV ratio: a hypothesis, untested (item 54)",
      universe: 4,
      read: 4,
      passing: 2,
      shortlist: ["BBB", "AAA"],
      rows: [
        { symbol: "AAA", ratio: 1.2, passes: true, why: [] },
        { symbol: "ZZZ", ratio: 1.0, passes: false, why: ["front/back ratio under 1.15"] },
        { symbol: "BBB", ratio: 1.5, passes: true, why: [] },
        { symbol: "CCC", ratio: null, passes: false, why: ["no front or back expiry with an IV"] },
      ],
      structures: [STRUCTURE],
      structures_dropped: { "fails the leg bars as one order": 3 },
    });
    const got = readTimeSpreads(config, null);
    expect(got.day).toBe("2026-11-06");
    expect(got.days).toEqual(["2026-11-06", "2026-11-05"]);
    expect(got.terms.map((t) => t.symbol)).toEqual(["BBB", "AAA", "CCC", "ZZZ"]);
    expect(got.structures[0]).toMatchObject({ underlying: "XYZ", debitMid: 2.56, priceStop: [91.0, null], rollBy: "2026-11-10" });
    expect(got.dropped).toEqual({ "fails the leg bars as one order": 3 });
    expect(got.order).toMatch(/untested/);
  });

  it("carries the legs, their quotes and the earnings date", () => {
    write("2026-11-06", { rows: [], structures: [STRUCTURE] });
    const s = readTimeSpreads(config, null).structures[0]!;
    expect(s.earningsDate).toBe("2026-12-01");
    expect(s.longLeg).toEqual({ strike: 100, right: "P", option: "XYZ   261218P00100000" });
    expect(s.shortLeg?.option).toBe("XYZ   261113P00100000");
    expect(s.entryQuotes).toEqual([
      [4.1, 4.3],
      [1.6, 1.7],
    ]);
  });

  it("carries the money after fees whole, or not at all", () => {
    const trade = {
      fee_open: 2.24,
      fee_close: 0.24,
      max_loss: 258.24,
      flat: 117.5,
      flat_vol_down: 80,
      vol_drop: 0.05,
      best: 130,
      best_at: 100,
      breakeven: [94, null],
      curve: [
        [90, -250, -255],
        [100, 130, 90],
      ],
    };
    const { flat: _, ...partial } = trade;
    write("2026-11-06", {
      rows: [],
      structures: [
        { ...STRUCTURE, trade, leveraged: "inverse" },
        { ...STRUCTURE, trade: partial },
        STRUCTURE,
        {
          ...STRUCTURE,
          trade: {
            ...trade,
            curve: [
              [90, 1, 1],
              [91, null, 1],
            ],
          },
        },
      ],
    });
    const [whole, part, old, bare] = readTimeSpreads(config, null).structures;
    expect(whole).toMatchObject({ leveraged: "inverse", trade: { feeOpen: 2.24, maxLoss: 258.24, flat: 117.5, breakeven: [94, null] } });
    expect(whole!.trade!.curve[1]).toEqual([100, 130, 90]);
    expect(part!.trade).toBeNull();
    expect(bare!.trade).toBeNull();
    expect(old).toMatchObject({ trade: null, leveraged: null });
  });

  it("carries the rule, a fund, and counts names a day up to the day shown, a changed file read again", () => {
    const two = [STRUCTURE, { ...STRUCTURE, underlying: "ABC" }, STRUCTURE];
    write("2026-11-04", { rows: [], structures: two });
    write("2026-11-05", { rows: [], structures: [] });
    write("2026-11-06", {
      rule: { min_ratio: 1.15, min_iv_rank: 0.3 },
      rows: [{ symbol: "AAA", passes: true, why: [], fund: true }],
      structures: [STRUCTURE],
    });
    fs.writeFileSync(path.join(tmp, "time-spreads", "2026-11-03.json"), "{half");
    const got = readTimeSpreads(config, "2026-11-05");
    expect(got.history).toEqual([
      { day: "2026-11-04", names: 2 },
      { day: "2026-11-05", names: 0 },
    ]);
    const last = readTimeSpreads(config, null);
    expect(last.rule).toEqual({ minRatio: 1.15, minIvRank: 0.3 });
    expect(last.terms[0]!.fund).toBe(true);
    write("2026-11-04", { rows: [], structures: [STRUCTURE] });
    fs.utimesSync(path.join(tmp, "time-spreads", "2026-11-04.json"), new Date(), new Date(Date.now() + 5000));
    expect(readTimeSpreads(config, null).history[0]).toEqual({ day: "2026-11-04", names: 1 });
  });

  it("says why nothing is sized when the day has no evaluation, or one without time spreads", () => {
    write("2026-11-06", { rows: [], structures: [STRUCTURE] });
    const none = readTimeSpreads(config, null);
    expect(none.account).toBeNull();
    expect(none.accountNote).toMatch(/no manage evaluation for 2026-11-06/);
    writeEval("2026-11-06", { accounts: [{ account: "****1234", portfolio: {} }] });
    const bare = readTimeSpreads(config, null);
    expect(bare.account).toBeNull();
    expect(bare.accountNote).toMatch(/carries no time-spread rows/);
  });

  it("reads the account's sizing from that day's evaluation, without the account number", () => {
    write("2026-11-06", { rows: [], structures: [STRUCTURE] });
    writeEval("2026-11-06", {
      accounts: [
        { account: "****1234", portfolio: null },
        {
          account: "****5678",
          portfolio: {
            time_spreads: {
              source_session: "2026-11-06",
              bp_cap_pct: 0.6,
              fits: [{ ...STRUCTURE, units: 2, binding: null }],
              fits_total: 1,
              too_big: [{ ...STRUCTURE, label: "other", units: 0, binding: "per-trade risk" }],
              too_big_total: 5,
            },
          },
        },
      ],
    });
    const got = readTimeSpreads(config, null);
    expect(got.accountNote).toBeNull();
    expect(got.account?.fits[0]).toMatchObject({ units: 2 });
    expect(got.account?.tooBig[0]).toMatchObject({ binding: "per-trade risk" });
    expect(got.account?.tooBigTotal).toBe(5);
    expect(JSON.stringify(got)).not.toContain("5678");
  });
});

describe("manageTimeSpreads", () => {
  it("is null on an evaluation from before the field", () => {
    expect(manageTimeSpreads(undefined)).toBeNull();
  });

  it("renames the sized rows and the delta filter", () => {
    const got = manageTimeSpreads({
      source_session: "2026-11-06",
      edge: "no tested edge",
      delta_filter: { book_bwd: 150, limit: 100, bullish_held_back: true },
      bp_cap_pct: 0.6,
      fits: [{ ...STRUCTURE, units: 2, binding: null, held_name: false, held_sector: true, bp_after_pct: 0.35 }],
      fits_total: 1,
      too_big: [],
      too_big_total: 0,
      dropped: { "bullish while the book is over its delta limit": 2 },
      error: null,
    })!;
    expect(got.deltaFilter).toEqual({ bookBwd: 150, limit: 100, bullishHeldBack: true });
    expect(got.fits[0]).toMatchObject({ units: 2, heldSector: true, bpAfterPct: 0.35 });
    expect(got.edge).toBe("no tested edge");
  });
});

describe("the exit plan of a time spread", () => {
  it("is the one the scan wrote on the row, and null on an older scan", () => {
    writePlans(path.join(tmp, "manage"), "2026-11-06", "b", {});
    write("2026-11-06", { rows: [], structures: [{ ...STRUCTURE, exit_plan: PLAN(3.2) }, STRUCTURE] });
    const got = readTimeSpreads(config, null);
    expect(got.structures.map((s) => s.exitPlan?.takeProfit?.price ?? null)).toEqual([3.2, null]);
    expect(got.planAccount).toEqual({ name: "****1234", netLiq: 13850 });
  });
});
