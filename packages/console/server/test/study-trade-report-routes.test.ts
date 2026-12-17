import { afterAll, afterEach, beforeAll, describe, expect, it } from "vitest";
import Fastify, { type FastifyInstance } from "fastify";
import { registerBacktestRoutes } from "../src/routes/backtest.js";
import { setBridgeCaller, type BridgeResult } from "../src/services/configBridge.js";
import { invalidateFeatures } from "../src/services/featuresBridge.js";
import {
  NOT_BACKTEST,
  resetStudyTradeReportCache,
  setStudyTradeReportCaller,
  type StudyTradeReportRequest,
} from "../src/services/studyTradeReportBridge.js";
import type { SpawnedJson } from "../src/services/moduleCli.js";

/**
 * A backtest study's trade report fails closed: it is built from licensed rows, so while the results
 * gate is not read as open the route answers the unknown-API 404 before anything spawns. The slug, arm
 * and window are checked before a spawn too. Every figure here is invented.
 */

function features(extra: Record<string, boolean> | null): BridgeResult {
  if (extra === null) return { ok: false, code: "unavailable", error: "config bridge unavailable" } as BridgeResult;
  return { ok: true, capabilities: {}, modules: {}, services: {}, features: { advisor: true, ...extra } } as unknown as BridgeResult;
}

const REPLY = {
  ok: true,
  study: "item7",
  scopes: [
    { name: "hold · judged", arm: "hold", window: "judged", part: 0, trades: 60 },
    { name: "stop · judged", arm: "stop", window: "judged", part: 0, trades: 58 },
  ],
  report: { scope: { mode: "backtest", name: "hold · judged", arm: "hold", window: "judged", part: 0 }, rules: ["x"] },
};

let spawned: StudyTradeReportRequest[] = [];
function stub(reply: (req: StudyTradeReportRequest) => SpawnedJson) {
  setStudyTradeReportCaller(async (req) => {
    spawned.push(req);
    return reply(req);
  });
}

let app: FastifyInstance;
beforeAll(async () => {
  app = Fastify();
  registerBacktestRoutes(app);
  await app.ready();
});
afterAll(async () => {
  await app.close();
});
afterEach(() => {
  setBridgeCaller();
  setStudyTradeReportCaller();
  invalidateFeatures();
  resetStudyTradeReportCache();
  spawned = [];
});

describe("study trade report route", () => {
  for (const [name, f] of [
    ["features failed", features(null)],
    ["the key is absent", features({})],
    ["the feature is false", features({ backtest_results: false })],
  ] as const) {
    it(`answers the unknown-API 404 and spawns nothing when ${name}`, async () => {
      setBridgeCaller(() => f);
      stub(() => ({ ok: true, json: REPLY, error: null }));
      const a = await app.inject({ method: "GET", url: "/api/backtest/studies/item7/trade-report" });
      expect(a.statusCode).toBe(404);
      expect(spawned).toHaveLength(0);
    });
  }

  it("refuses a bad slug, arm or window with a 400 and spawns nothing", async () => {
    setBridgeCaller(() => features({ backtest_results: true }));
    stub(() => ({ ok: true, json: REPLY, error: null }));
    for (const url of [
      "/api/backtest/studies/Item7/trade-report",
      "/api/backtest/studies/item7/trade-report?arm=a%20--x",
      "/api/backtest/studies/item7/trade-report?window=..%2Fx",
    ]) {
      expect((await app.inject({ method: "GET", url })).statusCode).toBe(400);
    }
    expect(spawned).toHaveLength(0);
  });

  it("passes the study, arm and window through and the reply back", async () => {
    setBridgeCaller(() => features({ backtest_results: true }));
    stub(() => ({ ok: true, json: { ...REPLY, cut_before: "2021-01-01" }, error: null }));
    const a = await app.inject({ method: "GET", url: "/api/backtest/studies/item7/trade-report?arm=hold&window=judged" });
    expect(a.statusCode).toBe(200);
    const body = a.json();
    expect(body.ok).toBe(true);
    expect(body.data.scopes).toHaveLength(2);
    expect(body.data.report.rules).toEqual(["x"]);
    expect(body.data.cutBefore).toBe("2021-01-01");
    expect(spawned).toEqual([{ study: "item7", arm: "hold", window: "judged" }]);
  });

  it("refuses a report whose scope is not a backtest's", async () => {
    setBridgeCaller(() => features({ backtest_results: true }));
    stub(() => ({ ok: true, json: { ...REPLY, report: { scope: { mode: "paper", name: "arms" } } }, error: null }));
    const body = (await app.inject({ method: "GET", url: "/api/backtest/studies/item7/trade-report" })).json();
    expect(body).toEqual({ ok: false, data: null, error: NOT_BACKTEST });
  });

  it("shows the orchestrator's words when it refuses", async () => {
    setBridgeCaller(() => features({ backtest_results: true }));
    stub(() => ({ ok: true, json: { ok: false, error: "no rows file" }, error: null }));
    const body = (await app.inject({ method: "GET", url: "/api/backtest/studies/item7/trade-report" })).json();
    expect(body.error).toBe("no rows file");
  });
});
