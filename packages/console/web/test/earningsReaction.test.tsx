import { describe, it, expect, vi } from "vitest";
import { renderToString } from "react-dom/server";
import type { EarningsHistoryReport } from "@console/shared";
import { EarningsReaction, ReactionChart, ReactionStats } from "../src/pages/Screeners/EarningsReaction";

const history = vi.hoisted(() => ({ reports: [] as EarningsHistoryReport[] }));
vi.mock("../src/lib/api", () => ({
  useEarningsHistory: () => ({
    isLoading: false,
    isError: false,
    data: { symbol: "COST", present: true, builtAt: null, yahoo: "read", reports: history.reports },
  }),
}));

/** The opened row's chart draws what the reader gave: a whisker only where a straddle was read, a note
 *  where a report has no reaction, a Yahoo date marked, and the upcoming straddle last. */

const R = (date: string, over: Partial<EarningsHistoryReport> = {}): EarningsHistoryReport => ({
  date,
  timing: "amc",
  source: "dolt",
  skipped: null,
  openPct: -1,
  highPct: 2,
  lowPct: -3,
  closePct: 1.5,
  straddlePct: 4,
  expiration: "2026-03-20",
  ...over,
});

describe("ReactionChart", () => {
  it("draws each report's date, marks a Yahoo date, and says why a report has no reaction or no chain", () => {
    const html = renderToString(
      <ReactionChart
        reports={[
          R("2025-03-06", { source: "yahoo" }),
          R("2024-05-30", { straddlePct: null }),
          R("2024-02-01", { closePct: null, skipped: "timing unknown" }),
        ]}
        upcoming={{ date: "2026-12-10", pct: 5.2 }}
        selected={0}
        onSelect={() => undefined}
      />,
    );
    expect(html).toContain("Mar 6");
    expect(html).toMatch(/&#x27;25(<!-- -->)? \*/); // the Yahoo date's mark
    expect(html).toContain("no chain");
    expect(html).toContain("timing unknown");
    expect(html).toContain("±5.2%");
    expect(html).toContain("is-selected");
  });

  it("says when the upcoming report has no straddle", () => {
    const html = renderToString(
      <ReactionChart reports={[R("2025-03-06")]} upcoming={{ date: "2026-12-10", pct: null }} selected={null} onSelect={() => undefined} />,
    );
    expect(html).toContain("no straddle");
  });
});

describe("ReactionStats", () => {
  it("shows the shares with their counts and this report against the average", () => {
    const html = renderToString(
      <ReactionStats
        s={{ n: 8, avgStraddlePct: 4.4, avgMovePct: 2.3, closedInside: 0.75, tradedInside: 0.5, medianRatio: 0.48 }}
        upcomingPct={4.4}
      />,
    );
    expect(html).toContain("±4.40%");
    expect(html).toContain("75% · 6 of 8");
    expect(html).toContain("50% · 4 of 8");
    expect(html).toContain("1.00× the average straddle");
  });
});

describe("EarningsReaction", () => {
  it("sums only the reports on screen: the 12 shown, not the two older ones outside", () => {
    const old = [R("2022-03-01", { closePct: -9, lowPct: -10 }), R("2022-06-01", { closePct: 9, highPct: 10 })];
    const recent = Array.from({ length: 12 }, (_, i) => R(`2023-${String(i + 1).padStart(2, "0")}-15`));
    history.reports = [...old, ...recent];
    const html = renderToString(<EarningsReaction symbol="COST" reportDate="2026-12-10" upcomingPct={4} />);
    expect(html).toContain("100% · 12 of 12"); // closed inside, over the 12 shown
    expect(html).toContain("12 reports with a chain");
  });
});
