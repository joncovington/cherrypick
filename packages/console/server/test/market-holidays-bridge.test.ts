import { spawnSync } from "node:child_process";
import { afterEach, describe, expect, it } from "vitest";
import { holidayYears, readMarketHolidays, setMarketHolidaysCaller } from "../src/services/marketHolidaysBridge.js";
import { suitePython } from "@console/shared/paths";

/**
 * The charts' market holidays come from core's calendar, never a TypeScript copy. What this layer can
 * still get wrong: the years it asks for (January needs December's), the memo, and reporting a failed
 * bridge as "no holidays" rather than as unavailable.
 */

afterEach(() => setMarketHolidaysCaller());

const JAN_2027 = Date.parse("2027-01-05T15:00:00Z");

describe("market holidays bridge", () => {
  it("asks for the ET year before, of and after today", () => {
    expect(holidayYears(JAN_2027)).toEqual([2026, 2027, 2028]);
    // 23:30 ET on Dec 31 is already Jan 1 in UTC; the ET year decides.
    expect(holidayYears(Date.parse("2027-01-01T04:30:00Z"))).toEqual([2025, 2026, 2027]);
  });

  it("flattens the calendar's answer and memoises it", async () => {
    let calls = 0;
    setMarketHolidaysCaller((years) => {
      calls += 1;
      return {
        ok: true,
        json: {
          ok: true,
          holidays: { [years[1]!]: ["2027-01-01"], [years[0]!]: ["2026-12-25", "2026-11-26"] },
          early_closes: { [years[0]!]: ["2026-12-24", "2026-11-27"] },
        },
        error: null,
      };
    });
    const out = await readMarketHolidays(JAN_2027);
    expect(out).toEqual({
      available: true,
      years: [2026, 2027, 2028],
      holidays: ["2026-11-26", "2026-12-25", "2027-01-01"],
      earlyCloses: ["2026-11-27", "2026-12-24"],
    });
    await readMarketHolidays(JAN_2027 + 60_000);
    expect(calls).toBe(1);
  });

  it("reports a failed bridge as unavailable, not as an empty calendar", async () => {
    setMarketHolidaysCaller(() => ({ ok: false, json: null, error: "no python" }));
    const out = await readMarketHolidays(JAN_2027);
    expect(out.available).toBe(false);
    expect(out.error).toBe("no python");
  });

  it("does not remember a failure: the next request asks again", async () => {
    let calls = 0;
    setMarketHolidaysCaller(() => {
      calls += 1;
      return calls === 1
        ? { ok: false, json: null, error: "timed out" }
        : { ok: true, json: { ok: true, holidays: { "2027": ["2027-01-01"] } }, error: null };
    });
    expect((await readMarketHolidays(JAN_2027)).available).toBe(false);
    const again = await readMarketHolidays(JAN_2027 + 1_000);
    expect(again.available).toBe(true);
    expect(again.holidays).toEqual(["2027-01-01"]);
  });
});

const canRun = spawnSync(suitePython(), ["-c", "import cherrypick.core.calendar"], { encoding: "utf-8" }).status === 0;

describe.skipIf(!canRun)("the real core calendar", () => {
  it("lists Christmas and Thanksgiving 2026, and not the half day after", async () => {
    const out = await readMarketHolidays(Date.parse("2026-12-20T15:00:00Z"));
    expect(out.available, out.error ?? "").toBe(true);
    expect(out.holidays).toContain("2026-12-25");
    expect(out.holidays).toContain("2026-11-26");
    expect(out.holidays).not.toContain("2026-11-27");
  });
});
