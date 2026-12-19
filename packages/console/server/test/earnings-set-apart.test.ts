import { beforeAll, describe, expect, it } from "vitest";
import fs from "node:fs";
import os from "node:os";
import path from "node:path";
import Database from "better-sqlite3";
import {
  ADVISED_ARM_PREFIX,
  earningsArmName,
  earningsSetApartGroup,
  isAdvisedArm,
  isFilteredArm,
  meicSetApartGroup,
  notAdvisedClause,
  notEarningsSetApartClause,
  isExitArm,
} from "@console/shared";
import type { ConsoleConfig } from "../src/config.js";
import { armsIn } from "../src/readers/armStatus.js";
import { NO_RANGE } from "../src/readers/dateRange.js";
import { readEarningsAnalytics, readEarningsCloses, readEarningsDetail } from "../src/readers/earnings.js";

/**
 * Earnings' pooled figures are the 7 strategy arms' alone (owner's call, 2026-12-06, as #1738 for
 * MEIC): an advised twin (`advised:<experiment>:<strategy>`) is set apart, counted on a line of its
 * own, never added in.
 */

const SCHEMA = fs.readFileSync(path.join(__dirname, "fixtures", "earnings-ledger-schema.sql"), "utf-8");
const at = (day: string) => Date.parse(`${day}T18:00:00Z`) / 1000;

let config: ConsoleConfig;

beforeAll(() => {
  const tmp = fs.mkdtempSync(path.join(os.tmpdir(), "console-earnings-apart-"));
  const dir = path.join(tmp, "earnings");
  fs.mkdirSync(dir);
  const db = new Database(path.join(dir, "paper_trades.db"));
  db.exec(SCHEMA);
  const ins = db.prepare(
    `INSERT INTO trades (order_id, strategy, symbol, expiration, entry_credit, pnl, opened_at, closed_at, quantity,
       entry_cost, exit_cost, status, arm)
     VALUES (?, ?, 'ZM', '2026-10-17', 1, ?, ?, ?, 1, 1, 1, ?, ?)`,
  );
  ins.run("a", "iron_fly", 100, at("2026-10-13"), at("2026-10-14"), "closed", "strat_test:iron_fly"); // net 98
  ins.run("b", "iron_condor", 50, at("2026-10-13"), at("2026-10-14"), "closed", "strat_test:iron_condor"); // net 48
  ins.run("c", "iron_fly", -300, at("2026-10-13"), at("2026-10-14"), "closed", "advised:pead-gate-off:iron_fly"); // net -302
  ins.run("d", "iron_condor", 20, at("2026-10-13"), at("2026-10-15"), "closed", "advised:condor-take-earlier:iron_condor"); // net 18
  ins.run("e", "iron_fly", null, at("2026-10-15"), null, "open", "advised:pead-gate-off:iron_fly");
  ins.run("f", "iron_condor", null, at("2026-10-15"), null, "open", "strat_test:iron_condor");
  // Two open twins against one open strategy arm: the held count tells the two apart.
  ins.run("g", "iron_fly", null, at("2026-10-15"), null, "open", "advised:pead-gate-off:iron_condor");
  // A strategy close on a later day (net 8), and a third twin close in an arm that already closed one (net -52).
  ins.run("h", "iron_fly", 10, at("2026-10-14"), at("2026-10-16"), "closed", "strat_test:iron_fly");
  ins.run("i", "iron_fly", -50, at("2026-10-13"), at("2026-10-15"), "closed", "advised:pead-gate-off:iron_fly");
  db.close();
  const configDir = path.join(tmp, "config");
  fs.mkdirSync(configDir);
  fs.writeFileSync(path.join(configDir, "earnings.json"), JSON.stringify({ strategies: { iron_fly: {}, iron_condor: {} } }));
  config = {
    paths: { earningsDir: dir, orchestratorConfig: path.join(tmp, "none.json"), fliesConfig: path.join(configDir, "flies.json") },
  } as unknown as ConsoleConfig;
});

describe("earnings: advised twins set apart", () => {
  it("pools the strategy arms alone and counts the twins on their own line", () => {
    const a = readEarningsAnalytics(config, "paper", "ALL");
    expect(a.kpis.closedTrades).toBe(3);
    expect(a.kpis.totalNet).toBe(154);
    expect(a.kpis.expectancy).toBeCloseTo(154 / 3, 10);
    expect(a.kpis.strategiesActive).toBe(2);
    expect(a.weekly.reduce((s, w) => s + w.net, 0)).toBe(154);
    // Three twin closes in two arms: the arms are counted once each, never once a trade.
    expect(a.setApart).toEqual({ arms: 2, trades: 3, net: -336 });
  });

  it("counts the sessions the strategy arms closed in, once each and never a twin's", () => {
    // a and b close on 10-14, h on 10-16; the twins close on 10-14 and 10-15, which add no session here.
    expect(readEarningsAnalytics(config, "paper", "ALL").kpis.sessions).toBe(2);
  });

  it("counts the strategy arms' held positions apart from a twin's, and lists the book whole", () => {
    const a = readEarningsAnalytics(config, "paper", "ALL");
    expect(a.kpis.held).toBe(1);
    expect(a.openPositions).toHaveLength(3);
  });

  it("hands the window's closes over already split: the strategy arms' alone, newest first, as many as asked", () => {
    const range = { from: "2026-10-14", to: "2026-10-15" };
    const all = readEarningsCloses(config, range, 25);
    // h closed on 10-16, outside the range.
    expect(all.total).toBe(2);
    expect(all.rows.map((r) => r.arm).sort()).toEqual(["strat_test:iron_condor", "strat_test:iron_fly"]);
    const one = readEarningsCloses(config, range, 1);
    expect([one.rows.length, one.total]).toEqual([1, 2]);
  });

  it("lists the closes newest first across days, and bounds them by the range", () => {
    const wide = readEarningsCloses(config, { from: "2026-10-14", to: "2026-10-16" }, 25);
    expect(wide.rows.map((r) => r.orderId)[0]).toBe("h");
    expect(wide.rows.map((r) => r.closedAt?.slice(0, 10))).toEqual(["2026-10-16", "2026-10-14", "2026-10-14"]);
    expect(readEarningsCloses(config, { from: "2026-10-16", to: "2026-10-16" }, 25).total).toBe(1);
  });

  it("never lists a position still open, whatever the range", () => {
    const unbounded = readEarningsCloses(config, NO_RANGE, 25);
    expect(unbounded.total).toBe(3);
    expect(unbounded.rows.every((r) => r.closedAt !== null)).toBe(true);
  });

  it("agrees with the shared rule: the SQL keeps exactly the arms earningsSetApartGroup pools", () => {
    const db = new Database(":memory:");
    const arms = ["strat_test:iron_fly", "advised:pead-gate-off:iron_fly", "ADVISED:x:iron_fly", "advisedx:iron_fly", "", "default"];
    const [clause, param] = notAdvisedClause("arm");
    const kept = arms.filter(
      (arm) => db.prepare<[string, string], { k: number }>(`SELECT (${clause}) AS k FROM (SELECT ? AS arm)`).get(param, arm)?.k === 1,
    );
    expect(kept).toEqual(arms.filter((a) => earningsSetApartGroup(a) === null));
  });
});

describe("one advised rule for every module", () => {
  it("sets the same arms apart as advised in MEIC and earnings", () => {
    const arms = ["advised:x", "advised:x:iron_fly", "ADVISED:x", "strat_test:iron_fly", "baseline", "control"];
    expect(arms.map((a) => earningsSetApartGroup(a) === "advised")).toEqual(arms.map((a) => meicSetApartGroup(a) === "advised"));
  });
});

describe("the advised rule, edge by edge", () => {
  it("is the prefix with its colon, case-sensitive, and nothing near it", () => {
    expect(ADVISED_ARM_PREFIX).toBe("advised:");
    expect(isAdvisedArm("advised:x")).toBe(true);
    for (const near of ["advisedx:iron_fly", "advised", "ADVISED:x", "x:advised:y", "", "strat_test:iron_fly"])
      expect([near, isAdvisedArm(near)]).toEqual([near, false]);
  });

  it("names an earnings arm for a page: the strategy, or the experiment and the strategy it twins", () => {
    expect(earningsArmName("strat_test:iron_fly")).toEqual({ name: "iron_fly", twinOf: null });
    expect(earningsArmName("advised:pead-gate-off:iron_fly")).toEqual({ name: "pead-gate-off", twinOf: "iron_fly" });
    // An experiment name holding a colon keeps it: everything between the prefix and the strategy.
    expect(earningsArmName("advised:a:b:iron_fly")).toEqual({ name: "a:b", twinOf: "iron_fly" });
    // A lone advised tag has no strategy to twin and no experiment to name: it reads as itself.
    expect(earningsArmName("advised:x")).toEqual({ name: "advised:x", twinOf: null });
    // Any other tag reads as itself.
    expect(earningsArmName("default")).toEqual({ name: "default", twinOf: null });
  });
});

describe("earnings: the filtered arm set apart (#2110)", () => {
  let fcfg: ConsoleConfig;
  beforeAll(() => {
    const tmp = fs.mkdtempSync(path.join(os.tmpdir(), "console-earnings-filtered-"));
    const dir = path.join(tmp, "earnings");
    fs.mkdirSync(dir);
    const db = new Database(path.join(dir, "paper_trades.db"));
    db.exec(SCHEMA);
    const ins = db.prepare(
      `INSERT INTO trades (order_id, strategy, symbol, expiration, entry_credit, pnl, opened_at, closed_at, quantity,
         entry_cost, exit_cost, status, arm)
       VALUES (?, ?, 'ZM', '2026-12-25', 1, ?, ?, ?, 1, 1, 1, ?, ?)`,
    );
    ins.run("a", "iron_fly", 100, at("2026-12-21"), at("2026-12-22"), "closed", "strat_test:iron_fly"); // net 98
    ins.run("fa", "iron_fly", 100, at("2026-12-21"), at("2026-12-22"), "closed", "filtered:iron_fly"); // net 98
    ins.run("fb", "iron_condor", -40, at("2026-12-21"), at("2026-12-22"), "closed", "filtered:iron_condor"); // net -42
    ins.run("t", "iron_fly", -300, at("2026-12-21"), at("2026-12-22"), "closed", "advised:x:iron_fly"); // net -302
    ins.run("fo", "iron_fly", null, at("2026-12-22"), null, "open", "filtered:iron_fly");
    db.prepare("UPDATE trades SET capital_at_risk = 700 WHERE order_id = 'fo'").run();
    ins.run("xa", "iron_condor", 30, at("2026-12-21"), at("2026-12-22"), "closed", "exit:protect-breakeven:iron_condor"); // net 28
    ins.run("xo", "iron_condor", null, at("2026-12-22"), null, "open", "exit:protect-breakeven:iron_condor");
    ins.run("o", "iron_fly", null, at("2026-12-22"), null, "open", "strat_test:iron_fly");
    db.prepare("UPDATE trades SET capital_at_risk = 500 WHERE order_id = 'o'").run();
    db.prepare("UPDATE trades SET capital_at_risk = 300 WHERE order_id = 'xo'").run();
    db.close();
    const configDir = path.join(tmp, "config");
    fs.mkdirSync(configDir);
    fs.writeFileSync(path.join(configDir, "earnings.json"), JSON.stringify({ strategies: { iron_fly: {}, iron_condor: {} } }));
    fcfg = {
      paths: { earningsDir: dir, orchestratorConfig: path.join(tmp, "none.json"), fliesConfig: path.join(configDir, "flies.json") },
    } as unknown as ConsoleConfig;
  });

  it("pools the strategy arms alone, with the filtered arm and the twins each on a line of their own", () => {
    const a = readEarningsAnalytics(fcfg, "paper", "ALL");
    expect([a.kpis.closedTrades, a.kpis.totalNet]).toEqual([1, 98]);
    expect(a.setApart).toEqual({ arms: 1, trades: 1, net: -302 });
    expect(a.filtered).toEqual({ arms: 2, trades: 2, net: 56 });
    expect(a.exitArm).toEqual({ arms: 1, trades: 1, net: 28 });
  });

  it("keeps the set-apart arms out of the detail's equity and per-strategy rows", () => {
    const d = readEarningsDetail(fcfg, "paper", "ALL");
    expect(d.equity.at(-1)?.cumulative).toBe(98);
    expect(d.perStrategy.map((s) => [s.strategy, s.trades])).toEqual([["iron_fly", 1]]);
  });

  it("keeps the desk's open count and capital at risk the strategy arms' (#2152)", () => {
    const d = readEarningsDetail(fcfg, "paper", "ALL");
    expect([d.openCount, d.capitalAtRisk]).toEqual([1, 500]);
  });

  it("keeps the arm count and the held count the strategy arms'", () => {
    const a = readEarningsAnalytics(fcfg, "paper", "ALL");
    expect(a.kpis.arms).toBe(2);
    expect(a.kpis.held).toBe(1);
  });

  it("never lists a filtered close among the strategy arms' closes", () => {
    const c = readEarningsCloses(fcfg, NO_RANGE, 25);
    expect(c.rows.map((r) => r.orderId)).toEqual(["a"]);
  });

  it("agrees with the shared rule: the SQL keeps exactly the arms earningsSetApartGroup pools", () => {
    const db = new Database(":memory:");
    const arms = [
      "strat_test:iron_fly",
      "filtered:iron_fly",
      "FILTERED:iron_fly",
      "filteredx:iron_fly",
      "exit:protect-breakeven:iron_condor",
      "EXIT:protect-breakeven:iron_condor",
      "exitx:iron_condor",
      "advised:x:iron_fly",
      "",
      "default",
    ];
    const [clause, params] = notEarningsSetApartClause("arm");
    // The clause's `?`s come first in the text, so they bind first.
    const pooled = arms.filter(
      (arm) => (db.prepare(`SELECT (${clause}) AS k FROM (SELECT ? AS arm)`).get(...params, arm) as { k: number }).k === 1,
    );
    expect(pooled).toEqual(arms.filter((a) => earningsSetApartGroup(a) === null));
  });

  it("names the filtered arm for a page, with its strategy", () => {
    expect(earningsArmName("filtered:iron_condor")).toEqual({ name: "filtered", twinOf: "iron_condor" });
    expect(earningsSetApartGroup("filtered:iron_fly")).toBe("filtered");
    expect(isFilteredArm("filteredx:iron_fly")).toBe(false);
  });

  it("names the exit arm for a page by its exit, with its strategy", () => {
    expect(earningsArmName("exit:protect-breakeven:iron_condor")).toEqual({ name: "protect-breakeven", twinOf: "iron_condor" });
    expect(earningsSetApartGroup("exit:protect-breakeven:iron_condor")).toBe("exit");
    expect(isExitArm("exitx:iron_condor")).toBe(false);
  });

  it("sets apart every registry arm that is not a strategy's own book", () => {
    const reg = armsIn("earnings", { strategies: { iron_fly: {}, iron_condor: {}, directional_credit_spread: {} } })!;
    for (const a of reg) if (!a.startsWith("strat_test:")) expect([a, earningsSetApartGroup(a)]).not.toEqual([a, null]);
  });
});
