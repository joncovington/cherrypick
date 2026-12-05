import { describe, it, expect, vi } from "vitest";
import { renderToString } from "react-dom/server";
import { MemoryRouter } from "react-router-dom";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { meicSetApartGroup, type ModulePerformanceGroup, type ModulePerformanceResult } from "@console/shared";

// Each cumulative card renders the arms it was handed and its first colour, so the split is readable
// from the markup (the chart itself draws only in a browser).
vi.mock("../src/components/performance/CumulativeCard", async (real) => ({
  ...(await real<typeof import("../src/components/performance/CumulativeCard")>()),
  CumulativeCard: ({ groups, firstColour }: { groups: ModulePerformanceGroup[]; firstColour?: number }) => (
    <i data-arms={groups.map((g) => g.tag).join(",")} data-first={String(firstColour ?? 0)} />
  ),
}));

const { PerformanceSlide } = await import("../src/components/performance/PerformanceSlide");
const { colourSlot } = await import("../src/components/performance/CumulativeCard");
const { ARM_COLORS } = await import("../src/components/chart/tokens");
const { MeicLightbox } = await import("../src/lightbox/manifests/MeicLightbox");

const group = (tag: string, net: number): ModulePerformanceGroup =>
  ({ tag, reading: { sample: 2 }, sessionNets: [["2026-11-20", net]], tradeNets: [net / 2, net / 2] }) as ModulePerformanceGroup;

function render(el: React.ReactElement): string {
  const perf = {
    ok: true,
    module: "meic",
    mode: "paper",
    schema: "meic_ic",
    era: { key: "current", from: null, note: null, moduleEra: null },
    nRecords: 8,
    groups: [group("control", 5000), group("bp-25k", 40), group("advised:late", 3000), group("bp-10k", 20)],
    exitReasons: [],
    heldBack: [],
    pairs: [],
    breaks: [],
    excursions: { ok: false },
    error: null,
  } as unknown as ModulePerformanceResult;
  const c = new QueryClient();
  c.setQueryData(["performance", "meic", "current", "paper"], perf);
  return renderToString(
    <QueryClientProvider client={c}>
      <MemoryRouter>{el}</MemoryRouter>
    </QueryClientProvider>,
  );
}

const cards = (out: string) => [...out.matchAll(/data-arms="([^"]*)" data-first="(\d+)"/g)].map((m) => [m[1], m[2]]);

describe("the cumulative cards MEIC's slide hands its arms to (#1779)", () => {
  it("gives the arms the first card and the set-apart arms the second, coloured on from the first", () => {
    const out = render(<PerformanceSlide module="meic" armCards={false} setApart={meicSetApartGroup} />);
    expect(cards(out)).toEqual([
      ["bp-25k,bp-10k", "0"],
      ["control,advised:late", "2"],
    ]);
  });

  it("keeps one card for a picked arm, set-apart reference line and all", () => {
    const out = render(<PerformanceSlide module="meic" armCards={false} arm="bp-25k" setApart={meicSetApartGroup} />);
    expect(cards(out)).toHaveLength(1);
    expect(out).not.toContain("set apart, on an axis");
  });

  it("colours a second card's lines on from the first's, wrapping round the palette", () => {
    expect([colourSlot(0, 1), colourSlot(2, 0), colourSlot(ARM_COLORS.length - 1, 1)]).toEqual([1, 2, 0]);
  });

  it("is what MEIC's performance tab draws: the lightbox hands the slide MEIC's rule", () => {
    expect(cards(render(<MeicLightbox slide="performance" />))).toEqual([
      ["bp-25k,bp-10k", "0"],
      ["control,advised:late", "2"],
    ]);
  });
});
