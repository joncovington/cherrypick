import { afterAll, beforeAll, describe, expect, it } from "vitest";
import fs from "node:fs";
import os from "node:os";
import path from "node:path";
import Database from "better-sqlite3";
import type { ConsoleConfig } from "../src/config.js";
import { closePooledDbs } from "../src/readers/db.js";
import { readEntryAttempts } from "../src/readers/attempts.js";
import { readOccupancy, strikeRule } from "../src/readers/occupancy.js";

/** What MEIC's attempts tab reads beside the timeline: exact counts by recorded reason, and each arm's strike rule. */

const SCHEMA = fs.readFileSync(path.join(__dirname, "fixtures", "meic-ledger-schema.sql"), "utf-8");
let config: ConsoleConfig;

beforeAll(() => {
  const tmp = fs.mkdtempSync(path.join(os.tmpdir(), "console-meicdetails-"));
  fs.mkdirSync(path.join(tmp, "meic"), { recursive: true });
  fs.mkdirSync(path.join(tmp, "config"), { recursive: true });
  const db = new Database(path.join(tmp, "meic", "paper_trades.db"));
  db.exec(SCHEMA);
  const attempt = db.prepare(
    `INSERT INTO entry_attempts (ts, trade_date, arm, symbol, outcome, block_detail, underlying_price)
     VALUES (?, '2026-09-25', 'armA', ?, ?, ?, 6000)`,
  );
  // Two symbols refused in one minute with one outcome: the timeline keeps one, the counts both.
  attempt.run("10:00", "SPX", "gate_blocked", "credit_below_floor");
  attempt.run("10:00", "XSP", "gate_blocked", "call_delta_exceeds_ceiling");
  attempt.run("10:01", "SPX", "gate_blocked", "credit_below_floor");
  attempt.run("10:02", "SPX", "no_fill", null);
  attempt.run("10:03", "SPX", "filled", null);
  const trade = db.prepare(
    `INSERT INTO ic_trades (trade_date, symbol, ic_order_id, status, arm, era, put_strike, call_strike, wing_width,
       net_credit, quantity, pnl, fees, underlying_price_entry, created_at, updated_at)
     VALUES ('2026-09-25', 'SPX', ?, 'open', ?, 'advisor', 5950, 6050, 5, 1.2, 1, 100, 5, 6000, 'x', 'x')`,
  );
  trade.run("a", "armA");
  trade.run("b", "armB");
  db.close();
  fs.writeFileSync(path.join(tmp, "config", "meic.json"), JSON.stringify({ overlap_scope: "shorts" }));
  fs.writeFileSync(path.join(tmp, "risk.json"), JSON.stringify({ profiles: { armA: { overlap_scope: "sign" }, armB: {} } }));
  config = {
    port: 0,
    paths: { cherrypick: tmp, meicDir: path.join(tmp, "meic"), meicRiskConfig: path.join(tmp, "risk.json") },
  } as unknown as ConsoleConfig;
});
afterAll(() => closePooledDbs());

describe("the refusals by recorded reason", () => {
  it("counts every row, those the timeline drops included", () => {
    const d = readEntryAttempts(config, "meic", "paper", "2026-09-25");
    expect(d.timeline.filter((r) => r.outcome === "gate_blocked")).toHaveLength(2);
    expect(d.arms[0]!.refusalDetails).toEqual({ credit_below_floor: 2, call_delta_exceeds_ceiling: 1, no_fill: 1 });
  });
});

describe("the strike rule an arm is held to", () => {
  it("comes with the open legs, for the arms that have some", () => {
    expect(readOccupancy(config, "meic", "paper", "2026-09-25").rules).toEqual({ armA: "sign", armB: "shorts" });
  });

  const base = { overlap_scope: "shorts", live: { arm: "pm" } };
  const registry = {
    profiles: {
      pm: { overlap_scope: "none" },
      bare: {},
      follows: { follows_live: true },
      twin: { shadow_of: "bp" },
      bp: { overlap_scope: "sign" },
      odd: { overlap_scope: "?" },
    },
  };
  it("is its own, else the arm's it shadows, else the top level's", () => {
    const of = (arm: string) => strikeRule(arm, "paper", base, registry);
    expect(["pm", "bare", "follows", "twin", "bp"].map(of)).toEqual(["none", "shorts", "none", "sign", "sign"]);
  });
  it("is the configured live arm's in live, whatever the ledger names it", () => {
    expect(strikeRule("meic-live", "live", base, registry)).toBe("none");
    expect(strikeRule("bp", "live", base, registry)).toBe("none");
  });
  it("is MEIC's strictest where nothing usable is set", () => {
    expect(strikeRule("odd", "paper", base, registry)).toBe("all");
    expect(strikeRule("bare", "paper", null, null)).toBe("all");
  });
});
