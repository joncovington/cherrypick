import { describe, it, expect, afterEach } from "vitest";
import fs from "node:fs";
import os from "node:os";
import path from "node:path";
import Database from "better-sqlite3";
import { loadConfig } from "../src/config.js";
import { closePooledDbs } from "../src/readers/db.js";
import { buyingPowerLimit, sideStop } from "../src/readers/meicArmConfig.js";
import { readMeicSummary } from "../src/readers/meic.js";
import { readMeicOpen } from "../src/readers/meicOpen.js";
import { readOccupancy } from "../src/readers/occupancy.js";

/** The positions tab's read: what a session holds, marked, and what each arm had open against its limit. */

const SCHEMA = fs.readFileSync(path.join(__dirname, "fixtures", "meic-ledger-schema.sql"), "utf-8");
const ALL = { symbol: null, profile: null, era: "ALL" };
const DAY = "2026-10-15";
const NOON = new Date("2026-10-15T16:00:00Z");
const AT = NOON.getTime() / 1000;

function insert(db: Database.Database, table: string, row: Record<string, unknown>): void {
  const names = Object.keys(row);
  db.prepare(`INSERT INTO ${table} (${names.join(", ")}) VALUES (${names.map(() => "?").join(", ")})`).run(...names.map((n) => row[n]));
}
function condor(db: Database.Database, id: number, over: Record<string, unknown> = {}): void {
  insert(db, "ic_trades", {
    id,
    ic_order_id: `c${id}`,
    trade_date: DAY,
    arm: "capped",
    symbol: "SPX",
    status: "open",
    pnl: null,
    fees: 3,
    net_credit: 1.0,
    put_credit: 0.5,
    call_credit: 0.5,
    put_strike: 6600,
    call_strike: 6700,
    quantity: 1,
    dollar_multiplier: 100,
    wing_width: 10,
    entry_time: `${DAY}T11:00:00`,
    put_symbol: ".SPXW261015P6600",
    long_put_symbol: ".SPXW261015P6590",
    call_symbol: ".SPXW261015C6700",
    long_call_symbol: ".SPXW261015C6710",
    created_at: `${DAY}T11:00:00`,
    updated_at: `${DAY}T11:00:00`,
    ...over,
  });
}

const BASE = { stop_trigger_ratio: 2, live: { arm: "traded", max_open_bp_dollars: 900 } };
const REGISTRY = {
  profiles: {
    capped: { max_open_bp_dollars: 5000, per_side_stop_management: false },
    traded: { stop_trigger_ratio: 3 },
    shadow: { follows_live: true },
    copy: { shadow_of: "capped", max_open_bp_dollars: 700 },
    twin: { shadow_of: "capped" },
  },
};

function home() {
  const dir = fs.mkdtempSync(path.join(os.tmpdir(), "console-meic-open-"));
  fs.mkdirSync(path.join(dir, "config"));
  fs.writeFileSync(path.join(dir, "config", "meic.json"), JSON.stringify(BASE));
  const risk = path.join(dir, "risk.json");
  fs.writeFileSync(risk, JSON.stringify(REGISTRY));
  const db = new Database(path.join(dir, "paper_trades.db"));
  db.exec(SCHEMA);
  const cache = path.join(dir, "stream_cache.db");
  const c = new Database(cache);
  c.exec("CREATE TABLE stream_quotes (symbol TEXT, bid REAL, ask REAL, mid REAL, updated_at REAL)");
  const q = c.prepare("INSERT INTO stream_quotes VALUES (?, ?, ?, NULL, ?)");
  q.run(".SPXW261015P6600", 0.38, 0.42, AT - 20);
  q.run(".SPXW261015P6590", 0.09, 0.11, AT - 10);
  q.run(".SPXW261015C6700", 0.29, 0.31, AT - 5);
  q.run(".SPXW261015C6710", 0.04, 0.06, AT - 5);
  c.close();
  const base = loadConfig();
  const config = { ...base, paths: { ...base.paths, meicDir: dir, streamCacheDb: cache, cherrypick: dir, meicRiskConfig: risk } };
  return { db, config };
}
const read = (config: ReturnType<typeof home>["config"], over: Partial<typeof ALL> = {}) =>
  readMeicOpen(config, "paper", DAY, { ...ALL, ...over }, NOON);

afterEach(() => closePooledDbs());

describe("the positions read", () => {
  it("marks each condor so its row adds up, and totals them as the today tab does", () => {
    const { db, config } = home();
    condor(db, 1);
    condor(db, 2, { arm: "traded", status: "partial", put_stop_cost: 0.9, pnl: -40, fees: 5 });
    insert(db, "ic_spread_legs", {
      ic_order_id: "c2",
      side: "put",
      status: "stopped",
      exit_time: `${DAY} 11:40:00`,
      created_at: DAY,
      updated_at: DAY,
    });
    const b = read(config);
    const [whole, half] = b.condors;
    expect(whole).toMatchObject({ entry: 100, close: -55, fees: 3, net: 42, buyingPower: 900, stopAt: null });
    expect(whole!.put).toMatchObject({ held: true, cost: 0.3, cash: -30, stoppedAt: null });
    expect(whole!.call).toMatchObject({ held: true, cost: 0.25, cash: -25 });
    expect(half).toMatchObject({ entry: 100, close: -115, fees: 5, net: -20, stopAt: 3 });
    expect(half!.put).toMatchObject({ held: false, cost: 0.9, cash: -90, stoppedAt: `${DAY} 11:40:00` });
    expect(half!.call).toMatchObject({ held: true, cost: 0.25, cash: -25 });
    expect(b.total).toMatchObject({ entry: 200, close: -170, fees: 8, net: 22, unmarked: 0 });
    expect(b.total.net).toBe(readMeicSummary(config, "paper", ALL, "day", DAY, NOON).hero.openMark!.value);
    db.close();
  });

  it("totals nothing while one condor has no mark, and keeps what a stopped side paid", () => {
    const { db, config } = home();
    condor(db, 1);
    condor(db, 2, { status: "partial", put_stop_cost: 0.9, call_symbol: ".SPXW261015C6750" });
    const b = read(config);
    expect(b.total).toMatchObject({ entry: 200, close: null, fees: 6, net: null, unmarked: 1 });
    expect(b.condors[1]!.put.cash).toBe(-90);
    expect(b.condors[1]!.call.cash).toBeNull();
    db.close();
  });

  it("lists only what holds a leg, and counts every condor against its arm until it leaves the book", () => {
    const { db, config } = home();
    condor(db, 1, { status: "expired", pnl: 100, exit_time: `${DAY}T16:00:30` });
    condor(db, 2, { status: "partial", put_stop_cost: 0.9, call_stop_cost: 0.8, pnl: -70 });
    condor(db, 3, { status: "pending" });
    condor(db, 4, { status: "cancelled" });
    condor(db, 5, { status: "partial_entry" });
    const b = read(config);
    expect(b.condors.map((c) => [c.id, c.partFilled, c.net])).toEqual([["c5", true, null]]);
    expect(b.spans.map((s) => [s.to, s.working])).toEqual([
      [`${DAY}T16:00:30`, false],
      [null, false],
      [null, true],
      [null, false],
    ]);
    db.close();
  });

  it("leaves the set-apart arms out and counts them, and shows an arm that only checked for an entry", () => {
    const { db, config } = home();
    condor(db, 1);
    condor(db, 2, { arm: "control" });
    for (const arm of ["traded", "control"])
      insert(db, "entry_attempts", { ts: `${DAY}T11:00:00`, trade_date: DAY, arm, symbol: "SPX", outcome: "gate_blocked" });
    const b = read(config);
    expect(b.condors.map((c) => c.arm)).toEqual(["capped"]);
    expect(b.apart).toBe(1);
    expect(b.arms).toEqual([
      { arm: "capped", symbol: "SPX", limit: 5000 },
      { arm: "traded", symbol: "SPX", limit: null },
    ]);
    // A set-apart arm picked by name reads as itself.
    expect(read(config, { profile: "control" }).condors.map((c) => c.arm)).toEqual(["control"]);
    db.close();
  });

  it("marks nothing on a past session's condor left open", () => {
    const { db, config } = home();
    condor(db, 1, { trade_date: "2026-10-14" });
    const b = readMeicOpen(config, "paper", "2026-10-14", ALL, NOON);
    expect(b.today).toBe(false);
    expect(b.total).toMatchObject({ net: null, unmarked: 1 });
    db.close();
  });
});

describe("an arm's settings", () => {
  const c = { base: BASE, registry: REGISTRY };
  it("caps buying power as MEIC merges it: an arm's own, the one it shadows, and the live block on both", () => {
    expect(buyingPowerLimit("capped", "paper", c)).toBe(5000);
    expect(buyingPowerLimit("traded", "paper", c)).toBeNull();
    expect(buyingPowerLimit("shadow", "paper", c)).toBe(900);
    expect(buyingPowerLimit("copy", "paper", c)).toBe(700);
    expect(buyingPowerLimit("twin", "paper", c)).toBe(900);
    expect(buyingPowerLimit("whatever the ledger calls it", "live", c)).toBe(900);
  });
  it("stops a side at the trade's own ratio, else the arm's, and never on an arm that holds", () => {
    expect(sideStop("capped", "paper", c, 2, 1.5)).toBeNull();
    expect(sideStop("traded", "paper", c, null, 1.5)).toBe(4.5);
    expect(sideStop("traded", "paper", c, 2, 1.5)).toBe(3);
    expect(sideStop("shadow", "paper", c, null, 1)).toBe(3);
  });
});

describe("a condor with both sides stopped", () => {
  const stopped = (db: Database.Database, id: number, day: string, side: "put" | "call", at: string) =>
    insert(db, "ic_spread_legs", {
      ic_order_id: `c${id}`,
      side,
      status: "stopped",
      exit_time: `${day} ${at}`,
      created_at: day,
      updated_at: day,
    });
  /** Sides stopped at 11:40 and 12:10, once still `partial` and once settled at the close, beside one stopped on one side. */
  function seeded(day: string) {
    const h = home();
    const both = { trade_date: day, put_stop_cost: 0.9, call_stop_cost: 0.8, pnl: -70 };
    condor(h.db, 1, { ...both, status: "partial" });
    condor(h.db, 2, { ...both, status: "stopped", exit_time: `${day} 16:00:30` });
    condor(h.db, 3, { trade_date: day, status: "partial", put_stop_cost: 0.9 });
    for (const id of [1, 2]) {
      stopped(h.db, id, day, "put", "11:40:00");
      stopped(h.db, id, day, "call", "12:10:00");
    }
    stopped(h.db, 3, day, "put", "11:40:00");
    return h;
  }
  const ends = (day: string) => {
    const { db, config } = seeded(day);
    const to = readMeicOpen(config, "paper", day, ALL, NOON).spans.map((s) => s.to);
    db.close();
    return to;
  };

  it("counts to the second side's stop, settled since or not", () => {
    expect(ends("2026-12-28")).toEqual(["2026-12-28 12:10:00", "2026-12-28 12:10:00", null]);
  });

  it("counted to the close in a session before MEIC freed it", () => {
    expect(ends("2026-12-24")).toEqual([null, "2026-12-24 16:00:30", null]);
  });

  it("holds no strikes, while one with a side stopped keeps all four", () => {
    const { db, config } = seeded(DAY);
    expect(readOccupancy(config, "meic", "paper", DAY).legs.map((l) => l.count)).toEqual([1, 1, 1, 1]);
    db.close();
  });
});
