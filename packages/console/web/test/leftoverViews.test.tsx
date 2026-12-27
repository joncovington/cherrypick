import { describe, expect, it } from "vitest";
import { renderToString } from "react-dom/server";
import type { ReactElement } from "react";
import { DailyRiskTiles, dailyRiskFlag, dailyRiskNote, type DailyRisk } from "../src/components/performance/DailyRiskTiles";
import { Gauge } from "../src/components/summary/kit";

/**
 * The views left on the old layout after the shared tabs (2026-11-07): the daily risk ratios say what
 * they are behind the ?, and a gauge's right tick stays inside the drawing.
 */

const text = (el: ReactElement) => renderToString(el).replace(/<!--\s*-->/g, "");

const risk = (over: Partial<DailyRisk> = {}): DailyRisk => ({
  sharpe: 1.2,
  sortino: 1.5,
  calmar: 0.8,
  recoveryFactor: 2,
  sampleSize: 12,
  undersampledFlag: false,
  sharpeOverfitFlag: false,
  ...over,
});

describe("the daily risk ratios", () => {
  it("draw the tiles only: the annualisation and the warnings are the card's ?", () => {
    const tiles = text(<DailyRiskTiles risk={risk({ undersampledFlag: true })} maxDrawdown={100} />);
    expect(tiles).toContain("sharpe (daily, ann.)");
    expect(tiles).not.toContain("Annualised on 252");
    expect(tiles).not.toContain("Too few sessions");
    const note = text(<>{dailyRiskNote(risk({ undersampledFlag: true }))}</>);
    expect(note).toContain("Annualised on 252 sessions from 12 of them");
    expect(note).toContain("help-warn");
  });

  it("flag a thin sample first, then a Sharpe too good for its sample, else nothing", () => {
    expect(dailyRiskFlag(risk())).toBeUndefined();
    expect(dailyRiskFlag(risk({ sharpeOverfitFlag: true }))).toBe("sharpe on a small sample");
    expect(dailyRiskFlag(risk({ undersampledFlag: true, sharpeOverfitFlag: true }))).toBe("too few sessions");
    expect(text(<>{dailyRiskNote(risk())}</>)).not.toContain("help-warn");
  });
});

describe("a gauge", () => {
  it("ends its right tick at the arc's foot, so a three-digit bound stays inside the drawing", () => {
    const out = text(<Gauge title="completion" rawPct={88} min={0} max={100} caption="of legged entries" />);
    expect(out).toMatch(/<text x="172" y="100" text-anchor="end" class="ts-tick">\+100<\/text>/);
  });
});
