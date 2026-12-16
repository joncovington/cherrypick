import { describe, it, expect } from "vitest";
import { renderToString } from "react-dom/server";
import type { TradeReport, TradeReportPayload } from "@console/shared";
import { TradeReportView, defaultScope } from "../src/pages/Meic/MeicTradeReport";
import fixture from "./fixtures/meic-trade-report.json";

const payload = fixture as unknown as TradeReportPayload;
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

  it("opens on the picked arm, else the pooled scope", () => {
    expect(defaultScope(payload, null, null)).toBe(0);
    expect(defaultScope(payload, "arm-a", null)).toBe(1);
    expect(defaultScope(payload, "nope", null)).toBe(0);
  });
});
