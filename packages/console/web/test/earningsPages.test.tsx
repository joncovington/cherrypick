import { describe, expect, it } from "vitest";
import { renderToString } from "react-dom/server";
import { MemoryRouter } from "react-router-dom";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import {
  earningsArmName,
  type EarningsCloses,
  type EarningsTradeRow,
  type ModulePerformanceGroup,
  type ModuleSummarySlice,
} from "@console/shared";
import { ModuleSummary } from "../src/components/summary/ModuleSummary";
import { ArmCard, sharedDomain, splitArms } from "../src/pages/Earnings/EarningsArmCards";
import { EarningsDayCloses } from "../src/pages/Earnings/EarningsDayCloses";
import { EarningsSession, EarningsStrip, SetApartLine, type EarningsAnalytics } from "../src/pages/Earnings/EarningsSession";

/**
 * #1744: earnings' pages read one scope, the 7 strategy arms, with the advised twins set apart on a
 * line and cards of their own (owner's call, 2026-12-06); today leads with the strip beside the weekly
 * chart, lists the window's closes in place of the tables that repeated performance, and performance
 * is one card per arm.
 */

const html = (el: React.ReactElement, client = new QueryClient()) =>
  renderToString(
    <QueryClientProvider client={client}>
      <MemoryRouter>{el}</MemoryRouter>
    </QueryClientProvider>,
  )
    .replace(/<!--\s*-->/g, "")
    .replace(/ data-discover="true"/g, "");

const open = () => ({
  strategy: "iron_fly",
  symbol: "ZZA",
  quantity: 1,
  price: 1,
  credit: 100,
  netOfCost: 98,
  maxLoss: 400,
  entryCost: 2,
  expiration: "2026-12-11",
});

const A: EarningsAnalytics = {
  kpis: { totalNet: 4907.77, closedTrades: 472, expectancy: 10.4, strategiesActive: 7, sessions: 55, held: 0 },
  openPositions: [open()],
  weekly: [
    { week: "2026-W48", net: -4531.95 },
    { week: "2026-W49", net: 2896.71 },
  ],
  setApart: { arms: 6, trades: 90, net: -2558.76 },
};

describe("earnings today: one scope, the twins set apart", () => {
  it("names the scope on every pooled tile and draws no pooled fall", () => {
    const out = html(<EarningsStrip a={A} />);
    expect(out).toContain("closed net · 7 arms");
    expect(out).toContain("$4,907.77");
    expect(out).toContain("472 trades");
    expect(out).toContain("marked net · 7 arms");
    expect(out).toContain("sessions · 7 arms");
    expect(out).not.toContain("deepest");
  });

  it("reads the strategy arms' held count from the server, never the twins' positions it lists", () => {
    const out = html(<EarningsStrip a={A} />);
    expect(out).toContain("none held");
  });

  it("reads open as — while a strategy arm holds a position it cannot mark yet, never a partial figure", () => {
    const out = html(<EarningsStrip a={{ ...A, kpis: { ...A.kpis, held: 1 } }} />);
    expect(out).toContain("1 position held · not marked yet");
    expect(out).not.toContain("none held");
    expect(out).toContain("waits on the open mark");
  });

  it("puts the twins on a line of their own, and nothing when they closed nothing", () => {
    const out = html(<SetApartLine s={A.setApart} />);
    expect(out).toContain("advised twins, 6 arms");
    expect(out).toContain("-$2,558.76");
    expect(out).toContain("90 trades · in no figure above");
    expect(html(<SetApartLine s={{ arms: 0, trades: 0, net: 0 }} />)).toBe("");
  });

  it("draws the weekly chart and the strip side by side under the era's question", () => {
    const out = html(<EarningsSession analytics={A} loading={false} />);
    expect(out).toContain("Where do the strategy arms stand?");
    expect(out).toContain("weekly net · 7 arms");
    expect(out).toContain("where it stands · 7 arms");
  });
});

const row = (over: Partial<EarningsTradeRow>): EarningsTradeRow => ({
  mode: "paper",
  orderId: "x",
  symbol: "CRDO",
  strategy: "iron_fly",
  expiration: null,
  entryCredit: null,
  quantity: 1,
  entryCash: null,
  exitCash: null,
  exitKind: "closed",
  exitReason: "profit_target",
  gross: 400,
  fees: 5.12,
  settlementFees: 0,
  slippage: 89.25,
  net: 305.63,
  openedAt: "2026-12-03T15:00:00-05:00",
  closedAt: "2026-12-04T10:10:00-05:00",
  arm: "strat_test:iron_fly",
  flag: null,
  ...over,
});

describe("earnings today: the window's closes", () => {
  it("draws the closes the server split and limited, and points to the history for the rest", () => {
    const client = new QueryClient();
    const closes: EarningsCloses = { rows: [row({ orderId: "b" }), row({ orderId: "a", symbol: "ZZB" })], total: 30 };
    client.setQueryData(["earnings-closes", "2026-12-04", "2026-12-04", 25], closes);
    const out = html(<EarningsDayCloses window={{ from: "2026-12-04", to: "2026-12-04", label: "day" }} label="Fri 4 Dec" />, client);
    expect(out).toContain("closed · 30 trades · strategy arms");
    expect(out).toContain("28 more in the");
    expect(out).toContain("iron_fly");
    expect(out).toContain("-$5.12");
  });

  const slice: ModuleSummarySlice = {
    module: "earnings",
    mode: "paper",
    window: { from: "2026-12-04", to: "2026-12-04", label: "day" },
    session: { day: "2026-12-04", prev: null, next: null },
    unit: "one earnings structure on one name",
    hero: { net: 305.63, gross: 400, costs: [], trades: 1, wins: 1, sessions: 1, daysWon: 1, daysLost: 0, open: 0 },
    tiles: [],
    gauges: [],
    breakdowns: [{ title: "by structure", column: "strategy", rows: [] }] as unknown as ModuleSummarySlice["breakdowns"],
    arms: [],
    notes: [],
  };

  it("draws the module's window detail in place of the breakdowns and by-arm tables", () => {
    const client = new QueryClient();
    client.setQueryData(["module-summary", "earnings", "paper", "day", null, null, null, null], slice);
    const plain = html(<ModuleSummary module="earnings" mode="paper" />, client);
    expect(plain).toContain("Which arm made it?");
    const detailed = html(
      <ModuleSummary
        module="earnings"
        mode="paper"
        windowDetail={(w, label) => (
          <p>
            closes {w.from} {label}
          </p>
        )}
      />,
      client,
    );
    expect(detailed).toContain("closes 2026-12-04");
    expect(detailed).not.toContain("Which arm made it?");
    expect(detailed).not.toContain("Where did the result come from?");
  });
});

const group = (tag: string, net: number, over: Partial<ModulePerformanceGroup> = {}): ModulePerformanceGroup => ({
  tag,
  reading: { net_pnl: net, sample: 108, win_rate: 0.71, sessions: 38 },
  sessionNets: [
    ["2026-11-03", 400],
    ["2026-11-05", -2829.73],
    ["2026-11-13", 840.98],
  ],
  tradeNets: [],
  underwater: {
    series: [],
    current: 0,
    max: -2829.73,
    typical: null,
    recovery_days: null,
    closed: 0,
  } as unknown as ModulePerformanceGroup["underwater"],
  standing: { kind: "trading" } as ModulePerformanceGroup["standing"],
  ...over,
});

describe("earnings performance: one card per arm, the twins apart", () => {
  it("names a strategy arm by its strategy and a twin by its experiment", () => {
    expect(earningsArmName("strat_test:iron_condor")).toEqual({ name: "iron_condor", twinOf: null });
    expect(earningsArmName("advised:pead-gate-off:iron_fly")).toEqual({ name: "pead-gate-off", twinOf: "iron_fly" });
  });

  const twin = { setApart: "advised" as const };

  it("splits by the reader's mark, never a rule of its own", () => {
    const { arms, twins } = splitArms([group("strat_test:iron_condor", 1), group("advised:pead-gate-off:iron_fly", 2, twin)]);
    expect(arms.map((g) => g.tag)).toEqual(["strat_test:iron_condor"]);
    expect(twins.map((g) => g.tag)).toEqual(["advised:pead-gate-off:iron_fly"]);
  });

  it("keeps every twin, which the registry never lists, and leaves out a history strategy arm", () => {
    const history = { standing: { kind: "history", since: null } as ModulePerformanceGroup["standing"] };
    const { arms, twins } = splitArms([
      group("strat_test:iron_condor", 1),
      group("strat_test:old_book", 1, history),
      group("advised:pead-gate-off:iron_fly", 2, { ...history, ...twin }),
    ]);
    expect(arms.map((g) => g.tag)).toEqual(["strat_test:iron_condor"]);
    expect(twins.map((g) => g.tag)).toEqual(["advised:pead-gate-off:iron_fly"]);
  });

  it("states net, trades, per trade, won and the arm's own deepest fall, closed by session", () => {
    const out = html(<ArmCard g={group("strat_test:iron_condor", 6012.1)} />);
    expect(out).toContain("iron_condor");
    expect(out).toContain("$6,012.10");
    expect(out).toContain("108 trades");
    expect(out).toContain("$55.67");
    expect(out).toContain("71%");
    expect(out).toContain("-$2,829.73");
    expect(out).toContain("38 sessions with a close · fall closed, by session");
    expect(out).toContain("running net over 3 sessions");
  });

  it("draws every card's running net on one scale, zero included", () => {
    expect(sharedDomain([group("strat_test:a", 1), group("strat_test:b", 1, { sessionNets: [["2026-11-03", 5000]] })])).toEqual([
      -2429.73, 5000,
    ]);
  });

  it("marks a twin and the strategy it twins", () => {
    const out = html(<ArmCard g={group("advised:pead-gate-off:iron_fly", 798.34, twin)} />);
    expect(out).toContain("advised twin");
    expect(out).toContain("twin of iron_fly");
  });
});

describe("an arm's calendar marks the sessions holding a position", () => {
  it("puts held on a day that closed nothing and explains it once", async () => {
    const { SessionCalendar } = await import("../src/components/performance/SessionCalendar");
    const out = html(
      <SessionCalendar
        days={[
          { date: "2026-11-30", net: 0, quiet: true, held: 3 },
          { date: "2026-12-01", net: 120 },
        ]}
      />,
    );
    expect(out).toContain("● 3 held");
    expect(out).toContain("● held: positions open at the close");
    const plain = html(<SessionCalendar days={[{ date: "2026-12-01", net: 120 }]} />);
    expect(plain).not.toContain("held");
  });
});
