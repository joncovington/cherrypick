import { describe, expect, it } from "vitest";
import { renderToString } from "react-dom/server";
import type { MaeNetResult, RollingEra } from "@console/shared";
import { MaeNetCard, RegimeCard, RollingCard, TailCard } from "../src/components/performance/PerformanceViews";

/**
 * The performance tab's four views (#996 part 3). Every figure is core's; these pin what the page
 * does with them: one line per era and none for an era under the window, a session with no regime
 * drawn as unmeasured, the tail band over exactly the sessions the CVaR averages, and unmatched
 * positions said rather than dropped.
 */

const text = (node: React.ReactElement) => renderToString(node).replace(/<!--\s*-->/g, "");

const days = (n: number, month: number, start = 1): Array<[string, number]> =>
  Array.from({ length: n }, (_, i) => [`2026-${String(month).padStart(2, "0")}-${String(start + i).padStart(2, "0")}`, 10 + (i % 3) - 1]);

function era(start: string, end: string, sessions: number, drawn: number): RollingEra {
  return { start, end, sessions, points: Array.from({ length: drawn }, (_, j) => [`${start}#${String(j)}`, 100 + j, 0.5]) };
}

describe("the rolling card", () => {
  it("draws one line per era, none for an era under the window, and says how far the current one is", () => {
    const html = text(
      <RollingCard
        eras={[era("2026-08-21", "2026-10-26", 44, 25), era("2026-10-27", "2026-11-02", 5, 0), era("2026-11-03", "2026-11-30", 18, 0)]}
      />,
    );
    // Two charts, each with one line for the one era long enough.
    expect(html.match(/data-era="2026-08-21"/g)).toHaveLength(2);
    expect(html).not.toContain('data-era="2026-10-27"');
    expect(html).not.toContain('data-era="2026-11-03"');
    expect(html).toContain("18 of 20 sessions");
    expect(html).toContain("21 Aug – 26 Oct, last window");
    expect(html).toContain("Sharpe per session");
    expect(html).not.toContain("a session");
  });
});

describe("the rolling card with no era long enough", () => {
  it("draws no empty charts and says why", () => {
    const html = text(<RollingCard eras={[era("2026-11-16", "2026-11-30", 9, 0)]} />);
    expect(html).not.toContain("<svg");
    expect(html).toContain("No era has 20 sessions yet");
    expect(html).toContain("9 of 20 sessions");
  });
});

describe("the regime card", () => {
  it("draws a session with no label as unmeasured, never as a trend", () => {
    const nets = days(3, 9);
    const html = text(
      <RegimeCard
        sessionNets={nets}
        regime={{ ok: true, labels: { "2026-09-01": "uptrend", "2026-09-02": "downtrend" } }}
        byRegime={{
          uptrend: { sessions: 1, net: 9, mean: 9 },
          downtrend: { sessions: 1, net: 10, mean: 10 },
          unmeasured: { sessions: 1, net: 11, mean: 11 },
        }}
        firstUnscored={undefined}
      />,
    );
    expect(html.match(/data-regime="unmeasured"/g)).toHaveLength(1);
    expect(html.match(/data-regime="uptrend"/g)).toHaveLength(1);
    expect(html).toContain("per session");
  });

  it("says why when the regime could not be read", () => {
    expect(
      text(
        <RegimeCard
          sessionNets={days(3, 9)}
          regime={{ ok: false, labels: {}, error: "market regime unavailable: no cache" }}
          byRegime={undefined}
          firstUnscored={undefined}
        />,
      ),
    ).toContain("market regime unavailable: no cache");
  });
});

describe("the tail card", () => {
  it("bands exactly the sessions core's CVaR averages and marks the CVaR", () => {
    const nets: Array<[string, number]> = Array.from({ length: 30 }, (_, i) => [`2026-09-${String(i + 1).padStart(2, "0")}`, i - 10]);
    const html = text(<TailCard sessionNets={nets} tail={{ count: 3, of: 30, cut: -8, quantile: 0.1 }} cvar={-9} />);
    expect(html).toContain('data-tail="3"');
    expect(html).toContain('data-cvar="-9"');
    expect(html).toContain("3 of 30 sessions");
  });

  it("says how many sessions it has while the CVaR is refused", () => {
    const html = text(<TailCard sessionNets={days(12, 9)} tail={null} cvar={null} />);
    expect(html).not.toContain("data-tail");
    expect(html).toContain("12 so far");
  });
});

const MAE: MaeNetResult = {
  ok: true,
  pairs: [
    { id: "a", tag: "strat_test:iron_fly", mae: -300, net: -120 },
    { id: "b", tag: "strat_test:iron_fly", mae: -20, net: 40 },
    { id: "c", tag: "strat_test:iron_condor", mae: -50, net: 15 },
  ],
  unmatched: 2,
  quartiles: {
    positions: 3,
    worst: { positions: 1, closed_above: 0, mae_at_most: -300 },
    best: { positions: 1, closed_above: 1, mae_at_least: -20 },
  },
  byTag: { "strat_test:iron_fly": null, "strat_test:iron_condor": null },
  error: null,
};

describe("the MAE-against-net card", () => {
  it("draws every paired position and says how many had no trade", () => {
    const html = text(<MaeNetCard maeNet={MAE} tag={null} />);
    expect(html.match(/<circle/g)).toHaveLength(3);
    expect(html).toContain("2 with no matching trade, left out");
    expect(html).toContain("worst quarter by MAE");
  });

  it("says the unmatched even when there are too few positions for quarters", () => {
    const html = text(<MaeNetCard maeNet={{ ...MAE, quartiles: null }} tag={null} />);
    expect(html).not.toContain("worst quarter by MAE");
    expect(html).toContain("2 with no matching trade, left out");
  });

  it("says a tag with no positions is a tag mismatch, not an arm without marks", () => {
    const html = text(<MaeNetCard maeNet={MAE} tag="double_calendar" />);
    expect(html).toContain("No marked position is tagged double_calendar");
  });

  it("draws only the picked arm's positions", () => {
    const html = text(<MaeNetCard maeNet={MAE} tag="strat_test:iron_fly" />);
    expect(html.match(/<circle/g)).toHaveLength(2);
  });

  it("where the arms hold the same lots, gives one row per arm and no pooled quarters (#1740)", () => {
    const byTag = {
      "strat_test:iron_fly": {
        positions: 4,
        worst: { positions: 1, closed_above: 0, mae_at_most: -300 },
        best: { positions: 1, closed_above: 1, mae_at_least: -20 },
      },
      "strat_test:iron_condor": null,
    };
    const html = text(<MaeNetCard maeNet={{ ...MAE, byTag, armsShareLots: true }} tag={null} />);
    expect(html).not.toContain("paired with their trades"); // the pooled tiles' positions count
    expect(html).not.toContain("or worse open"); // nor the pooled quarter tiles' notes
    expect(html).not.toContain("Under four positions"); // nor the pooled line
    expect(html).toMatch(/strat_test:iron_fly.*4.*-\$300\.00.*-\$20\.00/s);
    expect(html).toMatch(/strat_test:iron_condor.*under four positions/s);
    expect(text(<MaeNetCard maeNet={{ ...MAE, byTag: { "": null }, armsShareLots: true }} tag={null} />)).toContain("<td>(no arm)</td>");
    // Sorted by arm, though the reading listed iron_fly first.
    expect(html.indexOf("strat_test:iron_condor")).toBeLessThan(html.indexOf("strat_test:iron_fly"));
    expect(html).toContain("A lot several arms hold is one dot per arm, drawn on top of each other.");
    expect(text(<MaeNetCard maeNet={{ ...MAE, byTag }} tag={null} />)).not.toContain("one dot per arm");
  });

  it("where the arms hold the same lots, an arm's page keeps its quarter tiles (#1740)", () => {
    const iron = {
      positions: 4,
      worst: { positions: 1, closed_above: 0, mae_at_most: -300 },
      best: { positions: 1, closed_above: 1, mae_at_least: -20 },
    };
    const html = text(
      <MaeNetCard maeNet={{ ...MAE, byTag: { "strat_test:iron_fly": iron }, armsShareLots: true }} tag="strat_test:iron_fly" />,
    );
    expect(html).toContain("or worse open");
    expect(html).toContain("paired with their trades");
    expect(html).not.toContain("<th");
  });
});

/** The regime card's line point count, read off its SVG path. */
const linePoints = (html: string) => (/<path d="([^"]*)"/.exec(html)?.[1] ?? "").split(/[ML]/).filter((p) => p.trim() !== "").length;

describe("the regime card with a trade whose net is not recorded (#1858)", () => {
  const nets = days(5, 9);
  const regime = { ok: true, labels: { "2026-09-01": "uptrend" } } as const;

  it("stops its running net before the first session holding one, and keeps the ribbon whole", () => {
    const html = text(
      <RegimeCard sessionNets={nets} regime={regime} byRegime={undefined} firstUnscored={{ session: "2026-09-03", records: 1 }} />,
    );
    expect(linePoints(html)).toBe(2);
    expect(html.match(/data-regime=/g)).toHaveLength(5);
    expect(html).toContain("n/r from 2026-09-03: net not recorded on 1 trade; its running net stops before that session.");
  });

  it("draws the ribbon with no line when the first session is the one", () => {
    const html = text(
      <RegimeCard sessionNets={nets} regime={regime} byRegime={undefined} firstUnscored={{ session: "2026-09-01", records: 3 }} />,
    );
    expect(linePoints(html)).toBe(0);
    expect(html.match(/data-regime=/g)).toHaveLength(5);
    expect(html).not.toContain("No sessions yet");
    expect(html).toContain("on 3 trades;");
  });

  it("is unchanged when every trade has a net", () => {
    for (const f of [undefined, { session: null, records: 0 }]) {
      const html = text(<RegimeCard sessionNets={nets} regime={regime} byRegime={undefined} firstUnscored={f} />);
      expect(linePoints(html)).toBe(5);
      expect(html).not.toContain("n/r from");
    }
  });
});
