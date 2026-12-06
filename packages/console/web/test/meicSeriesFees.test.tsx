import { describe, it, expect } from "vitest";
import { renderToString } from "react-dom/server";
import { MemoryRouter } from "react-router-dom";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import type { SessionDay } from "@console/shared";
import { MeicPerformanceTab, periodBars, periodGapNote, studyGapNotes } from "../src/pages/Meic/MeicPerformanceTab";
import { calendarWeeks, SessionCalendar } from "../src/components/performance/SessionCalendar";
import { scopedSessionDays } from "../src/lib/sessionDays";

/**
 * #1835: a day holding a condor whose fees are not recorded has no net, so MEIC's day and cumulative
 * series stop before it and read n/r from it on, never as gross less $0.
 */

const html = (el: React.ReactElement, client = new QueryClient()) =>
  renderToString(
    <QueryClientProvider client={client}>
      <MemoryRouter>{el}</MemoryRouter>
    </QueryClientProvider>,
  )
    .replace(/<!--\s*-->/g, "")
    .replace(/ data-discover="true"/g, "");

const NO_GAP = { condors: 0, from: null };
const GAP = { condors: 2, from: "2026-11-03" };

/** The performance read over three days, the second without a net when `gap`. */
function perf(gap: boolean) {
  return {
    arms: [],
    equity: gap
      ? [{ date: "2026-11-02", netPnl: 44, equity: 100_044, drawdown: 0 }]
      : [
          { date: "2026-11-02", netPnl: 44, equity: 100_044, drawdown: 0 },
          { date: "2026-11-03", netPnl: -94, equity: 99_950, drawdown: 94 },
          { date: "2026-11-04", netPnl: 30, equity: 99_980, drawdown: 64 },
        ],
    seriesFees: gap ? GAP : NO_GAP,
    risk: {
      sharpe: gap ? null : 1.25,
      sortino: null,
      calmar: gap ? null : 0.5,
      recoveryFactor: gap ? null : -0.21,
      sampleSize: gap ? 1 : 3,
      undersampledFlag: false,
      sharpeOverfitFlag: false,
    },
    periods: [
      {
        period: "2026-11-02",
        trades: 2,
        netPnl: 44,
        cumulative: 44,
        winRatePct: 50,
        profitFactor: 2,
        avgWin: 97,
        avgLoss: -53,
        expectancy: 22,
      },
      gap
        ? {
            period: "2026-11-03",
            trades: 2,
            netPnl: null,
            cumulative: null,
            winRatePct: null,
            profitFactor: null,
            avgWin: null,
            avgLoss: null,
            expectancy: null,
          }
        : {
            period: "2026-11-03",
            trades: 2,
            netPnl: -94,
            cumulative: -50,
            winRatePct: 0,
            profitFactor: null,
            avgWin: null,
            avgLoss: -47,
            expectancy: -47,
          },
      {
        period: "2026-11-04",
        trades: 1,
        netPnl: 30,
        cumulative: gap ? null : -20,
        winRatePct: 100,
        profitFactor: null,
        avgWin: 30,
        avgLoss: null,
        expectancy: 30,
      },
    ],
    studyArms: [
      { arm: "bp-25k", points: [{ date: "2026-11-02", cumulative: 44 }], fees: gap ? GAP : NO_GAP },
      { arm: "bp-10k", points: [{ date: "2026-11-04", cumulative: 3 }], fees: NO_GAP },
    ],
    bySession: [],
    byIvRank: [],
    regimeCoverage: [],
  };
}

function tab(gap: boolean): string {
  const c = new QueryClient();
  c.setQueryData(["meic-performance", "paper", "daily", null, null, null], perf(gap));
  return html(<MeicPerformanceTab mode="paper" symbol={null} profile={null} />, c);
}

describe("MEIC's day series with a condor whose fees are not recorded (#1835)", () => {
  it("reads the ratios and the drawdown n/r, says where the curve stops, and why", () => {
    const out = tab(true);
    const tiles = out.slice(0, out.indexOf("arm comparison"));
    expect(tiles.match(/>n\/r</g)).toHaveLength(5);
    expect(tiles).toContain(">not recorded<");
    expect(out).toContain("n/r from 2026-11-03: fees not recorded on 2 condors, so the curve stops before that day.");
    expect(out).toContain("bp-25k: n/r from 2026-11-03: fees not recorded on 2 condors; its line stops before that day.");
    expect(out).not.toContain("bp-10k: n/r");
  });

  it("says nothing of it when every fee is recorded", () => {
    const out = tab(false);
    expect(out).not.toContain("n/r");
    expect(out).not.toContain("not recorded");
  });

  it("draws no bar for a period without a net, and no cumulative from it on", () => {
    expect(periodBars(perf(true).periods)).toEqual({
      bars: [
        { x: "2026-11-02", y: 44 },
        { x: "2026-11-04", y: 30 },
      ],
      overlay: [{ x: "2026-11-02", y: 44 }],
    });
    expect(periodBars(perf(false).periods).bars).toHaveLength(3);
    expect(periodBars(perf(false).periods).overlay).toHaveLength(3);
  });

  it("names the periods without a net, and none where every period has one", () => {
    expect(periodGapNote(perf(true).periods)).toBe(
      "2026-11-03 is n/r: a condor's fees are not recorded, so the bar is left out and the cumulative stops before it.",
    );
    expect(periodGapNote(perf(false).periods)).toBeNull();
    expect(studyGapNotes(perf(false).studyArms)).toEqual([]);
  });
});

describe("a session without a net in the calendar (#1835)", () => {
  const DAYS: SessionDay[] = [
    { date: "2026-11-02", net: 44 },
    { date: "2026-11-03", unrecorded: true },
    { date: "2026-11-04", net: 30 },
    { date: "2026-11-09", net: 12 },
  ];

  it("reads the day and its week n/r, never the other days' sum", () => {
    const weeks = calendarWeeks(DAYS);
    expect(weeks.map((w) => [w.monday, w.net, w.unrecorded])).toEqual([
      ["2026-11-02", null, true],
      ["2026-11-09", 12, false],
    ]);
    const out = html(<SessionCalendar days={DAYS} />);
    expect(out.match(/>n\/r</g)).toHaveLength(2);
    expect(out).not.toContain("+$74.00");
    expect(out).toContain("+$12.00");
    expect(out).toContain("4 sessions, 4 with a close");
    expect(out).toContain("n/r: a condor's fees are not recorded".replace("'", "&#x27;"));
  });

  it("is laid over the arms' calendars as a session with no net, not an unknown one", () => {
    const days = scopedSessionDays(
      [
        { date: "2026-11-02", net: 44 },
        { date: "2026-11-03", net: null },
      ],
      [],
    );
    expect(days).toEqual([
      { date: "2026-11-02", net: 44 },
      { date: "2026-11-03", unrecorded: true },
    ]);
  });
});
