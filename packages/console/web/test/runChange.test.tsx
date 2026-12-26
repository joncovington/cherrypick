import { describe, it, expect } from "vitest";
import { renderToString } from "react-dom/server";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import type { BuilderRunCard } from "@console/shared";
import { changeLine, RunCardView } from "../src/pages/Builder/BuilderRunCard";
import { changeParts } from "../src/pages/Builder/runChange";

type Obj = Record<string, unknown>;
const leg = (name: string, action: string, side: string, strike: Obj, more: Obj = {}): Obj => ({
  name,
  action,
  qty: 1,
  side,
  strike,
  ...more,
});

/** A made-up four-leg structure, so nothing here is a saved automation. */
const L1 = leg("L1", "STO", "put", { rule: "delta", target: 0.2 });
const L2 = leg("L2", "BTO", "put", { rule: "same_as", leg: "L1" });
const L3 = leg("L3", "STO", "call", { rule: "spot", points: 5, match: "nearest" });
const L4 = leg("L4", "BTO", "call", { rule: "from_leg", leg: "L3", points: 10 });
const LEGS = [L1, L2, L3, L4];
const legs = (after: unknown, before: unknown = LEGS) => ({ key: "legs", before, after });
const swap = (i: number, next: Obj) => LEGS.map((l, j) => (j === i ? next : l));

describe("a run's change in words", () => {
  it("names the one leg and strike rule that moved, on one line", () => {
    const moved = swap(1, { ...L2, strike: { rule: "from_leg", leg: "L1", points: 0, match: "nearest" } });
    expect(changeLine([legs(moved)], true)).toBe("L2 strike: same as L1 → 0 points from L1 (nearest)");
  });

  it("names an added leg, a removed one, and a leg's own fields", () => {
    expect(changeParts(legs(LEGS.slice(0, 3)))).toEqual(["L4 removed: Long Call, 10 points from L3"]);
    expect(changeParts(legs(LEGS, LEGS.slice(0, 3)))).toEqual(["L4 added: Long Call, 10 points from L3"]);
    expect(changeParts(legs(swap(0, { ...L1, qty: 2, expiry: "far" })))).toEqual(["L1 quantity: 1 → 2", "L1 expiry: near → far"]);
    expect(changeParts(legs(swap(0, { ...L1, action: "BTO", side: "call" })))).toEqual(["L1: Short Put → Long Call"]);
  });

  it("reads both spellings of a leg as the same leg", () => {
    const { action: _a, qty: _q, side: _s, ...rest } = L1;
    expect(changeParts(legs(swap(0, { ...rest, side: -1, right: "P" })))).toEqual(["legs: same trade, written differently"]);
    expect(changeParts(legs([L2, L1, L3, L4]))).toEqual(["legs: reordered"]);
  });

  it("counts what a row has no room for, and the card still names each", () => {
    const all = LEGS.map((l) => ({ ...l, qty: 3 }));
    expect(changeLine([legs(all)], true)).toBe("4 legs changed");
    expect(changeParts(legs(all))).toHaveLength(4);
  });

  it("names what moved in a filter, a list of names and a list inside an entry of a list", () => {
    const rsi = { gate: "rsi", n: 14, max: 70 };
    const vix = { gate: "vix_level", max: 25 };
    expect(changeLine([{ key: "gates", before: [rsi], after: [{ ...rsi, max: 60 }, vix] }], true)).toBe(
      "gates: rsi max 70 → 60; vix level added (max 25)",
    );
    expect(changeLine([{ key: "gates", before: [rsi], after: null }], true)).toBe("gates: rsi removed (n 14, max 70)");
    expect(changeLine([{ key: "skip_events.labels", before: ["FOMC"], after: ["CPI"] }], true)).toBe(
      "skip_events.labels: CPI added, FOMC removed",
    );
    expect(changeLine([{ key: "x.days", before: [1, 2], after: [1, 3] }], true)).toBe("x.days 1, 2 → 1, 3");
    const adj = (l: Obj[]) => [{ name: "defend", when: { pct: 2 }, legs: l }];
    expect(changeParts({ key: "adjustments", before: adj([L1]), after: adj([{ ...L1, qty: 2 }]) })).toEqual([
      "adjustments: defend L1 quantity: 1 → 2",
    ]);
  });

  it("pairs what did not change first, so of two filters of one kind the right one is named", () => {
    const call = { gate: "gex_max_otm", side: "call", max: 0.5 };
    const put = { gate: "gex_max_otm", side: "put", max: 0.5 };
    const gates = (before: unknown[], after: unknown[]) => changeParts({ key: "gates", before, after });
    expect(gates([call, put], [put])).toEqual(["gates: gex max otm removed (side call, max 0.5)"]);
    expect(gates([put], [call, put])).toEqual(["gates: gex max otm added (side call, max 0.5)"]);
    expect(gates([call, put], [put, call])).toEqual(["gates: reordered"]);
    expect(gates([call, put], [call, { ...put, max: 1 }])).toEqual(["gates: gex max otm 2 max 0.5 → 1"]);
    const filter = (n: number) => ({ a: { name: "rsi", n }, above: 50 });
    const when = (before: unknown[], after: unknown[]) => changeParts({ key: "only_when", before, after });
    expect(when([filter(5), filter(14)], [filter(14)])).toEqual(["only_when: entry 1 removed (a name rsi, n 5, above 50)"]);
  });

  it("counts one leg once, whatever it is called and however much of it moved", () => {
    const old = (name: string, more: Obj = {}) => ({ name, right: "P", side: -1, strike: { rule: "spot", points: -5 }, ...more });
    const moved = old("short_put", { side: -2, expiry: "far", strike: { rule: "spot", points: -10 } });
    const c = legs([moved, old("long_put", { side: 1 })], [old("short_put"), old("long_put", { side: 1 })]);
    expect(changeLine([c], true)).toBe("1 leg changed");
    expect(changeParts(c)).toHaveLength(3);
  });

  it("gives an added or removed leg its contracts and its far expiry", () => {
    const far = { name: "L5", right: "C", side: 2, expiry: "far", strike: { rule: "spot", points: 20 } };
    expect(changeParts(legs([...LEGS, far]))).toEqual(["L5 added: Long Call ×2, far expiry, 20 points from the price"]);
    expect(changeParts(legs(LEGS, [...LEGS, far]))).toEqual(["L5 removed: Long Call ×2, far expiry, 20 points from the price"]);
  });

  it("leaves a plain value as it was", () => {
    expect(changeLine([{ key: "far_expiry.tolerance", before: null, after: 1 }], true)).toBe("far_expiry.tolerance none → 1");
  });

  it("never prints a bracket from a stored value, whatever the shape", () => {
    const shapes: unknown[] = [
      null,
      1,
      "a",
      [],
      [1],
      ["a"],
      [{}],
      [{ a: [{ b: [1, { c: null }] }] }],
      [[1], [2]],
      { a: { b: [] } },
      LEGS,
      [null],
      [{ strike: null }],
    ];
    for (const key of ["legs", "gates", "x.y"])
      for (const before of shapes)
        for (const after of shapes) {
          const said = [changeLine([{ key, before, after }], true), ...changeParts({ key, before, after })].join("\n");
          expect(said).not.toMatch(/[{}[\]]|undefined|NaN/);
          expect(said.trim()).not.toBe("");
        }
  });
});

const CARD = (changes: BuilderRunCard["changes"]): BuilderRunCard => ({
  run: "builder-mine-2611161730",
  automation: "mine",
  symbol: "SPX",
  source: "recorded-0dte",
  store: "gex/history.db",
  cadence: "stored minutes",
  sessions: ["2026-10-13", "2026-11-13"],
  session_count: 23,
  still_open: 0,
  generated_at: null,
  licensed: false,
  tiles: { net: 10, net_mid: 12, gross: 40, trades: 4, sessions: 23, per_trade: 2.5, win_rate: 0.5, max_dd: -130, net_over_dd: 0.08 },
  curve: [],
  years: [],
  skips: [],
  previous: "builder-mine-2611151730",
  changes,
  trades: [],
});

describe("the run card's change list", () => {
  it("names each change and keeps the stored values behind a disclosure", () => {
    const moved = swap(1, { ...L2, strike: { rule: "from_leg", leg: "L1", points: 0 } });
    const card = CARD([legs(moved), { key: "exit.stop", before: 1.5, after: 2 }]);
    const out = renderToString(
      <QueryClientProvider client={new QueryClient()}>
        <RunCardView card={card} />
      </QueryClientProvider>,
    ).replace(/<!--\s*-->/g, "");
    expect(out).toContain("L2 strike: same as L1 → 0 points from L1");
    expect(out).toContain("exit.stop: 1.5 → 2");
    const [open, behind] = out.split('<details class="builder-run-stored"');
    expect(open).not.toContain("same_as");
    expect(behind).toContain("same_as");
  });
});
