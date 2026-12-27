import { describe, it, expect } from "vitest";
import type { MeasurementBreak, ModulePerformanceGroup } from "@console/shared";
import { groupBreaks } from "../src/components/performance/breakGroups";
import { markerHost } from "../src/components/performance/CumulativeCard";

const group = (over: Partial<ModulePerformanceGroup> = {}): ModulePerformanceGroup =>
  ({
    tag: "bp-25k",
    sessionNets: [
      ["2026-09-29", 5204.64],
      ["2026-10-01", 1334.01],
      ["2026-12-04", 4800.06],
    ],
    ...over,
  }) as unknown as ModulePerformanceGroup;

const brk = (date: string, key: string, scope: string | null = "*"): MeasurementBreak =>
  ({ date, key, scope, note: null }) as MeasurementBreak;

describe("the cumulative chart's grouped changes", () => {
  const sessions = [
    "2026-09-29",
    "2026-10-01",
    "2026-10-02",
    "2026-10-05",
    "2026-10-06",
    "2026-10-07",
    "2026-10-08",
    "2026-10-09",
    "2026-10-12",
    "2026-10-30",
  ];

  it("puts changes within three sessions of a group's first under one marker, oldest first, counting repeats", () => {
    const groups = groupBreaks(
      [
        brk("2026-10-30", "partial_session"),
        brk("2026-10-07", "gate_changed", "a"),
        brk("2026-10-02", "arm_added", "b"),
        brk("2026-10-01", "arm_added", "a"),
        brk("2026-08-21", "advisor_era_cutover"),
      ],
      sessions,
    );
    expect(groups.map((g) => [g.session, g.from, g.to, g.labels])).toEqual([
      ["2026-09-29", "2026-08-21", "2026-10-02", ["advisor era cutover", "arm added ×2"]],
      ["2026-10-07", "2026-10-07", "2026-10-07", ["gate changed"]],
      ["2026-10-30", "2026-10-30", "2026-10-30", ["partial session"]],
    ]);
  });

  it("places a change between sessions on the next session, and one after the last on the last", () => {
    const groups = groupBreaks([brk("2026-10-03", "cadence"), brk("2026-11-30", "partial_session")], sessions);
    expect(groups.map((g) => g.session)).toEqual(["2026-10-05", "2026-10-30"]);
  });

  it("rides the line with the most sessions, so a late-starting arm's markers keep their dates", () => {
    const short = group();
    const long = group({ tag: "control", sessionNets: [["2026-08-21", 1], ...group().sessionNets] } as Partial<ModulePerformanceGroup>);
    expect(markerHost([short, long])).toBe(1);
    expect(markerHost([long, short])).toBe(0);
    expect(markerHost([short, group({ tag: "x" })])).toBe(0);
  });

  it("joins a change exactly three sessions after the group's first, and starts a new group at four", () => {
    expect(groupBreaks([brk("2026-09-29", "a"), brk("2026-10-05", "b")], sessions)).toHaveLength(1);
    expect(groupBreaks([brk("2026-09-29", "a"), brk("2026-10-06", "b")], sessions)).toHaveLength(2);
  });

  it("draws none on a line with no sessions", () => {
    expect(groupBreaks([brk("2026-10-03", "cadence")], [])).toEqual([]);
  });
});
