import { afterEach, beforeEach, describe, expect, it } from "vitest";
import fs from "node:fs";
import os from "node:os";
import path from "node:path";
import type { TradeReport } from "@console/shared";
import type { ConsoleConfig } from "../src/config.js";
import { readEarningsReport } from "../src/readers/earningsReport.js";

/** Earnings' report tab, read from a made-up file the module's own writer made. */
const FILE = path.join(__dirname, "fixtures", "earnings-trade-report.json");
type Doc = { mode: string; as_of: string; scopes: TradeReport[] };
const CONDOR = "strat_test:iron_condor";
const DEBIT = "strat_test:expected_move_butterfly";

let tmp: string;
let config: ConsoleConfig;
let doc: Doc;
beforeEach(() => {
  tmp = fs.mkdtempSync(path.join(os.tmpdir(), "earnings-report-"));
  config = { port: 0, paths: { cherrypick: tmp, meicDir: tmp, earningsDir: tmp } } as unknown as ConsoleConfig;
  doc = JSON.parse(fs.readFileSync(FILE, "utf-8")) as Doc;
});
afterEach(() => fs.rmSync(tmp, { recursive: true, force: true }));

const scope = (arm: string) => doc.scopes.find((s) => s.scope.name === arm)!;
const read = (arm: string | null = null) => {
  fs.writeFileSync(path.join(tmp, "trade_report-paper.json"), JSON.stringify(doc));
  return readEarningsReport(config, arm);
};
const cents = (v: number) => Math.round(v * 100) / 100;

describe("the arms", () => {
  it("lists strategies before set-apart arms, most trades first, and opens on the first", () => {
    scope("filtered:iron_condor").footnote.trades = 900;
    const x = read();
    expect(x.arms.map((a) => [a.arm, a.apart])).toEqual([
      [CONDOR, false],
      ["strat_test:iron_fly", false],
      [DEBIT, false],
      ["filtered:iron_condor", true],
    ]);
    expect(x.own?.arm).toBe(CONDOR);
    expect(read("not an arm").own?.arm).toBe(CONDOR);
    expect(read(DEBIT).own?.arm).toBe(DEBIT);
  });

  it("gives the reason, and no figure, with no file", () => {
    const x = readEarningsReport(config, null);
    expect(x.own).toBeNull();
    expect(x.reason).toMatch(/earnings-trade-report/);
  });
});

describe("the money", () => {
  it("adds up from the trades to the module's own net", () => {
    for (const arm of doc.scopes.map((s) => s.scope.name)) {
      const own = read(arm).own!;
      const m = own.money;
      expect(m.net).toBe(scope(arm).headline.net);
      expect(cents(m.gross! - m.fees! - (m.settlement ?? 0) - m.slippage!)).toBe(m.net);
      if (own.credit) expect(cents(m.entry! + m.exit!)).toBe(m.gross);
      expect(own.points.at(-1)!.running).toBe(m.net);
    }
  });

  it("gives a debit arm no entry, exit or stopped-at-the-credit figure", () => {
    const own = read(DEBIT).own!;
    expect([own.credit, own.money.entry, own.money.exit, own.capped]).toEqual([false, null, null, null]);
    expect(own.losses[0]!.timesCredit).toBeNull();
  });

  it("gives no total once a trade's figure is missing, and never a zero", () => {
    scope(CONDOR).history[0]!.fees = null;
    expect(read().own!.money.fees).toBeNull();
    scope(CONDOR).history[0]!.net = null;
    const own = read().own!;
    expect([own.money.net, own.perTrade]).toEqual([null, null]);
    expect(own.splits!.every((s) => s.none === null || s.none.net === null)).toBe(true);
  });

  it("keeps a missing split's known part in the fees, so the column still adds up", () => {
    for (const r of scope(CONDOR).history) r.settlement = 0;
    const whole = read().own!.money;
    scope(CONDOR).history[0]!.settlement = null;
    scope(CONDOR).history[1]!.slippage = null;
    const m = read().own!.money;
    expect([m.settlement, m.slippage]).toEqual([null, null]);
    const known = scope(CONDOR).history.reduce((n, r) => n + Math.abs(r.slippage ?? 0), 0);
    expect(m.fees).toBeCloseTo(whole.fees! + known, 2);
  });

  it("reads a figure the module could not give as null", () => {
    (scope(CONDOR).headline as unknown as Record<string, unknown>).profit_factor = "n/r";
    expect(read().own!.profitFactor).toBeNull();
  });
});

describe("the trades", () => {
  it("puts the year on an entry day, the one before it across New Year", () => {
    const s = scope(CONDOR);
    Object.assign(s.trades_sorted[0]!, { label: "ZZZ 12-31", session: "2027-01-04" });
    Object.assign(s.trades_sorted[1]!, { label: "YYY 01-04", session: "2027-01-05" });
    Object.assign(s.trades_sorted[2]!, { label: "XXX", session: "2027-01-05" });
    expect(read().own!.sorted.slice(0, 3)).toMatchObject([
      { symbol: "ZZZ", entered: "2026-12-31" },
      { symbol: "YYY", entered: "2027-01-04" },
      { symbol: "XXX", entered: null },
    ]);
  });

  it("marks the worst trades from the largest loss, then the best, at their own place on the line", () => {
    const own = read().own!;
    const nets = own.marks.map((m) => m.net);
    expect(nets.slice(0, 3)).toEqual([...nets.slice(0, 3)].sort((a, b) => a - b));
    expect(nets.at(-1)).toBeGreaterThan(0);
    for (const m of own.marks) expect(scope(CONDOR).cumulative.points[m.at]!.net).toBe(m.net);
  });

  it("files a loss's readings under the splits, with an unrecorded one null", () => {
    const l = scope(CONDOR).largest_losses[0]!;
    l.bands["Report timing"] = null;
    const got = read().own!.losses[0]!;
    expect(got.readings.dispersion).toBe(l.bands["Move dispersion"]);
    expect(got.readings.timing).toBeNull();
    expect(Object.keys(got.readings)).not.toContain("ending");
  });
});

describe("the groups", () => {
  it("make every trade and every dollar of the arm, with a line for the ones not recorded", () => {
    const own = read().own!;
    expect(own.splits!.some((s) => s.none !== null)).toBe(true);
    for (const s of own.splits!) {
      expect(s.groups.reduce((n, g) => n + g.trades, s.none?.trades ?? 0)).toBe(own.trades);
      expect(cents(s.groups.reduce((n, g) => n + (g.net ?? 0), s.none?.net ?? 0))).toBeCloseTo(own.money.net!, 2);
    }
  });

  it("are held back, with the leads, under the trades an arm needs", () => {
    const x = read("strat_test:iron_fly");
    expect([x.own!.splits, x.own!.leads, x.needed]).toEqual([null, null, 50]);
  });

  it("list a losing split's best group once, as a loser", () => {
    const s = scope(CONDOR);
    if (s.avoid.withheld || s.improve.withheld) throw new Error("the fixture withholds its leads");
    const [best] = s.improve.rows;
    s.avoid.rows = [{ ...best!, avg_net: -1 }];
    s.improve.rows = [{ ...best!, avg_net: -1 }];
    expect(read().own!.leads!.rows.map((l) => l.why)).toEqual(["lost"]);
  });

  it("count a trade with no net among the not recorded, list no lead, and say where the line stops", () => {
    const s = scope(CONDOR);
    const was = read().own!.splits![0]!.none?.trades ?? 0;
    s.footnote.no_net = 1;
    s.footnote.trades += 1;
    s.cumulative.stops_before = "2026-12-01";
    const own = read().own!;
    expect(own.splits![0]!.none!.trades).toBe(was + 1);
    expect([own.leads, own.stopsBefore]).toEqual([null, "2026-12-01"]);
  });

  it("list both kinds of lead, and count only groups known at entry", () => {
    const own = read().own!;
    const s = scope(CONDOR);
    const n = (i: TradeReport["avoid"]) => (i.withheld ? 0 : i.rows.length);
    expect(own.leads!.rows).toHaveLength(n(s.avoid) + n(s.improve));
    expect(n(s.improve)).toBeGreaterThan(0);
    expect(own.leads!.rows.filter((l) => l.why === "best")).toHaveLength(n(s.improve));
    const early = own.splits!.filter((x) => x.key !== "ending").flatMap((x) => x.groups);
    expect([own.leads!.of, own.leads!.big]).toEqual([early.length, early.filter((g) => !g.thin).length]);
  });
});
