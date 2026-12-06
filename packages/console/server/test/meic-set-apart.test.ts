import { describe, it, expect, afterEach } from "vitest";
import { spawnSync } from "node:child_process";
import fs from "node:fs";
import os from "node:os";
import path from "node:path";
import Database from "better-sqlite3";
import { loadConfig } from "../src/config.js";
import { closePooledDbs } from "../src/readers/db.js";
import { meicSetApartGroup } from "@console/shared";
import {
  pooledArmClauses,
  readMeic,
  readMeicAnalytics,
  readMeicDeepAnalytics,
  readMeicSummary,
  NO_TRADE_QUERY,
} from "../src/readers/meic.js";

/**
 * #1738: with no arm picked, a pooled MEIC figure is the arms' alone. The sampling arm `control`
 * (hundreds of condors a session) and the past advisor arms (`advised:<experiment>`, the same scale)
 * are set apart: never added in, each still read alone when picked, and the today hero names what
 * it left out on a line of its own.
 */

const SCHEMA = fs.readFileSync(path.join(__dirname, "fixtures", "meic-ledger-schema.sql"), "utf-8");
const ALL = { symbol: null, profile: null, era: "ALL" };
const DAY = "2026-12-04";

function ledger() {
  const dir = fs.mkdtempSync(path.join(os.tmpdir(), "console-meic-apart-"));
  const db = new Database(path.join(dir, "paper_trades.db"));
  db.exec(SCHEMA);
  const base = loadConfig();
  return { db, config: { ...base, paths: { ...base.paths, meicDir: dir } } };
}

let n = 0;
/** One settled condor; `arm` null is a trade whose arm was never recorded (no attempt row then). */
function trade(db: Database.Database, arm: string | null, pnl: number, symbol = "SPX", fees: number | null = 1): void {
  n += 1;
  db.prepare(
    `INSERT INTO ic_trades (ic_order_id, trade_date, arm, symbol, status, pnl, fees, net_credit, quantity,
       wing_width, entry_time, call_delta_at_entry, created_at, updated_at)
     VALUES (?, ?, ?, ?, 'expired', ?, ?, 1.0, 1, 5, ?, 0.1, ?, ?)`,
  ).run(`t${n}`, DAY, arm, symbol, pnl, fees, `${DAY}T12:00:00`, `${DAY}T12:00:00`, `${DAY}T16:00:00`);
  if (arm === null) return;
  db.prepare(`INSERT INTO entry_attempts (ts, trade_date, arm, symbol, outcome, ic_order_id) VALUES (?, ?, ?, ?, 'filled', ?)`).run(
    `${DAY}T12:00:00`,
    DAY,
    arm,
    symbol,
    `t${n}`,
  );
}

function seed(db: Database.Database): void {
  trade(db, "bp-25k", 11); // net 10
  trade(db, "bp-25k", 21); // net 20
  trade(db, "control", 101); // net 100
  trade(db, "control", 201); // net 200
  trade(db, "control", 301); // net 300
  trade(db, "advised:entry-window-1330", 1001); // net 1000
  trade(db, "advised:other", 51); // net 50
}

afterEach(() => closePooledDbs());

describe("MEIC's pooled figures set control and the advised arms apart", () => {
  it("headlines the arms alone on today, with each set-apart group on its own line", () => {
    const { db, config } = ledger();
    seed(db);
    const s = readMeicSummary(config, "paper", ALL, "day", DAY, undefined);
    expect(s.hero.trades).toBe(2);
    expect(s.hero.net).toBe(30);
    expect(s.entries.total).toBe(2);
    expect(s.evaluations.evaluated).toBe(2);
    expect(s.setApart).toEqual([
      { group: "control", arms: 1, trades: 3, net: 600 },
      { group: "advised", arms: 2, trades: 2, net: 1050 },
    ]);
    // The comparison card is still every arm, each on its own row.
    expect(s.arms.map((a) => a.arm).sort()).toEqual(["advised:entry-window-1330", "advised:other", "bp-25k", "control"]);
    db.close();
  });

  it("reads control alone when it is picked, with nothing set apart", () => {
    const { db, config } = ledger();
    seed(db);
    const s = readMeicSummary(config, "paper", { ...ALL, profile: "control" }, "day", DAY, undefined);
    expect(s.hero.trades).toBe(3);
    expect(s.hero.net).toBe(600);
    expect(s.setApart).toEqual([]);
    db.close();
  });

  it("leaves them out of the sessions tab's periods, calendar and breakdowns", () => {
    const { db, config } = ledger();
    seed(db);
    const all = readMeicAnalytics(config, "paper", ALL).periods.find((p) => p.label === "all");
    expect(all?.net).toBe(30);
    expect(all?.trades).toBe(2);
    const deep = readMeicDeepAnalytics(config, "paper", ALL);
    expect(deep.calendar).toEqual([{ date: DAY, net: 30, trades: 2 }]);
    expect(deep.bySymbol.map((r) => r.trades)).toEqual([2]);
    expect(readMeicDeepAnalytics(config, "paper", { ...ALL, profile: "control" }).bySymbol.map((r) => r.trades)).toEqual([3]);
    db.close();
  });

  it("leaves them out of the session tiles' totals and the daily summaries, which follow the picked arm", () => {
    const { db, config } = ledger();
    seed(db);
    const pooled = readMeic(config, "paper", { ...NO_TRADE_QUERY, era: "ALL", day: DAY });
    expect(pooled.totals.trades).toBe(2);
    expect(pooled.totals.net).toBe(30);
    expect(pooled.summaries.map((r) => [r.summaryDate, r.netPnl, r.totalEntries])).toEqual([[DAY, 30, 2]]);
    const control = readMeic(config, "paper", { ...NO_TRADE_QUERY, era: "ALL", day: DAY, profile: "control" });
    expect(control.totals.net).toBe(600);
    expect(control.summaries.map((r) => r.netPnl)).toEqual([600]);
    db.close();
  });
});

describe("MEIC's pooled figures, edge cases", () => {
  it("keep a trade whose arm was never recorded: it is none of the set-apart arms", () => {
    const { db, config } = ledger();
    seed(db);
    trade(db, null, 5); // net 4
    expect(readMeicSummary(config, "paper", ALL, "day", DAY, undefined).hero.net).toBe(34);
    expect(readMeicAnalytics(config, "paper", ALL).periods.find((p) => p.label === "all")?.net).toBe(34);
    db.close();
  });

  it("foot the by-arm card's rows to the hero and to each set-apart line, to the cent", () => {
    const { db, config } = ledger();
    // Each row nets $10.004, so each arm x symbol row rounds to $10.00 while two of them sum to $20.01.
    trade(db, "bp-25k", 10.004, "SPX", 0);
    trade(db, "bp-10k", 10.004, "SPX", 0);
    trade(db, "control", 10.004, "SPX", 0);
    trade(db, "control", 10.004, "XSP", 0);
    const s = readMeicSummary(config, "paper", ALL, "day", DAY, undefined);
    const cents = (arms: string[]) => Math.round(s.arms.filter((a) => arms.includes(a.arm)).reduce((t, a) => t + a.net!, 0) * 100);
    expect(s.hero.net).toBe(20.01);
    expect(cents(["bp-25k", "bp-10k"])).toBe(2001);
    expect(s.setApart).toEqual([{ group: "control", arms: 1, trades: 2, net: 20.01 }]);
    expect(cents(["control"])).toBe(2001);
    db.close();
  });

  it("read a set-apart line n/r while one of its condors never recorded its fees, as its arm row reads", () => {
    const { db, config } = ledger();
    seed(db);
    trade(db, "control", 50, "SPX", null);
    const s = readMeicSummary(config, "paper", ALL, "day", DAY, undefined);
    expect(s.hero.net).toBe(30); // the pooled arms recorded every fee
    expect(s.setApart?.find((l) => l.group === "control")).toEqual({ group: "control", arms: 1, trades: 4, net: null });
    expect(s.arms.find((a) => a.arm === "control")?.net).toBeNull();
    expect(s.arms.find((a) => a.arm === "bp-25k")?.net).toBe(30);
    db.close();
  });

  it("keep an n/r arm row n/r with an arm picked, plug no other row, and list it last", () => {
    const { db, config } = ledger();
    trade(db, "bp-25k", 10.004, "SPX", 0);
    trade(db, "bp-10k", 10.004, "SPX", 0);
    trade(db, "bp-5k", 20, "SPX", null); // settled without its fees
    const s = readMeicSummary(config, "paper", { ...ALL, profile: "bp-25k" }, "day", DAY, undefined);
    expect(s.arms.map((a) => [a.arm, a.net])).toEqual([
      ["bp-10k", 10],
      ["bp-25k", 10],
      ["bp-5k", null],
    ]);
    db.close();
  });

  it("read an arm's net while a condor it still holds has no fees yet: only a settled one makes it n/r", () => {
    const { db, config } = ledger();
    trade(db, "bp-25k", 11); // net 10
    db.prepare(
      `INSERT INTO ic_trades (ic_order_id, trade_date, arm, symbol, status, pnl, fees, net_credit, quantity,
         wing_width, entry_time, call_delta_at_entry, created_at, updated_at)
       VALUES ('held', ?, 'bp-25k', 'SPX', 'open', NULL, NULL, 1.0, 1, 5, ?, 0.1, ?, ?)`,
    ).run(DAY, `${DAY}T13:00:00`, `${DAY}T13:00:00`, `${DAY}T13:00:00`);
    const s = readMeicSummary(config, "paper", ALL, "day", DAY, undefined);
    expect(s.arms.find((a) => a.arm === "bp-25k")?.net).toBe(10);
    db.close();
  });
});

const RULE_ARMS = [
  "control",
  "Control",
  "advised:entry-window-1330",
  "advised:",
  "bp-25k",
  "live-shadow",
  "control-2",
  "my-advised:x",
  "ADVISED:x",
  "unassigned",
  "",
];

/** The review fact set's own rule (`meic_set_apart_group`, #1762) over RULE_ARMS, from THIS checkout's
 * source; null when Python or the package cannot be reached here. */
function reviewRule(): Array<string | null> | null {
  const repo = path.resolve(__dirname, "..", "..", "..", "..");
  const script = [
    "import json, os, sys",
    "root = sys.argv[1]",
    "sys.path.insert(0, os.path.join(root, 'packages', 'core'))",
    "sys.path.insert(0, os.path.join(root, 'packages', 'review', 'src'))",
    "from cherrypick.review.facts import meic_set_apart_group",
    "print(json.dumps([meic_set_apart_group(a) for a in json.loads(sys.argv[2])]))",
  ].join("\n");
  const out = spawnSync("python", ["-c", script, repo, JSON.stringify(RULE_ARMS)], { encoding: "utf-8", timeout: 60_000 });
  if (out.status !== 0 || typeof out.stdout !== "string") return null;
  try {
    return JSON.parse(out.stdout.trim().split("\n").pop() ?? "") as Array<string | null>;
  } catch {
    return null;
  }
}

describe("the set-apart rule", () => {
  it("names the same arms in SQL as in @console/shared", () => {
    const db = new Database(":memory:");
    const clauses = pooledArmClauses("arm");
    const where = clauses.map(([clause]) => clause).join(" AND ");
    const params = clauses.map(([, param]) => param);
    for (const arm of RULE_ARMS) {
      const pooled = db.prepare(`SELECT 1 FROM (SELECT ? AS arm) WHERE ${where}`).get(arm, ...params) !== undefined;
      expect([arm, pooled]).toEqual([arm, meicSetApartGroup(arm) === null]);
    }
    db.close();
  });

  it("names the same arms in the review fact set, whose MEIC return is the arms' own", (ctx) => {
    const review = reviewRule();
    if (review === null) ctx.skip();
    expect(RULE_ARMS.map((arm, i) => [arm, review?.[i]])).toEqual(RULE_ARMS.map((arm) => [arm, meicSetApartGroup(arm)]));
  });
});
