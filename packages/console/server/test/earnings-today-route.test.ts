import { afterAll, beforeAll, describe, expect, it } from "vitest";
import fs from "node:fs";
import os from "node:os";
import path from "node:path";
import Database from "better-sqlite3";
import Fastify, { type FastifyInstance } from "fastify";
import type { EarningsToday } from "@console/shared";
import type { ConsoleConfig } from "../src/config.js";
import { registerSecurity } from "../src/security.js";
import { closePooledDbs } from "../src/readers/db.js";
import { registerModuleRoutes } from "../src/routes/modules.js";
import { setMarketHolidaysCaller } from "../src/services/marketHolidaysBridge.js";

/** `GET /api/earnings/today`: what the route passes on from its address. */
const SCHEMA = fs.readFileSync(path.join(__dirname, "fixtures", "earnings-ledger-schema.sql"), "utf-8");
const at = (day: string, minute = 0) => Date.parse(`${day}T00:00:00Z`) / 1000 + 36_000 + minute * 60;
const TOTAL = 120;

let app: FastifyInstance;
let tmp: string;

beforeAll(async () => {
  tmp = fs.mkdtempSync(path.join(os.tmpdir(), "console-earnings-today-route-"));
  const dir = path.join(tmp, "earnings");
  fs.mkdirSync(dir);
  fs.writeFileSync(path.join(tmp, "config.json"), JSON.stringify({}));
  const db = new Database(path.join(dir, "paper_trades.db"));
  db.exec(SCHEMA);
  const ins = db.prepare(
    `INSERT INTO trades (order_id, strategy, symbol, expiration, entry_credit, pnl, opened_at, closed_at, quantity,
       entry_cost, exit_cost, status, arm)
     VALUES (?, 'iron_fly', 'ZM', '2026-10-17', 1, 5, ?, ?, 1, 1, 1, 'closed', 'strat_test:iron_fly')`,
  );
  for (let i = 0; i < TOTAL; i++) ins.run(`o${i}`, at("2026-10-13", 0), at("2026-10-14", i));
  db.close();
  const paths = Object.fromEntries(
    ["meic", "flies", "calendars", "pmcc", "curve", "bwb", "contango", "weeklyput", "ladder", "automations", "gex"].map((m) => [
      `${m}Dir`,
      path.join(tmp, m),
    ]),
  );
  const config = {
    port: 0,
    paths: {
      cherrypick: tmp,
      streamCacheDb: "",
      watchdogLast: "",
      orchestratorConfig: path.join(tmp, "config.json"),
      consoleData: "",
      ...paths,
      earningsDir: dir,
      reviewDir: "",
      manageDir: "",
      overviewDir: "",
      meicRiskConfig: "",
      fliesConfig: "",
      pmccConfigCandidates: [],
      calendarsConfigCandidates: [],
      curveConfigCandidates: [],
    },
  } as unknown as ConsoleConfig;
  app = Fastify();
  registerSecurity(app);
  registerModuleRoutes(app, config);
  await app.ready();
});

afterAll(async () => {
  await app.close();
  closePooledDbs();
  fs.rmSync(tmp, { recursive: true, force: true });
});

describe("GET /api/earnings/today", () => {
  const today = async (query: string): Promise<EarningsToday> => {
    const res = await app.inject({ method: "GET", url: `/api/earnings/today${query}` });
    expect(res.statusCode).toBe(200);
    return res.json() as EarningsToday;
  };
  beforeAll(() =>
    setMarketHolidaysCaller(() => ({ ok: true, error: null, json: { holidays: { "2026": [] }, early_closes: {} } }) as never),
  );
  afterAll(() => setMarketHolidaysCaller());

  it("reads the day and range asked for", async () => {
    const t = await today("?range=week&day=2026-10-14");
    expect(t.window).toMatchObject({ from: "2026-10-12", to: "2026-10-18" });
    expect(t.money.trades).toBe(TOTAL);
    expect([t.closed.rows.length, t.closed.total]).toEqual([25, TOTAL]);
  });

  it("reads today for a day that is not a date", async () => {
    const t = await today("?day=yesterday");
    expect(t.day).toBe(t.today);
    expect(t.tradingDay).not.toBeNull();
  });
});
