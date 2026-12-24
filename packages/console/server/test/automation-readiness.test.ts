import { describe, it, expect, beforeAll, afterEach } from "vitest";
import fs from "node:fs";
import os from "node:os";
import path from "node:path";
import Fastify, { type FastifyInstance } from "fastify";
import type { ConsoleConfig } from "../src/config.js";
import { registerSecurity, CSRF_TOKEN } from "../src/security.js";
import { registerConfigRoutes } from "../src/routes/configOps.js";
import { registerModuleRoutes } from "../src/routes/modules.js";
import { readAutomationsReadiness, setAutomationReadinessCallers } from "../src/readers/automationReadiness.js";
import { setBridgeCaller, type BridgeResult } from "../src/services/configBridge.js";
import { invalidateFeatures } from "../src/services/featuresBridge.js";
import type { SpawnedJson } from "../src/services/moduleCli.js";

/**
 * The readiness read: the backtest package's finished Builder results handed to the automations module,
 * whose three items per automation are passed through. The console adds only what it alone knows: a
 * licensed run it may not show (`withheld`), and a read that failed (`unknown`, never ready or missing).
 * Shown to fail: a failed backtest read defaulted to an empty run list read `none`; with the licence
 * filter removed the withheld run counted; without the memo clear a pin did not show.
 */

const SPEC = (run: string, licensed: boolean) => ({
  run,
  generated_at: run.slice(-10),
  sizing: "as_saved",
  licensed,
  automation: { symbol: "SPX" },
});
const ITEMS = {
  reference: { state: "none" },
  events: { state: "covered", labels: [{ label: "OPEX", known: true, through: null }] },
};

let stdins: string[] = [];
let pinned = false;

function features(results: boolean) {
  invalidateFeatures();
  setBridgeCaller(
    () => ({ ok: true, capabilities: {}, modules: {}, services: {}, features: { backtest_results: results } }) as unknown as BridgeResult,
  );
}

/** A module that answers as the real one does on the run item: ready when a run was handed in. */
function callers(specs: SpawnedJson, moduleFails = false) {
  setAutomationReadinessCallers(
    () => specs,
    (stdin) => {
      stdins.push(stdin);
      if (moduleFails) return { ok: false, json: null, error: "made-up: the module is not installed" };
      const req = JSON.parse(stdin) as { runs?: Record<string, unknown[]> };
      const mine =
        req.runs === undefined
          ? { state: "unknown" }
          : (req.runs["mine"] ?? []).length > 0
            ? { state: "ready", run: "r" }
            : { state: "none" };
      return {
        ok: true,
        error: null,
        json: {
          ok: true,
          date: "2030-01-02",
          automations: {
            mine: { ...ITEMS, run: mine, reference: pinned ? { state: "pinned", run: "builder-mine-3001010900" } : ITEMS.reference },
          },
        },
      };
    },
  );
}

const specs = (rows: unknown[], unreadable: string[] = []): SpawnedJson => ({
  ok: true,
  error: null,
  json: { ok: true, specs: { mine: rows }, unreadable },
});

afterEach(() => {
  setAutomationReadinessCallers();
  setBridgeCaller();
  invalidateFeatures();
  stdins = [];
  pinned = false;
});

describe("the readiness read", () => {
  it("hands the finished runs to the module and passes its three items through", async () => {
    features(true);
    callers(specs([SPEC("builder-mine-3001010900", false)]));
    const out = await readAutomationsReadiness();
    expect(out.error).toBeNull();
    expect(out.date).toBe("2030-01-02");
    expect(JSON.parse(stdins[0]!)).toEqual({ runs: { mine: [SPEC("builder-mine-3001010900", false)] } });
    expect(out.automations["mine"]).toEqual({
      run: { state: "ready", run: "r", generated_at: null, blocks: [] },
      reference: { state: "none", run: null },
      events: { state: "covered", labels: [{ label: "OPEX", known: true, through: null }] },
    });
  });

  it("a failed backtest read is unknown, never missing, and the other two items still come", async () => {
    features(true);
    callers({ ok: false, json: null, error: "made-up: backtest read unavailable" });
    const out = await readAutomationsReadiness();
    expect(JSON.parse(stdins[0]!)).toEqual({});
    expect(out.error).toBe("made-up: backtest read unavailable");
    expect(out.automations["mine"]!.run.state).toBe("unknown");
    expect(out.automations["mine"]!.events.state).toBe("covered");
  });

  it("a failed module read answers with the error and no automation", async () => {
    features(true);
    callers(specs([]), true);
    const out = await readAutomationsReadiness();
    expect(out).toEqual({ date: null, automations: {}, error: "made-up: the module is not installed" });
  });

  it("drops a licensed run while licensed results are withheld, and says withheld", async () => {
    features(false);
    callers(specs([SPEC("builder-mine-3001010900", true)]));
    const out = await readAutomationsReadiness();
    expect(JSON.parse(stdins[0]!)).toEqual({ runs: { mine: [] } });
    expect(out.automations["mine"]!.run.state).toBe("withheld");
  });

  it("a withheld one-contract run hides nothing: the module would not have counted it", async () => {
    features(false);
    callers(specs([{ ...SPEC("builder-mine-3001010900", true), sizing: "one_contract" }]));
    expect((await readAutomationsReadiness()).automations["mine"]!.run.state).toBe("none");
  });

  it("counts a licensed run when licensed results are shown", async () => {
    features(true);
    callers(specs([SPEC("builder-mine-3001010900", true)]));
    expect((await readAutomationsReadiness()).automations["mine"]!.run.state).toBe("ready");
  });

  it("an automation whose only result did not parse is unknown, not missing", async () => {
    features(true);
    callers(specs([], ["builder-mine-3001010900.json"]));
    expect((await readAutomationsReadiness()).automations["mine"]!.run.state).toBe("unknown");
  });
});

describe("the readiness route", () => {
  let app: FastifyInstance;
  beforeAll(async () => {
    const tmp = fs.mkdtempSync(path.join(os.tmpdir(), "console-readiness-"));
    const config = { port: 0, paths: { cherrypick: tmp, orchestratorConfig: path.join(tmp, "config.json") } } as unknown as ConsoleConfig;
    app = Fastify();
    registerSecurity(app);
    registerConfigRoutes(app, config);
    registerModuleRoutes(app, config);
    await app.ready();
  });
  const get = () => app.inject({ method: "GET", url: "/api/automations/readiness", headers: { host: "127.0.0.1:5070" } });

  it("serves the read", async () => {
    features(true);
    callers(specs([]));
    const res = await get();
    expect(res.statusCode).toBe(200);
    expect(res.json().automations.mine.run.state).toBe("none");
  });

  it("shows a pin at once: the pin clears the memo", async () => {
    callers(specs([]));
    features(true);
    expect((await get()).json().automations.mine.reference.state).toBe("none");
    pinned = true;
    setBridgeCaller((req) =>
      req.op === "automation_reference"
        ? ({ ok: true, name: "mine", run: "builder-mine-3001010900" } as unknown as BridgeResult)
        : ({ ok: true, capabilities: {}, modules: {}, services: {}, features: { backtest_results: true } } as unknown as BridgeResult),
    );
    const pin = await app.inject({
      method: "POST",
      url: "/api/automations/builder/reference",
      payload: { name: "mine", run: "builder-mine-3001010900" },
      headers: { host: "127.0.0.1:5070", "x-csrf-token": CSRF_TOKEN },
    });
    expect(pin.statusCode).toBe(200);
    expect((await get()).json().automations.mine.reference.state).toBe("pinned");
  });
});
