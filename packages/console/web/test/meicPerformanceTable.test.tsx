import { describe, it, expect } from "vitest";
import { renderToString } from "react-dom/server";
import { MemoryRouter } from "react-router-dom";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { meicSetApartGroup, type ModulePerformanceResult } from "@console/shared";
import { MEIC_SLIDES, NAV_DECL } from "../src/lightbox/navGroups";
import { PerformanceSlide } from "../src/components/performance/PerformanceSlide";

const html = (el: React.ReactElement, client = new QueryClient()) =>
  renderToString(
    <QueryClientProvider client={client}>
      <MemoryRouter>{el}</MemoryRouter>
    </QueryClientProvider>,
  )
    .replace(/<!--\s*-->/g, "")
    .replace(/ data-discover="true"/g, "");

describe("MEIC's shared performance view", () => {
  it("draws no per-arm cards where the module compares its arms in a table of its own", () => {
    const perf: ModulePerformanceResult = {
      ok: true,
      module: "meic",
      mode: "paper",
      schema: "meic_ic",
      era: { key: "current", from: null, note: null, moduleEra: null },
      nRecords: 2,
      groups: [{ tag: "control", reading: { sample: 2 }, sessionNets: [["2026-11-20", 10]], tradeNets: [5, 5] }],
      exitReasons: [],
      heldBack: [],
      pairs: [],
      breaks: [],
      error: null,
    };
    const client = () => {
      const c = new QueryClient();
      c.setQueryData(["performance", "meic", "current", "paper"], perf);
      return c;
    };
    expect(html(<PerformanceSlide module="meic" />, client())).toContain("How has each arm done?");
    // With every arm and MEIC's rule, control draws beneath on an axis of its own (#1779); a picked arm,
    // or a module with no rule, keeps one axis.
    expect(html(<PerformanceSlide module="meic" armCards={false} setApart={meicSetApartGroup} />, client())).toContain(
      "set apart, on an axis of their own",
    );
    expect(html(<PerformanceSlide module="meic" armCards={false} />, client())).not.toContain("set apart, on an axis");
    const out = html(<PerformanceSlide module="meic" armCards={false} />, client());
    expect(out).not.toContain("How has each arm done?");
    expect(out).toContain("cumulative net P&amp;L");
  });

  it("has no analysis tab: each arm's page holds it, and the old address reaches performance", () => {
    expect(MEIC_SLIDES.map((x) => x.id as string)).not.toContain("analysis");
    expect(NAV_DECL.meic.legacy?.["analysis"]).toBe("performance");
  });
});
