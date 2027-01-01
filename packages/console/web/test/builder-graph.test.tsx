import { describe, it, expect } from "vitest";
import { renderToString } from "react-dom/server";
import type { BuilderPayoff } from "@console/shared";
import { PayGraph } from "../src/pages/Builder/PayGraph";
import type { Payoff } from "../src/pages/Builder/BuilderForm";
import { WhatItDoes } from "../src/pages/Builder/WhatItDoes";

const html = (el: React.ReactElement) => renderToString(el).replace(/<!--\s*-->/g, "");

/** A made-up iron condor, in whole dollars for one contract. */
const PLACED: BuilderPayoff = {
  name: "x",
  symbol: "INDX",
  state: "placed",
  source: { kind: "live", at: "2030-01-02T10:02" },
  spot: 2471,
  expiry: "2030-01-09",
  legs: [
    { name: "a", right: "P", side: -1, strike: 2420, offset: -10 },
    { name: "b", right: "P", side: 1, strike: 2395, offset: -15 },
    { name: "c", right: "C", side: -1, strike: 2525, offset: 11 },
    { name: "d", right: "C", side: 1, strike: 2550, offset: 16 },
  ],
  curve: [
    [2371, -1940],
    [2395, -1940],
    [2420, 560],
    [2525, 560],
    [2550, -1940],
    [2574, -1940],
  ],
  max_profit: 560,
  max_loss: 1940,
};
const SKETCH: BuilderPayoff = {
  name: "x",
  symbol: "INDX",
  state: "not_placed",
  live: "no fresh INDX price",
  recorded: "no session held",
  sketch: {
    ...({} as NonNullable<BuilderPayoff["sketch"]>),
    curve: [
      [-2, -1],
      [-1, 1],
      [1, 1],
      [2, -1],
    ],
    legs: [
      { name: "a", right: "P", side: -1, at: -1, label: "0.16 delta" },
      { name: "b", right: "P", side: 1, at: -2, label: "25 below" },
    ] as never,
  },
};
const of = (p: BuilderPayoff, more: Partial<Payoff> = {}): Payoff => ({ empty: false, data: p, stale: false, last: p, ...more });

describe("the builder's one graph", () => {
  it("draws the money over the strikes, marks each leg and the price, and says it all in words", () => {
    const out = html(<PayGraph p={PLACED} />);
    expect(out.match(/class="bld-leg is-sold"/g)).toHaveLength(2);
    expect(out.match(/class="bld-leg"/g)).toHaveLength(2);
    for (const k of ["2395", "2420", "2525", "2550"]) expect(out).toContain(`>${k}</span>`);
    expect(out).toContain("price now, 2,471");
    expect(out).toContain("sold at 2420 and 2525 and bought at 2395 and 2550");
    expect(html(<PayGraph p={{ ...PLACED, source: { kind: "recorded", at: "2030-01-02T10:02" } }} />)).toContain("price then, 2,471");
  });

  it("draws the rule's shape, with no money, when there is nothing to price it on", () => {
    const out = html(<PayGraph p={SKETCH} />);
    expect(out).toContain("without money");
    expect(out).toContain("25 below");
    expect(out).not.toContain("$");
  });

  it("marks a strike both sold and bought there as both, and draws nothing from a single point", () => {
    const fly = { ...PLACED, legs: PLACED.legs!.map((g) => ({ ...g, strike: 2420 })) };
    expect(html(<PayGraph p={fly} />).match(/class="bld-leg[^"]*"/g)).toEqual(['class="bld-leg is-both"']);
    const calendar = { ...PLACED, legs: PLACED.legs!.slice(0, 2).map((g) => ({ ...g, strike: 2420 })) };
    const out = html(<PayGraph p={calendar} />);
    expect(out).toContain("sold at 2420 and bought at 2420");
    for (const key of ["sold", "bought"]) expect(out).toMatch(new RegExp(`is-${key}[^>]*>(</i>)?${key}<`));
    expect(html(<PayGraph p={{ ...SKETCH, sketch: undefined }} />)).toBe("");
  });
});

describe("what it will do", () => {
  const card = (payoff: Payoff) => html(<WhatItDoes said={null} payoff={payoff} />);

  it("gives the most and the worst for one contract with their signs, and where the prices are from", () => {
    const out = card(of(PLACED));
    expect(out).toMatch(/\+\$560\.00[\s\S]*at most[\s\S]*per contract before costs/);
    expect(out).toMatch(/-\$1,940\.00[\s\S]*at worst/);
    expect(out).toContain(">live prices<");
  });

  it("says no limit, never a figure, for a side without one", () => {
    expect(card(of({ ...PLACED, max_loss: null }))).toMatch(/no limit[\s\S]*at worst/);
  });

  it("shows no money without prices", () => {
    const out = card(of(SKETCH));
    expect(out).toContain("no prices to place it on now");
    expect(out).toContain("so this is its shape without money");
    expect(out).toContain(">no prices<");
    expect(out).not.toContain("$");
  });

  it("promises no shape where there is none", () => {
    const out = card(of({ ...SKETCH, sketch: undefined, error: "timed out" }));
    expect(out).toContain("The example could not be read.");
    expect(out).not.toContain("its shape");
  });

  it("waits for a leg, and dims an answer to an earlier edit", () => {
    expect(card({ empty: true, data: null, stale: false, last: null })).toContain("Add a leg");
    expect(card({ empty: false, data: null, stale: true, last: PLACED })).toContain("is-stale");
  });
});
