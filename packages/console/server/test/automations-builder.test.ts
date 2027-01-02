import { afterEach, describe, expect, it } from "vitest";
import { readAutomationsBuilder, setAutomationsBuilderCaller, shapeBuilder } from "../src/services/automationsBuilderBridge.js";

const ROW = {
  name: "mine",
  group: null,
  symbol: "SPX",
  enabled: true,
  note: "a new automation",
  start: "2026-11-18",
  register: null,
  summary: "structure, entry, gates, exit, size not backtested",
  blocks: [
    { block: "entry", state: "not_backtested", keys: { entry: { kind: "time", at: "10:30" } } },
    { block: "exit", state: "odd", keys: {} },
  ],
  forward: { measure: "session_sum", field: "net_pnl", min_obs: 30 },
  suggestion: {
    blocks: ["entry", "exit"],
    window: ["2025-11-13", "2026-11-13"],
    possible: false,
    needs: [
      {
        field: "chain",
        expiry: "0dte",
        cadence: "1m",
        covered: false,
        source: null,
        nearest: { source: "recorded-0dte", first: "2026-10-13", last: "2026-11-13", why: "starts 2026-10-13" },
      },
    ],
  },
};
const CLI = {
  ok: true,
  date: "2026-11-16",
  automations: [ROW, { name: "iron-condor-1345", symbol: "SPX", register: { item: 75, verdict: "passed" }, blocks: [], suggestion: null }],
};

afterEach(() => setAutomationsBuilderCaller());

describe("the automation builder read", () => {
  it("shapes each automation, its blocks, labels and suggestion", () => {
    const [mine, condor] = shapeBuilder(CLI);
    expect(mine!.start).toBe("2026-11-18");
    expect(mine!.blocks.map((b) => b.state)).toEqual(["not_backtested", "not_backtested"]); // an unknown label is not a pass
    expect(mine!.blocks[0]!.keys).toEqual({ entry: { kind: "time", at: "10:30" } });
    expect(mine!.suggestion!.needs[0]!.nearest!.first).toBe("2026-10-13");
    expect(mine!.suggestion!.possible).toBe(false);
    // Fail closed: a suggestion or need that does not say it is our own reads as licensed.
    expect(mine!.suggestion!.licensed).toBe(true);
    expect(mine!.suggestion!.needs[0]!.licensed).toBe(true);
    const own = shapeBuilder({
      automations: [
        { ...ROW, suggestion: { ...ROW.suggestion, licensed: false, needs: [{ ...ROW.suggestion.needs[0], licensed: false }] } },
      ],
    });
    expect(own[0]!.suggestion!.licensed).toBe(false);
    expect(own[0]!.suggestion!.needs[0]!.licensed).toBe(false);
    expect(condor!.register).toEqual({ item: 75, verdict: "passed" });
    expect(condor!.suggestion).toBeNull();
    expect(condor!.forward).toBeNull();
    expect(shapeBuilder(null)).toEqual([]);
  });

  it("keeps what it trades and the strategy its legs are, plain settings only", () => {
    const strategy = { strategy: "iron_condor", settings: { target: 0.16, direction: "short", odd: { a: 1 } }, exact: "yes" };
    const [got] = shapeBuilder({ automations: [{ ...ROW, structure: "Iron condor", strategy }] });
    expect(got!.structure).toBe("Iron condor");
    expect(got!.strategy).toEqual({ strategy: "iron_condor", settings: { target: 0.16, direction: "short" }, exact: false });
    const [older] = shapeBuilder(CLI);
    expect([older!.structure, older!.strategy]).toEqual([null, null]);
  });

  it("keeps the state the module gives it, and none it does not know", () => {
    const state = (v: unknown) => shapeBuilder({ automations: [{ ...ROW, state: v }] })[0]!.state;
    expect([state("off_group"), state("retired"), state("asleep"), state(undefined)]).toEqual(["off_group", "retired", null, null]);
  });

  it("keeps the windows a run may take and each need's reason, end and monthly alternative", () => {
    const window = { key: "vendor-mid-spx-to36:2025-12-02:2026-11-16", start: "2025-12-02", end: "2026-11-16", source: "vendor-mid-spx-to36",
      licensed: true, density: 0.99, thin: false, holds: "SPX every expiry 29-36 days out" }; // prettier-ignore
    const need = { ...ROW.suggestion.needs[0], covered: true, through: "2026-11-13", why: "past 28 days out",
      monthly: { source: "vendor-mid-spx", first: "2020-01-02", through: "2026-11-13" } }; // prettier-ignore
    const [got] = shapeBuilder({ automations: [{ ...ROW, suggestion: { ...ROW.suggestion, needs: [need],
      windows: [window, { key: "no-dates" }, { ...window, licensed: undefined, density: "x" }] } }] }); // prettier-ignore
    const s = got!.suggestion!;
    expect(s.windows).toEqual([window, { ...window, licensed: true, density: null }]); // one without its dates is left out
    expect(s.needs[0]).toMatchObject({ through: "2026-11-13", why: "past 28 days out", monthly: need.monthly });
    expect(shapeBuilder(CLI)[0]!.suggestion!.windows).toEqual([]); // an older module offers none
  });

  it("reads through the package and reports why it could not", async () => {
    setAutomationsBuilderCaller(() => ({ ok: true, json: CLI, error: null }));
    const got = await readAutomationsBuilder(1);
    expect(got.date).toBe("2026-11-16");
    expect(got.automations).toHaveLength(2);
    setAutomationsBuilderCaller(() => ({ ok: false, json: null, error: "not installed" }));
    expect(await readAutomationsBuilder(2)).toEqual({ date: null, automations: [], error: "not installed" });
  });
});
