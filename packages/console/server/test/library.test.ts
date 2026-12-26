import { describe, it, expect, beforeAll, afterEach, vi } from "vitest";
import Fastify, { type FastifyInstance } from "fastify";
import { registerSecurity, CSRF_TOKEN } from "../src/security.js";
import { registerLibraryRoutes, resetLibraryCache, TTL_MS } from "../src/routes/library.js";
import { setBridgeCaller, type BridgeRequest, type BridgeResult } from "../src/services/configBridge.js";
import { invalidateFeatures } from "../src/services/featuresBridge.js";

/**
 * The library routes (#1733). A licensed result is shown, declared from or saved from only while
 * licensed results may be shown: withheld, nothing of it leaves the server, its place in the ranking
 * included. Every figure here is invented.
 */

let app: FastifyInstance;
let seen: BridgeRequest[] = [];

function fakeBridge(answers: Partial<Record<BridgeRequest["op"], BridgeResult>>) {
  setBridgeCaller((req) => {
    seen.push(req);
    return answers[req.op] ?? { ok: false, code: "bad_request", error: `unexpected ${req.op}` };
  });
}

const features = (results: boolean) =>
  ({ ok: true, modules: {}, features: { advisor: true, backtest: false, backtest_results: results } }) as BridgeResult;

const OURS = "library-2611010900-c1";
const VENDORS = "library-2611020900-c2";
const AUTOMATION = { symbol: "QQQ", legs: [{ name: "short_put", action: "STO", side: "put" }] };

function row(id: string, net: number, extra: Record<string, unknown> = {}) {
  return {
    id,
    words: id,
    trades: 64,
    sessions: 60,
    net,
    net_stressed: net / 2,
    passes: net > 0,
    rank: { read: "ranked", sharpe: 0.2, dsr: 0.9 },
    placebo: null,
    automation: AUTOMATION,
    why_not: null,
    ...extra,
  };
}

function result(name: string, licensed: boolean | null, net: number) {
  return {
    name,
    symbol: "QQQ",
    licensed,
    generated_at: "2026-11-02T09:00:00-05:00",
    candidate: { id: "c1", name: `put-spread-${licensed ? "v" : "o"}`, title: "Friday put spread", mechanism: "m", sources: [] },
    signal: false,
    automations_refused: null,
    rows: [row("base", net), row("width=x1.5", -net, { why_not: "only a point that passed the design read can be declared" })],
    declared: [],
  };
}

const BOARD = {
  ok: true,
  results: [result(OURS, false, 3412.5), result(VENDORS, true, 98765.43)],
  library_trials: 212,
  ranking: [
    { result: VENDORS, point: "base", dsr: 0.97 },
    { result: OURS, point: "base", dsr: 0.9 },
  ],
} as BridgeResult;

const post = (url: string, payload: unknown) =>
  app.inject({ method: "POST", url, payload, headers: { host: "127.0.0.1:5070", "x-csrf-token": CSRF_TOKEN } });
const get = (url: string) => app.inject({ method: "GET", url, headers: { host: "127.0.0.1:5070" } });

beforeAll(async () => {
  app = Fastify();
  registerSecurity(app);
  registerLibraryRoutes(app);
  await app.ready();
});

afterEach(() => {
  setBridgeCaller();
  resetLibraryCache();
  invalidateFeatures();
  seen = [];
});

describe("the library read", () => {
  it("shows nothing of a licensed result while licensed results are withheld", async () => {
    fakeBridge({ library_results: BOARD, features: features(false) });
    const res = await get("/api/backtest/library");
    expect(res.statusCode).toBe(200);
    const body = res.json();
    expect(body.results.map((r: { name: string }) => r.name)).toEqual([OURS]);
    expect(body.ranking).toEqual([{ result: OURS, point: "base", dsr: 0.9 }]);
    expect(body.withheld).toBe(1);
    expect(res.body).not.toContain(VENDORS);
    expect(res.body).not.toContain("98765.43");
    expect(res.body).not.toContain("0.97");
    expect(res.body).not.toContain("put-spread-v");
  });

  it("shows every result while licensed results may be shown", async () => {
    fakeBridge({ library_results: BOARD, features: features(true) });
    const body = (await get("/api/backtest/library")).json();
    expect(body.results).toHaveLength(2);
    expect(body.ranking).toHaveLength(2);
    expect(body.withheld).toBe(0);
    expect(body.library_trials).toBe(212);
  });

  it("withholds a result that does not say it is unlicensed", async () => {
    const UNSAID = "library-2611030900-c3";
    const board = { ...BOARD, results: [result(OURS, false, 3412.5), result(UNSAID, null, 777.77)] } as BridgeResult;
    fakeBridge({ library_results: board, features: features(false) });
    const body = (await get("/api/backtest/library")).json();
    expect(body.results.map((r: { name: string }) => r.name)).toEqual([OURS]);
    expect(body.withheld).toBe(1);
  });

  it("withholds when the features answer cannot be read", async () => {
    fakeBridge({ library_results: BOARD });
    const body = (await get("/api/backtest/library")).json();
    expect(body.results.map((r: { name: string }) => r.name)).toEqual([OURS]);
  });
});

describe("Declare", () => {
  it("passes one result and point on, and says what the backtest answers", async () => {
    fakeBridge({
      library_results: BOARD,
      features: features(false),
      library_declare: { ok: true, id: OURS, point: "base", declared_at: "t" },
    });
    const res = await post("/api/backtest/library/declare", { id: OURS, point: "base", extra: "x" });
    expect(res.statusCode).toBe(200);
    expect(seen.at(-1)).toEqual({ op: "library_declare", id: OURS, point: "base" });
    await post("/api/backtest/library/declare", { id: OURS, point: "base", mechanism: "Puts are dear." });
    expect(seen.at(-1)).toEqual({ op: "library_declare", id: OURS, point: "base", mechanism: "Puts are dear." });
    expect(res.json()).toMatchObject({ ok: true, id: OURS, point: "base" });
  });

  it("never declares from a withheld result", async () => {
    fakeBridge({ library_results: BOARD, features: features(false), library_declare: { ok: true } });
    const res = await post("/api/backtest/library/declare", { id: VENDORS, point: "base" });
    expect(res.statusCode).toBe(403);
    expect(res.json().code).toBe("withheld");
    expect(seen.some((r) => r.op === "library_declare")).toBe(false);
  });

  it("takes an adapted copy's result as it takes a scout candidate's", async () => {
    const COPY = "library-2611010900-c1a1";
    const board = { ...BOARD, results: [...(BOARD.results as object[]), { ...result(COPY, false, 120), name: COPY }] } as BridgeResult;
    fakeBridge({
      library_results: board,
      features: features(false),
      library_declare: { ok: true, id: COPY, point: "base", declared_at: "t" },
      automation_save: { ok: true, added: true, backup: null },
    });
    expect((await post("/api/backtest/library/declare", { id: COPY, point: "base" })).statusCode).toBe(200);
    expect(seen.at(-1)).toEqual({ op: "library_declare", id: COPY, point: "base" });
    expect((await post("/api/backtest/library/save", { id: COPY, point: "base", name: "friday-monthly" })).statusCode).toBe(200);
    expect(seen.at(-1)).toMatchObject({ op: "automation_save", name: "friday-monthly", create_only: true });
  });

  it("takes a re-screen's result by its own name", async () => {
    for (const AGAIN of ["library-2611010900-c1w", "library-2611010900-c1a1w"]) {
      const board = { ...BOARD, results: [...(BOARD.results as object[]), { ...result(AGAIN, false, 120), name: AGAIN }] } as BridgeResult;
      fakeBridge({
        library_results: board,
        features: features(false),
        library_declare: { ok: true, id: AGAIN, point: "base", declared_at: "t" },
      });
      expect((await post("/api/backtest/library/declare", { id: AGAIN, point: "base" })).statusCode).toBe(200);
      expect(seen.at(-1)).toEqual({ op: "library_declare", id: AGAIN, point: "base" });
    }
  });

  it("refuses an id or a point that is not one by shape, asking nothing", async () => {
    fakeBridge({ library_results: BOARD, features: features(true) });
    const shapes = [
      { id: "library-x", point: "base" },
      { id: OURS, point: "--id" },
      { id: OURS },
      {},
      { id: "library-2611010900-c1a", point: "base" },
      { id: "library-2611010900-c1ww", point: "base" },
      { id: "library-2611010900-c1wa1", point: "base" },
    ];
    for (const body of shapes) {
      expect((await post("/api/backtest/library/declare", body)).statusCode).toBe(400);
    }
    expect(seen).toEqual([]);
  });

  it("refuses a mechanism that is not a short string, asking nothing (#1772)", async () => {
    fakeBridge({ library_results: BOARD, features: features(true) });
    for (const mechanism of ["x".repeat(401), 7, ["a"]]) {
      expect((await post("/api/backtest/library/declare", { id: OURS, point: "base", mechanism })).statusCode).toBe(400);
    }
    expect(seen).toEqual([]);
  });

  it("passes the backtest's refusal on as it is worded", async () => {
    const why = "a signal entry is declared only once it beats a random entry time (it reads no)";
    fakeBridge({ library_results: BOARD, features: features(true), library_declare: { ok: false, code: "invalid", error: why } });
    const res = await post("/api/backtest/library/declare", { id: OURS, point: "base" });
    expect(res.statusCode).toBeGreaterThanOrEqual(400);
    expect(res.json().error).toBe(why);
  });
});

describe("Save as automation", () => {
  it("saves the library's own automation for the point, create-only, never one the page sends", async () => {
    fakeBridge({ library_results: BOARD, features: features(false), automation_save: { ok: true, added: true, backup: null } });
    const res = await post("/api/backtest/library/save", {
      id: OURS,
      point: "base",
      name: "friday-put-spread",
      automation: { symbol: "EVIL" },
    });
    expect(res.statusCode).toBe(200);
    expect(seen.at(-1)).toEqual({ op: "automation_save", name: "friday-put-spread", automation: AUTOMATION, create_only: true });
    expect(res.json()).toMatchObject({ ok: true, name: "friday-put-spread", enabled: false });
  });

  it("passes the editor's refusal on, with the module's problems", async () => {
    fakeBridge({
      library_results: BOARD,
      features: features(false),
      automation_save: { ok: false, code: "invalid", error: "limits: required", problems: ["limits: required"] } as BridgeResult,
    });
    const refused = await post("/api/backtest/library/save", { id: OURS, point: "base", name: "n" });
    expect(refused.statusCode).toBe(422);
    expect(refused.json().problems).toEqual(["limits: required"]);
  });

  it("says a name is taken as the editor words it", async () => {
    const taken = "an automation named taken exists already: choose another name";
    fakeBridge({ library_results: BOARD, features: features(false), automation_save: { ok: false, code: "conflict", error: taken } });
    const res = await post("/api/backtest/library/save", { id: OURS, point: "base", name: "taken" });
    expect(res.statusCode).toBe(409);
    expect(res.json().error).toBe(taken);
  });

  it("refuses a name the module would not take, asking nothing", async () => {
    fakeBridge({ library_results: BOARD, features: features(true), automation_save: { ok: true } });
    for (const name of ["", "x".repeat(49), "two words", 7]) {
      expect((await post("/api/backtest/library/save", { id: OURS, point: "base", name })).statusCode).toBe(400);
    }
    expect(seen.some((r) => r.op === "automation_save")).toBe(false);
  });

  it("says a point the library does not hold is not found", async () => {
    fakeBridge({ library_results: BOARD, features: features(true), automation_save: { ok: true } });
    expect((await post("/api/backtest/library/save", { id: OURS, point: "width=x9", name: "n" })).statusCode).toBe(404);
    expect((await post("/api/backtest/library/save", { id: "library-2611099900-c1", point: "base", name: "n" })).statusCode).toBe(404);
    expect(seen.some((r) => r.op === "automation_save")).toBe(false);
  });

  it("saves nothing for a point whose automation could not be read", async () => {
    const blind = result(OURS, false, 3412.5);
    blind.rows = [row("base", 3412.5, { automation: null })];
    fakeBridge({
      library_results: { ...BOARD, results: [blind] } as BridgeResult,
      features: features(true),
      automation_save: { ok: true },
    });
    expect((await post("/api/backtest/library/save", { id: OURS, point: "base", name: "n" })).statusCode).toBe(409);
    expect(seen.some((r) => r.op === "automation_save")).toBe(false);
  });

  it("never saves from a withheld result", async () => {
    fakeBridge({ library_results: BOARD, features: features(false), automation_save: { ok: true } });
    expect((await post("/api/backtest/library/save", { id: VENDORS, point: "base", name: "n" })).statusCode).toBe(403);
    expect(seen.some((r) => r.op === "automation_save")).toBe(false);
  });
});

describe("the kept read", () => {
  it("is shared for a while and dropped by a Declare", async () => {
    fakeBridge({ library_results: BOARD, features: features(true), library_declare: { ok: true, id: OURS, point: "base" } });
    await get("/api/backtest/library");
    await get("/api/backtest/library");
    expect(seen.filter((r) => r.op === "library_results")).toHaveLength(1);
    await post("/api/backtest/library/declare", { id: OURS, point: "base" });
    await get("/api/backtest/library");
    expect(seen.filter((r) => r.op === "library_results")).toHaveLength(2);
  });

  it("never keeps a read that failed", async () => {
    let answer: BridgeResult = { ok: false, code: "unavailable", error: "the backtest package could not be asked" };
    setBridgeCaller((req) => {
      seen.push(req);
      return req.op === "library_results" ? answer : features(true);
    });
    expect((await get("/api/backtest/library")).statusCode).toBeGreaterThanOrEqual(500);
    answer = BOARD;
    expect((await get("/api/backtest/library")).statusCode).toBe(200);
  });

  it("is read again once it is older than the time it is kept", async () => {
    vi.useFakeTimers({ toFake: ["Date"] });
    try {
      fakeBridge({ library_results: BOARD, features: features(true) });
      await get("/api/backtest/library");
      vi.setSystemTime(Date.now() + TTL_MS - 1);
      await get("/api/backtest/library");
      expect(seen.filter((r) => r.op === "library_results")).toHaveLength(1);
      vi.setSystemTime(Date.now() + 1);
      await get("/api/backtest/library");
      expect(seen.filter((r) => r.op === "library_results")).toHaveLength(2);
    } finally {
      vi.useRealTimers();
    }
  });

  it("draws the page from the old read while it refreshes, and never saves from it", async () => {
    vi.useFakeTimers({ toFake: ["Date"] });
    try {
      const saves = { automation_save: { ok: true } as BridgeResult, features: features(true) };
      fakeBridge({ library_results: BOARD, ...saves });
      await get("/api/backtest/library");
      vi.setSystemTime(Date.now() + TTL_MS);
      fakeBridge({ library_results: { ...BOARD, results: [] } as BridgeResult, ...saves });
      // The old read still holds the point; the new one does not, and a Save asks the new one.
      expect((await post("/api/backtest/library/save", { id: OURS, point: "base", name: "from-library" })).statusCode).toBe(404);
      expect(seen.some((r) => r.op === "automation_save")).toBe(false);
      vi.setSystemTime(Date.now() + TTL_MS);
      fakeBridge({ library_results: BOARD, ...saves });
      expect((await get("/api/backtest/library")).json().results).toEqual([]); // the page: the old read
    } finally {
      vi.useRealTimers();
    }
  });
});

describe("the review of candidates our data does not cover", () => {
  const UNCOVERED = {
    ok: true,
    candidates: [
      {
        batch: "2612080306",
        candidate: "c15",
        task: 811,
        failure: "open",
        state: "not_covered",
        title: "Weekly straddle",
        symbol: "ZZZ",
        window: ["2025-12-08", "2026-12-07"],
        needs: [{ field: "chain", expiry: "all", cadence: "1m", why: null, nearest: null, monthly: null, fixes: [{ kind: "none_known" }] }],
      },
    ],
    errors: [{ batch: "2612070101", error: "the backtest package could not be asked (is it installed?)" }],
  } as BridgeResult;

  it("passes the orchestrator's answer on and asks nothing else", async () => {
    fakeBridge({ library_uncovered: UNCOVERED });
    const res = await get("/api/backtest/library/uncovered");
    expect(res.statusCode).toBe(200);
    const body = res.json();
    expect(body.candidates).toEqual((UNCOVERED as Record<string, unknown>)["candidates"]);
    expect(body.errors).toEqual((UNCOVERED as Record<string, unknown>)["errors"]);
    expect(seen.map((r) => r.op)).toEqual(["library_uncovered"]);
  });

  it("is kept, so a second visit starts no second read", async () => {
    fakeBridge({ library_uncovered: UNCOVERED });
    await get("/api/backtest/library/uncovered");
    await get("/api/backtest/library/uncovered");
    expect(seen).toHaveLength(1);
  });

  it("passes a failure on with its code", async () => {
    fakeBridge({ library_uncovered: { ok: false, code: "unavailable", error: "the orchestrator could not be asked" } });
    expect((await get("/api/backtest/library/uncovered")).statusCode).toBeGreaterThanOrEqual(500);
  });

  it("registers no write: there is nothing to post to from the review", async () => {
    fakeBridge({ library_uncovered: UNCOVERED });
    for (const url of ["/api/backtest/library/uncovered", "/api/backtest/library/requeue", "/api/backtest/library/fetch"]) {
      expect((await post(url, {})).statusCode).toBe(404);
    }
    expect(seen).toEqual([]);
  });
});
