import { describe, expect, it } from "vitest";
import type { CandleBar, ProfileBarsPayload } from "@console/shared";
import { sessionDates, sessionHolidaysFor } from "../src/lib/marketProfile";
import { buildView, partialPeriods } from "../src/pages/Profile/profileView";
import { recentProfiles, sessionProfiles } from "../src/pages/Intraday/profileOverlay";

/**
 * A live bar on an NYSE holiday makes no cash session (#2167). Thanksgiving 2026 is a full holiday
 * (Nov 26) followed by a half day (Nov 27, closed at 13:00). Futures keep their holiday sessions:
 * the caller passes them an empty set.
 */

const HOLIDAYS: ReadonlySet<string> = new Set(["2026-11-26", "2026-12-25"]);
const NONE: ReadonlySet<string> = new Set();

/** 15-minute bars for one ET date in November (EST, UTC-5) from 09:30 to the given close. */
function day(date: string, closeHour = 16, base = 600): CandleBar[] {
  const open = Date.parse(`${date}T14:30:00Z`) / 1000;
  const n = ((closeHour - 9.5) * 60) / 15;
  return Array.from({ length: n }, (_, i) => ({
    t: open + i * 900,
    o: base + i * 0.1,
    h: base + i * 0.1 + 0.3,
    l: base + i * 0.1 - 0.3,
    c: base + i * 0.1,
    v: 1000,
  }));
}

const live = [...day("2026-11-25"), ...day("2026-11-26"), ...day("2026-11-27", 13)];

const empty: ProfileBarsPayload = {
  symbol: "SPY",
  available: true,
  reason: null,
  sessions: [],
  barSeconds: 900,
  bars: [],
  contracts: {},
  newestSession: null,
  fetchedAt: null,
};

describe("market holidays", () => {
  it("sessionDates drops a holiday and keeps the half day", () => {
    expect(sessionDates(live, HOLIDAYS)).toEqual(["2026-11-25", "2026-11-27"]);
    expect(sessionDates(live, NONE)).toEqual(["2026-11-25", "2026-11-26", "2026-11-27"]);
  });

  it("the sessions panel makes no live column on a holiday; the half day is partial", () => {
    const v = buildView(empty, 0, live, HOLIDAYS)!;
    expect(v.live).toEqual(["2026-11-25", "2026-11-27"]);
    const half = v.profiles.find((p) => p.session === "2026-11-27")!;
    expect(partialPeriods(half)).toBe("A–G");
  });

  it("a future, given no holidays, keeps its holiday session", () => {
    expect(buildView(empty, 0, live, NONE)!.live).toEqual(["2026-11-25", "2026-11-26", "2026-11-27"]);
  });

  it("the chart overlay's newest and prior sessions skip the holiday", () => {
    const now = Date.parse("2026-11-27T20:00:00Z");
    const p = sessionProfiles(live, HOLIDAYS, now, "SPY");
    expect(p.latest?.session).toBe("2026-11-27");
    expect(p.prior?.session).toBe("2026-11-25");
    expect(recentProfiles(p, live, undefined, 5, HOLIDAYS).map((x) => x.session)).toEqual(["2026-11-25", "2026-11-27"]);
  });

  it("gives a cash symbol the calendar's holidays and a future none", () => {
    const cal = { available: true, years: [2025, 2026, 2027], holidays: ["2026-11-26", "2026-12-25"], earlyCloses: [] };
    expect([...sessionHolidaysFor("SPY", cal)]).toEqual(["2026-11-26", "2026-12-25"]);
    expect(sessionHolidaysFor("/ESH27:XCME", cal).size).toBe(0);
    expect(sessionHolidaysFor("/ES", cal).size).toBe(0);
  });

  it("falls back to no holidays while the calendar loads or when its bridge fails", () => {
    expect(sessionHolidaysFor("SPY", undefined).size).toBe(0);
    expect(sessionHolidaysFor("SPY", { available: false, years: [], holidays: ["2026-12-25"], earlyCloses: [], error: "x" }).size).toBe(0);
  });
});
