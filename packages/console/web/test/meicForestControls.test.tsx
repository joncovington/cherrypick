import { describe, expect, it } from "vitest";
import { renderToString } from "react-dom/server";
import { MemoryRouter } from "react-router-dom";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { MeicForestCard, realisedTotal } from "../src/pages/Meic/MeicForestCard";

/**
 * MEIC's forest keeps the chart wide on a phone (2026-11-07): its x width, y scale, y range and
 * per-condor switch sit behind filter & sort with a summary line, as the flies forest's do, instead of
 * four selects stacked in the card's head above a squeezed chart.
 */
const html = () =>
  renderToString(
    <QueryClientProvider client={new QueryClient()}>
      <MemoryRouter>
        <MeicForestCard mode="paper" scope={{ day: null, symbol: null, profile: null, era: null }} />
      </MemoryRouter>
    </QueryClientProvider>,
  ).replace(/<!-- -->/g, "");

describe("the MEIC forest's controls", () => {
  it("sit behind filter & sort, with what is on said in the summary line", () => {
    const out = html();
    expect(out).toContain('aria-label="Filter and sort"');
    expect(out).not.toContain("<select");
    for (const part of ["x width auto", "book total", "y range auto", "each condor shown"]) expect(out).toContain(part);
  });
});

describe("the MEIC forest's realised figures (#1829)", () => {
  const arm = (name: string, realisedNet: number | null) => ({
    arm: name,
    positions: [{ icOrderId: `${name}-1`, putStrike: 6600, callStrike: 6700, wingWidth: 10, netCredit: 1, quantity: 1 }],
    prices: [6550, 6650, 6750],
    pnl: [-900, 100, -900],
    outcome: { entered: 1, stopped: 0, expired: 1, open: 0, realisedNet },
    perPosition: [],
  });
  const scope = { day: null, symbol: null, profile: null, era: null };
  const render = (arms: ReturnType<typeof arm>[]) => {
    const client = new QueryClient();
    client.setQueryData(["meic-forest", "paper", scope, null], {
      mode: "paper",
      tradeDate: "2026-12-03",
      symbol: "SPX",
      symbols: ["SPX"],
      tradesToday: 2,
      openPositions: 0,
      asEntered: arms,
      arms: [],
      releasedStrikes: [],
      lastSpot: null,
    });
    return renderToString(
      <QueryClientProvider client={client}>
        <MemoryRouter>
          <MeicForestCard mode="paper" scope={scope} />
        </MemoryRouter>
      </QueryClientProvider>,
    ).replace(/<!-- -->/g, "");
  };
  it("totals the realised net only while every arm's is recorded", () => {
    expect(realisedTotal([arm("bp-25k", 50), arm("bp-10k", 97)])).toBe(147);
    expect(realisedTotal([arm("bp-25k", null), arm("bp-10k", 97)])).toBeNull();
    expect(realisedTotal([])).toBeNull();
  });
  it("reads an arm with a condor without fees made n/r in the legend", () => {
    const out = render([arm("bp-25k", null), arm("bp-10k", 97)]);
    expect(out).toContain('bp-25k — 1 condor<span class="muted"> · made n/r (fees not recorded)</span>');
    expect(out).toContain('bp-10k — 1 condor<span class="pnl-pos"> · made $97.00</span>');
  });
});
