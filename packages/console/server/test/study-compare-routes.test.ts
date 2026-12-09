import { afterAll, afterEach, beforeAll, describe, expect, it } from "vitest";
import Fastify, { type FastifyInstance } from "fastify";
import { registerBacktestRoutes } from "../src/routes/backtest.js";
import { setBridgeCaller, type BridgeResult } from "../src/services/configBridge.js";
import { invalidateFeatures } from "../src/services/featuresBridge.js";
import { resetStudyCompareCache, setStudyCompareCaller, type StudyCompareRequest } from "../src/services/studyCompareBridge.js";
import type { SpawnedJson } from "../src/services/moduleCli.js";

/**
 * Compare › studies' read fails closed: every figure in it is from licensed results, so while the
 * results gate is not read as open the route answers the unknown-API 404 before anything spawns.
 * Each slug, the count and the fill are checked before a spawn too. Every figure here is invented.
 */

function features(extra: Record<string, boolean> | null): BridgeResult {
  if (extra === null) return { ok: false, code: "unavailable", error: "config bridge unavailable" } as BridgeResult;
  return { ok: true, capabilities: {}, modules: {}, services: {}, features: { advisor: true, ...extra } } as unknown as BridgeResult;
}

const COMPARE = {
  ok: true,
  fill: "model",
  columns: [{ key: "c0", from: "2020-01-02", through: "2022-05-13", judged: ["item7"], reported: [], whole: false }],
  studies: [
    {
      study: "item7",
      id: 7,
      title: "a put spread",
      hypothesis: "it pays",
      status: "rejected",
      outcome: "failed",
      provisional: false,
      holdout_seen: false,
      stale: true,
      comparable: true,
      verdict_fill: "model",
      fills: ["model", "mid"],
      windows: [{ key: "judged", from: "2020-01-02", through: "2022-05-13", judged: true, part: 0 }],
      arms: [
        {
          arm: "hold",
          verdict: "fail",
          why: "the design part failed on delta",
          cells: [
            {
              column: "c0",
              kind: "verdict",
              verdict: "fail",
              n: 300,
              capital_t: 1.2,
              delta_t: 0.4,
              bars: { capital: { verdict: "fail" } },
              mean_net: 12.5,
              rows: 300,
              first: "2020-01-02",
              last: "2022-05-13",
            },
            { column: "c1", kind: "reading", verdict: "pass", n: 10, bars: {} },
            { column: "c2", kind: "empty", words: "not replayed here" },
            { column: "c3", kind: "guess" },
          ],
        },
      ],
    },
    { study: "item8", comparable: false, why: "no rows file" },
  ],
  definitions: [{ term: "Capital bar", text: "beats bills" }],
};

let spawned: StudyCompareRequest[] = [];
function stub(reply: (req: StudyCompareRequest) => SpawnedJson) {
  setStudyCompareCaller(async (req) => {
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
  setStudyCompareCaller();
  invalidateFeatures();
  resetStudyCompareCache();
  spawned = [];
});

describe("study compare route", () => {
  for (const [name, f] of [
    ["features failed", features(null)],
    ["the key is absent", features({})],
    ["the feature is false", features({ backtest_results: false })],
  ] as const) {
    it(`answers the unknown-API 404 and spawns nothing when ${name}`, async () => {
      setBridgeCaller(() => f);
      stub(() => ({ ok: true, json: COMPARE, error: null }));
      for (const url of ["/api/compare/studies", "/api/compare/studies?s=item7&fill=mid"]) {
        const a = await app.inject({ method: "GET", url });
        expect(a.statusCode).toBe(404);
        expect(a.json()).toEqual({ error: "not found" });
      }
      expect(spawned).toHaveLength(0);
    });
  }

  it("refuses a bad slug, too many picks, a repeat or a bad fill with a 400 and spawns nothing", async () => {
    setBridgeCaller(() => features({ backtest_results: true }));
    stub(() => ({ ok: true, json: COMPARE, error: null }));
    for (const url of [
      "/api/compare/studies?s=Item7",
      "/api/compare/studies?s=item7,..%2Fx",
      "/api/compare/studies?s=item7%20--fill",
      "/api/compare/studies?s=a1,a2,a3,a4,a5,a6,a7",
      "/api/compare/studies?s=item7,item7",
      "/api/compare/studies?s=item7&fill=bid",
    ]) {
      expect((await app.inject({ method: "GET", url })).statusCode).toBe(400);
    }
    expect(spawned).toHaveLength(0);
  });

  it("passes the picks and fill through and renames the reply, a reading never carrying a word", async () => {
    setBridgeCaller(() => features({ backtest_results: true }));
    stub(() => ({ ok: true, json: COMPARE, error: null }));
    const a = await app.inject({ method: "GET", url: "/api/compare/studies?s=item7,item8&fill=mid" });
    expect(a.statusCode).toBe(200);
    expect(spawned).toEqual([{ studies: ["item7", "item8"], fill: "mid" }]);
    const d = a.json().data;
    const seven = d.studies[0];
    expect(seven).toMatchObject({ study: "item7", holdoutSeen: false, stale: true, verdictFill: "model" });
    const cells = seven.arms[0].cells;
    expect(cells.map((c: { kind: string }) => c.kind)).toEqual(["verdict", "reading", "empty"]);
    expect(cells[0]).toMatchObject({ verdict: "fail", capitalT: 1.2, meanNet: 12.5 });
    expect(cells[1].verdict).toBeNull();
    expect(cells[2]).toMatchObject({ words: "not replayed here", bars: {} });
    expect(d.studies[1]).toMatchObject({ study: "item8", comparable: false, why: "no rows file" });
  });

  it("renames the detail block and the facts, and no detail entry carries a verdict", async () => {
    setBridgeCaller(() => features({ backtest_results: true }));
    const detail = {
      cumulative: [
        {
          study: "item7",
          arm: "hold",
          points: [["2020-01-02", 1250], ["bad"]],
          judged: [{ from: "2020-01-02", through: "2022-05-13" }],
          verdict: "pass",
        },
      ],
      pairs: [
        {
          kind: "within",
          a: { study: "item7", arm: "stop1" },
          b: { study: "item7", arm: "hold" },
          cells: [{ column: "c0", sessions: 40, mean_diff: 2.5, t: 1.1, verdict: "pass" }],
        },
      ],
      bands: {
        bands: [
          { name: "low", top: 18 },
          { name: "crisis", top: null },
        ],
        arms: [{ study: "item7", arm: "hold", groups: [{ band: "low", n: 3, mean_net: 4.5 }] }],
      },
      filters: [
        {
          child: "item8",
          parent: "item7",
          words: "prior close above 18",
          arms: [
            {
              arm: "hold",
              kept: { n: 5, mean_net: 3 },
              set_aside: { n: 6, mean_net: 1 },
              no_prior: { n: 1 },
              diff: 2,
              t: 0.7,
              verdict: "pass",
            },
          ],
        },
      ],
      years: { years: [2020], arms: [{ study: "item7", arm: "hold", cells: [{ year: 2020, n: 4, mean_net: 2.25 }] }] },
      whole: [
        {
          study: "item7",
          arm: "hold",
          trades: 300,
          per_year: 150,
          year_net: 450,
          drawdown_p99_year: -900,
          worst: -120,
          source: "record",
          verdict: "fail",
        },
      ],
    };
    const facts = [{ key: "passed", count: 0, of: 4, words: "arms passed", rule: "recorded passes" }, { key: "bad" }];
    stub(() => ({
      ok: true,
      json: { ...COMPARE, detail, facts, studies: [{ ...COMPARE.studies[0], cut_before: "2021-01-01" }] },
      error: null,
    }));
    const d = (await app.inject({ method: "GET", url: "/api/compare/studies?s=item7&fill=model" })).json().data;
    expect(d.facts).toEqual([{ key: "passed", count: 0, of: 4, words: "arms passed", rule: "recorded passes" }]);
    expect(d.studies[0].cutBefore).toBe("2021-01-01");
    expect(d.detail.cumulative[0].points).toEqual([["2020-01-02", 1250]]);
    expect(d.detail.pairs[0].cells[0]).toEqual({ column: "c0", sessions: 40, meanDiff: 2.5, t: 1.1, words: null });
    expect(d.detail.bands.bands[1]).toEqual({ name: "crisis", top: null });
    expect(d.detail.filters[0].arms[0]).toEqual({
      arm: "hold",
      kept: { n: 5, meanNet: 3 },
      setAside: { n: 6, meanNet: 1 },
      noPrior: 1,
      diff: 2,
      t: 0.7,
    });
    expect(d.detail.whole[0]).toMatchObject({ perYear: 150, yearNet: 450, drawdownP99Year: -900, source: "record" });
    expect(JSON.stringify(d.detail)).not.toMatch(/verdict/);
  });

  it("carries an observation, a via on a reading only, a column's observed and a fact with no count", async () => {
    setBridgeCaller(() => features({ backtest_results: true }));
    const reading = (column: string, extra: Record<string, unknown> = {}) => ({ column, kind: "reading", n: 4, bars: {}, ...extra });
    const obs = {
      study: "item9300",
      status: "observation",
      comparable: true,
      fills: ["model"],
      windows: [],
      observation: { replays: { r_hold: { study: "item7", arm: "hold" }, bad: { study: 7 } }, already_read: "item7's sessions" },
      arms: [
        {
          arm: "own",
          verdict: "pass",
          cells: [
            { column: "c0", kind: "verdict", verdict: "pass", n: 3, bars: {} },
            reading("c1", { via: "item9300" }),
            { column: "c2", kind: "empty", words: "not replayed here", via: "item9300" },
          ],
        },
      ],
    };
    const host = {
      ...COMPARE.studies[0],
      arms: [{ arm: "hold", verdict: "fail", cells: [reading("c0", { via: "item9300" })] }],
    };
    const facts = [
      { key: "passed", count: null, of: null, words: "no recorded verdict", rule: "recorded passes" },
      { key: "cleared", count: 2, of: 3, words: "readings clear", rule: "every bar" },
      { key: "half", count: 1, of: null, words: "x", rule: "y" },
    ];
    const columns = [{ ...COMPARE.columns[0], observed: ["item9300", 4] }];
    stub(() => ({
      ok: true,
      json: { ...COMPARE, columns, facts, studies: [host, obs, { study: "item9301", observation: "x" }] },
      error: null,
    }));
    const d = (await app.inject({ method: "GET", url: "/api/compare/studies?s=item7,item9300,item9301&fill=model" })).json().data;
    expect(d.columns[0].observed).toEqual(["item9300"]);
    expect(d.studies[0].observation).toBeNull();
    expect(d.studies[0].arms[0].cells[0]).toMatchObject({ kind: "reading", via: "item9300" });
    expect(d.studies[1].observation).toEqual({ replays: { r_hold: { study: "item7", arm: "hold" } }, alreadyRead: "item7's sessions" });
    expect(d.studies[2].observation).toBeNull();
    const cells = d.studies[1].arms[0].cells;
    // An observation's cell is never a verdict, whatever the reply says; an arm of one carries no verdict word.
    expect(cells[0]).toMatchObject({ kind: "reading", verdict: null, via: null });
    expect(d.studies[1].arms[0].verdict).toBeNull();
    expect(cells[1].via).toBe("item9300");
    expect(cells[2]).toMatchObject({ kind: "empty", via: null });
    expect(d.facts).toEqual([
      { key: "passed", count: null, of: null, words: "no recorded verdict", rule: "recorded passes" },
      { key: "cleared", count: 2, of: 3, words: "readings clear", rule: "every bar" },
    ]);
  });

  it("lists every study with no picks, and memoises per argument", async () => {
    setBridgeCaller(() => features({ backtest_results: true }));
    stub(() => ({ ok: true, json: { ok: true, studies: [{ study: "item7", comparable: false, why: "no rows file" }] }, error: null }));
    const a = await app.inject({ method: "GET", url: "/api/compare/studies" });
    await app.inject({ method: "GET", url: "/api/compare/studies" });
    expect(a.json().data.studies[0].why).toBe("no rows file");
    expect(spawned).toEqual([{ studies: [], fill: "model" }]);
  });

  it("passes the orchestrator's refusal on as an error", async () => {
    setBridgeCaller(() => features({ backtest_results: true }));
    stub(() => ({ ok: true, json: { ok: false, error: "no register row for study item9" }, error: null }));
    const a = await app.inject({ method: "GET", url: "/api/compare/studies?s=item9" });
    expect(a.json()).toEqual({ ok: false, data: null, error: "no register row for study item9" });
  });
});
