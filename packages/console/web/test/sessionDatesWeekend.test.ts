import { describe, expect, it } from "vitest";
import { sessionDates, NO_HOLIDAYS } from "../src/lib/marketProfile";

// 10:00 ET (15:00 UTC in December) on the given date.
const tenAm = (date: string) => ({ t: Date.parse(`${date}T15:00:00Z`) / 1000, o: 1, h: 1, l: 1, c: 1, v: 1 });

describe("sessionDates", () => {
  it("drops weekend bars inside regular hours", () => {
    const bars = ["2026-12-18", "2026-12-19", "2026-12-20", "2026-12-21"].map(tenAm);
    expect(sessionDates(bars, NO_HOLIDAYS)).toEqual(["2026-12-18", "2026-12-21"]);
  });
});
