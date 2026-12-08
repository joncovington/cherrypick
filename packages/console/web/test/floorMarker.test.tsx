import { describe, it, expect } from "vitest";
import { renderToString } from "react-dom/server";
import { MemoryRouter } from "react-router-dom";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import type {
  AutomationsGroupUnit,
  AutomationsHistory,
  AutomationsHistoryRow,
  AutomationsLine,
  AutomationsPerformance,
  GroupsEditMember,
  GroupsEditView,
} from "@console/shared";
import { AutomationsCosts, AutomationsPerformancePage, ClosedStructures } from "../src/pages/Automations/AutomationsPages";
import { GroupUnitBody } from "../src/pages/Automations/GroupUnit";
import { PremiumCard } from "../src/pages/Automations/AutomationDid";
import { DrawdownCard } from "../src/pages/Automations/AutomationRecord";
import { GroupsFlow } from "../src/pages/Automations/AutomationsGroups";

/**
 * The floor marker on every automations surface that counts a floor-settled trade (#1742): a row's
 * chip, a card's flag, and the note in words under a table that holds a marked row. Invented arms and
 * figures throughout.
 */

const html = (el: React.ReactElement, c = new QueryClient(), url = "/") =>
  renderToString(
    <QueryClientProvider client={c}>
      <MemoryRouter initialEntries={[url]}>{el}</MemoryRouter>
    </QueryClientProvider>,
  )
    .replace(/<!--\s*-->/g, "")
    .replace(/ data-discover="true"/g, "");

const line = (over: Partial<AutomationsLine> = {}): AutomationsLine => ({
  trades: 2,
  net: 100,
  gross: 120,
  fees: 10,
  settlement: 0,
  slippage: 10,
  netStress: 90,
  netMid: 110,
  wins: 1,
  mean: 50,
  worst: -20,
  drawdown: 20,
  curve: [{ x: "2026-11-03", y: 100 }],
  floorSettled: 0,
  netPriced: 100,
  ...over,
  // A line counts its floor closes among its kinds, as the server gives it.
  modelled: over.modelled ?? ((over.floorSettled ?? 0) > 0 ? { floor_settled: over.floorSettled } : {}),
});

const FLOORED = line({ trades: 1, net: -900, mean: -900, worst: -900, drawdown: 900, floorSettled: 1, netPriced: null });
const MEASURED = line({ net: 300, netPriced: 300 });
const COMBINED = line({ trades: 3, net: -600, drawdown: 900, floorSettled: 1, netPriced: 300 });
const PERF: AutomationsPerformance = {
  dbPresent: true,
  arms: { "demo-floor": FLOORED, "demo-ok": MEASURED },
  open: {},
  combined: COMBINED,
};

const FLAG = 'class="help-flag"';

describe("performance and costs (#1742)", () => {
  it("flags the drawdown tile and the running net, chips the floored arm's row, and says the P&L without it", () => {
    const out = html(<AutomationsPerformancePage perf={PERF} />);
    expect(out.match(/⚑ 1 floor<\/button>/g)?.length).toBe(2); // the drawdown tile and the running-net card
    expect(out).toContain("trades in exit order; counts 1 trade settled at a floor");
    expect(out).toContain('demo-floor</a> <span class="chip chip-warn modelled-chip"');
    expect(out).not.toMatch(/demo-ok<\/a> <span class="chip chip-warn modelled-chip"/);
    expect(out).toContain("⚑ 1 close settled at a floor: its net is the floor value");
    expect(out).toContain("P&amp;L without it is $300.00.");
  });

  it("chips the costs row and counts it, with no figure", () => {
    const out = html(<AutomationsCosts perf={PERF} />);
    expect(out).toContain('demo-floor</a> <span class="chip chip-warn modelled-chip"');
    expect(out).toContain("⚑ 1 close settled at a floor");
    expect(out).not.toContain("without it");
  });

  it("marks nothing where no trade settled at a floor", () => {
    const clean: AutomationsPerformance = { ...PERF, arms: { "demo-ok": MEASURED }, combined: MEASURED };
    for (const out of [html(<AutomationsPerformancePage perf={clean} />), html(<AutomationsCosts perf={clean} />)]) {
      expect(out).not.toContain("modelled");
      expect(out).not.toContain("⚑");
    }
  });
});

describe("history (#1742)", () => {
  const row = (positionId: string, netPnl: number, modelled: AutomationsHistoryRow["modelled"]): AutomationsHistoryRow => ({
    positionId,
    arm: "demo-arm",
    symbol: "SPX",
    expiration: "2026-11-04",
    entrySession: "2026-11-03",
    exitSession: "2026-11-04",
    bookedOn: "2026-11-04",
    exitReason: "settlement",
    netStress: null,
    netMid: null,
    legs: [],
    quantity: 1,
    price: 1,
    entryCash: 100,
    exitCash: netPnl - 100,
    exitKind: "settled",
    grossPnl: netPnl,
    fees: 0,
    settlementFees: 0,
    slippage: 0,
    netPnl,
    modelled,
  });

  it("chips the floored row on its arm, tints it, and gives the count and the P&L without it by the totals and under the table", () => {
    const data: AutomationsHistory = {
      rows: [row("p1", -900, ["floor_settled"]), row("p2", 300, [])],
      totals: { positions: 2, gross: -600, fees: 0, settlementFees: 0, slippage: 0, net: -600 },
      floorSettled: 1,
      netPriced: 300,
      modelled: { floor_settled: 1 },
    };
    const c = new QueryClient();
    c.setQueryData(["automations-history", { arm: null, from: null, to: null }], data);
    const out = html(<ClosedStructures arm={null} />, c);
    expect(out.match(/class="chip chip-warn modelled-chip"/g)?.length).toBe(1);
    // On the first column, so it shows however far the table is scrolled.
    expect(out).toMatch(/demo-arm<\/a> <span class="chip chip-warn modelled-chip"/);
    expect(out.match(/class="cal-row-click modelled-row"/g)?.length).toBe(1);
    expect(out).toContain("⚑ 1 at a floor · P&amp;L without it $300.00");
    expect(out).toContain("⚑ 1 structure settled at a floor");
    expect(out).toContain("P&amp;L without it is $300.00.");
  });
});

describe("a group (#1742)", () => {
  const unit = (l: AutomationsLine): AutomationsGroupUnit => ({
    name: "demo-group",
    enabled: true,
    members: ["demo-floor", "demo-ok"],
    line: l,
    risk: null,
    member_risk: [],
    refused: { cap: 0, share: 0, unknown: 0, latest: [] },
    together: null,
  });

  it("puts the count and the P&L without them in the net tile's foot, and flags the drawdown", () => {
    const out = html(<GroupUnitBody g={unit(COMBINED)} />);
    expect(out).toContain("no allocation set; 1 settled at a floor, P&amp;L without it $300.00");
    expect(out).toContain(`${FLAG}`);
    expect(out).toContain("largest fall of the members&#x27; running net; counts 1 trade settled at a floor");
    expect(out).toContain("⚑ 1 floor</button>");
  });

  it("flags nothing for a measured group", () => {
    expect(html(<GroupUnitBody g={unit(MEASURED)} />)).not.toContain("⚑");
  });

  const m = (name: string): GroupsEditMember => ({
    name,
    enabled: true,
    start: null,
    state: "on",
    from: null,
    verdict: null,
    symbol: "SPX",
    shipped: true,
    forward: false,
  });
  const VIEW: GroupsEditView = {
    today: "2026-11-18",
    next_session: "2026-11-19",
    counts: { on: 2, waiting: 0, off_group: 0, off_own: 0, retired: 0 },
    groups: [{ name: "demo-group", enabled: true, members: [m("demo-floor"), m("demo-ok")] }],
    ungrouped: [],
  };
  const seeded = () => {
    const c = new QueryClient();
    c.setQueryData(["automations-performance"], PERF);
    return c;
  };

  it("chips the group's net, all, and names its net without them in the index note", () => {
    const out = html(<GroupsFlow view={VIEW} />, seeded(), "/automations/groups");
    expect(out.match(/class="chip chip-warn modelled-chip"/g)?.length).toBe(1);
    expect(out).toContain("⚑ 1 trade settled at a floor");
    expect(out).toContain("demo-group: $300.00 without it.");
    // On the name, the first column, so it shows however the table scrolls.
    expect(out).toMatch(/>demo-group<\/a> <span class="chip chip-warn modelled-chip"/);
  });

  it("chips the floored member's net, all, and gives the members' P&L without it", () => {
    const out = html(<GroupsFlow view={VIEW} />, seeded(), "/automations/groups?group=demo-group");
    expect(out.match(/class="chip chip-warn modelled-chip"/g)?.length).toBe(1);
    expect(out).toContain("⚑ 1 trade of demo-floor settled at a floor");
    expect(out).toMatch(/>demo-floor<\/a> <span class="chip chip-warn modelled-chip"/);
    expect(out).toContain("P&amp;L without it is $300.00.");
  });
});

describe("an automation's page (#1742)", () => {
  it("flags the premium card, and leaves a measured one alone", () => {
    expect(html(<PremiumCard line={FLOORED} />)).toContain("⚑ 1 floor</button>");
    expect(html(<PremiumCard line={MEASURED} />)).not.toContain("⚑");
  });

  it("flags drawdown by session from its own read's count", () => {
    const u = {
      series: [["2026-11-16", -5]] as [string, number][],
      current: -5,
      max: -5,
      typical: -5,
      recovery_days: null,
      episodes: 1,
      closed: 0,
    };
    expect(html(<DrawdownCard u={u} firstUnscored={undefined} modelled={{ floor_settled: 2 }} />)).toContain("⚑ 2 floor</button>");
    expect(html(<DrawdownCard u={u} firstUnscored={undefined} />)).not.toContain("⚑");
  });
});

describe("the other modelled kinds (#1936)", () => {
  const BOUNDED = line({ trades: 1, net: 40, netPriced: 40, modelled: { bounded: 1 } });
  const KINDS: AutomationsPerformance = {
    dbPresent: true,
    arms: { "demo-band": BOUNDED, "demo-ok": MEASURED },
    open: {},
    combined: line({ trades: 3, net: 340, netPriced: 340, modelled: { bounded: 1, estimated: 1 } }),
  };

  it("flags and counts them on performance and costs, chips the arm, and gives no figure without them", () => {
    const out = html(<AutomationsPerformancePage perf={KINDS} />);
    expect(out.match(/⚑ 1 stand-in · 1 bounded<\/button>/g)?.length).toBe(2);
    expect(out).toContain("counts 1 trade closed on a stand-in quote and 1 trade closed beyond the stored band");
    expect(out).toMatch(/demo-band<\/a> <span class="chip chip-warn modelled-chip"[^>]*>⚑<span class="modelled-chip-word"> bounded/);
    expect(out).not.toContain("without");
    const costs = html(<AutomationsCosts perf={KINDS} />);
    expect(costs).toContain("1 close closed on a stand-in quote");
    expect(costs).not.toContain("without");
  });

  it("flags the premium card and a group's drawdown, and chips the group and its member", () => {
    expect(html(<PremiumCard line={BOUNDED} />)).toContain("⚑ 1 bounded</button>");
    const g: AutomationsGroupUnit = {
      name: "demo-group",
      enabled: true,
      members: ["demo-band", "demo-ok"],
      line: KINDS.combined,
      risk: null,
      member_risk: [],
      refused: { cap: 0, share: 0, unknown: 0, latest: [] },
      together: null,
    };
    const unit = html(<GroupUnitBody g={g} />);
    expect(unit).toContain("⚑ 1 stand-in · 1 bounded</button>");
    expect(unit).toContain("no allocation set<"); // the net tile's floor foot: no floor, no figure
    const c = new QueryClient();
    c.setQueryData(["automations-performance"], KINDS);
    const view: GroupsEditView = {
      today: "2026-11-18",
      next_session: "2026-11-19",
      counts: { on: 2, waiting: 0, off_group: 0, off_own: 0, retired: 0 },
      groups: [
        {
          name: "demo-group",
          enabled: true,
          members: ["demo-band", "demo-ok"].map((name) => ({
            name,
            enabled: true,
            start: null,
            state: "on" as const,
            from: null,
            verdict: null,
            symbol: "SPX",
            shipped: true,
            forward: false,
          })),
        },
      ],
      ungrouped: [],
    };
    const index = html(<GroupsFlow view={view} />, c, "/automations/groups");
    expect(index).toMatch(/>demo-group<\/a> <span class="chip chip-warn modelled-chip"[^>]*>⚑<span class="modelled-chip-word"> bounded/);
    expect(index).toContain("⚑ 1 trade closed beyond the stored band");
    expect(index).not.toContain("without");
    const members = html(<GroupsFlow view={view} />, c, "/automations/groups?group=demo-group");
    expect(members).toMatch(/>demo-band<\/a> <span class="chip chip-warn modelled-chip"/);
    expect(members).toContain("⚑ 1 trade of demo-band closed beyond the stored band");
    expect(members).not.toContain("without");
  });

  it("chips each kind on its history row, counts each under the table, and keeps the totals chip to the floor", () => {
    const row = (positionId: string, netPnl: number, modelled: AutomationsHistoryRow["modelled"]): AutomationsHistoryRow => ({
      positionId,
      arm: "demo-arm",
      symbol: "SPX",
      expiration: "2026-11-04",
      entrySession: "2026-11-03",
      exitSession: "2026-11-04",
      bookedOn: "2026-11-04",
      exitReason: "target",
      netStress: null,
      netMid: null,
      legs: [],
      quantity: 1,
      price: 1,
      entryCash: 100,
      exitCash: netPnl - 100,
      exitKind: "closed",
      grossPnl: netPnl,
      fees: 0,
      settlementFees: 0,
      slippage: 0,
      netPnl,
      modelled,
    });
    const data: AutomationsHistory = {
      rows: [row("p1", -900, ["floor_settled"]), row("p2", 300, ["estimated", "bounded"]), row("p3", 50, [])],
      totals: { positions: 3, gross: -550, fees: 0, settlementFees: 0, slippage: 0, net: -550 },
      floorSettled: 1,
      netPriced: 350,
      modelled: { floor_settled: 1, estimated: 1, bounded: 1 },
    };
    const c = new QueryClient();
    c.setQueryData(["automations-history", { arm: null, from: null, to: null }], data);
    const out = html(<ClosedStructures arm={null} />, c);
    expect(out).toContain('<span class="modelled-chip-word"> stand-in · bounded</span>');
    expect(out).toContain("⚑ 1 at a floor · P&amp;L without it $350.00");
    expect(out).toContain("1 structure closed on a stand-in quote");
    expect(out).toContain("1 structure closed beyond the stored band");
    expect(out).toContain("P&amp;L without the 1 at a floor is $350.00.");
  });
});
