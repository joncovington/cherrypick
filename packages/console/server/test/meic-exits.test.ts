import { afterEach, describe, expect, it } from "vitest";
import fs from "node:fs";
import os from "node:os";
import path from "node:path";
import Database from "better-sqlite3";
import type { MeicStop } from "@console/shared";
import { loadConfig } from "../src/config.js";
import { closePooledDbs } from "../src/readers/db.js";
import { perStop, readMeicExits } from "../src/readers/meicExits.js";

/** The exits tab's read: how the condors of each arm ended, and what a stop paid against holding. */

const SCHEMA = fs.readFileSync(path.join(__dirname, "fixtures", "meic-ledger-schema.sql"), "utf-8");
const DAY = "2026-10-15";
const NOW = new Date(`${DAY}T19:30:00Z`);
const scope = (o: Record<string, string | null> = {}) => ({ symbol: null, profile: null, era: "ALL", ...o });

let nextId = 0;
function condor(db: Database.Database, over: Record<string, unknown> = {}): string {
  const id = ++nextId;
  const row: Record<string, unknown> = {
    id,
    ic_order_id: `c${String(id)}`,
    trade_date: "2026-10-14",
    arm: "holds",
    symbol: "SPX",
    status: "expired",
    exit_reason: "expired_settlement",
    pnl: 100,
    fees: 4,
    net_credit: 1,
    put_credit: 0.5,
    call_credit: 0.5,
    put_strike: 6600,
    call_strike: 6700,
    quantity: 1,
    dollar_multiplier: 100,
    wing_width: 10,
    entry_time: "2026-10-14T11:00:00",
    put_settle_value: 0,
    call_settle_value: 0,
    created_at: "2026-10-14T11:00:00",
    updated_at: "2026-10-14T11:00:00",
    ...over,
  };
  const names = Object.keys(row);
  db.prepare(`INSERT INTO ic_trades (${names.join(", ")}) VALUES (${names.map(() => "?").join(", ")})`).run(...names.map((n) => row[n]));
  return String(row["ic_order_id"]);
}
const STOPPED = { arm: "stops", status: "stopped", exit_reason: "stopped+expired_settlement", pnl: -200 };

function home(fill: (db: Database.Database) => void) {
  const dir = fs.mkdtempSync(path.join(os.tmpdir(), "console-meic-exits-"));
  fs.mkdirSync(path.join(dir, "config"));
  fs.writeFileSync(path.join(dir, "config", "meic.json"), JSON.stringify({ stop_trigger_ratio: 2 }));
  const risk = path.join(dir, "risk.json");
  fs.writeFileSync(
    risk,
    JSON.stringify({ profiles: { holds: { per_side_stop_management: false }, control: { per_side_stop_management: false } } }),
  );
  const db = new Database(path.join(dir, "paper_trades.db"));
  db.exec(SCHEMA);
  fill(db);
  db.close();
  const config = loadConfig();
  return { ...config, paths: { ...config.paths, cherrypick: dir, meicDir: dir, meicRiskConfig: risk } } as ReturnType<typeof loadConfig>;
}
const read = (fill: (db: Database.Database) => void, o: { scope?: ReturnType<typeof scope>; range?: string; day?: string } = {}) =>
  readMeicExits(home(fill), "paper", o.scope ?? scope(), o.range ?? "all", o.day ?? null, NOW);

afterEach(() => closePooledDbs());

describe("how the condors of each arm ended", () => {
  const fill = (db: Database.Database) => {
    condor(db);
    condor(db, { put_settle_value: 3, pnl: -200 });
    condor(db, { status: "force_closed", exit_reason: "force_close_fomc", pnl: 20 });
    condor(db, { status: "open", pnl: null, exit_reason: null, trade_date: DAY });
    condor(db, { ...STOPPED, put_stop_cost: 3 });
    condor(db, { ...STOPPED, status: "partial", put_stop_cost: 3, trade_date: DAY, put_settle_value: null, call_settle_value: null });
    condor(db, { arm: "control" });
    condor(db, { arm: "advised:x" });
    condor(db, { status: "cancelled", pnl: null });
  };
  it("counts each arm's closed condors by ending, set-apart arms last, and what is still open", () => {
    const r = read(fill);
    expect(r.arms.map((a) => [a.arm, a.group, a.condors, a.net])).toEqual([
      ["holds", null, 3, -92],
      ["stops", null, 1, -204],
      ["advised:x", "advised", 1, 96],
      ["control", "control", 1, 96],
    ]);
    expect(r.arms[0]!.endings).toEqual([
      { ending: "expired", trades: 1 },
      { ending: "settled", trades: 1 },
      { ending: "early", trades: 1 },
    ]);
    expect(r.open).toBe(2);
  });
  it("keeps every arm listed with one picked, and reads the rest for that one", () => {
    const r = read(fill, { scope: scope({ profile: "stops" }) });
    expect(r.arms).toHaveLength(4);
    expect(r.open).toBe(1);
  });
  it("has no net for an arm while one of its condors lacks fees", () => {
    expect(read((db) => (condor(db), condor(db, { fees: null, symbol: "NOFEE" }))).arms[0]!.net).toBeNull();
  });
  it("reads only the window asked for", () => {
    const two = (db: Database.Database) => (condor(db), condor(db, { trade_date: "2026-10-01" }));
    expect(read(two, { range: "day", day: "2026-10-01" }).arms[0]!.condors).toBe(1);
    expect(read(two, { range: "month", day: "2026-10-01" }).arms[0]!.condors).toBe(2);
  });
});

describe("what a stop paid against holding", () => {
  it("sets the stop's cost against the side's settlement, before fees", () => {
    const r = read((db) => {
      const id = condor(db, { ...STOPPED, put_stop_cost: 3, put_settle_value: 7.5 });
      condor(db, { ...STOPPED, call_stop_cost: 2.2, quantity: 2 });
      db.prepare(
        "INSERT INTO ic_spread_legs (ic_order_id, side, status, exit_time, created_at, updated_at) VALUES (?, 'put', 'stopped', '2026-10-14 14:31:00-04:00', 'x', 'x')",
      ).run(id);
    });
    expect(r.stops.map((s) => [s.side, s.paidCash, s.heldCash, s.diff, s.at])).toEqual([
      ["put", -300, -750, 450, "2026-10-14 14:31:00-04:00"],
      ["call", -440, 0, -440, null],
    ]);
    expect(r.total).toEqual({ stops: 2, saved: 1, sessions: 1, paid: -740, held: -750, diff: 10 });
    expect(r.stopArms.map((a) => [a.arm, a.diff])).toEqual([["stops", 10]]);
    expect(r.perStop).toBeNull();
  });
  it("counts both sides of a condor stopped on both", () => {
    expect(read((db) => condor(db, { ...STOPPED, put_stop_cost: 3, call_stop_cost: 2 })).total.stops).toBe(2);
  });
  it("leaves out a stop with no settlement to compare with, and says why", () => {
    const r = read((db) => {
      condor(db, { ...STOPPED, status: "partial", put_stop_cost: 3, trade_date: DAY, put_settle_value: null, call_settle_value: null });
      condor(db, { ...STOPPED, put_stop_cost: 3, put_settle_value: null });
      condor(db, { ...STOPPED, status: "force_closed", exit_reason: "force_close_fomc", put_stop_cost: 3 });
    });
    expect([r.stops.length, r.waiting, r.unsettled]).toEqual([0, 1, 2]);
  });
  it("gives a set-apart arm its own line and keeps it out of the total, unless it is the one picked", () => {
    const fill = (db: Database.Database) => {
      condor(db, { ...STOPPED, put_stop_cost: 3 });
      condor(db, { ...STOPPED, arm: "advised:x", put_stop_cost: 5 });
    };
    const r = read(fill);
    expect(r.total.stops).toBe(1);
    expect(r.stopArms.map((a) => [a.arm, a.group, a.stops])).toEqual([
      ["stops", null, 1],
      ["advised:x", "advised", 1],
    ]);
    const one = read(fill, { scope: scope({ profile: "advised:x" }) });
    expect([one.total.paid, one.stopArms.length]).toEqual([-500, 1]);
  });
  it("takes the interval from the spread between sessions, not between stops", () => {
    const stop = (tradeDate: string, diff: number) => ({ tradeDate, diff }) as MeicStop;
    const days = ["a", "b", "c", "d", "e"];
    const one = days.map((d, i) => stop(d, i * 10));
    // Mean 20, sd 15.811, t 2.776 on 4 degrees of freedom.
    expect(perStop(one)).toEqual({ mean: 20, ci95: [0.37, 39.63] });
    // The same session twice over says no more than once.
    expect(perStop([...one, ...one])).toEqual({ mean: 20, ci95: [0.37, 39.63] });
    expect(perStop(one.slice(1))).toBeNull();
  });
});

describe("what became of a side once its short strike was reached", () => {
  it("counts each side by its ending, by the arm's own rule, and by the hour it was first reached", () => {
    const at = (h: string) => `2026-10-14 ${h}:12:00.5-04:00`;
    const r = read((db) => {
      condor(db, { put_touch_time: at("10"), call_touch_time: at("15"), call_settle_value: 2 });
      condor(db, { status: "force_closed", exit_reason: "force_close_fomc", put_touch_time: at("10"), put_settle_value: 1 });
      condor(db, { ...STOPPED, put_touch_time: at("14"), put_stop_cost: 3, put_settle_value: 6 });
      // Its call is still held: no ending yet.
      condor(db, { ...STOPPED, status: "partial", put_touch_time: at("14"), call_touch_time: at("15"), put_stop_cost: 3, trade_date: DAY });
      condor(db, { arm: "control", put_touch_time: at("10") });
    });
    expect(r.touches).toEqual([
      {
        arm: "holds",
        hasStop: false,
        worthless: 1,
        settled: 1,
        stopped: 0,
        early: 1,
        hours: [
          { hour: 10, n: 2 },
          { hour: 15, n: 1 },
        ],
      },
      { arm: "stops", hasStop: true, worthless: 0, settled: 0, stopped: 2, early: 0, hours: [{ hour: 14, n: 2 }] },
    ]);
  });
  it("puts a touch first seen as the day settles in the last hour", () => {
    const r = read((db) => condor(db, { put_touch_time: "2026-10-14 16:00:09-04:00" }));
    expect(r.touches[0]!.hours).toEqual([{ hour: 15, n: 1 }]);
  });
  it("knows an arm's stop from its config where it has stopped nothing", () => {
    const r = read((db) => condor(db, { arm: "stops", put_touch_time: "2026-10-14 14:12:00-04:00" }));
    expect(r.touches[0]!.hasStop).toBe(true);
  });
});
