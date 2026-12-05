import { describe, it, expect, beforeAll, afterEach } from "vitest";
import fs from "node:fs";
import os from "node:os";
import path from "node:path";
import Fastify, { type FastifyInstance } from "fastify";
import type { ConsoleConfig } from "../src/config.js";
import { registerSecurity, CSRF_TOKEN } from "../src/security.js";
import { registerConfigRoutes } from "../src/routes/configOps.js";
import { setBridgeCaller, type BridgeRequest, type BridgeResult } from "../src/services/configBridge.js";
import { invalidateFeatures } from "../src/services/featuresBridge.js";

/**
 * The Builder's backtest routes (#1180): the button sends a name and nothing else (the window and the
 * source are the module's), and the run card shows a licensed result only while licensed results may
 * be shown.
 */

let app: FastifyInstance;
let seen: BridgeRequest[] = [];

function fakeBridge(answers: Partial<Record<BridgeRequest["op"], BridgeResult>>) {
  setBridgeCaller((req) => {
    seen.push(req);
    return answers[req.op] ?? { ok: false, code: "bad_request", error: `unexpected ${req.op}` };
  });
}

function features(results: boolean): BridgeResult {
  return { ok: true, modules: {}, features: { advisor: true, backtest: false, backtest_results: results } } as BridgeResult;
}

const RUN = (licensed: boolean, run: string) => ({
  run,
  symbol: "SPX",
  source: licensed ? "vendor-0dte-spx-60s" : "recorded-0dte",
  licensed,
  summary: { mine: { sessions: 20, trades: 18, net: 120.5, mean_net: 6.69 } },
});

const post = (url: string, payload: unknown) =>
  app.inject({ method: "POST", url, payload, headers: { host: "127.0.0.1:5070", "x-csrf-token": CSRF_TOKEN } });
const get = (url: string) => app.inject({ method: "GET", url, headers: { host: "127.0.0.1:5070" } });

beforeAll(async () => {
  const tmp = fs.mkdtempSync(path.join(os.tmpdir(), "console-builder-backtest-"));
  const config = { port: 0, paths: { cherrypick: tmp, orchestratorConfig: path.join(tmp, "config.json") } } as unknown as ConsoleConfig;
  app = Fastify();
  registerSecurity(app);
  registerConfigRoutes(app, config);
  await app.ready();
});

afterEach(() => {
  setBridgeCaller();
  invalidateFeatures();
  seen = [];
});

describe("the Builder's backtest button", () => {
  it("sends the name alone, whatever else the page sends: a store of its own is dropped", async () => {
    fakeBridge({
      automation_backtest: {
        ok: true,
        run: "builder-mine-2611161730",
        task: 401,
        window: ["2025-11-14", "2026-11-13"],
        source: "recorded-0dte",
      },
    });
    const res = await post("/api/automations/builder/backtest", { name: "mine", source: "vendor-eod-chains", from: "2011-01-01" });
    expect(res.statusCode).toBe(200);
    expect(seen).toEqual([{ op: "automation_backtest", name: "mine" }]);
    expect(res.json()).toMatchObject({ ok: true, name: "mine", task: 401, source: "recorded-0dte" });
  });

  it("sends one of the suggestion's window keys, and refuses anything shaped otherwise", async () => {
    fakeBridge({
      automation_backtest: {
        ok: true,
        run: "builder-mine-2611161730",
        task: 402,
        window: ["2019-02-11", "2026-11-13"],
        source: "dolt-chains",
        key: "dolt-chains:2019-02-11:2026-11-13",
      },
    });
    const res = await post("/api/automations/builder/backtest", { name: "mine", window: "dolt-chains:2019-02-11:2026-11-13" });
    expect(res.statusCode).toBe(200);
    expect(seen).toEqual([{ op: "automation_backtest", name: "mine", window: "dolt-chains:2019-02-11:2026-11-13" }]);
    expect(res.json()).toMatchObject({ key: "dolt-chains:2019-02-11:2026-11-13", source: "dolt-chains" });
    seen = [];
    for (const bad of [["2011-01-01", "2026-11-13"], "2011-01-01", "../x:2011-01-01:2026-11-13", 7]) {
      expect((await post("/api/automations/builder/backtest", { name: "mine", window: bad })).statusCode).toBe(400);
    }
    expect(seen).toEqual([]);
  });

  it("sends one contract and go on only when true, and refuses either shaped otherwise (#1703, #1704)", async () => {
    fakeBridge({
      automation_backtest: {
        ok: true,
        run: "builder-mine-2611161730",
        task: 403,
        window: ["2025-11-14", "2026-11-13"],
        one_contract: true,
        go_on: true,
      },
    });
    const res = await post("/api/automations/builder/backtest", { name: "mine", one_contract: true, go_on: true });
    expect(res.statusCode).toBe(200);
    expect(seen).toEqual([{ op: "automation_backtest", name: "mine", one_contract: true, go_on: true }]);
    expect(res.json()).toMatchObject({ one_contract: true, go_on: true });
    seen = [];
    await post("/api/automations/builder/backtest", { name: "mine", one_contract: false, go_on: false });
    expect(seen).toEqual([{ op: "automation_backtest", name: "mine" }]);
    seen = [];
    for (const bad of ["true", 1, null]) {
      expect((await post("/api/automations/builder/backtest", { name: "mine", go_on: bad })).statusCode).toBe(400);
      expect((await post("/api/automations/builder/backtest", { name: "mine", one_contract: bad })).statusCode).toBe(400);
    }
    expect(seen).toEqual([]);
  });

  it("passes the orchestrator's refusal through", async () => {
    fakeBridge({ automation_backtest: { ok: false, code: "invalid", error: "our data does not cover a backtest of it (chain)" } });
    const res = await post("/api/automations/builder/backtest", { name: "mine" });
    expect(res.statusCode).toBeGreaterThanOrEqual(400);
    expect(res.json().error).toContain("does not cover");
  });

  it("refuses a body without a name, and needs the CSRF token", async () => {
    expect((await post("/api/automations/builder/backtest", {})).statusCode).toBe(400);
    const bare = await app.inject({
      method: "POST",
      url: "/api/automations/builder/backtest",
      payload: { name: "mine" },
      headers: { host: "127.0.0.1:5070" },
    });
    expect(bare.statusCode).toBe(403);
    expect(seen).toEqual([]);
  });
});

describe("the run card", () => {
  const runs: BridgeResult = {
    ok: true,
    name: "mine",
    tasks: [{ id: 401, run: "builder-mine-2611161730", status: "done" }],
    runs: [RUN(false, "builder-mine-2611161730"), RUN(true, "builder-mine-2611151730"), { ...RUN(false, "x"), licensed: undefined }],
    results_unavailable: false,
  } as BridgeResult;

  it("withholds licensed results, and any not plainly unlicensed, while the gate is shut", async () => {
    fakeBridge({ automation_runs: runs, features: features(false) });
    const res = await get("/api/automations/builder/runs?name=mine");
    expect(res.statusCode).toBe(200);
    const body = res.json();
    expect(body.runs.map((r: { run: string }) => r.run)).toEqual(["builder-mine-2611161730"]);
    expect(body.withheld).toBe(2);
    expect(body.tasks).toHaveLength(1);
  });

  it("shows them while it is open", async () => {
    fakeBridge({ automation_runs: runs, features: features(true) });
    const body = (await get("/api/automations/builder/runs?name=mine")).json();
    expect(body.runs).toHaveLength(3);
    expect(body.withheld).toBe(0);
  });

  it("refuses a missing name", async () => {
    expect((await get("/api/automations/builder/runs")).statusCode).toBe(400);
  });
});

describe("one run's card", () => {
  const card = (licensed: boolean | undefined): BridgeResult =>
    ({ ok: true, run: "builder-mine-2611161730", licensed, tiles: { net: 10 }, trades: [] }) as BridgeResult;
  const url = "/api/automations/builder/run?name=mine&run=builder-mine-2611161730";

  it("asks for the named run and returns its card", async () => {
    fakeBridge({ automation_run: card(false), features: features(false) });
    const res = await get(url);
    expect(res.statusCode).toBe(200);
    expect(seen[0]).toEqual({ op: "automation_run", name: "mine", run: "builder-mine-2611161730" });
    expect(res.json()).toMatchObject({ run: "builder-mine-2611161730", tiles: { net: 10 } });
    expect(res.json().ok).toBeUndefined();
  });

  it("refuses a licensed card, and one not plainly unlicensed, while the gate is shut", async () => {
    for (const licensed of [true, undefined]) {
      fakeBridge({ automation_run: card(licensed), features: features(false) });
      invalidateFeatures();
      const res = await get(url);
      expect(res.statusCode).toBe(403);
      expect(res.json().tiles).toBeUndefined();
    }
  });

  it("shows a licensed card while it is open", async () => {
    fakeBridge({ automation_run: card(true), features: features(true) });
    expect((await get(url)).statusCode).toBe(200);
  });

  it("refuses a missing run", async () => {
    expect((await get("/api/automations/builder/run?name=mine")).statusCode).toBe(400);
  });
});
