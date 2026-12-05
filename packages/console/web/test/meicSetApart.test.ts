import { describe, it, expect } from "vitest";
import { meicSetApartGroup, type ModulePerformanceGroup } from "@console/shared";
import { chartReference, setApartNote, splitCharted } from "../src/components/performance/PerformanceSlide";
import { pooledAttemptRows } from "../src/pages/Meic/MeicSession";
import { setApartWords } from "../src/pages/Meic/SummarySlide";

/** #1738: a pooled MEIC figure never adds control or the advised arms to the arms. */

const group = (tag: string, sessions: number, trades: number): ModulePerformanceGroup => ({
  tag,
  reading: {},
  sessionNets: Array.from({ length: sessions }, (_, i): [string, number] => [`2026-11-${String(i + 1).padStart(2, "0")}`, 1]),
  tradeNets: Array.from({ length: trades }, () => 1),
});

describe("the cumulative chart's reference line", () => {
  it("is drawn beside the picked arm while it trades on the arms' scale", () => {
    const groups = [group("friday:control", 10, 10), group("friday:wide", 10, 12)];
    const ref = chartReference(groups, "friday:wide", "friday:control");
    expect(ref.drawn?.tag).toBe("friday:control");
    expect(ref.leftOff).toBeNull();
  });

  it("is left off, with its scale, when it trades many times as often as the arms (MEIC's control)", () => {
    const groups = [group("control", 10, 2700), group("bp-25k", 10, 300), group("bp-10k", 10, 130), group("live-shadow", 10, 10)];
    const ref = chartReference(groups, "bp-25k", "control");
    expect(ref.drawn).toBeUndefined();
    expect(ref.leftOff).toEqual({ tag: "control", scale: 2700 / 130 });
  });

  it("is left off by its own name, whatever the module calls it", () => {
    const groups = [group("friday:control", 10, 2700), group("friday:wide", 10, 12), group("friday:narrow", 10, 10)];
    const ref = chartReference(groups, "friday:wide", "friday:control");
    expect(ref.drawn).toBeUndefined();
    expect(ref.leftOff).toEqual({ tag: "friday:control", scale: 2700 / 12 });
  });

  it("is never drawn with no arm picked, or on the reference's own page", () => {
    const groups = [group("control", 10, 2700), group("bp-25k", 10, 300)];
    expect(chartReference(groups, null, "control")).toEqual({ drawn: undefined, leftOff: null });
    expect(chartReference(groups, "control", "control")).toEqual({ drawn: undefined, leftOff: null });
  });
});

describe("the cumulative chart with every arm (#1779)", () => {
  const groups = [group("control", 10, 2700), group("bp-25k", 10, 300), group("advised:late", 10, 900), group("bp-10k", 10, 130)];

  it("draws MEIC's set-apart arms beneath, on an axis of their own", () => {
    const { onAxis, beneath } = splitCharted(groups, meicSetApartGroup);
    expect(onAxis.map((g) => g.tag)).toEqual(["bp-25k", "bp-10k"]);
    expect(beneath.map((g) => g.tag)).toEqual(["control", "advised:late"]);
    expect(setApartNote(beneath)).toContain("These 2 arms trade on another scale");
    expect(setApartNote(beneath.slice(0, 1))).toContain("control trades on another scale");
  });

  it("keeps every arm on one axis in a module with no set-apart rule", () => {
    const { onAxis, beneath } = splitCharted(groups, undefined);
    expect(onAxis).toEqual(groups);
    expect(beneath).toEqual([]);
  });
});

describe("the session's evaluations tile", () => {
  const rows = [
    { arm: "bp-25k", attempts: 4 },
    { arm: "control", attempts: 300 },
    { arm: "advised:entry-window-1330", attempts: 200 },
  ];
  it("adds up the arms alone with no arm picked", () => {
    expect(pooledAttemptRows(rows, null).map((r) => r.arm)).toEqual(["bp-25k"]);
  });
  it("reads the picked arm alone, control included", () => {
    expect(pooledAttemptRows(rows, "control").map((r) => r.arm)).toEqual(["control"]);
  });
});

describe("the today hero's set-apart line", () => {
  it("names each group it left out, with its trades and net", () => {
    expect(
      setApartWords([
        { group: "control", arms: 1, trades: 319, net: 54881.81 },
        { group: "advised", arms: 9, trades: 1200, net: -4.5 },
      ]),
    ).toEqual(["control +$54,881.81 on 319 trades", "9 past advisor arms -$4.50 on 1,200 trades"]);
    expect(setApartWords([{ group: "advised", arms: 1, trades: 1, net: 0 }])).toEqual(["1 past advisor arm +$0.00 on 1 trade"]);
  });
});
