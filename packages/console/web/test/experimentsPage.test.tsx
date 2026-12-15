import { describe, it, expect } from "vitest";
import { renderToString } from "react-dom/server";
import { MemoryRouter } from "react-router-dom";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import type { ModuleSummarySlice } from "@console/shared";
import { ExperimentsPage, lastTradedOf, shownExperiments } from "../src/pages/Experiments/ExperimentsPage";

describe("an experiment switched off", () => {
  const on = (pmcc: boolean) =>
    ({
      ok: true,
      capabilities: {},
      modules: Object.fromEntries(
        ["pmcc", "calendars", "curve", "contango", "weeklyput", "automations"].map((m) => [
          m,
          { configured: true, enabled: m === "pmcc" ? pmcc : true, missing: [] },
        ]),
      ),
      services: {},
      features: {},
    }) as unknown as Parameters<typeof shownExperiments>[0];

  it("loses its card with its pages, and an unread answer shows every card", () => {
    // Automations left the page for the rail (2026-11-18).
    expect(shownExperiments(on(false)).map((e) => e.id)).toEqual(["calendars", "curve", "contango", "weeklyput"]);
    expect(shownExperiments(on(true)).map((e) => e.id)).toEqual(["pmcc", "calendars", "curve", "contango", "weeklyput"]);
    expect(shownExperiments(undefined)).toHaveLength(5);
  });
});

/**
 * The paper-only experiments on
 * one page, a card each, every figure the module's own summary read.
 */

const render = () =>
  renderToString(
    <QueryClientProvider client={new QueryClient()}>
      <MemoryRouter>
        <ExperimentsPage />
      </MemoryRouter>
    </QueryClientProvider>,
  ).replace(/<!-- -->/g, "");

describe("the Experiments page", () => {
  it("has a card for each experiment, with its tested status and links into its own pages", () => {
    const html = render();
    for (const id of ["pmcc", "calendars", "curve", "contango"]) {
      expect(html).toContain(`data-experiment="${id}"`);
      expect(html).toContain(`href="/${id}/positions"`);
    }
    expect(html).toContain("drawdown, not return"); // contango's status line
  });

  it("has no card for the retired flies", () => {
    expect(render()).not.toContain('data-experiment="flies"');
  });

  it("names the last traded day only when it is not today", () => {
    const day = (from: string) => ({ window: { label: "day", from, to: from } }) as unknown as ModuleSummarySlice;
    expect(lastTradedOf(day("2026-10-19"), "2026-10-30")).toBe("2026-10-19");
    expect(lastTradedOf(day("2026-10-30"), "2026-10-30")).toBeNull();
    expect(lastTradedOf(undefined, "2026-10-30")).toBeNull();
  });
});
