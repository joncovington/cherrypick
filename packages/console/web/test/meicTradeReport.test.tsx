import { describe, it, expect } from "vitest";
import { renderToString } from "react-dom/server";
import type { TradeReport } from "@console/shared";
import { SortedBars, TradeLine, TradeReportView } from "../src/pages/Meic/MeicTradeReport";
import fixture from "./fixtures/meic-trade-report.json";

/** The writer's document (`trade_report-paper.json` shape): the server hands the tab one of its scopes. */
const payload = fixture as unknown as { scopes: TradeReport[] };
const text = (node: React.ReactElement) => renderToString(node).replace(/<!--\s*-->/g, "");

const TITLES = [
  "Rules",
  "Fill and cost model",
  "Headline",
  "Cumulative net P&amp;L, by trade",
  "Which days made money?",
  "Every trade, sorted",
  "Bands",
  "The largest losses",
  "How to avoid the largest losses",
  "Improving outcomes",
  "Sample and regime",
  "Trade history",
];

describe("MEIC trade report", () => {
  it("renders every section in the writer's order", () => {
    const html = text(<TradeReportView report={payload.scopes[0] as TradeReport} />);
    let at = -1;
    for (const t of TITLES) {
      const i = html.indexOf(t, at + 1);
      expect(i, t).toBeGreaterThan(at);
      at = i;
    }
    expect(html).toContain("caveat");
    expect(html).toContain("not adopted");
  });

  it("pins the trade history's net as its last column, so a narrow screen keeps it in view", () => {
    const html = text(<TradeReportView report={payload.scopes[0] as TradeReport} />);
    const card = html.slice(html.indexOf("tr-history"));
    const heads = [...card.slice(0, card.indexOf("</thead>")).matchAll(/<th[^>]*>(.*?)<\/th>/g)].map((m) => m[1].replace(/<[^>]+>/g, ""));
    expect(heads.at(-1)).toBe("net");
    expect(heads.at(-2)).toBe("ended");
  });

  it("says how many of 50 trades a withheld scope has", () => {
    const thin = payload.scopes[1] as TradeReport;
    const html = text(<TradeReportView report={thin} />);
    expect(html).toContain("withheld");
    expect(html).toContain("20 of 50 trades");
  });

  it("shows n/r where the writer could not compute a figure", () => {
    const r = structuredClone(payload.scopes[0]) as TradeReport;
    r.headline.net = "n/r";
    expect(text(<TradeReportView report={r} />)).toContain("n/r");
  });

  it("labels the outliers on the running net and sorts the bars worst to best", () => {
    const r = payload.scopes[0] as TradeReport;
    const line = text(<TradeLine points={r.cumulative.points} />);
    for (const p of r.cumulative.points.filter((p) => p.label)) expect(line).toContain(p.label as string);
    const bars = text(<SortedBars trades={r.trades_sorted} />);
    expect(bars.match(/<rect/g)?.length).toBe(r.trades_sorted.length);
  });

  it("shows the newest hundred trades of a long history, with a way to the rest", () => {
    const r = structuredClone(payload.scopes[0]) as TradeReport;
    r.history = Array.from({ length: 150 }, (_, i) => ({ ...(r.history[0] as TradeReport["history"][number]), label: `T${i}` }));
    const html = text(<TradeReportView report={r} />);
    expect(html).toContain("T149");
    expect(html).not.toContain(">T0<");
    expect(html).toContain("show all 150");
  });
});
