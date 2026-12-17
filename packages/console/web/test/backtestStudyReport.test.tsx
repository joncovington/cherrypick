import { describe, it, expect } from "vitest";
import { renderToString } from "react-dom/server";
import { MemoryRouter } from "react-router-dom";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import type { StudyLongRunYear, StudyReport, StudyReportArm } from "@console/shared";
import {
  ADVICE_WORD,
  BASELINE_ROW,
  LongRun,
  ReportBody,
  ReportTab,
  baselineRisk,
  measureT,
  measureValue,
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
    expect(DIALOG_TABS.map((t) => t.id)).toEqual(["overview", "report", "trades", "declaration", "grid", "queue"]);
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
    span: "",
    n: 150,
    net: 1234.5,
    drawdown: -400,
    market: "rising, calm",
    against: null,
    ...over,
  });

  const one = (arm: string, leftOut: { from: string | null; before: string | null }[] = []) => ({
    arm,
    years: [y({})],
    all: { years: 1, n: 150, net: 1234.5, drawdown: -400, against: null },
    leftOut,
  });

  it("names each arm above its table when there is more than one, and its file when there are several", () => {
    const stop = { from: "2023-01-01", before: null };
    const twoArms = renderToString(
      <LongRun tables={[{ file: "results.json", arms: [one("wide", [stop]), one("narrow", [stop])], bills: null }]} />,
    );
    expect(twoArms).toContain('<div class="card-subhead">wide</div>');
    expect(twoArms).toContain('<div class="card-subhead">narrow</div>');
    // Each arm says where its own table stops.
    expect(twoArms.split("Not shown, from 2023-01-01").length - 1).toBe(2);
    const twoFiles = renderToString(
      <LongRun
        tables={[
          {
            file: "design.json",
            arms: [
              one("wide", [
                { from: null, before: "2020-01-01" },
                { from: "2023-01-01", before: "2024-01-01" },
              ]),
            ],
            bills: null,
          },
          { file: "holdout.json", arms: [one("wide")], bills: null },
        ]}
      />,
    );
    expect(twoFiles).toContain('<div class="card-subhead">wide · design.json</div>');
    expect(twoFiles).toContain('<div class="card-subhead">wide · holdout.json</div>');
    expect(twoFiles).toContain("Not shown, before 2020-01-01 and 2023-01-01 to 2024-01-01: the verdict did not read it.");
    expect(twoFiles.split("Not shown,").length - 1).toBe(1);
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
                years: [y({}), y({ year: 2022, span: "to Dec 30", net: -310.5, drawdown: -900, market: null })],
                all: { years: 2, n: 300, net: 924, drawdown: -1300, against: null },
                leftOut: [{ from: "2023-01-01", before: null }],
              },
            ],
            bills: null,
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
    expect(html).toContain("Not shown, from 2023-01-01: the verdict did not read it.");
    expect(html).toContain('<td class="pnl-pos">+$1,234.50</td>');
    expect(html).toContain('<td class="pnl-neg">-$1,300.00</td>');
    // Each year's drawdown and the whole run's net are toned; a market the study could not read is a dash.
    expect(html).toContain('<td class="pnl-neg">-$900.00</td>');
    expect(html).toContain('<td class="pnl-pos">+$924.00</td>');
    expect(html).toContain('<td>2022<span class="muted"> to Dec 30</span></td><td class="pnl-neg">-$310.50</td>');
    expect(html).toContain('<td>2021</td><td class="pnl-pos">+$1,234.50</td>');
    expect(html).not.toContain("<th>sessions</th>");
    expect(html).toContain("<td>—</td>");
    expect(html).toContain("<b>ALL</b>");
    expect(html).toContain("every market above");
    // One arm needs no name above its table.
    expect(html).not.toContain("card-subhead");
    expect(renderToString(<LongRun tables={[]} />)).toBe("");
    expect(renderToString(<ReportBody report={REPORT} />)).not.toContain("The long run");
    const tables = [
      {
        file: "results.json",
        arms: [{ arm: "wide", years: [y({})], all: { years: 1, n: 150, net: 1234.5, drawdown: -400, against: null }, leftOut: [] }],
        bills: null,
      },
    ];
    expect(renderToString(<ReportBody report={{ ...REPORT, longRun: tables }} />)).toContain("The long run, year by year");
    // A study under dated splits has no against-bills column and no note about it.
    expect(html).not.toContain("against bills");
    expect(html).not.toContain("Against bills");
    expect(html).not.toContain("study-long-run-bills");
  });

  it("draws a yearly study's years against bills in the verdict colours, with what it means", () => {
    const html = renderToString(
      <LongRun
        tables={[
          {
            file: "results.json",
            arms: [
              {
                arm: "wide",
                years: [
                  y({ against: { words: "held", held: true } }),
                  y({ year: 2022, against: { words: "fell short, a hard year", held: false } }),
                  y({ year: 2023, against: { words: "too few trades", held: null } }),
                  y({ year: 2024 }),
                ],
                all: { years: 4, n: 400, net: 900, drawdown: -1300, against: { words: "held in 1 of 2; 0 of 1 hard", held: false } },
                leftOut: [],
              },
            ],
            bills: { baseline: "control", minTrades: 20 },
          },
        ]}
      />,
    );
    expect(html).toContain("<th>against bills</th>");
    // Only a table with the column is drawn wider (a phone scrolls the rest less).
    expect(html).toContain('<table class="data-table study-long-run-bills">');
    expect(html).toContain('<td class="against-held">held</td>');
    expect(html).toContain('<td class="against-short">fell short, a hard year</td>');
    expect(html).toContain('<td class="muted">too few trades</td>');
    expect(html).toContain('<td class="against-short">held in 1 of 2; 0 of 1 hard</td>');
    // A year the study wrote no word for is a dash, so the column stays whole.
    expect(html).toContain("<td>rising, calm</td><td>—</td></tr>");
    expect(html).toContain("A hard year is one the control arm lost. A year with fewer than 20 trades is shown and not counted.");
  });

  it("draws the column when only the years, or only the whole run, carry a word, and the note from any table", () => {
    const held = { words: "held", held: true };
    const arm = (years: StudyLongRunYear["against"], all: StudyLongRunYear["against"]) => ({
      arm: "wide",
      years: [y({ against: years })],
      all: { years: 1, n: 150, net: 1234.5, drawdown: -400, against: all },
      leftOut: [],
    });
    for (const a of [arm(held, null), arm(null, held)]) {
      expect(renderToString(<LongRun tables={[{ file: "results.json", arms: [a], bills: null }]} />)).toContain("<th>against bills</th>");
    }
    const note = renderToString(
      <LongRun
        tables={[
          { file: "design.json", arms: [arm(held, held)], bills: null },
          { file: "results.json", arms: [arm(held, held)], bills: { baseline: "control", minTrades: 20 } },
        ]}
      />,
    );
    expect(note).toContain("A hard year is one the control arm lost.");
  });

  const BANDS = {
    words: null,
    rows: [
      { band: "low", top: 18, n: 120, net: 900, mean: 7.5, t: 1.42 },
      { band: "elevated", top: 25, n: 22, net: -310, mean: -14.09, t: null },
      { band: "crisis", top: null, n: 0, net: null, mean: null, t: null },
    ],
  };
  const REFERENCE = {
    bar: 2,
    ratio: 1.37,
    why: null,
    market: { symbol: "SPY", from: "2020-01-03", to: "2026-12-11", weeks: 362, ratio: 3.81, words: null },
  };

  it("draws an arm's VIX bands in place of its years, with the whole run under them", () => {
    const html = renderToString(<LongRun tables={[{ file: "results.json", arms: [{ ...one("wide"), bands: BANDS }], bills: null }]} />);
    expect(html).toContain("The long run, by VIX band");
    expect(html).not.toContain("rising, calm");
    expect(html).toContain("<th>VIX band</th><th>trades</th><th>net</th><th>mean</th><th>capital t</th>");
    expect(html).toMatch(/low<span class="muted"> to 18<\/span><\/td><td>120<\/td>/);
    expect(html).toContain("<td>1.42</td>");
    // Under the kit's floor of trades the band's t is a dash, and an empty band is its count alone.
    expect(html).toMatch(/<td>22<\/td><td class="[^"]*">[^<]*310\.00<\/td><td class="[^"]*">[^<]*14\.09<\/td><td>—<\/td>/);
    expect(html).toMatch(/<td>crisis<\/td><td>0<\/td><td[^>]*>—<\/td><td[^>]*>—<\/td><td>—<\/td>/);
    expect(html).toMatch(/<b>ALL<\/b><\/td><td>150<\/td>/);
  });

  it("keeps the year table under the yearly rule and for a result with no bands, the bands under the years", () => {
    const held = { words: "held", held: true };
    const yearly = {
      ...one("wide"),
      years: [y({ against: held })],
      bands: BANDS,
    };
    const html = renderToString(<LongRun tables={[{ file: "results.json", arms: [yearly], bills: null }]} />);
    expect(html).toContain("The long run, year by year");
    expect(html).toContain("rising, calm");
    expect(html.indexOf("rising, calm")).toBeLessThan(html.indexOf("<th>VIX band</th>"));

    const old = renderToString(<LongRun tables={[{ file: "results.json", arms: [one("wide")], bills: null }]} />);
    expect(old).toContain("rising, calm");
    expect(old).not.toContain("VIX band");

    const words = { rows: [], words: "no Cboe VIX history in the market files" };
    const unread = renderToString(<LongRun tables={[{ file: "results.json", arms: [{ ...one("wide"), bands: words }], bills: null }]} />);
    expect(unread).toContain("rising, calm");
    expect(unread).toContain("no Cboe VIX history in the market files");
  });

  it("sets the arm's tail ratio beside the market's over the same window, or the study's words", () => {
    const html = renderToString(
      <LongRun tables={[{ file: "results.json", arms: [{ ...one("wide"), bands: BANDS, tailReference: REFERENCE }], bills: null }]} />,
    );
    expect(html).toContain("<th>tail ratio</th><th>judged under</th><th>holding SPY</th><th>window</th>");
    expect(html).toContain("<td>1.37</td><td>2.0</td><td>3.81</td><td>2020-01-03 to 2026-12-11</td>");

    const none = {
      bar: 1,
      ratio: null,
      why: "mean net is not positive",
      market: { symbol: "SPY", from: null, to: null, weeks: null, ratio: null, words: "no closes over the window" },
    };
    const said = renderToString(
      <LongRun tables={[{ file: "results.json", arms: [{ ...one("wide"), tailReference: none }], bills: null }]} />,
    );
    expect(said).toContain("<td>mean net is not positive</td><td>1.0</td><td>no closes over the window</td><td>—</td>");
    expect(said).toContain("rising, calm");
  });
});

describe("the Report tab's compare link", () => {
  const render = (on: boolean, comparable: boolean) => {
    const c = new QueryClient();
    c.setQueryData(["features"], { ok: true, capabilities: {}, modules: {}, services: {}, features: { backtest_results: on } });
    c.setQueryData(["bridged", "backtest", "study-report", "item7"], { ok: true, data: REPORT, error: null });
    c.setQueryData(["bridged", "study-compare-list"], {
      ok: true,
      data: { fill: "model", columns: [], studies: [{ study: "item7", comparable }], definitions: [], withheld: false },
      error: null,
    });
    const row = { study: "item7" } as unknown as Parameters<typeof ReportTab>[0]["row"];
    return renderToString(
      <QueryClientProvider client={c}>
        <MemoryRouter>
          <ReportTab row={row} />
        </MemoryRouter>
      </QueryClientProvider>,
    );
  };

  it("links to Compare › studies only while the gate is open and the study can be compared", () => {
    expect(render(true, true)).toContain('href="/compare/studies?s=item7"');
    expect(render(true, false)).not.toContain("/compare/studies");
    expect(render(false, true)).not.toContain("/compare/studies");
  });
});
