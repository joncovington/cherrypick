import { describe, it, expect } from "vitest";
import { normalizeMaeNet } from "../src/services/metricsBridge.js";

describe("the mae-net bridge (#1740)", () => {
  it("carries whether the module's arms hold the same lots, false when core does not say", () => {
    expect(normalizeMaeNet({ ok: true, arms_share_lots: true }).armsShareLots).toBe(true);
    expect(normalizeMaeNet({ ok: true }).armsShareLots).toBe(false);
  });

  it("reads core's pairs, quarters and per-arm quarters as before", () => {
    const out = normalizeMaeNet({ ok: true, pairs: [{ id: "a", tag: "x", mae: -1, net: 2 }], unmatched: 3, by_tag: { x: null } });
    expect(out).toEqual({
      ok: true,
      pairs: [{ id: "a", tag: "x", mae: -1, net: 2 }],
      unmatched: 3,
      quartiles: null,
      byTag: { x: null },
      armsShareLots: false,
      error: null,
    });
  });
});
