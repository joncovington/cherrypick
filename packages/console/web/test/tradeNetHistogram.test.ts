import { describe, expect, it } from "vitest";
import { binTradeNets } from "../src/components/performance/TradeNetHistogram";

describe("binTradeNets", () => {
  it("starts an all-winner arm's axis at $0 (#1722)", () => {
    expect(binTradeNets([37.03, 60, 150])[0]!.lo).toBe(0);
  });

  it("ends an all-loser arm's axis at $0, binned over the range up to it", () => {
    const bins = binTradeNets([-37.03, -60, -150]);
    expect(bins[bins.length - 1]!.hi).toBe(0);
    // The width is chosen over -150..0 (50), not over the trades alone (-150..-37.03, which gives 20).
    expect(bins.map((b) => [b.lo, b.hi, b.n])).toEqual([
      [-150, -100, 1],
      [-100, -50, 1],
      [-50, 0, 1],
    ]);
  });

  it("keeps a trade of exactly $0 beside the losers, and an arm of only $0 trades", () => {
    const bins = binTradeNets([-40, -10, 0]);
    expect(bins.reduce((n, b) => n + b.n, 0)).toBe(3);
    expect(binTradeNets([0, 0]).reduce((n, b) => n + b.n, 0)).toBe(2);
  });

  it("keeps a tight cluster far from zero within 24 bins", () => {
    const bins = binTradeNets([1000, 1003, 1005, 1010]);
    expect(bins.length).toBeLessThanOrEqual(24);
    expect(bins[0]!.lo).toBe(0);
    expect(bins.reduce((n, b) => n + b.n, 0)).toBe(4);
  });

  it("bins a mixed-sign arm as before", () => {
    expect(binTradeNets([-45, -10, 5, 30, 80, 120]).map((b) => [b.lo, b.hi, b.n])).toEqual([
      [-50, 0, 2],
      [0, 50, 2],
      [50, 100, 1],
      [100, 150, 1],
    ]);
  });
});
