import { afterEach, describe, expect, it } from "vitest";
import fs from "node:fs";
import os from "node:os";
import path from "node:path";
import Database from "better-sqlite3";
import Fastify from "fastify";
import { loadConfig } from "../src/config.js";
import { closePooledDbs } from "../src/readers/db.js";
import { NO_TRADE_QUERY, readMeic, readMeicDeepAnalytics, readMeicSessions } from "../src/readers/meic.js";
import { registerModuleRoutes } from "../src/routes/modules.js";

/** The sessions tab's read: each line is what the history tab adds up to for that day. */

const SCHEMA = fs.readFileSync(path.join(__dirname, "fixtures", "meic-ledger-schema.sql"), "utf-8");
const ALL = { symbol: null, profile: null, era: "ALL" };
const D1 = "2026-12-03";
const D2 = "2026-12-04";

type Row = {
  day: string;
  pnl: number | null;
  fees?: number | null;
  settlement?: number | null;
  status?: string;
  reason?: string;
  symbol?: string;
};

function home(rows: Row[]) {
  const dir = fs.mkdtempSync(path.join(os.tmpdir(), "console-meic-tab-"));
  const db = new Database(path.join(dir, "paper_trades.db"));
  db.exec(SCHEMA);
  const put = db.prepare(
    `INSERT INTO ic_trades (ic_order_id, trade_date, arm, symbol, status, exit_reason, pnl, fees, settlement_fees, net_credit,
       quantity, wing_width, entry_time, call_delta_at_entry, created_at, updated_at)
     VALUES (?, ?, 'bp-25k', ?, ?, ?, ?, ?, ?, 1.0, 1, 5, ?, 0.1, ?, ?)`,
  );
  rows.forEach((r, i) => {
    const at = `${r.day}T12:00:00`;
    const fees = r.fees === undefined ? 5 : r.fees;
    const settlement = r.settlement === undefined ? 0 : r.settlement;
    put.run(`t${i}`, r.day, r.symbol ?? "SPX", r.status ?? "expired", r.reason ?? "expired", r.pnl, fees, settlement, at, at, at);
  });
  db.close();
  const base = loadConfig();
  return { ...base, paths: { ...base.paths, meicDir: dir } };
}

afterEach(() => closePooledDbs());

const ROWS: Row[] = [
  { day: D1, pnl: 95 },
  { day: D1, pnl: -210, status: "stopped", reason: "put_stop" },
  { day: D2, pnl: 80.1 },
  { day: D2, pnl: 60.2, symbol: "XSP" },
  { day: D2, pnl: -40, fees: 10, settlement: 5 },
  { day: D2, pnl: -50, status: "partial", reason: "call_stop" },
  { day: D2, pnl: null, status: "open", fees: null },
  { day: D2, pnl: 999, status: "cancelled" },
];

describe("MEIC's sessions, a line each", () => {
  it("combines a session's symbols, newest first, with every ending counted and the row adding up", () => {
    const { sessions } = readMeicSessions(home(ROWS), "paper", ALL);
    expect(sessions).toEqual([
      {
        date: D2,
        condors: 4,
        won: 2,
        endings: [
          { ending: "expired", trades: 2 },
          { ending: "settled", trades: 1 },
          { ending: "part", trades: 1 },
        ],
        gross: 50.3,
        fees: 20,
        settlementFees: 5,
        net: 25.3,
        feesMissing: 0,
      },
      {
        date: D1,
        condors: 2,
        won: 1,
        endings: [
          { ending: "expired", trades: 1 },
          { ending: "stopped", trades: 1 },
        ],
        gross: -115,
        fees: 10,
        settlementFees: 0,
        net: -125,
        feesMissing: 0,
      },
    ]);
  });

  it("says of a day what the history tab and the breakdowns say of it", () => {
    const config = home(ROWS);
    const { sessions } = readMeicSessions(config, "paper", ALL);
    for (const s of sessions) {
      const t = readMeic(config, "paper", { ...NO_TRADE_QUERY, era: "ALL", view: "history", day: s.date }).totals;
      expect([t.trades, t.closed?.wins, t.gross, t.fees, t.settlementFees, t.net]).toEqual([
        s.condors,
        s.won,
        s.gross,
        s.fees,
        s.settlementFees,
        s.net,
      ]);
      expect(t.closed?.endings.map(({ ending, trades }) => ({ ending, trades }))).toEqual(s.endings);
    }
    const cut = readMeicDeepAnalytics(config, "paper", ALL).byWeekday;
    const total = (xs: number[]) => Math.round(xs.reduce((a, b) => a + b, 0) * 100) / 100;
    expect(total(cut.map((c) => (c.avgNet ?? 0) * c.trades))).toBe(total(sessions.map((s) => s.net ?? 0)));
  });

  it("keeps settlement inside fees where a condor never recorded it apart, so the row still adds up", () => {
    const rows: Row[] = [
      { day: D1, pnl: 100, fees: 12, settlement: 5 },
      { day: D1, pnl: 100, fees: 9, settlement: null },
    ];
    expect(readMeicSessions(home(rows), "paper", ALL).sessions[0]).toMatchObject({ gross: 200, fees: 21, settlementFees: null, net: 179 });
  });

  it("is served per ledger and per scope, never one's lines under the other's name", async () => {
    const config = home(ROWS);
    const app = Fastify();
    registerModuleRoutes(app, config);
    const get = async (q: string) => (await app.inject({ method: "GET", url: `/api/meic/sessions?${q}` })).json() as unknown;
    expect(await get("mode=paper&era=ALL")).toMatchObject({ mode: "paper", sessions: [{ condors: 4 }, { condors: 2 }] });
    expect(await get("mode=paper&era=ALL&symbol=XSP")).toMatchObject({ sessions: [{ condors: 1 }] });
    expect(await get("mode=live&era=ALL")).toEqual({ mode: "live", sessions: [] });
    await app.close();
  });

  it("follows the symbol", () => {
    const { sessions } = readMeicSessions(home(ROWS), "paper", { ...ALL, symbol: "XSP" });
    expect(sessions.map((s) => [s.date, s.condors, s.net])).toEqual([[D2, 1, 55.2]]);
  });
});
