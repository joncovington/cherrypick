import { describe, it, expect } from "vitest";
import { renderToString } from "react-dom/server";
import { MemoryRouter } from "react-router-dom";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import type { AutomationReading } from "@console/shared";
import { at, bandChart, stripDomain, WorkingBody } from "../src/pages/Automations/AutomationWorking";

const html = (el: React.ReactElement) =>
  renderToString(
    <QueryClientProvider client={new QueryClient()}>
      <MemoryRouter>{el}</MemoryRouter>
    </QueryClientProvider>,
  )
    .replace(/<!--\s*-->/g, "")
    .replace(/ data-discover="true"/g, "");

const RUN = "builder-mine-2611201000";
const BASE: AutomationReading = { name: "mine", pinned: RUN, withheld: false, error: null, reading: null };
const BAND = Array.from({ length: 25 }, (_, i) => ({
  k: i + 1,
  p10: -40 * Math.sqrt(i + 1),
  p50: 5 * (i + 1),
  p90: 40 * Math.sqrt(i + 1),
}));

const FULL: AutomationReading = {
  ...BASE,
  reading: {
    state: "inside",
    licensed: false,
    reference: {
      run: RUN,
      automation: "mine",
      symbol: "SPX",
      first: "2025-11-01",
      last: "2026-11-01",
      trades: 250,
      sessions: 250,
      insufficient: false,
      mean: 5,
      percentiles: { p10: -40, p25: -10, p50: 6, p75: 20, p90: 39 },
      entry_rate: 0.8,
      band: BAND,
      sample_computed: 120,
    },
    paper: {
      trades: 5,
      rows: [
        { i: 1, session: "2026-11-16", net: -60, place: "below", percentile: 3.5, running: -60 },
        { i: 2, session: "2026-11-17", net: 10, place: "inside", percentile: 58, running: -50 },
        { i: 3, session: "2026-11-18", net: 12, place: "inside", percentile: 61, running: -38 },
        { i: 4, session: "2026-11-19", net: 45, place: "above", percentile: 93, running: 7 },
        { i: 5, session: "2026-11-20", net: 8, place: "inside", percentile: 55, running: 15 },
      ],
      counts: { below: 1, inside: 3, above: 1 },
      net: 15,
      mean: 3,
      running_place: "inside",
      band_at: BAND[4]!,
      entry: { entered: 5, missed: 1, rate: 0.8333 },
    },
    sample: { needed: 40, basis: "declared", have: 5 },
  },
};

describe("Is it working?", () => {
  it("asks for a pin when none is set, with the way to its runs in Backtest › library", () => {
    const out = html(<WorkingBody name="mine" data={{ ...BASE, pinned: null }} />);
    expect(out).toContain("No Builder run is pinned as this automation&#x27;s backtest reference");
    expect(out).toContain('href="/backtest/library?tab=hand-built&amp;automation=mine"');
  });

  it("sends a reference too short to the same runs, where another is pinned", () => {
    const short = { ...FULL, reading: { ...FULL.reading!, state: "no_reference" as const } };
    const out = html(<WorkingBody name="mine" data={short} />);
    expect(out).toContain('href="/backtest/library?tab=hand-built&amp;automation=mine"');
    expect(out).not.toContain("Open in Builder");
  });

  it("says a licensed reference is withheld, and shows no figure", () => {
    const out = html(<WorkingBody name="mine" data={{ ...BASE, withheld: true }} />);
    expect(out).toContain("is licensed, and licensed results are not shown now");
    expect(out).not.toContain("$");
  });

  it("says a pinned run too short for a reference is too short", () => {
    const data: AutomationReading = {
      ...BASE,
      reading: {
        state: "no_reference",
        licensed: false,
        reference: {
          run: RUN,
          automation: "mine",
          symbol: "SPX",
          first: null,
          last: null,
          trades: 12,
          sessions: 12,
          insufficient: true,
          min_trades: 30,
        },
        paper: { trades: 0, entry: { entered: 0, missed: 0, rate: null } },
      },
    };
    expect(html(<WorkingBody name="mine" data={data} />)).toContain("has 12 trades; a reference needs 30");
  });

  it("reads the record: the state, the sample against the declared count, the rates, each trade's place", () => {
    const out = html(<WorkingBody name="mine" data={FULL} />);
    expect(out).toContain(">on track<");
    expect(out).toContain("3 of 5 trades inside the usual range, 1 below, 1 above");
    expect(out).toContain(">5 of 40<");
    expect(out).toContain("trades its forward rule declares");
    expect(out).toContain(">83% vs 80%<");
    expect(out).toContain('<span class="chip chip-warn">below</span>');
    expect(out).toContain('<span class="chip chip-info">above</span>');
    expect(out.match(/class="ar-strip-dot /g)?.length).toBe(5);
    expect(out).toContain("2025-11-01 to 2026-11-01");
  });

  it("says when the sample is computed rather than declared", () => {
    const reading = { ...FULL.reading!, sample: { needed: 120, basis: "computed" as const, have: 5 } };
    expect(html(<WorkingBody name="mine" data={{ ...FULL, reading }} />)).toContain("trades the run&#x27;s spread needs, computed");
  });

  it("scales without inventing: the strip widens to every trade, a point maps onto the width", () => {
    expect(stripDomain(-40, 39, [-60, 45])).toEqual([-79.5, 78.5]);
    expect(stripDomain(-40, 39, [-200])).toEqual([-200, 78.5]);
    expect(at(0, -10, 10)).toBe(50);
    expect(at(99, -10, 10)).toBe(100);
    const c = bandChart(BAND, [-60, -50]);
    expect(c.K).toBe(25);
    expect(c.lo).toBe(Math.min(-60, ...BAND.map((b) => b.p10)));
    expect(c.today).not.toBeNull();
    expect(c.ahead).toBeNull();
  });

  it("draws the road ahead from paper's point today, inside the chart's domain", () => {
    const ahead = [
      { k: 3, p10: -300, p50: -40, p90: 20 },
      { k: 4, p10: -320, p50: -30, p90: 400 },
    ];
    const c = bandChart(BAND.slice(0, 4), [-60, -50], 600, 220, ahead);
    expect(c.ahead?.split(" ")[0]).toBe(`${String(c.last?.x)},${String(c.last?.y)}`);
    expect(c.lo).toBe(-320);
    expect(c.hi).toBe(400);
    // Its far edge reaches the chart's last trade: the domain runs to the cone's last k.
    expect(bandChart(BAND.slice(0, 2), [-60], 600, 220, ahead).K).toBe(4);
  });

  it("names the road ahead in the legend only when the reading has one", () => {
    const ahead = Array.from({ length: 20 }, (_, i) => ({
      k: 6 + i,
      p10: 15 - 10 * (i + 1),
      p50: 15 + 4 * (i + 1),
      p90: 15 + 10 * (i + 1),
    }));
    const withAhead = { ...FULL.reading!, paper: { ...FULL.reading!.paper, ahead } };
    const out = html(<WorkingBody name="mine" data={{ ...FULL, reading: withAhead }} />);
    expect(out).toContain("ar-band-ahead");
    expect(out).toContain("from today, where the next 20 trades should land");
    expect(html(<WorkingBody name="mine" data={FULL} />)).not.toContain("ar-band-ahead");
  });
});

describe("Is it working? with floor closes (#1686)", () => {
  const floor = (paperN: number, runN: number): AutomationReading => ({
    ...FULL,
    reading: {
      ...FULL.reading!,
      reference: { ...FULL.reading!.reference, floor_settled: runN, mean_priced: runN ? 6.5 : 5 },
      paper: { ...FULL.reading!.paper, floor_settled: paperN, net_priced: paperN ? 75 : 15, mean_priced: paperN ? 25 : 3 },
    },
  });

  it("gives each side's floor count and its mean without them in the mean tile's foot, and flags the tile", () => {
    const out = html(<WorkingBody name="mine" data={floor(2, 4)} />);
    expect(out).toContain("$3.00 vs $5.00");
    expect(out).toContain("without floor closes: paper $25.00 (2 left out) vs the run&#x27;s $6.50 (4 left out)");
    expect(out).toContain("⚑ 6 floor");
  });

  it("says when every paper trade is a floor close", () => {
    const d = floor(5, 0);
    d.reading!.paper.mean_priced = null;
    expect(html(<WorkingBody name="mine" data={d} />)).toContain("paper — (5 left out)");
  });

  it("is as before with none", () => {
    const out = html(<WorkingBody name="mine" data={floor(0, 0)} />);
    expect(out).not.toContain("without floor closes");
    expect(out).not.toContain("⚑");
  });
});
