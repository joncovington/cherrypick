import { describe, it, expect } from "vitest";
import { renderToString } from "react-dom/server";
import type { StudyLongRunYear, StudyReport, StudyReportArm } from "@console/shared";
import {
  ADVICE_WORD,
  BASELINE_ROW,
  LongRun,
  ReportBody,
  baselineRisk,
  measureT,
  measureValue,
  sessionsWords,
  windowFill,
} from "../src/pages/Backtest/StudyReport";
import { mondayOf } from "../src/pages/Backtest/StudyWeek";
import { DIALOG_TABS } from "../src/pages/Backtest/StudyCards";

/**
 * A study's Report tab prints the orchestrator's report (`study-report`) and works nothing out: the
 * reading and advice are its words, the chart its figures on the measure picked. Invented figures.
 */

function arm(over: Partial<StudyReportArm>): StudyReportArm {
  return {
    arm: "wide",
    group: "arms",
    window: "design",
    file: "study-design.json",
    mean: 12,
    t: 2.1,
    n: 40,
    p: null,
    verdict: "fail",
    sessions: 100,
    entryRate: 0.4,
    netPerTrade: 30,
    netPerTradeDerived: true,
    perRisk: 0.02,
    perRiskBase: 0.03,
    paired: { mean: 2, t: 0.5, n: 100, p: 0.3 },
    pairedVs: "base",
    pairedBoth: { mean: 20, t: 3, n: 40, p: 0.001 },
    ...over,
  };
}

const REPORT: StudyReport = {
  study: "item7",
  provisional: true,
  windows: ["design", "holdout"],
  arms: [arm({}), arm({ window: "holdout", mean: -3, paired: { mean: -1, t: -0.2, n: 50, p: 0.6 }, pairedBoth: null })],
  comparisons: [],
  verdicts: [],
  measures: [
    { key: "paired", label: "Gain over baseline", note: "The arm minus its baseline.", t: "paired" },
    { key: "per_risk", label: "Return on buying power", note: "Net over buying power.", t: null },
  ],
  gates: [{ key: "stabilization", name: "Stabilization gate", text: "Waits for **two** flat bars." }],
  reading: [{ kind: "trades_less", text: "**wide trades better but trades less (design).**" }],
  advice: [{ kind: "new_study", text: "Declare a fallback study: take **wide** first.", why: "wide beats the baseline when both trade" }],
  failedSteps: [],
  longRun: [],
};

describe("the Report tab", () => {
  it("sits beside the overview in the study lightbox", () => {
    expect(DIALOG_TABS.map((t) => t.id)).toEqual(["overview", "report", "declaration", "grid", "queue"]);
  });

  it("prints the reading, the advice with its reason, the gates, the chart and the arm table", () => {
    const html = renderToString(<ReportBody report={REPORT} />);
    expect(html).toContain("What the figures say");
    expect(html).toContain("<strong>wide trades better but trades less (design).</strong>");
    expect(html).toContain("What to do next");
    expect(html).toContain(ADVICE_WORD.new_study);
    expect(html).toContain("Why: wide beats the baseline when both trade.");
    expect(html).toContain("Suggestions only");
    expect(html).toContain("Stabilization gate");
    expect(html).toContain("<strong>two</strong>");
    // The first measure is shown, with its t-statistic chart.
    expect(html).toContain("The arm minus its baseline.");
    expect(html).toContain("t-statistic");
    // Net per trade worked out from net per session is marked; the baseline's return on BP beside.
    expect(html).toContain("≈30.00");
    expect(html).toContain("(3.00%)");
  });

  it("says so when there is nothing to act on, and draws no chart without figures", () => {
    const html = renderToString(<ReportBody report={{ ...REPORT, advice: [], arms: [], measures: [] }} />);
    expect(html).toContain("Nothing to act on");
    expect(html).not.toContain("Every arm, by window");
    expect(html).not.toContain("Arm table");
  });

  it("draws the baseline's return on buying power as its own row, one bar per window", () => {
    const report: StudyReport = {
      ...REPORT,
      arms: [arm({ perRiskBase: 0.03 }), arm({ window: "holdout", perRisk: 0.01, perRiskBase: 0.02 })],
      measures: [{ key: "per_risk", label: "Return on buying power", note: "n", t: null }],
    };
    expect(baselineRisk(report, "design")).toBe(3);
    expect(baselineRisk(report, "holdout")).toBe(2);
    expect(baselineRisk(report, "whole")).toBeNull();
    const html = renderToString(<ReportBody report={report} />);
    expect(html).toContain(`>${BASELINE_ROW}</text>`);
    expect(html).toContain(`${BASELINE_ROW} · design: 3.00`);
    expect(html).toContain(`${BASELINE_ROW} · holdout: 2.00`);
    // Another measure has no baseline row.
    expect(renderToString(<ReportBody report={REPORT} />)).not.toContain(`>${BASELINE_ROW}</text>`);
  });

  it("reads each measure off the arm as the orchestrator stated it", () => {
    const a = arm({});
    expect(measureValue(a, "paired")).toBe(2);
    expect(measureValue(a, "paired_both")).toBe(20);
    expect(measureValue(a, "per_risk")).toBe(2);
    expect(measureValue(a, "entry_rate")).toBe(0.4);
    expect(measureT(a, "paired_both")).toBe(3);
    expect(measureT(a, null)).toBeNull();
    expect(windowFill(["design", "holdout"], "holdout")).toBe("var(--chart-orange)");
  });
});

describe("This week", () => {
  it("starts on the Monday of the week, a Monday itself included", () => {
    expect(mondayOf(new Date("2026-11-07T12:00:00Z"))).toBe("2026-11-02"); // Saturday
    expect(mondayOf(new Date("2026-11-08T12:00:00Z"))).toBe("2026-11-02"); // Sunday
    expect(mondayOf(new Date("2026-11-02T09:00:00Z"))).toBe("2026-11-02");
    expect(mondayOf(new Date("2026-01-01T09:00:00Z"))).toBe("2025-12-29");
  });
});

describe("gains and losses in the report's tables", () => {
  it("are coloured with the console's own classes", () => {
    const html = renderToString(<ReportBody report={REPORT} />);
    // The design row's mean (12) and the holdout's (-3); the holdout's paired difference (-1).
    expect(html).toMatch(/<td class="pnl-pos">12\.0?0?<\/td>/);
    expect(html).toMatch(/<td class="pnl-neg">-3\.0?0?<\/td>/);
    expect(html).toContain('<span class="pnl-neg">-1.00</span>');
    expect(html).not.toMatch(/class="(pos|neg)"/);
  });
});

describe("the long run, year by year", () => {
  const y = (over: Partial<StudyLongRunYear>): StudyLongRunYear => ({
    year: 2021,
    weekdays: ["Mon", "Wed", "Fri"],
    from: null,
    to: null,
    n: 150,
    net: 1234.5,
    drawdown: -400,
    market: "rising, calm",
    ...over,
  });
  const EVERY = ["Mon", "Tue", "Wed", "Thu", "Fri"];

  it("words each year's sessions as the mockup does", () => {
    expect(sessionsWords(y({}))).toBe("Mon Wed Fri");
    expect(sessionsWords(y({ weekdays: EVERY, from: "2022-05-03" }))).toBe("every day from May");
    expect(sessionsWords(y({ weekdays: EVERY }))).toBe("every day");
    expect(sessionsWords(y({ weekdays: EVERY, to: "2026-12-04" }))).toBe("to Dec 4");
    expect(sessionsWords(y({ to: "2026-12-04" }))).toBe("Mon Wed Fri to Dec 4");
    expect(sessionsWords(y({ weekdays: EVERY, from: "2026-03-02", to: "2026-12-04" }))).toBe("every day from Mar to Dec 4");
  });

  it("draws each year, the whole run, and where it stops; nothing when the study wrote none", () => {
    const html = renderToString(
      <LongRun
        tables={[
          {
            file: "results.json",
            arms: [
              {
                arm: "wide",
                years: [y({}), y({ year: 2022, weekdays: EVERY, net: -310.5, drawdown: -900, market: null, to: "2022-12-30" })],
                all: { years: 2, n: 300, net: 924, drawdown: -1300 },
                leftOut: [{ from: "2023-01-01", before: null }],
              },
            ],
          },
        ]}
      />,
    );
    expect(html).toContain("The long run, year by year");
    expect(html).toContain("+$1,234.50");
    expect(html).toContain("-$310.50");
    expect(html).toContain("rising, calm");
    expect(html).toContain("to Dec 30");
    expect(html).toContain("2 years");
    expect(html).toContain("-$1,300.00");
    expect(html).toContain("never judged");
    expect(html).toContain("It stops at 2023-01-01");
    expect(html).toContain('<td class="pnl-pos">+$1,234.50</td>');
    expect(html).toContain('<td class="pnl-neg">-$1,300.00</td>');
    // One arm needs no name above its table.
    expect(html).not.toContain("card-subhead");
    expect(renderToString(<LongRun tables={[]} />)).toBe("");
    expect(renderToString(<ReportBody report={REPORT} />)).not.toContain("The long run");
    const tables = [
      {
        file: "results.json",
        arms: [{ arm: "wide", years: [y({})], all: { years: 1, n: 150, net: 1234.5, drawdown: -400 }, leftOut: [] }],
      },
    ];
    expect(renderToString(<ReportBody report={{ ...REPORT, longRun: tables }} />)).toContain("The long run, year by year");
  });
});
