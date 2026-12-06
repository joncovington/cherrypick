import { beforeAll, describe, expect, it } from "vitest";
import fs from "node:fs";
import os from "node:os";
import path from "node:path";
import Database from "better-sqlite3";
import { earningsSetApartGroup } from "@console/shared";
import type { ConsoleConfig } from "../src/config.js";
import { earningsPooledClause, readEarningsAnalytics } from "../src/readers/earnings.js";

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
    expect(a.kpis.closedTrades).toBe(2);
    expect(a.kpis.totalNet).toBe(146);
    expect(a.strategies.map((s) => s.strategy).sort()).toEqual(["iron_condor", "iron_fly"]);
    expect(a.weekly.reduce((s, w) => s + w.net, 0)).toBe(146);
    expect(a.setApart).toEqual({ arms: 2, trades: 2, net: -284 });
  });

  it("names each open position's arm, so a twin's can be set apart", () => {
    const a = readEarningsAnalytics(config, "paper", "ALL");
    expect(a.openPositions.map((p) => p.arm)).toEqual(["advised:pead-gate-off:iron_fly"]);
  });

  it("agrees with the shared rule: the SQL keeps exactly the arms earningsSetApartGroup pools", () => {
    const db = new Database(":memory:");
    const arms = ["strat_test:iron_fly", "advised:pead-gate-off:iron_fly", "ADVISED:x:iron_fly", "advisedx:iron_fly", "", "default"];
    const [clause, param] = earningsPooledClause("arm");
    const kept = arms.filter(
      (arm) => db.prepare<[string, string], { k: number }>(`SELECT (${clause}) AS k FROM (SELECT ? AS arm)`).get(param, arm)?.k === 1,
    );
    expect(kept).toEqual(arms.filter((a) => earningsSetApartGroup(a) === null));
  });
});
