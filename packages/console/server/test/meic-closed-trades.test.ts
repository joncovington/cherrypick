import { afterAll, beforeAll, describe, expect, it } from "vitest";
import fs from "node:fs";
import os from "node:os";
import path from "node:path";
import Database from "better-sqlite3";
import Fastify from "fastify";
import type { MeicPayload } from "@console/shared";
import type { ConsoleConfig } from "../src/config.js";
import { MEIC_ENDINGS, NO_TRADE_QUERY, readMeic, type MeicTradeQuery } from "../src/readers/meic.js";
import { registerModuleRoutes } from "../src/routes/modules.js";

/**
 * MEIC's closed trades: the ending a row carries is the one the filter matches and the counts count, it
 * agrees with `exitKind`, and the scope's entry + exit is its gross.
 */

let config: ConsoleConfig;
let tmp: string;
const DAY = "2026-10-14";

function seed(db: Database.Database): void {
  db.exec(`CREATE TABLE ic_trades (
    id INTEGER PRIMARY KEY, ic_order_id TEXT, trade_date TEXT, arm TEXT, symbol TEXT, status TEXT,
    pnl REAL, fees REAL, settlement_fees REAL, slippage_dollars REAL, net_credit REAL, dollar_multiplier REAL,
    quantity INTEGER, wing_width REAL, put_strike REAL, call_strike REAL, put_credit REAL, call_credit REAL,
    put_stop_cost REAL, call_stop_cost REAL, put_settle_value REAL, call_settle_value REAL,
    entry_time TEXT, exit_reason TEXT, iv_rank_at_entry REAL)`);
  const add = db.prepare(
    `INSERT INTO ic_trades (ic_order_id, trade_date, arm, symbol, status, pnl, fees, settlement_fees, net_credit,
       dollar_multiplier, quantity, put_credit, call_credit, put_stop_cost, call_stop_cost, put_settle_value,
       call_settle_value, entry_time, exit_reason)
     VALUES (?, ?, ?, 'SPX', ?, ?, ?, ?, 1.0, 100, 1, 0.5, 0.5, ?, ?, ?, ?, ?, ?)`,
  );
  const t = (
    id: string,
    arm: string,
    status: string,
    pnl: number | null,
    fees: number | null,
    settle: number | null,
    stops: [number | null, number | null],
    values: [number | null, number | null],
    reason: string | null,
    hh: string,
  ) => add.run(id, DAY, arm, status, pnl, fees, settle, ...stops, ...values, `${DAY}T${hh}:00`, reason);
  t("worthless", "bp-5k", "expired", 100, 7, 0, [null, null], [0, 0], "expired_settlement", "10:00");
  // The stopped put would have settled in the money; the held call did not.
  t("stopped", "bp-10k", "stopped", -150, 8, 0, [2.5, null], [9, 0], "stopped+expired_settlement", "10:30");
  t("both", "bp-10k", "stopped", -300, 8, 0, [2, 2], [0, 0], "stopped", "10:45");
  t("half", "bp-25k", "stopped", -250, 12, 5, [2, null], [0, 1.5], "stopped+expired_settlement", "11:00");
  t("settled", "bp-25k", "expired", -200, 12, 5, [null, null], [3, 0], "expired_settlement", "11:30");
  t("early", "bp-25k", "closed", 20, 7, 0, [null, null], [null, null], "force_close_fomc", "12:00");
  t("open", "bp-25k", "open", null, 4, null, [null, null], [null, null], null, "12:30");
}

beforeAll(() => {
  tmp = fs.mkdtempSync(path.join(os.tmpdir(), "console-meic-closed-"));
  const dir = path.join(tmp, "meic");
  fs.mkdirSync(dir, { recursive: true });
  const db = new Database(path.join(dir, "paper_trades.db"));
  seed(db);
  db.close();
  config = { paths: { meicDir: dir } } as unknown as ConsoleConfig;
});
afterAll(() => fs.rmSync(tmp, { recursive: true, force: true }));

const read = (q: Partial<MeicTradeQuery> = {}): MeicPayload =>
  readMeic(config, "paper", { ...NO_TRADE_QUERY, era: "ALL", view: "history", date: DAY, ...q });

describe("MEIC's closed trades", () => {
  it("names each condor's ending, a side settling in the money outranking the stop beside it", () => {
    const got = Object.fromEntries(read().trades.rows.map((r) => [r.icOrderId, r.ending]));
    expect(got).toEqual({
      worthless: "expired",
      stopped: "stopped",
      both: "stopped",
      half: "settled",
      settled: "settled",
      early: "early",
    });
  });

  it("agrees with the exit kind the rows already carry", () => {
    const kind = { expired: "expired", settled: "settled", stopped: "closed", early: "closed" } as Record<string, string>;
    for (const r of read().trades.rows) expect([r.icOrderId, r.exitKind]).toEqual([r.icOrderId, kind[r.ending!]]);
  });

  it("says which sides were stopped, and whose condor it is", () => {
    const rows = read().trades.rows;
    const of = (id: string) => rows.find((r) => r.icOrderId === id)!;
    expect(of("stopped").stoppedSides).toEqual(["put"]);
    expect(of("both").stoppedSides).toEqual(["put", "call"]);
    expect(of("settled").stoppedSides).toEqual([]);
    expect(of("both").arm).toBe("bp-10k");
  });

  it("adds up: entry and exit are the gross, and the endings are every trade and the net", () => {
    const t = read().totals;
    const c = t.closed!;
    expect(c.entry).toBe(600);
    expect(c.entry! + c.exit!).toBeCloseTo(t.gross!, 2);
    expect(c.endings.reduce((n, e) => n + e.trades, 0)).toBe(t.trades);
    expect(c.endings.reduce((n, e) => n + e.net!, 0)).toBeCloseTo(t.net!, 2);
    expect(c.wins).toBe(2);
    expect([c.best?.icOrderId, c.best?.net, c.worst?.icOrderId, c.worst?.net]).toEqual(["worthless", 93, "both", -308]);
  });

  it("filters to an ending with the count the totals gave it", () => {
    for (const e of read().totals.closed!.endings) {
      const one = read({ ending: e.ending });
      expect([e.ending, one.trades.total, one.totals.net]).toEqual([e.ending, e.trades, e.net]);
      expect(one.trades.rows.every((r) => r.ending === e.ending)).toBe(true);
    }
  });

  it("sorts by arm and finds an arm by its name", () => {
    expect(read({ sort: "arm", dir: "asc" }).trades.rows[0]!.arm).toBe("bp-10k");
    expect(read({ search: "bp-5k" }).trades.rows.map((r) => r.icOrderId)).toEqual(["worthless"]);
  });

  it("leaves the totals of the open positions without them", () => {
    expect(read({ view: "positions" }).totals.closed).toBeUndefined();
  });

  it("takes an ending from the address, and ignores a word that is not one", async () => {
    const app = Fastify();
    registerModuleRoutes(app, config);
    const at = async (ending: string) =>
      (await app.inject(`/api/meic?mode=paper&view=history&era=ALL&date=${DAY}&ending=${ending}`)).json<MeicPayload>().trades.total;
    expect(await at("stopped")).toBe(2);
    expect(await at("nonsense")).toBe(6);
    expect(MEIC_ENDINGS).toContain("stopped");
    await app.close();
  });

  it("counts a half-stopped condor's stopped side alone", () => {
    const file = path.join(config.paths.meicDir, "paper_trades.db");
    const run = (sql: string) => {
      const db = new Database(file);
      db.exec(sql);
      db.close();
    };
    run(`UPDATE ic_trades SET status = 'partial', pnl = -150, exit_reason = NULL, put_stop_cost = 2 WHERE ic_order_id = 'open'`);
    const one = read({ ending: "part" });
    expect([one.trades.rows[0]!.entryCash, one.trades.rows[0]!.exitCash]).toEqual([50, -200]);
    expect([one.totals.closed!.entry, one.totals.closed!.exit]).toEqual([50, -200]);
    run(`UPDATE ic_trades SET status = 'open', pnl = NULL, put_stop_cost = NULL WHERE ic_order_id = 'open'`);
  });

  it("does not make up a net or a best trade where fees were never recorded", () => {
    const db = new Database(path.join(config.paths.meicDir, "paper_trades.db"));
    db.prepare("UPDATE ic_trades SET fees = NULL, settlement_fees = NULL WHERE ic_order_id = 'worthless'").run();
    db.close();
    const c = read().totals.closed!;
    expect(c.endings.find((e) => e.ending === "expired")).toEqual({ ending: "expired", trades: 1, net: null });
    expect(c.best?.icOrderId).toBe("early");
    expect(c.entry).toBe(600);
  });
});
