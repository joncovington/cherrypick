import { describe, it, expect } from "vitest";
import { renderToString } from "react-dom/server";
import { MemoryRouter } from "react-router-dom";
import type { GroupMoney } from "@console/shared";
import { CostsBody } from "../src/components/costs/SharedCosts";
import { EARNINGS_SLIDES, LADDER_SLIDES, NAV_DECL, WEEKLYPUT_SLIDES } from "../src/lightbox/navGroups";

const html = (el: React.ReactElement) =>
  renderToString(<MemoryRouter>{el}</MemoryRouter>)
    .replace(/<!--\s*-->/g, "")
    .replace(/ data-discover="true"/g, "");

function m(over: Partial<GroupMoney> = {}): GroupMoney {
  return { trades: 3, unrecorded: 0, gross: 100, fees: 6, settlement: 1, slippage: 6, net: 87, slippage_inside_fill: false, ...over };
}

describe("the shared costs tab", () => {
  it("lays each arm's money out in its own columns, and the module's line from core", () => {
    const out = html(
      <CostsBody
        groups={[
          ["iron_fly", m()],
          ["iron_condor", m({ gross: 50, net: 37 })],
        ]}
        total={m({ trades: 6, gross: 150, fees: 12, settlement: 2, slippage: 12, net: 124 })}
      />,
    );
    expect(out).toContain("iron_fly");
    expect(out).toContain("every arm");
    expect(out).toContain("+$150.00");
    expect(out).toContain("-$12.00");
    expect(out).toContain("$124.00");
  });

  it("says slippage is in the fill where the module concedes it there, never a zero cost", () => {
    const inside = m({ slippage: null, slippage_inside_fill: true });
    const out = html(<CostsBody groups={[["control", inside]]} total={inside} />);
    expect(out).toContain("in the fill");
    expect(out).not.toContain("-$0.00");
  });

  it("shows cost drag where core gives a premium, and no column where it gives none", () => {
    const priced = m({ premium: 260, premium_trades: 3, cost_drag_pct: 5.0 });
    const out = html(
      <CostsBody
        groups={[
          ["iron_fly", priced],
          ["calendar", m({ premium: null, premium_trades: 0, cost_drag_pct: null })],
        ]}
        total={priced}
      />,
    );
    expect(out).toContain("cost drag");
    expect(out).toContain("5.0%");
    expect(out).toContain("3 of 3 trades, every row of the ledger");
    expect(out).toContain("—");
    const none = html(<CostsBody groups={[["lot", m()]]} total={m()} />);
    expect(none).not.toContain("cost drag</");
    expect(none).not.toContain("%");
  });

  it("counts trades whose cost was never recorded", () => {
    expect(html(<CostsBody groups={[]} total={m({ unrecorded: 2 })} />)).toContain("2 trades have no recorded cost");
  });

  it("links an arm to its page where the module has them", () => {
    const out = html(<CostsBody groups={[["path", m()]]} total={null} armLink={(a) => `/calendars/arm/${a}`} />);
    expect(out).toContain('href="/calendars/arm/path"');
  });

  it("is a tab in earnings and ladder, with performance, earnings help", () => {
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
