import { describe, it, expect, afterEach } from "vitest";
import {
  ledgerModuleNormalize,
  readExcursions,
  resetExcursionsCache,
  setExcursionsCaller,
} from "../src/services/excursionsBridge.js";

/**
 * MAE/MFE per closed position, via each module's own `excursions` verb. Position shape genuinely
 * differs per module (curve/calendars/pmcc tag by `book`, earnings by `strategy`; earnings has no
 * per-position `n`) -- what these tests pin is that both normalise into the SAME shape
 * `ExcursionsCard.tsx` reads, and that a module with no Python excursions support (meic/flies/bwb)
 * reports unavailable rather than an empty result that would read as "no positions ever moved."
 */

afterEach(() => {
  setExcursionsCaller();
  resetExcursionsCache();
});

describe("the excursions bridge", () => {
  it("normalises a ledger-module's book-tagged positions", async () => {
    setExcursionsCaller(() => ({
      ok: true,
      error: null,
      data: {
        positions: [{ id: "p1", tag: "control", symbol: "VXX", mae: -20.0, mfe: 40.0, n: 4 }],
        maeDistribution: { median: -20.0, n: 1 },
        mfeDistribution: { median: 40.0, n: 1 },
      },
    }));
    const out = await readExcursions("curve", "/db/curve.db", null, 1_000);
    expect(out.ok).toBe(true);
    expect(out.data?.positions[0]).toEqual({ id: "p1", tag: "control", symbol: "VXX", mae: -20.0, mfe: 40.0, n: 4 });
  });

  it("marks a position with no MAE as unmarked, so its placeholder 0 is never paired as a measurement", () => {
    const data = ledgerModuleNormalize("position_id", "arm")({
      excursions: { positions: [{ position_id: 1, arm: "control", mae: -12 }, { position_id: 2, arm: "control", mae: null }] },
    });
    expect(data.positions.map((p) => p.unmarked)).toEqual([undefined, true]);
    expect(data.positions[1]?.mae).toBe(0);
  });

  it("reports an unavailable module (meic/flies/bwb) as an error, never an empty result", async () => {
    // No SPEC exists for these -- an empty {positions:[]} would read as "every position was
    // exactly flat," which is not what "this module isn't wired" means.
    setExcursionsCaller(() => ({ ok: false, data: null, error: "excursions unavailable" }));
    const out = await readExcursions("meic", "/db/meic.db", null, 1_000);
    expect(out.ok).toBe(false);
    expect(out.data).toBeNull();
    expect(out.error).toContain("unavailable");
  });

  it("memoises per (module, db), because MAE/MFE replays every usable mark", async () => {
    let calls = 0;
    setExcursionsCaller(() => {
      calls += 1;
      return { ok: true, error: null, data: { positions: [], maeDistribution: { median: null, n: 0 }, mfeDistribution: { median: null, n: 0 } } };
    });
    await readExcursions("curve", "/db/curve.db", null, 1_000);
    await readExcursions("curve", "/db/curve.db", null, 60_000);
    expect(calls).toBe(1);
    await readExcursions("curve", "/db/curve.db", null, 1_000 + 200_000);
    expect(calls).toBe(2);
  });

  it("memoises different modules and db paths under separate keys", async () => {
    let calls = 0;
    setExcursionsCaller(() => {
      calls += 1;
      return { ok: true, error: null, data: { positions: [], maeDistribution: { median: null, n: 0 }, mfeDistribution: { median: null, n: 0 } } };
    });
    await readExcursions("curve", "/db/curve.db", null, 1_000);
    await readExcursions("pmcc", "/db/pmcc.db", null, 1_000);
    await readExcursions("curve", "/db/other-curve.db", null, 1_000);
    expect(calls).toBe(3);
  });
});
