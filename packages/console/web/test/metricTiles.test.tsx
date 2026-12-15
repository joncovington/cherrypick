import { describe, it, expect } from "vitest";
import { renderToString } from "react-dom/server";
import { MetricTiles } from "../src/components/performance/MetricTiles";

/**
 * `calibration_reading`'s win_rate/return_on_capital/capture_rate are FRACTIONS (0.0567, not
 * 5.67) -- `fmtPct` expects an already-scaled percent, so a call site that forgot to multiply by
 * 100 would silently render "0.06%" for a 6% capture rate. That is exactly the bug this test
 * exists to catch: it was live in an early draft of MetricTiles.tsx before being caught here.
 */

const text = (node: React.ReactElement) => renderToString(node).replace(/<!--\s*-->/g, "");

const READING = {
  sample: 3,
  net_pnl: 12.5,
  win_rate: 0.6667,
  expectancy: 4.17,
  profit_factor: 1.8,
  sharpe: 0.9,
  max_drawdown: 8.0,
  return_on_capital: 0.0124,
  capture_rate: { value: 0.0567, n: 1 },
};

describe("MetricTiles", () => {
  it("scales win_rate/return_on_capital/capture_rate as percentages, not fractions", () => {
    const html = text(<MetricTiles reading={READING} />);
    expect(html).toContain("66.7%"); // win_rate 0.6667 -> 66.7%, not 0.7%
    expect(html).toContain("1.2%"); // return_on_capital 0.0124 -> 1.2%, not 0.0%
    expect(html).toContain("5.7%"); // capture_rate.value 0.0567 -> 5.7%, not 0.1%
  });

  it("calls return on capital what it divides by: the capital of every trade, summed (#1722)", () => {
    const html = text(<MetricTiles reading={READING} />);
    expect(html).toContain("return on capital traded");
    expect(html).toContain("summed over every trade");
    expect(html).toContain("net / largest peak");
  });

  it("renders max_drawdown as a negative dollar figure", () => {
    const html = text(<MetricTiles reading={READING} />);
    expect(html).toContain("-$8.00");
  });

  it("shows an em-dash rather than crashing on a missing or wrongly-typed key", () => {
    const html = text(<MetricTiles reading={{ sample: "not-a-number" }} />);
    expect(html).toContain("—");
    expect(html).not.toContain("NaN");
  });

  it("attaches n= to a metric with a coverage count, distinct from a metric with none", () => {
    const html = text(<MetricTiles reading={READING} />);
    expect(html).toContain("n=3");
    // capture_rate carries its OWN n (1), separate from the group's overall sample (3).
    expect(html).toContain("n=1");
  });

  it("puts the break-even win rate under the win rate, and the average win and loss under profit factor", () => {
    const reading = { ...READING, win_rate: 0.77, avg_win: 141, avg_loss: -1421, breakeven_win_rate: 0.9097 };
    const html = text(<MetricTiles reading={reading} />);
    expect(html).toContain("77.0%");
    expect(html).toContain("break-even 91.0%"); // a fraction, scaled like win_rate
    expect(html).toContain("avg win $141.00");
    expect(html).toContain("avg loss -$1,421.00");
  });

  it("draws no break-even line when the reading has none, rather than a 0%", () => {
    // One-sided books (core.metrics.payoff) and readings from before the payoff carry no rate.
    const before = text(<MetricTiles reading={READING} />);
    expect(before).not.toContain("stat-note"); // no payoff keys at all: no second line anywhere
    const oneSided = text(<MetricTiles reading={{ ...READING, avg_win: 20, avg_loss: null, breakeven_win_rate: null }} />);
    expect(oneSided).not.toMatch(/stat-note[^>]*>break-even/);
    expect(oneSided).toContain("avg loss —");
  });

  it("renders a dozen tiles, so the 2/3/4/6-column grid never ends on a ragged row", () => {
    const html = text(<MetricTiles reading={READING} />);
    expect(html.match(/class="stat-tile"/g)?.length).toBe(12);
    expect(html).toContain("tile-grid-12");
  });

  it("shows the per-session sharpe and PSR over sessions, beside the per-trade one", () => {
    const reading = { ...READING, sessions: 20, session_sharpe: 0.31, psr: 0.9123, worst_session: { session: "2026-09-02", net: -140 } };
    const html = text(<MetricTiles reading={reading} />);
    expect(html).toContain("0.31");
    expect(html).toContain("91.2%"); // psr is a fraction, scaled like win rate
    expect(html).toContain("-$140.00");
    expect(html).toContain("20 sessions with a close");
  });

  it("says no losses for a profit factor with no losing trade, rather than a dash", () => {
    const html = text(<MetricTiles reading={{ ...READING, profit_factor: null, avg_win: 47.01, avg_loss: null }} />);
    expect(html).toContain("no losses");
  });

  it("says how many arms a reading was picked from, with its deflated figure (#996)", () => {
    const reading = {
      ...READING,
      sessions: 20,
      session_sharpe: 0.31,
      psr: 0.9123,
      dsr: 0.4411,
      trials: { arms: 10, scored: 6, sessions: 22 },
    };
    const html = text(<MetricTiles reading={reading} />);
    expect(html).toContain("picked from 6 arms over 22 sessions, 4 more too short to count");
    expect(html).toContain("deflated for them 44.1%");
    const alone = text(<MetricTiles reading={{ ...reading, trials: { arms: 1, scored: 1, sessions: 20 } }} />);
    expect(alone).toContain("the only arm read, over 20 sessions");
    expect(alone).not.toContain("deflated for them");
    // No arm long enough for a Sharpe: none is "the only arm with" one (the ladder's five arms, 2026-12-04).
    const none = text(<MetricTiles reading={{ ...reading, trials: { arms: 5, scored: 0, sessions: 12 } }} />);
    expect(none).toContain("none of the 5 arms has a Sharpe yet, over 12 sessions across them");
    expect(none).not.toContain("the only arm");
    // A reading from before the field says nothing rather than a count it does not have.
    const { trials: _t, dsr: _d, ...old } = reading;
    expect(text(<MetricTiles reading={old} />)).not.toContain("picked from");
  });

  it("tones win rate and profit factor by nothing: a 50% or 1.0 threshold is a verdict, not a sign", () => {
    for (const reading of [READING, { ...READING, win_rate: 0.3, profit_factor: 0.6 }]) {
      const html = text(<MetricTiles reading={reading} />);
      for (const label of ["win rate", "profit factor"]) {
        const tile = new RegExp(`stat-label">${label}</span>.*?<span class="stat-value([^"]*)"`).exec(html);
        expect(tile, label).not.toBeNull();
        expect(tile?.[1], label).not.toMatch(/pnl-(pos|neg)/);
      }
    }
  });

  it("reads a refused per-session sharpe (too few sessions) as an em-dash, not a zero", () => {
    const html = text(<MetricTiles reading={{ ...READING, sessions: 3, session_sharpe: null, psr: null }} />);
    expect(html).not.toContain("0.0%");
  });
});
