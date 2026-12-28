import { describe, expect, it } from "vitest";
import { renderToString } from "react-dom/server";
import { MemoryRouter } from "react-router-dom";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import type { ModuleSummarySlice } from "@console/shared";
import { ModuleSummary } from "../src/components/summary/ModuleSummary";

const slice: ModuleSummarySlice = {
  module: "ladder",
  mode: "paper",
  window: { from: "2026-12-04", to: "2026-12-04", label: "day" },
  session: { day: "2026-12-04", prev: null, next: null },
  unit: "one lot",
  hero: { net: 305.63, gross: 400, costs: [], trades: 1, wins: 1, sessions: 1, daysWon: 1, daysLost: 0, open: 0 },
  tiles: [],
  gauges: [],
  breakdowns: [{ title: "by exit", column: "exit", rows: [] }] as unknown as ModuleSummarySlice["breakdowns"],
  arms: [],
  notes: [],
};
const page = (s: ModuleSummarySlice) => {
  const client = new QueryClient();
  client.setQueryData(["module-summary", "ladder", "paper", "day", null, null, null, null], s);
  return renderToString(
    <QueryClientProvider client={client}>
      <MemoryRouter>
        <ModuleSummary module="ladder" mode="paper" />
      </MemoryRouter>
    </QueryClientProvider>,
  );
};

describe("a module's summary", () => {
  it("draws the window's breakdowns, then its arms", () => {
    const out = page(slice);
    expect(out).toContain("by exit");
    expect(out.indexOf("Where did the result come from?")).toBeGreaterThan(0);
    expect(out.indexOf("Which arm made it?")).toBeGreaterThan(out.indexOf("Where did the result come from?"));
  });

  it("asks nothing of the breakdowns where the module gives none", () => {
    const out = page({ ...slice, breakdowns: [] });
    expect(out).not.toContain("Where did the result come from?");
    expect(out).toContain("Which arm made it?");
  });
});
