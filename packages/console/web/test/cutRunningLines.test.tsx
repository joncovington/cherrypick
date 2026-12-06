import { describe, it, expect, vi } from "vitest";
import { renderToString } from "react-dom/server";
import { MemoryRouter } from "react-router-dom";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import type { ModulePerformanceGroup, ModulePerformanceResult } from "@console/shared";

// The drawdown chart draws only in a browser; here it prints the points it was handed, so what the
// card gives it is readable from the markup.
vi.mock("../src/components/performance/UnderwaterChart", () => ({
  UnderwaterChart: ({ depths }: { depths: Array<[string, number]> }) => (
    <i data-chart-points={String(depths.length)} data-chart-last={depths.at(-1)?.[0] ?? ""} />
  ),
}));

const { UnderwaterCard } = await import("../src/components/performance/UnderwaterCard");
const { PerformanceSlide } = await import("../src/components/performance/PerformanceSlide");

const SERIES: Array<[string, number]> = [
  ["2026-11-16", 0],
  ["2026-11-17", -42.5],
  ["2026-11-18", -10],
  ["2026-11-19", -80],
];
const U = { series: SERIES, current: -80, max: -80, typical: -42.5, recovery_days: null, episodes: 1, closed: 0 };
const CUT = { session: "2026-11-18", records: 1 };

describe("the drawdown chart is handed the cut series (#1858)", () => {
  it("draws the points before the cut, and every point when there is none", () => {
    const cut = renderToString(<UnderwaterCard u={U} firstUnscored={CUT} />);
    expect(cut).toContain('data-chart-points="2"');
    expect(cut).toContain('data-chart-last="2026-11-17"');
    expect(renderToString(<UnderwaterCard u={U} firstUnscored={undefined} />)).toContain('data-chart-points="4"');
  });
});

describe("a module's performance tab passes where an arm's net stops (#1858)", () => {
  const group = {
    tag: "bp-25k",
    reading: { sample: 4 },
    sessionNets: SERIES.map(([s], i) => [s, 10 - i * 20]),
    tradeNets: [1, 2, 3, 4],
    underwater: U,
    firstUnscored: CUT,
  } as unknown as ModulePerformanceGroup;
  const perf = {
    ok: true,
    module: "meic",
    mode: "paper",
    schema: "meic_ic",
    era: { key: "current", from: null, note: null, moduleEra: null },
    nRecords: 4,
    groups: [group],
    exitReasons: [],
    heldBack: [],
    pairs: [],
    breaks: [],
    excursions: { ok: false },
    regime: { ok: true, labels: {} },
    error: null,
  } as unknown as ModulePerformanceResult;

  it("to the drawdown under the cumulative chart and to the regime card", () => {
    const c = new QueryClient();
    c.setQueryData(["performance", "meic", "current", "paper"], perf);
    const out = renderToString(
      <QueryClientProvider client={c}>
        <MemoryRouter>
          <PerformanceSlide module="meic" armCards={false} arm="bp-25k" />
        </MemoryRouter>
      </QueryClientProvider>,
    ).replace(/<!--\s*-->/g, "");
    expect(out).toContain("the drawdown chart stops before that session");
    expect(out).toContain('data-chart-last="2026-11-17"');
    expect(out).toContain("its running net stops before that session");
  });
});
