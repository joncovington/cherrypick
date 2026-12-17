import { describe, it, expect } from "vitest";
import { renderToString } from "react-dom/server";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import type { BridgedResult, StudyRow, StudyTradeReportPayload, TradeReport } from "@console/shared";
import { StudyTradeReportTab } from "../src/pages/Backtest/StudyTradeReport";
import { DIALOG_TABS } from "../src/pages/Backtest/StudyCards";
import fixture from "./fixtures/meic-trade-report.json";

/** A study's Trades tab draws the backtest's report of one arm on one judged window and works nothing
 *  out. Invented figures: the MEIC fixture's scopes, relabelled as a backtest's. */

const scopes = (fixture as unknown as { scopes: TradeReport[] }).scopes;
const asBacktest = (r: TradeReport, arm: string): TradeReport => ({
  ...r,
  scope: { mode: "backtest", name: `${arm} · judged`, arm, window: "judged", part: 0 },
});

function render(result: BridgedResult<StudyTradeReportPayload>): string {
  const c = new QueryClient();
  c.setQueryData(["bridged", "backtest", "study-trade-report", "item7", "", ""], result);
  const row = { study: "item7" } as unknown as StudyRow;
  return renderToString(
    <QueryClientProvider client={c}>
      <StudyTradeReportTab row={row} />
    </QueryClientProvider>,
  ).replace(/<!--\s*-->/g, "");
}

const payload = (report: TradeReport, cutBefore: string | null = null): BridgedResult<StudyTradeReportPayload> => ({
  ok: true,
  data: {
    study: "item7",
    scopes: [
      { name: "hold · judged", arm: "hold", window: "judged", part: 0, trades: 60 },
      { name: "stop · judged", arm: "stop", window: "judged", part: 0, trades: 20 },
    ],
    report,
    cutBefore,
  },
  error: null,
});

describe("the Trades tab", () => {
  it("sits after the Report tab in the study lightbox", () => {
    const ids = DIALOG_TABS.map((t) => t.id);
    expect(ids.indexOf("trades")).toBe(ids.indexOf("report") + 1);
  });

  it("lists each scope as a chip and draws the picked one", () => {
    const html = render(payload(asBacktest(scopes[0] as TradeReport, "hold")));
    expect(html).toContain("hold · judged · 60");
    expect(html).toContain("stop · judged · 20");
    expect(html).toMatch(/aria-pressed="true"[^>]*>hold · judged/);
    expect(html).toContain("Fill and cost model");
  });

  it("says how many of 50 trades a withheld scope has", () => {
    const html = render(payload(asBacktest(scopes[1] as TradeReport, "stop")));
    expect(html).toContain("20 of 50 trades");
  });

  it("names a seen holdout's cut", () => {
    expect(render(payload(asBacktest(scopes[0] as TradeReport, "hold"), "2021-01-01"))).toContain("holdout from 2021-01-01 seen");
  });

  it("shows the refusal's words", () => {
    const html = render({ ok: false, data: null, error: "its nets are returns on buying power, not dollars" });
    expect(html).toContain("its nets are returns on buying power, not dollars");
  });
});
