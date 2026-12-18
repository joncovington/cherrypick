import { describe, it, expect } from "vitest";
import { renderToString } from "react-dom/server";
import { MemoryRouter } from "react-router-dom";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import type { VerdictArm, VerdictResult } from "@console/shared";
import { ARM_JUMPS, LEAD_JUMP_ID, ModuleArmPage } from "../src/components/armpage/ModuleArmPage";
import { EarningsArmEdge, WORST_TOP } from "../src/pages/Earnings/EarningsArmEdge";
import { EDGE_LABEL, EarningsEdgeSection } from "../src/pages/Earnings/EarningsVerdict";
import { NAV_DECL, resolveSlide } from "../src/lightbox/navGroups";

const ARM: VerdictArm = {
  arm: "strat_test:iron_fly",
  strategy: "iron_fly",
  retired: null,
  started: null,
  n: 12,
  wins: 7,
  win_pct: 58.3,
  gross: 900,
  costs: 240,
  net: 660,
  capital_at_risk: 6000,
  ror_pct: 11,
  expectancy: 55,
  ci: { events: 9, expectancy: [-20, 120], ror_pct: [-4.5, 26.2] },
  cost_drag_pct: 8.1,
  by_exit_reason: [{ reason: "profit_target", n: 7, net: 1100 }],
  concentration: {
    worst_events: [
      { symbol: "ZZA", opened: "2026-11-02", net: -310 },
      { symbol: "ZZB", opened: "2026-11-09", net: -120 },
    ],
    net_ex_worst3: 1090,
  },
  stops: { n: 3, net: -480, green_first: 2, green_first_net: -260 },
  covariates: {
    iv_rv_ratio: {
      n: 12,
      buckets: [
        { lo: 0.9, hi: 1.1, n: 4, net: -100, ror_pct: -5 },
        { lo: 1.1, hi: 1.4, n: 4, net: 300, ror_pct: 15 },
        { lo: 1.4, hi: 2.2, n: 4, net: 460, ror_pct: 23 },
      ],
    },
    winrate: { n: 3, buckets: [] },
  },
  trades: [
    {
      order_id: "a",
      symbol: "ZZC",
      opened: "2026-11-16",
      exit_reason: "profit_target",
      net: 140,
      capital_at_risk: 500,
      max_unrealized_pnl: 180,
    },
    {
      order_id: "b",
      symbol: "ZZA",
      opened: "2026-11-02",
      exit_reason: "stop_loss",
      net: -310,
      capital_at_risk: 500,
      max_unrealized_pnl: null,
    },
  ],
  cumulative: [],
};

const VERDICT: VerdictResult = {
  ok: true,
  error: null,
  verdict: {
    since: null,
    include_flagged: false,
    ci_level: 0.9,
    bootstrap: { seed: 7, draws: 2000, cluster: "event" },
    flag_rules: [{ key: "pre_fix", opened_from: "2026-09-01", opened_to: "2026-09-10", note: "marks recorded wrong" }],
    excluded: [{ rule: "pre_fix", n: 4, net: -90 }],
    flagged: [],
    breaks: [],
    arms: [ARM],
  },
};

const html = (el: React.ReactElement, path = "/earnings/arm/x", verdict: VerdictResult = VERDICT) => {
  const client = new QueryClient();
  client.setQueryData(["earnings-verdict", null, false], verdict);
  return renderToString(
    <QueryClientProvider client={client}>
      <MemoryRouter initialEntries={[path]}>{el}</MemoryRouter>
    </QueryClientProvider>,
  )
    .replace(/<!--\s*-->/g, "")
    .replace(/ data-discover="true"/g, "");
};

describe("earnings' verdict on an arm's page", () => {
  it("states the arm's edge after costs in the verdict's own scope", () => {
    const out = html(<EarningsArmEdge name="strat_test:iron_fly" era={null} />);
    expect(out).toContain("Is there an edge after costs, and how sure are we?");
    expect(out).toContain("+11.0%");
    expect(out).toContain("90% interval -4.5% to +26.2%");
    expect(out).toContain("interval spans zero");
    expect(out).toContain("12 trades over 9 reports");
    expect(out).toContain("2 in the green first");
    // The scope is stated beside the figures: they need not match the every-row read below.
    expect(out).toContain("controls only");
    expect(out).toContain("4 flagged rows left out");
  });

  it("draws no flagged-rows chip when no row is flagged", () => {
    const none: VerdictResult = { ...VERDICT, verdict: { ...VERDICT.verdict!, excluded: [] } };
    const out = html(<EarningsArmEdge name="strat_test:iron_fly" era={null} />, "/earnings/arm/x", none);
    expect(out).toContain("controls only");
    expect(out).not.toContain("flagged rows");
  });

  it("lists its trades worst first and its entry readings by tercile", () => {
    const out = html(<EarningsArmEdge name="strat_test:iron_fly" era={null} />);
    expect(out.indexOf("ZZA")).toBeGreaterThan(-1);
    const worst = out.slice(out.indexOf("trades, worst first"));
    expect(worst.indexOf("ZZA")).toBeLessThan(worst.indexOf("ZZC"));
    expect(out).toContain("IV / RV");
    // A reading too thin to split is on the one waiting line, not a row of its own (#1744).
    const table = out.slice(out.indexOf("by tercile"), out.indexOf("Waiting on data"));
    expect(table).not.toContain("historical winrate");
    expect(out).toContain("historical winrate thirds · too few readings to split");
    expect(out).toContain("not a test");
  });

  it("shows the worst trades first and the rest behind show all", () => {
    const many = Array.from({ length: 14 }, (_, i) => ({
      ...ARM.trades[0]!,
      order_id: `t${String(i)}`,
      symbol: `ZQ${String(i).padStart(2, "0")}`,
      net: -i * 10,
    }));
    const client = new QueryClient();
    client.setQueryData(["earnings-verdict", null, false], {
      ...VERDICT,
      verdict: { ...VERDICT.verdict!, arms: [{ ...ARM, trades: many }] },
    });
    const out = renderToString(
      <QueryClientProvider client={client}>
        <MemoryRouter>
          <EarningsArmEdge name="strat_test:iron_fly" era={null} />
        </MemoryRouter>
      </QueryClientProvider>,
    );
    expect(out).toContain("show all 14");
    expect(out).toContain("ZQ13");
    expect(out).toContain(`ZQ${String(14 - WORST_TOP).padStart(2, "0")}`);
    expect(out).not.toContain(`ZQ${String(13 - WORST_TOP).padStart(2, "0")}`);
  });

  it("says so for an arm the verdict does not read", () => {
    const out = html(<EarningsArmEdge name="strat_test:iron_fly:twin" era={null} />);
    expect(out).toContain("no closed trades for this arm in the verdict&#x27;s scope");
    expect(out).not.toContain("trades, worst first");
    // Its trades may all be flagged rows: the scope switch stays, so they can be shown.
    expect(out).toContain("4 flagged rows left out");
  });

  it("is the page's first section, with its own jump", () => {
    const out = html(
      <ModuleArmPage
        module="earnings"
        name="strat_test:iron_fly"
        back={{ to: "/earnings/performance", label: "performance" }}
        lead={{ label: EDGE_LABEL, node: <EarningsArmEdge name="strat_test:iron_fly" era={null} /> }}
      />,
    );
    const at = [LEAD_JUMP_ID, ...ARM_JUMPS.map((j) => j.id)].map((id) => out.indexOf(`id="${id}"`));
    expect(at.every((i) => i > -1)).toBe(true);
    expect([...at].sort((a, b) => a - b)).toEqual(at);
    expect(out).toContain(`href="#${LEAD_JUMP_ID}">${EDGE_LABEL}</a>`);
  });

  it("opens performance on every arm's edge, each opening its page, in the verdict's scope", () => {
    const out = html(<EarningsEdgeSection era={null} />, "/earnings/performance");
    expect(out).toContain("Which strategies show an edge after costs?");
    expect(out).toContain('href="/earnings/arm/strat_test%3Airon_fly"');
    expect(out).toContain("controls only");
    expect(out).not.toContain("?arm=");
  });

  it("states cost drag with the verdict, in its scope", () => {
    const out = html(<EarningsArmEdge name="strat_test:iron_fly" era={null} />);
    expect(out).toContain("cost drag");
    expect(out).toContain("8.1%");
  });

  it("sends the strategies tab, and its old ids, to performance", () => {
    const slides = NAV_DECL.earnings.slides;
    expect(slides.some((x) => x.id === "strategies")).toBe(false);
    expect(resolveSlide("earnings", "strategies", slides)).toBe("performance");
    expect(resolveSlide("earnings", "detail", slides)).toBe("performance");
    expect(NAV_DECL.earnings.simple).toContain("performance");
  });
});
