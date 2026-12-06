import { describe, it, expect } from "vitest";
import { renderToString } from "react-dom/server";
import type { ModulePerformanceGroup } from "@console/shared";
import { ArmStrip, heldGroup } from "../src/components/performance/ArmStrip";

const html = (el: React.ReactElement) => renderToString(el).replace(/<!--\s*-->/g, "");

const LADDER: ModulePerformanceGroup = {
  tag: "session",
  reading: { sample: 20, net_pnl: 940.23, sessions: 10 },
  sessionNets: [["2026-11-16", 38.31]],
  tradeNets: [],
  calendar: [
    { date: "2026-11-16", net: 38.31 },
    { date: "2026-11-17", net: 0, quiet: true },
  ],
  strip: "marked",
  marked: {
    basis: "gross_at_bid",
    at: "bid",
    closed: 940.23,
    open: -263.16,
    open_n: 3,
    marked: 677.07,
    as_of: "2026-12-04T19:59:14-05:00",
    ticks: 17492,
    deepest: { depth: -1484.98, at: "2026-11-25T11:44:49-05:00", high: 774.13, high_at: "2026-11-24T08:15:26-05:00" },
  },
};

describe("an arm's strip", () => {
  it("leads with closed, open at the bid, marked net, the marked fall and the sessions", () => {
    const out = html(<ArmStrip module="ladder" g={LADDER} />);
    expect(out).toContain("+$940.23");
    expect(out).toContain("20 lots · after every cost");
    expect(out).toContain("-$263.16");
    expect(out).toContain("3 lots held · bid 19:59");
    expect(out).toContain("+$677.07");
    expect(out).toContain("-$1,484.98");
    expect(out).toContain("marked · 25 Nov 11:44, from +$774.13");
    expect(out).toContain("10 with a close");
  });

  it("reads a 0DTE arm's fall by session and holds nothing open", () => {
    const meic: ModulePerformanceGroup = {
      ...LADDER,
      strip: "by_session",
      marked: undefined,
      calendar: undefined,
      underwater: { series: [], current: 0, max: -260.5, typical: 0, recovery_days: null, closed: 0 },
    };
    const out = html(<ArmStrip module="meic" g={meic} />);
    expect(out).toContain("nothing held past the close");
    expect(out).toContain("-$260.50");
    expect(out).toContain("closed, by session");
  });

  it("says what it could not mark, and never shows a partial open figure", () => {
    const g: ModulePerformanceGroup = {
      ...LADDER,
      marked: { ...LADDER.marked!, open: null, marked: null, unmarked: 2 },
    };
    const out = html(<ArmStrip module="ladder" g={g} />);
    expect(out).toContain("3 lots held · not every one marked");
    expect(out).toContain("leaves out 2 lots with no mark");
  });

  it("draws a held-only arm as a marked strip with nothing closed", () => {
    const g = heldGroup("dc-1428-spx", { ...LADDER.marked!, closed: 0, open: -1107.5, marked: -1107.5, open_n: 2 });
    expect(g.strip).toBe("marked");
    expect(g.tag).toBe("dc-1428-spx");
    const out = html(<ArmStrip module="automations" g={g} />);
    expect(out).toContain("nothing closed yet");
    expect(out).toContain("-$1,107.50");
  });
});
