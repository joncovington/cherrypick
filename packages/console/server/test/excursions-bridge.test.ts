import { describe, it, expect, afterEach } from "vitest";
import { argvFor, normalize, readExcursions, resetExcursionsCache, setExcursionsCaller } from "../src/services/excursionsBridge.js";

/**
 * MAE/MFE per closed position, for every module through `core.excursions list`. What these pin: the
 * verb is asked for the metrics read's own window, its positions arrive in the one shape
 * `ExcursionsCard.tsx` reads with their basis, a position core could not price stays counted and is
 * never a 0, and MEIC is asked through the same verb (core answers it from its nightly store).
 */

afterEach(() => {
  setExcursionsCaller();
  resetExcursionsCache();
});

const EMPTY = {
  positions: [],
  maeDistribution: { median: null, n: 0 },
  mfeDistribution: { median: null, n: 0 },
  notPriced: {},
  notPricedByTag: {},
};

describe("the excursions bridge", () => {
  it("asks core for the module's schema over the window, era only when there is one", () => {
    expect(argvFor("earnings", "/db/e.db", "2026-08-21", null)).toEqual([
      "-m",
      "cherrypick.core.excursions",
      "list",
      "--db",
      "/db/e.db",
      "--schema",
      "earnings",
      "--start",
      "2026-08-21",
    ]);
    expect(argvFor("pmcc", "/db/p.db", null, "shield").slice(-4)).toEqual(["--schema", "pmcc", "--era", "shield"]);
  });

  it("reads core's positions with their basis, and keeps what it could not price counted", () => {
    const data = normalize({
      positions: [
        { id: "E1", tag: "strat_test:iron_fly", symbol: "TSM", mae: -80, mfe: 30, n: 2, basis: "gross_as_recorded" },
        { id: "E2", tag: "strat_test:iron_fly", symbol: "TSM", mae: null, mfe: 0, n: 0, basis: "gross_as_recorded" },
      ],
      mae_distribution: { median: -80, n: 1 },
      mfe_distribution: { median: 30, n: 1 },
      not_priced: { "no usable mark between entry and close": 12 },
      not_priced_by_tag: { "strat_test:iron_fly": { "no usable mark between entry and close": 12, bad: "x" } },
      distribution_by_tag: { "strat_test:iron_fly": { mae: { median: -80, n: 1 }, mfe: { median: 30, n: 1 } }, junk: 3 },
      arms_share_lots: true,
    });
    expect(data.positions).toEqual([
      { id: "E1", tag: "strat_test:iron_fly", symbol: "TSM", mae: -80, mfe: 30, n: 2, basis: "gross_as_recorded" },
    ]);
    expect(data.notPriced).toEqual({ "no usable mark between entry and close": 12 });
    expect(data.notPricedByTag).toEqual({ "strat_test:iron_fly": { "no usable mark between entry and close": 12 } });
    expect(data.maeDistribution).toEqual({ median: -80, n: 1 });
    expect(data.armsShareLots).toBe(true);
    expect(normalize({}).armsShareLots).toBe(false);
    expect(data.distributionByTag).toEqual({
      "strat_test:iron_fly": { mae: { median: -80, n: 1 }, mfe: { median: 30, n: 1 } },
    });
  });

  it("asks for MEIC through the same verb and schema", async () => {
    const asked: string[] = [];
    setExcursionsCaller((module) => {
      asked.push(module);
      return { ok: true, data: EMPTY, error: null };
    });
    const out = await readExcursions("meic", "/db/meic.db", null, null, 1_000);
    expect(out.ok).toBe(true);
    expect(asked).toEqual(["meic"]);
    expect(argvFor("meic", "/db/meic.db", null, null)).toEqual([
      "-m",
      "cherrypick.core.excursions",
      "list",
      "--db",
      "/db/meic.db",
      "--schema",
      "meic_ic",
    ]);
  });

  it("memoises per module, db and window", async () => {
    let calls = 0;
    setExcursionsCaller(() => {
      calls += 1;
      return { ok: true, error: null, data: EMPTY };
    });
    await readExcursions("curve", "/db/curve.db", "2026-08-21", null, 1_000);
    await readExcursions("curve", "/db/curve.db", "2026-08-21", null, 60_000);
    expect(calls).toBe(1);
    await readExcursions("curve", "/db/curve.db", null, null, 60_000);
    await readExcursions("pmcc", "/db/pmcc.db", null, "shield", 60_000);
    expect(calls).toBe(3);
    await readExcursions("curve", "/db/curve.db", "2026-08-21", null, 1_000 + 200_000);
    expect(calls).toBe(4);
  });
});
