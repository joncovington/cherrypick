import { describe, expect, it } from "vitest";
import { judgeLiveness, secondsIntoSession } from "../src/services/loopLiveness.js";

/** A stopped loop is a fault only while the market is open, by the calendar the suite trades off. */

const CAL = { holidays: ["2026-12-25"], earlyCloses: ["2026-12-24"] };
const at = (iso: string): number => Date.parse(iso);

describe("secondsIntoSession", () => {
  it("counts from the open through the close", () => {
    expect(secondsIntoSession(at("2026-12-23T09:29:59-05:00"), CAL)).toBeNull();
    expect(secondsIntoSession(at("2026-12-23T09:30:00-05:00"), CAL)).toBe(0);
    expect(secondsIntoSession(at("2026-12-23T15:59:00-05:00"), CAL)).toBe(6 * 3600 + 29 * 60);
    expect(secondsIntoSession(at("2026-12-23T16:00:01-05:00"), CAL)).toBeNull();
    expect(secondsIntoSession(at("2026-12-23T00:10:00-05:00"), CAL)).toBeNull();
  });

  it("follows daylight time", () => {
    expect(secondsIntoSession(at("2026-07-01T13:30:00Z"), CAL)).toBe(0);
  });

  it("has no session on a holiday or a weekend, and ends at 13:00 on an early close", () => {
    expect(secondsIntoSession(at("2026-12-25T11:00:00-05:00"), CAL)).toBeNull();
    expect(secondsIntoSession(at("2026-12-26T11:00:00-05:00"), CAL)).toBeNull();
    expect(secondsIntoSession(at("2026-12-24T12:59:00-05:00"), CAL)).not.toBeNull();
    expect(secondsIntoSession(at("2026-12-24T14:00:00-05:00"), CAL)).toBeNull();
  });

  it("still knows weekends, and judges weekdays, when the calendar cannot be read", () => {
    const none = { holidays: [], earlyCloses: [] };
    expect(secondsIntoSession(at("2026-12-26T11:00:00-05:00"), none)).toBeNull();
    expect(secondsIntoSession(at("2026-12-23T11:00:00-05:00"), none)).toBe(5400);
  });
});

describe("judgeLiveness", () => {
  const row = (ageSeconds: number | null, cadenceSeconds: number | null = 60) =>
    ({ id: "meic", label: "meic", kind: "loop", ageSeconds, cadenceSeconds }) as const;

  it("judges nothing while the market is closed, and still reports the age", () => {
    expect(judgeLiveness(row(84_000), 20, null)).toMatchObject({ ageSeconds: 84_000, overBy: null });
  });

  it("is over once the module's own freshness limit passes, not its cadence", () => {
    expect(judgeLiveness(row(83), 20, 7200).overBy).toBeNull();
    expect(judgeLiveness(row(1200), 20, 7200).overBy).toBeNull();
    expect(judgeLiveness(row(1500), 20, 7200)).toMatchObject({ limitSeconds: 1200, overBy: 300 });
    expect(judgeLiveness(row(700), 10, 7200).overBy).toBe(100);
    expect(judgeLiveness(row(1500), null, 7200).overBy).toBe(300);
  });

  it("counts from the open, so the session before is not late at 09:30", () => {
    expect(judgeLiveness(row(63_000), 20, 60).overBy).toBeNull();
    expect(judgeLiveness(row(63_000), 20, 1260).overBy).toBe(60);
  });

  it("does not judge a producer with no cadence or no tick", () => {
    expect(judgeLiveness(row(9000, null), null, 7200)).toMatchObject({ limitSeconds: null, overBy: null });
    expect(judgeLiveness(row(null), 20, 7200).overBy).toBeNull();
  });
});
