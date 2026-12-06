import { describe, it, expect } from "vitest";
import { floorSentence, twinsOf } from "../src/pages/Flies/ForestCard";

type Curve = Parameters<typeof floorSentence>[0];
type Arms = Parameters<typeof twinsOf>[0];

function curve(pnl: number[]): Curve {
  return {
    empty: false,
    positions: 1,
    prices: pnl.map((_, i) => 7700 + i),
    pnl,
    structures: [],
    centers: [],
    wing: 5,
    floor: {
      worst: Math.min(...pnl),
      worstAt: 7700,
      worstTail: "above",
      floorHolds: false,
      locked: false,
      band: null,
      bandOpen: { below: false, above: false },
      bands: [],
      bandsOpen: { below: false, above: false },
      unboundedBelow: false,
    },
  } as unknown as Curve;
}

describe("the forest's identical curves", () => {
  it("names an arm the config no longer holds as the twin, never the base, whatever the name order", () => {
    const same = curve([-10, 50, -10]);
    // "advised:…" and "a-old" sort before "control"; the history flag, not the name, decides.
    const arms: Arms = [
      { arm: "a-old", curve: same, history: true },
      { arm: "advised:x", curve: same, history: true },
      { arm: "control", curve: same, history: false },
    ];
    expect(twinsOf(arms)).toEqual(
      new Map([
        ["a-old", "control"],
        ["advised:x", "control"],
      ]),
    );
  });

  it("names the first in order as the base where the config cannot say", () => {
    const same = curve([1, 2]);
    const arms: Arms = [
      { arm: "advised:x", curve: same, history: false },
      { arm: "control", curve: same, history: false },
    ];
    expect(twinsOf(arms)).toEqual(new Map([["control", "advised:x"]]));
  });

  it("names no twin for curves that differ", () => {
    const arms: Arms = [
      { arm: "control", curve: curve([1, 2]), history: false },
      { arm: "old", curve: curve([1, 3]), history: true },
    ];
    expect(twinsOf(arms).size).toBe(0);
  });
});
