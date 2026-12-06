import { describe, it, expect, vi } from "vitest";
import type { ReactElement } from "react";
import { renderToString } from "react-dom/server";
import { MemoryRouter } from "react-router-dom";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import type { MeicSummaryRow, ModulePerformanceResult, SessionDay } from "@console/shared";
import { Cell, SessionCalendar } from "../src/components/performance/SessionCalendar";
import { MeicPeriodLine, foldPeriods } from "../src/pages/Meic/MeicPeriodLine";
import { MeicDeepCards } from "../src/pages/Meic/MeicDeepCards";
import { SessionSummaryRow, sessionChoices } from "../src/lightbox/manifests/MeicLightbox";
import { stepDay } from "../src/lib/stepDay";

const period = (label: string, net: number, trades: number) => ({ label, net, trades, wins: trades, losses: 0 });
const strip = (html: string) => html.replace(/<!-- -->/g, "");

describe("MEIC's calendar periods on one line (#1739)", () => {
  it("drops the year where it is all again, to the cent and in trades, whatever the labels' case", () => {
    // The reader's own labels, and its sums a hair apart in floating point.
    const same = [
      period("today", 0, 0),
      period("week", 30, 2),
      period("month", 20, 1),
      period("year", 90.1, 9),
      period("all", 90.10000000000001, 9),
    ];
    expect(foldPeriods(same).map((p) => p.label)).toEqual(["today", "week", "month", "all"]);
    expect(foldPeriods([period("YEAR", 90, 9), period("All", 90, 9)]).map((p) => p.label)).toEqual(["All"]);
  });

  it("keeps the year where its net or its trades differ from all's", () => {
    expect(foldPeriods([period("year", 90, 9), period("all", 120, 9)]).map((p) => p.label)).toEqual(["year", "all"]);
    expect(foldPeriods([period("year", 90, 9), period("all", 90, 12)]).map((p) => p.label)).toEqual(["year", "all"]);
  });

  it("names each period with its net, its trades and its win rate over the trades that won or lost", () => {
    const out = strip(
      renderToString(
        <MeicPeriodLine
          periods={[
            { label: "WEEK", net: 1234.5, trades: 40, wins: 39, losses: 1 },
            { label: "MONTH", net: -40, trades: 8, wins: 5, losses: 1 },
            { label: "TODAY", net: 0, trades: 0, wins: 0, losses: 0 },
          ]}
        />,
      ),
    );
    expect(out).toContain("week");
    expect(out).toContain('<b class="pnl-pos">$1,234.50</b>');
    expect(out).toContain("40 trades · 98% won");
    expect(out).toContain('<b class="pnl-neg">');
    expect(out).toContain("8 trades · 83% won");
    expect(out).toContain('<b class="muted">$0.00</b>');
  });
});

describe("a calendar cell that opens its session (#1739)", () => {
  const days: SessionDay[] = [
    { date: "2026-11-24", net: 40 },
    { date: "2026-11-25", net: 0, quiet: true },
    { date: "2026-11-26", holiday: true },
    { date: "2026-11-27" },
    { date: "2026-11-30", partial: { from: "10:05", to: "11:40" } },
  ];

  it("is a button for each session with a record where the page offers one, never a holiday or an unknown day", () => {
    const out = renderToString(<SessionCalendar days={days} onPick={() => undefined} />);
    expect(out.match(/<button/g)?.length).toBe(3);
    expect(out).toContain("2026-11-24: +$40");
    expect(out).toContain("open this session");
  });

  it("stays a plain cell everywhere else", () => {
    expect(renderToString(<SessionCalendar days={days} />)).not.toContain("<button");
  });

  it("hands the page its own date on a click", () => {
    const onPick = vi.fn();
    for (const d of [days[0]!, days[4]!]) {
      const el = Cell({ d, maxAbs: 40, onPick }) as ReactElement<{ type?: string; onClick?: () => void }>;
      expect(el.props.type).toBe("button");
      el.props.onClick?.();
    }
    expect(onPick.mock.calls).toEqual([["2026-11-24"], ["2026-11-30"]]);
  });
});

describe("the sessions tab's calendar on the page (#1739)", () => {
  const cal = (dates: string[]): SessionDay[] => dates.map((date) => ({ date, net: 1 }));
  const perf = {
    ok: true,
    module: "meic",
    mode: "paper",
    groups: [
      {
        tag: "bp-25k",
        calendar: cal(["2026-11-24", "2026-11-25"]),
        sessionNets: [],
        tradeNets: [],
        reading: {},
        standing: { kind: "trading" },
      },
      {
        tag: "old",
        calendar: cal(["2026-11-24"]),
        sessionNets: [["2026-11-24", 1]],
        tradeNets: [],
        reading: {},
        standing: { kind: "retired", since: "2026-11-24" },
      },
    ],
  } as unknown as ModulePerformanceResult;
  const render = (profile: string | null, onPickSession?: (d: string) => void) => {
    const c = new QueryClient();
    c.setQueryData(["meic-deep", "paper", null, profile, null], {
      calendar: [
        { date: "2026-11-24", net: 40, trades: 2 },
        { date: "2026-11-25", net: -5, trades: 1 },
      ],
      nlv: [],
      byDelta: [],
      byWing: [],
      bySymbol: [],
      byWeekday: [],
      byHour: [],
    });
    // The marks come from every era's read.
    c.setQueryData(["performance", "meic", "ALL", "paper"], perf);
    return renderToString(
      <QueryClientProvider client={c}>
        <MemoryRouter>
          <MeicDeepCards mode="paper" profile={profile} onPickSession={onPickSession} />
        </MemoryRouter>
      </QueryClientProvider>,
    );
  };

  it("opens a session from a cell where the page hands it a way to, and draws every era's marks", () => {
    expect(render(null, () => undefined).match(/sc-open/g)?.length).toBe(2);
    expect(render(null)).not.toContain("sc-open");
    expect(render(null)).toContain("2026-11-25: -$5");
  });

  it("ends a picked arm no longer trading at its last day", () => {
    const out = render("old");
    expect(out).toContain("2026-11-24: +$40");
    expect(out).not.toContain("2026-11-25:");
  });
});

describe("the header's session select (#1739)", () => {
  it("offers a day opened from the calendar that is not among the newest 20, once", () => {
    expect(sessionChoices("2026-10-01", ["2026-12-04", "2026-12-03"])).toEqual(["2026-10-01", "2026-12-04", "2026-12-03"]);
    expect(sessionChoices("2026-12-03", ["2026-12-04", "2026-12-03"])).toEqual(["2026-12-04", "2026-12-03"]);
    expect(sessionChoices(null, ["2026-12-04"])).toEqual(["2026-12-04"]);
  });

  it("walks the day arrows from a day opened outside the newest 20, as the header does", () => {
    const newest = ["2026-12-04", "2026-12-03"];
    const days = sessionChoices("2026-10-01", newest);
    expect(stepDay(days, "2026-10-01", "2026-12-05", 1)).toBe("2026-12-03");
    expect(stepDay(days, "2026-10-01", "2026-12-05", -1)).toBe("2026-10-01");
  });
});

describe("the daily summaries' row (#1829)", () => {
  const row = (over: Partial<MeicSummaryRow>): MeicSummaryRow => ({
    mode: "paper",
    summaryDate: "2026-12-03",
    symbol: "SPX",
    totalEntries: 9,
    entriesFilled: 9,
    entriesStopped: 1,
    netPnl: 155,
    winRatePct: 66.7,
    ...over,
  });
  const cells = (r: MeicSummaryRow) =>
    renderToString(
      <table>
        <tbody>
          <SessionSummaryRow s={r} />
        </tbody>
      </table>,
    ).replace(/<!-- -->/g, "");
  it("reads a session's win rate and net n/r while a condor that session has no fees recorded", () => {
    expect(cells(row({ netPnl: null, winRatePct: null })).match(/<span class="muted">n\/r<\/span>/g)).toHaveLength(2);
    // The win rate follows the net: a session without a net has no win rate either.
    expect(cells(row({ netPnl: null, winRatePct: 50 }))).not.toContain("50.0");
    const recorded = cells(row({}));
    expect(recorded).not.toContain("n/r");
    expect(recorded).toContain("<td>66.7</td>");
  });
});
