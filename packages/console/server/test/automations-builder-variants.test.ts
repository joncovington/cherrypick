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
 * The advisor's variants routes (#1548): "Suggest variants" sends a name and nothing else (the run, the
 * split and the model are the orchestrator's), and a licensed batch is shown, declared from or tested
 * only while licensed results may be shown. A withheld one is never spent.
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

const ID = "variants-mine-2611291400";
const BATCH = (licensed: boolean) => ({ ok: true, name: ID, licensed, rows: [], tried: 3 }) as BridgeResult;

const post = (url: string, payload: unknown) =>
  app.inject({ method: "POST", url, payload, headers: { host: "127.0.0.1:5070", "x-csrf-token": CSRF_TOKEN } });
const get = (url: string) => app.inject({ method: "GET", url, headers: { host: "127.0.0.1:5070" } });

beforeAll(async () => {
  const tmp = fs.mkdtempSync(path.join(os.tmpdir(), "console-builder-variants-"));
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

describe("Suggest variants", () => {
  it("sends the name alone, whatever else the page sends", async () => {
    fakeBridge({ automation_variants: { ok: true, batch: ID, tasks: [601, 602], run: "builder-mine-2611161730", split: "2026-07-18" } });
    const res = await post("/api/automations/builder/variants", { name: "mine", model: "x", diff: { size: 9 } });
    expect(res.statusCode).toBe(200);
    expect(seen).toEqual([{ op: "automation_variants", name: "mine" }]);
    expect(res.json()).toMatchObject({ ok: true, batch: ID, tasks: [601, 602], split: "2026-07-18" });
  });

  it("passes a refusal through, the claude capability's included", async () => {
    fakeBridge({ automation_variants: { ok: false, code: "unavailable", error: "asking for variants needs the claude capability" } });
    const res = await post("/api/automations/builder/variants", { name: "mine" });
    expect(res.statusCode).toBeGreaterThanOrEqual(400);
    expect(res.json().error).toContain("claude");
  });

  it("lists a licensed batch only while licensed results may be shown", async () => {
    const list = {
      ok: true,
      tasks: [],
      batches: [
        { name: ID, licensed: true },
        { name: "variants-mine-2611281400", licensed: false },
      ],
    } as BridgeResult;
    fakeBridge({ automation_variant_batches: list, features: features(false) });
    const shut = (await get("/api/automations/builder/variant-batches?name=mine")).json();
    expect(shut.batches.map((b: { name: string }) => b.name)).toEqual(["variants-mine-2611281400"]);
    expect(shut.withheld).toBe(1);
  });

  it("refuses a licensed batch's read while licensed results are withheld", async () => {
    fakeBridge({ automation_variant_batch: BATCH(true), features: features(false) });
    expect((await get(`/api/automations/builder/variant-batch?name=mine&id=${ID}`)).statusCode).toBe(403);
    fakeBridge({ automation_variant_batch: BATCH(true), features: features(true) });
    invalidateFeatures();
    expect((await get(`/api/automations/builder/variant-batch?name=mine&id=${ID}`)).statusCode).toBe(200);
  });
});

describe("Declare and the held-out test of a variant", () => {
  it("are asked for by name, batch and variant once the batch is readable", async () => {
    fakeBridge({
      automation_variant_batch: BATCH(false),
      automation_variant_declare: { ok: true, variant: "v2" },
      features: features(false),
    });
    const res = await post("/api/automations/builder/variant-declare", { name: "mine", id: ID, variant: "v2" });
    expect(res.statusCode).toBe(200);
    expect(seen.filter((r) => r.op !== "features")).toEqual([
      { op: "automation_variant_batch", name: "mine", id: ID },
      { op: "automation_variant_declare", name: "mine", id: ID, variant: "v2" },
    ]);
  });

  it("never spends a withheld licensed batch's held-out part", async () => {
    fakeBridge({ automation_variant_batch: BATCH(true), automation_variant_holdout: { ok: true }, features: features(false) });
    const res = await post("/api/automations/builder/variant-holdout", { name: "mine", id: ID, variant: "v2" });
    expect(res.statusCode).toBe(403);
    expect(seen.map((r) => r.op)).not.toContain("automation_variant_holdout");
  });

  it("refuses an id or a variant shaped otherwise without asking", async () => {
    fakeBridge({});
    for (const body of [
      { name: "mine", id: "grid-mine-2611291400", variant: "v2" },
      { name: "mine", id: ID, variant: "v2-" },
      { name: "mine", id: ID, variant: "v0" },
      { name: "mine", id: ID, variant: "../x" },
      { name: "mine", id: ID },
    ]) {
      expect((await post("/api/automations/builder/variant-holdout", body)).statusCode).toBe(400);
    }
    expect(seen).toEqual([]);
  });
});
