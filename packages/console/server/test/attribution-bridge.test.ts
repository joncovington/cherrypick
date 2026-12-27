import { describe, it, expect, beforeAll, afterEach } from "vitest";
import fs from "node:fs";
import os from "node:os";
import path from "node:path";
import Fastify, { type FastifyInstance } from "fastify";
import type { ConsoleConfig } from "../src/config.js";
import { registerSecurity } from "../src/security.js";
import { registerPerformanceRoutes } from "../src/routes/performance.js";
import {
  argvList,
  argvRead,
  normalizeArm,
  normalizeTrade,
  readAttributionArm,
  readAttributionTrade,
  resetAttributionCache,
  setAttributionCallers,
} from "../src/services/attributionBridge.js";

/**
 * Greek P&L attribution through `core.attribution list|read`. What these pin: the console only ever
 * asks for the two reading verbs (never `price`, which writes the store) and never names a store; a
 * figure comes through exactly as core rounded it, so a row still adds up; a trade the nightly job has
 * not priced yet stays a count and is never a zero; one `list` serves every arm of a window; a trade's
 * steps are kept, bounded; and the live ledger is not asked at all.
 */

afterEach(() => {
  setAttributionCallers();
  resetAttributionCache();
});

const SRC = path.resolve(path.dirname(new URL(import.meta.url).pathname.replace(/^\/([A-Za-z]:)/, "$1")), "..", "src");
const read = (rel: string) => fs.readFileSync(path.join(SRC, rel), "utf-8");

const money = {
  theta: 96.94,
  vega: -12.62,
  delta: -170.49,
  gamma: -98.94,
  vanna_charm: 2.73,
  residual: -0.12,
  marked: -182.5,
  unmarked: -15.0,
  gross: -197.5,
  fees: 8.33,
  settlement: 0.0,
  net: -205.83,
  theta_vega: 84.32,
  crossing_theta_vega: 0.0,
  slippage_in_gross: 5.0,
}; // fmt: skip

const totals = (extra: Record<string, unknown> = {}) => ({
  ...money,
  trades: 2,
  not_priced_yet: 41,
  over_bound: 1,
  settlement_not_recorded: 0,
  low_coverage: 1,
  unpriced_leg_steps: 3,
  sessions: 2,
  first_session: "2026-11-24",
  last_session: "2026-12-03",
  not_read: { "no quote history": 1 },
  ...extra,
}); // fmt: skip

const LIST = {
  ok: true,
  read: true,
  clock: "trading",
  overnight_fraction: 0.25,
  non_trading_day_fraction: 0.1,
  residual_bound: { fraction: 0.1, floor: 25 },
  coverage_floor: 0.9,
  reasons: { at_intrinsic: "a leg's mid was at or under its intrinsic value" },
  stored: { store: "x", priced_at: "2026-12-03T18:30:00" },
  arms: { control: totals(), wide: totals({ trades: 0, not_priced_yet: 5 }) },
  over_bound: [
    {
      position_id: "P1",
      arm: "control",
      session: "2026-12-03",
      entry_time: "2026-12-03T14:47:00-05:00",
      residual: 87.39,
      marked: -80,
      cause: { t0: "a", t1: "b", residual: 87.39, reason: "at_intrinsic" },
    },
    { position_id: "P2", arm: "wide", session: "2026-12-02", entry_time: null, residual: 30, marked: 1, cause: null },
  ],
  rows: [],
}; // fmt: skip

describe("the attribution bridge asks, and reads, only", () => {
  it("builds `list` and `read` arguments and no others, with no store and no write verb", () => {
    const argvs = [
      argvList("/db/p.db", "meic_ic", "2026-08-21", null),
      argvRead("/db/p.db", "meic_ic", "P1", true),
      argvRead("/db/p.db", "meic_ic", "P1", false),
    ];
    for (const argv of argvs) {
      expect(argv.slice(0, 3)).toEqual(["-m", "cherrypick.core.attribution", argv[2]]);
      expect(["list", "read"]).toContain(argv[2]);
      expect(argv).not.toContain("price");
      expect(argv).not.toContain("--store");
    }
    expect(argvs[0]).toEqual([
      "-m",
      "cherrypick.core.attribution",
      "list",
      "--db",
      "/db/p.db",
      "--schema",
      "meic_ic",
      "--limit",
      "0",
      "--start",
      "2026-08-21",
    ]);
    expect(argvs[1]!.slice(-3)).toEqual(["--position-id", "P1", "--steps"]);
    expect(argvs[2]).not.toContain("--steps");
  });

  it("holds no path to an order, and no way to ask core to write its store", () => {
    for (const file of ["services/attributionBridge.ts", "readers/attribution.ts"]) {
      const text = read(file);
      for (const word of [
        "createOrder",
        "createComplexOrder",
        "replaceOrder",
        "cancelOrder",
        "postOrderDryRun",
        "--store",
        "--arm",
        "--confirm",
        "livearm",
        "orchestrator",
      ]) {
        expect(text.includes(word), `${file} names ${word}`).toBe(false);
      }
      // `price` is core's writing verb; the only place it may appear is a sentence saying it is not asked
      expect(/["'`]price["'`]/.test(text), `${file} passes price as a value`).toBe(false);
    }
  });
});

describe("normalising core's answer", () => {
  it("picks the arm's totals, with every figure exactly as core gave it", () => {
    const arm = normalizeArm(LIST, "control", { from: "2026-08-21", to: null });
    const t = arm.totals;
    expect([t.theta, t.vega, t.delta, t.gamma, t.vannaCharm, t.residual]).toEqual([96.94, -12.62, -170.49, -98.94, 2.73, -0.12]);
    expect(Math.round((t.theta + t.vega + t.delta + t.gamma + t.vannaCharm + t.residual) * 100) / 100).toBe(t.marked);
    expect(Math.round((t.marked + t.unmarked) * 100) / 100).toBe(t.gross);
    expect(Math.round((t.gross - (t.fees ?? 0) - (t.settlement ?? 0)) * 100) / 100).toBe(t.net);
    expect(t.notRead).toEqual({ "no quote history": 1 });
    expect(arm.window).toEqual({ from: "2026-08-21", to: null });
    expect(arm.coverageFloor).toBe(0.9);
    expect(arm.clock).toEqual({ clock: "trading", overnightFraction: 0.25, nonTradingDayFraction: 0.1 });
  });

  it("lists only the arm's own over-bound trades, each with its cause and its entry", () => {
    const arm = normalizeArm(LIST, "control", { from: null, to: null });
    expect(arm.overBound).toEqual([
      {
        positionId: "P1",
        arm: "control",
        session: "2026-12-03",
        entryTime: "2026-12-03T14:47:00-05:00",
        residual: 87.39,
        marked: -80,
        cause: { t0: "a", t1: "b", residual: 87.39, reason: "at_intrinsic" },
      },
    ]);
    expect(normalizeArm(LIST, "wide", { from: null, to: null }).overBound[0]!.cause).toBeNull();
  });

  it("keeps a trade not priced yet as a count, never as money", () => {
    const wide = normalizeArm(LIST, "wide", { from: null, to: null }).totals;
    expect(wide.trades).toBe(0);
    expect(wide.notPricedYet).toBe(5);
    // an arm core has no totals for at all is zero trades, none priced, nothing invented
    const none = normalizeArm(LIST, "absent", { from: null, to: null }).totals;
    expect([none.trades, none.notPricedYet, none.theta, none.sessions, none.firstSession]).toEqual([0, 0, 0, 0, null]);
  });

  it("reads an unrecorded settlement as null, and an unrecorded fee too, never as zero", () => {
    const t = normalizeTrade({ ...money, settlement: null, fees: null, net: null, position_id: "P1", steps: [] });
    expect([t.settlement, t.fees, t.net]).toEqual([null, null, null]);
    expect(t.steps).toEqual([]);
    expect(normalizeTrade({ ...money, position_id: "P1" }).steps).toBeNull();
  });

  it("reads each step, the exits and the cause of a trade", () => {
    const t = normalizeTrade({
      ...money,
      position_id: "P1",
      coverage: 0.9835,
      over_bound: true,
      over_bound_cause: { t0: "a", t1: "b", residual: 5, reason: "quote_gap" },
      exits: [{ side: "put", time: "2026-11-24T14:56:28-05:00", reason: "per_side_stop" }],
      steps: [
        {
          t0: "a",
          t1: "b",
          theta: 1,
          vega: 2,
          delta: 3,
          gamma: 4,
          vanna_charm: 5,
          residual: 6,
          net: 21,
          theta_vega: 3,
          crosses_close: false,
          unpriced_legs: 1,
          at_intrinsic_legs: 0,
        },
      ],
    });
    expect(t.coverage).toBe(0.9835);
    expect(t.overBoundCause?.reason).toBe("quote_gap");
    expect(t.exits).toEqual([{ side: "put", time: "2026-11-24T14:56:28-05:00", reason: "per_side_stop" }]);
    expect(t.steps![0]).toMatchObject({ vannaCharm: 5, thetaVega: 3, unpricedLegs: 1, crossesClose: false });
  });
});

describe("reading through the callers", () => {
  it("asks core once for a window and serves every arm from that answer", async () => {
    let calls = 0;
    setAttributionCallers(() => {
      calls += 1;
      return Promise.resolve(LIST);
    });
    const win = { from: "2026-08-21", to: null };
    const a = await readAttributionArm("/db/p.db", "meic_ic", "control", win, 1_000);
    const b = await readAttributionArm("/db/p.db", "meic_ic", "wide", win, 2_000);
    expect(calls).toBe(1);
    expect(a.data?.totals.notPricedYet).toBe(41);
    expect(b.data?.totals.notPricedYet).toBe(5);
    await readAttributionArm("/db/p.db", "meic_ic", "control", { from: null, to: null }, 3_000);
    expect(calls).toBe(2);
  });

  it("asks core for one symbol, and never answers one symbol with another's list", async () => {
    const asked: Array<string | null> = [];
    setAttributionCallers((_db, _schema, _from, _to, symbol) => {
      asked.push(symbol);
      return Promise.resolve({ ...LIST, arms: { control: totals({ trades: symbol === null ? 9 : 4 }) } });
    });
    const win = { from: null, to: null };
    const read = async (symbol?: string) =>
      (await readAttributionArm("/db/p.db", "meic_ic", "control", symbol === undefined ? win : { ...win, symbol }, 1_000)).data?.totals
        .trades;
    expect([await read(), await read("XSP"), await read("SPX"), await read("XSP")]).toEqual([9, 4, 4, 4]);
    expect(asked).toEqual([null, "XSP", "SPX"]);
    expect(argvList("/db/p.db", "meic_ic", null, null, "XSP").slice(-1)).toEqual(["--symbol=XSP"]);
    expect(argvList("/db/p.db", "meic_ic", null, null).join(" ")).not.toContain("--symbol");
  });

  it("passes a module core does not read through as an answer, and a failure as an error", async () => {
    setAttributionCallers(() => Promise.resolve({ ok: true, schema: "weeklyput", read: false, reason: "not read for this module" }));
    const none = await readAttributionArm("/db/w.db", "weeklyput", "x", { from: null, to: null });
    expect(none).toEqual({ ok: true, read: false, reason: "not read for this module", error: null, data: null });
    resetAttributionCache();
    setAttributionCallers(() => Promise.resolve("attribution unavailable — exit 1"));
    const failed = await readAttributionArm("/db/p.db", "meic_ic", "control", { from: null, to: null });
    expect(failed).toMatchObject({ ok: false, read: false, data: null, error: "attribution unavailable — exit 1" });
  });

  it("keeps a trade's steps once read, and bounds how many it keeps", async () => {
    const seen: string[] = [];
    setAttributionCallers(undefined, (_db, _schema, id) => {
      seen.push(id);
      return Promise.resolve({ ok: true, attributed: true, position_id: id, ...money, steps: [] });
    });
    await readAttributionTrade("/db/p.db", "meic_ic", "P0");
    await readAttributionTrade("/db/p.db", "meic_ic", "P0");
    expect(seen).toEqual(["P0"]);
    for (let i = 1; i <= 45; i += 1) await readAttributionTrade("/db/p.db", "meic_ic", `P${String(i)}`);
    await readAttributionTrade("/db/p.db", "meic_ic", "P0"); // long since pushed out
    expect(seen.filter((id) => id === "P0")).toHaveLength(2);
    await readAttributionTrade("/db/p.db", "meic_ic", "P45"); // the newest is still in hand
    expect(seen.filter((id) => id === "P45")).toHaveLength(1);
  });

  it("answers a trade core cannot read with core's reason, and keeps a failure out of the cache", async () => {
    setAttributionCallers(undefined, () => Promise.resolve({ ok: true, attributed: false, reason: "no quote history" }));
    expect(await readAttributionTrade("/db/p.db", "meic_ic", "X")).toMatchObject({
      ok: true,
      read: true,
      attributed: false,
      reason: "no quote history",
      trade: null,
    });
    let asked = 0;
    setAttributionCallers(undefined, () => {
      asked += 1;
      return Promise.resolve({ ok: true, attributed: false, reason: "no quote history" });
    });
    await readAttributionTrade("/db/p.db", "meic_ic", "X");
    await readAttributionTrade("/db/p.db", "meic_ic", "X");
    expect(asked).toBe(2); // a refusal is asked again, never kept
    let calls = 0;
    setAttributionCallers(undefined, () => {
      calls += 1;
      return Promise.resolve("attribution unavailable — timed out");
    });
    expect((await readAttributionTrade("/db/p.db", "meic_ic", "Y")).ok).toBe(false);
    await readAttributionTrade("/db/p.db", "meic_ic", "Y");
    expect(calls).toBe(2);
  });
});

describe("GET /api/attribution", () => {
  let app: FastifyInstance;
  beforeAll(async () => {
    const tmp = fs.mkdtempSync(path.join(os.tmpdir(), "console-attribution-"));
    fs.writeFileSync(path.join(tmp, "config.json"), JSON.stringify({}));
    const config = {
      port: 0,
      paths: {
        cherrypick: tmp,
        streamCacheDb: "",
        watchdogLast: "",
        orchestratorConfig: path.join(tmp, "config.json"),
        consoleData: "",
        meicDir: path.join(tmp, "meic"),
        fliesDir: path.join(tmp, "flies"),
        earningsDir: path.join(tmp, "earnings"),
        calendarsDir: path.join(tmp, "calendars"),
        pmccDir: path.join(tmp, "pmcc"),
        curveDir: path.join(tmp, "curve"),
        bwbDir: path.join(tmp, "bwb"),
        contangoDir: path.join(tmp, "contango"),
        automationsDir: path.join(tmp, "automations"),
        weeklyputDir: path.join(tmp, "weeklyput"),
        ladderDir: path.join(tmp, "ladder"),
        gexDir: "",
        reviewDir: "",
        manageDir: "",
        overviewDir: "",
        meicRiskConfig: "",
        fliesConfig: "",
        pmccConfigCandidates: [],
        calendarsConfigCandidates: [],
        curveConfigCandidates: [],
      },
    } as unknown as ConsoleConfig; // fmt: skip
    app = Fastify();
    registerSecurity(app);
    registerPerformanceRoutes(app, config);
    await app.ready();
  });

  it("reads MEIC's paper ledger over the header's era as dates", async () => {
    let asked: unknown[] = [];
    setAttributionCallers((db, schema, from, to, symbol) => {
      asked = [path.basename(db), schema, from, to, symbol];
      return Promise.resolve(LIST);
    });
    const res = await app.inject({ method: "GET", url: "/api/attribution?module=meic&arm=control&era=advisor" });
    const body = res.json();
    expect(body.read).toBe(true);
    expect(body.data.totals.notPricedYet).toBe(41);
    expect(asked).toEqual(["paper_trades.db", "meic_ic", "2026-08-21", null, null]);
    await app.inject({ method: "GET", url: "/api/attribution?module=meic&arm=control&era=advisor&symbol=XSP" });
    expect(asked.at(-1)).toBe("XSP");
  });

  it("reads MEIC's live ledger, a close under the arm that took it and not under the account tag", async () => {
    let askedArm: unknown[] = [];
    let askedTrade: unknown[] = [];
    const live = {
      ...LIST,
      // Core keys a live close by its `live_arm`; one with none stays under `live`, the account tag.
      arms: { "dc-35": totals({ trades: 3, not_priced_yet: 0 }), live: totals({ trades: 2, not_priced_yet: 7 }) },
    };
    setAttributionCallers(
      (db, schema, from, to) => {
        askedArm = [path.basename(db), schema, from, to];
        return Promise.resolve(live);
      },
      (db, schema, positionId) => {
        askedTrade = [path.basename(db), schema, positionId];
        return Promise.resolve({ ok: true, attributed: false, reason: "no quote history" });
      },
    );
    const arm = (await app.inject({ method: "GET", url: "/api/attribution?module=meic&arm=dc-35&mode=live&era=ALL" })).json();
    expect(askedArm).toEqual(["meic_trades.db", "meic_ic", null, null]);
    expect(arm.read).toBe(true);
    expect(arm.paperOnly).toBeUndefined();
    expect(arm.data.totals.trades).toBe(3);
    expect(arm.data.totals.notPricedYet).toBe(0);
    const trade = (await app.inject({ method: "GET", url: "/api/attribution/trade?module=meic&position=LP1&mode=live" })).json();
    expect(askedTrade).toEqual(["meic_trades.db", "meic_ic", "LP1"]);
    expect(trade).toMatchObject({ ok: true, attributed: false, reason: "no quote history" });
    expect(trade.paperOnly).toBeUndefined();
  });

  it("never answers live from a paper read of the same arm or trade, or the other way round", async () => {
    const arms: string[] = [];
    const trades: string[] = [];
    setAttributionCallers(
      (db) => {
        arms.push(path.basename(db));
        return Promise.resolve(
          path.basename(db) === "meic_trades.db"
            ? { ...LIST, arms: { same: totals({ trades: 9 }) } }
            : { ...LIST, arms: { same: totals({ trades: 4 }) } },
        );
      },
      (db) => {
        trades.push(path.basename(db));
        // An attributed read is the one the bridge keeps, so this is the answer a shared key would reuse.
        const arm = path.basename(db) === "meic_trades.db" ? "dc-35" : "control";
        return Promise.resolve({ ok: true, attributed: true, position_id: "SAME", arm, ...money, steps: [] });
      },
    );
    const q = "/api/attribution?module=meic&arm=same&era=2026-01-02";
    const paper = (await app.inject({ method: "GET", url: q })).json();
    const live = (await app.inject({ method: "GET", url: `${q}&mode=live` })).json();
    expect([paper.data.totals.trades, live.data.totals.trades]).toEqual([4, 9]);
    expect(arms).toEqual(["paper_trades.db", "meic_trades.db"]);
    const t = "/api/attribution/trade?module=meic&position=SAME";
    expect((await app.inject({ method: "GET", url: t })).json().trade.arm).toBe("control");
    expect((await app.inject({ method: "GET", url: `${t}&mode=live` })).json().trade.arm).toBe("dc-35");
    expect(trades).toEqual(["paper_trades.db", "meic_trades.db"]);
  });

  it("refuses an unknown module and a missing arm or position by name", async () => {
    expect((await app.inject({ method: "GET", url: "/api/attribution?module=nope&arm=x" })).statusCode).toBe(404);
    expect((await app.inject({ method: "GET", url: "/api/attribution?module=meic" })).statusCode).toBe(400);
    expect((await app.inject({ method: "GET", url: "/api/attribution/trade?module=meic" })).statusCode).toBe(400);
  });
});
