import { describe, it, expect } from "vitest";
import { EARNINGS_SLIDES, LADDER_SLIDES, NAV_DECL, WEEKLYPUT_SLIDES } from "../src/lightbox/navGroups";

describe("the tabs a module has", () => {
  it("gives earnings and ladder a costs tab, with performance, and earnings help", () => {
    const ids = (s: readonly { id: string }[]) => s.map((x) => x.id);
    for (const t of ["performance", "costs", "guide"]) expect(ids(EARNINGS_SLIDES)).toContain(t);
    for (const t of ["performance", "costs"]) expect(ids(LADDER_SLIDES)).toContain(t);
  });

  it("earnings has no analysis tab: each arm's page holds it, and the old address reaches performance", () => {
    expect(EARNINGS_SLIDES.map((x) => x.id as string)).not.toContain("analysis");
    expect(NAV_DECL.earnings.legacy?.["analysis"]).toBe("performance");
  });

  it("weeklyput has no analysis tab: each arm's page holds it, and the old address reaches performance", () => {
    expect(WEEKLYPUT_SLIDES.map((x) => x.id as string)).not.toContain("analysis");
    expect(NAV_DECL.weeklyput.legacy?.["analysis"]).toBe("performance");
  });
});
