import { describe, it, expect } from "vitest";
import { renderToString } from "react-dom/server";
import type { ModulePerformanceGroup } from "@console/shared";
import {
  CumulativeCard,
  cumulativePoints,
  drawnNets,
  markerHost,
  markerSessions,
  unscoredNotes,
} from "../src/components/performance/CumulativeCard";

/**
 * #1848: a session holding a trade with no recorded net has no net, so an arm's cumulative line has
 * none from it on. The card stops the line before that session (`firstUnscored`, from core) and says
 * so under the chart; the series itself stays whole for every other reader.
 */

const NETS: Array<[string, number]> = [
  ["2026-11-02", 40],
  ["2026-11-03", -10],
  ["2026-11-05", 25],
  ["2026-11-06", 5],
];

const group = (over: Partial<ModulePerformanceGroup> = {}): ModulePerformanceGroup => ({
  tag: "bp-25k",
  reading: {},
  sessionNets: NETS,
  tradeNets: [],
  ...over,
});

describe("an arm's cumulative line with a trade whose net is not recorded (#1848)", () => {
  it("stops before the first session holding one", () => {
    const g = group({ firstUnscored: { session: "2026-11-05", records: 1 } });
    expect(drawnNets(g)).toEqual(NETS.slice(0, 2));
    // The series itself is left whole for every other reader.
    expect(g.sessionNets).toEqual(NETS);
  });

  it("stops before a session that is missing from the series because none of its trades has a net", () => {
    expect(drawnNets(group({ firstUnscored: { session: "2026-11-04", records: 2 } }))).toEqual(NETS.slice(0, 2));
  });

  it("draws nothing when the first session is the one, and every point when there is none", () => {
    expect(drawnNets(group({ firstUnscored: { session: "2026-11-02", records: 1 } }))).toEqual([]);
    expect(drawnNets(group())).toEqual(NETS);
    expect(drawnNets(group({ firstUnscored: { session: null, records: 0 } }))).toEqual(NETS);
    // Unscored but on no session: nothing to stop at.
    expect(drawnNets(group({ firstUnscored: { session: null, records: 1 } }))).toEqual(NETS);
  });

  it("puts the break markers on the longest line as drawn, not as recorded", () => {
    const cut = group({ firstUnscored: { session: "2026-11-03", records: 1 } });
    const other = group({ tag: "control", sessionNets: NETS.slice(0, 3) });
    expect(markerHost([cut, other])).toBe(1);
    expect(markerHost([group(), other])).toBe(0);
    // Equal as drawn: the first of them.
    expect(markerHost([group({ tag: "control", sessionNets: NETS.slice(0, 1) }), cut])).toBe(0);
  });

  it("places the break markers over the host line's drawn sessions", () => {
    const cut = group({ firstUnscored: { session: "2026-11-05", records: 1 } });
    expect(markerSessions([cut])).toEqual(["2026-11-02", "2026-11-03"]);
    expect(markerSessions([])).toEqual([]);
  });

  it("draws the running net up to the cut and no further", () => {
    const cut = group({ firstUnscored: { session: "2026-11-05", records: 1 } });
    expect(cumulativePoints(cut)).toEqual([
      { session: "2026-11-02", value: 40 },
      { session: "2026-11-03", value: 30 },
    ]);
    expect(cumulativePoints(group()).at(-1)).toEqual({ session: "2026-11-06", value: 60 });
  });

  it("says which line stops, where and why, and nothing for a whole line", () => {
    const one = group({ firstUnscored: { session: "2026-11-05", records: 1 } });
    const two = group({ tag: "control", firstUnscored: { session: "2026-11-03", records: 2 } });
    expect(unscoredNotes([one, group({ tag: "bp-10k" }), two])).toEqual([
      "bp-25k: n/r from 2026-11-05: net not recorded on 1 trade; its line stops before that session.",
      "control: n/r from 2026-11-03: net not recorded on 2 trades; its line stops before that session.",
    ]);
    expect(unscoredNotes([group()])).toEqual([]);
    // Unscored on no session: the line does not stop, so nothing says it does.
    expect(unscoredNotes([group({ firstUnscored: { session: null, records: 1 } })])).toEqual([]);
  });

  it("prints the notes under the chart", () => {
    const out = renderToString(<CumulativeCard groups={[group({ firstUnscored: { session: "2026-11-05", records: 1 } })]} breaks={[]} />);
    expect(out).toContain("bp-25k: n/r from 2026-11-05: net not recorded on 1 trade; its line stops before that session.");
    expect(renderToString(<CumulativeCard groups={[group()]} breaks={[]} />)).not.toContain("n/r");
  });
});
