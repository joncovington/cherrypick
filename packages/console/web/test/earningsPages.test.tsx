import { describe, expect, it, vi } from "vitest";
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

/**
 * The two reads a page makes through `lib/api` are stubbed where a test must see what the page asked
 * for or hand it a reading: the closes (`useEarningsCloses`, whose arguments are recorded) and the
 * performance reading (`useModulePerformance`). Every other hook is the real one.
 */
const stub = vi.hoisted(() => ({
  closes: { rows: [], total: 0 } as { rows: unknown[]; total: number },
  closesCalls: [] as unknown[][],
  performance: { data: undefined, isLoading: true, dataUpdatedAt: 0 } as { data: unknown; isLoading: boolean; dataUpdatedAt: number },
}));
vi.mock("../src/lib/api", async (importOriginal) => ({
  ...(await importOriginal<typeof import("../src/lib/api")>()),
  useEarningsCloses: (...args: unknown[]) => {
    stub.closesCalls.push(args);
    return { data: stub.closes, isLoading: false };
  },
  useModulePerformance: () => stub.performance,
}));
/** The page's text, tags and spacing gone. */
const text = (out: string) => out.replace(/<[^>]+>/g, " ").replace(/\s+/g, " ");
import { ArmCard, EarningsArmCards, sharedDomain, splitArms } from "../src/pages/Earnings/EarningsArmCards";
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
  kpis: { totalNet: 4907.77, closedTrades: 472, expectancy: 10.4, strategiesActive: 5, sessions: 55, held: 0, arms: 7 },
  openPositions: [open()],
  weekly: [
    { week: "2026-W48", net: -4531.95 },
    { week: "2026-W49", net: 2896.71 },
  ],
  setApart: { arms: 6, trades: 90, net: -2558.76 },
};

const weeks = (n: number) => Array.from({ length: n }, (_, i) => ({ week: `2026-W${String(i + 1).padStart(2, "0")}`, net: (i + 1) * 10 }));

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

  it("reads each tile's figure: closed net, marked net with nothing held, sessions and expectancy", () => {
    const out = text(html(<EarningsStrip a={A} />));
    expect(out).toContain("closed net · 7 arms +$4,907.77 472 trades · after every cost");
    expect(out).toContain("open, marked none held nothing carrying risk");
    expect(out).toContain("marked net · 7 arms +$4,907.77 closed: nothing open");
    expect(out).toContain("sessions · 7 arms 55 with a close");
    expect(out).toContain("expectancy / trade +$10.40 7 arms, net of costs");
  });

  it("holds the marked net back while a position is held, and counts the positions", () => {
    const out = text(html(<EarningsStrip a={{ ...A, kpis: { ...A.kpis, held: 3 } }} />));
    expect(out).toContain("open, marked — 3 positions held · not marked yet");
    expect(out).toContain("marked net · 7 arms — waits on the open mark");
    expect(out).not.toContain("closed: nothing open");
  });

  it("tones the nets by their sign, and an unmeasured expectancy reads —", () => {
    const loss = html(<EarningsStrip a={{ ...A, kpis: { ...A.kpis, totalNet: -120, expectancy: null } }} />);
    expect(loss).toMatch(/pnl-neg[^>]*>-\$120\.00/);
    expect(text(loss)).toContain("expectancy / trade — 7 arms, net of costs");
    // Nothing held: the marked net is the closed net and tones with it; held, it is a dim dash.
    const signed = (out: string) => out.match(/pnl-pos[^>]*>\+\$4,907\.77/g)?.length ?? 0;
    expect(signed(html(<EarningsStrip a={A} />))).toBe(2);
    expect(signed(html(<EarningsStrip a={{ ...A, kpis: { ...A.kpis, held: 1 } }} />))).toBe(1);
    expect(html(<EarningsStrip a={{ ...A, kpis: { ...A.kpis, totalNet: 0 } }} />)).toMatch(/muted[^>]*>\$0\.00/);
  });

  it("signs the twins' net by its class, and says one arm and one trade in the singular", () => {
    expect(html(<SetApartLine s={{ arms: 1, trades: 1, net: 12.5 }} />)).toMatch(/pnl-pos[^>]*>\$12\.50/);
    expect(html(<SetApartLine s={{ arms: 1, trades: 1, net: -12.5 }} />)).toMatch(/pnl-neg[^>]*>-\$12\.50/);
    expect(html(<SetApartLine s={{ arms: 1, trades: 1, net: 0 }} />)).toMatch(/pnl-pos[^>]*>\$0\.00/);
    const one = text(html(<SetApartLine s={{ arms: 1, trades: 1, net: 12.5 }} />));
    expect(one).toContain("advised twins, 1 arm ");
    expect(one).toContain("1 trade · in no figure above");
  });

  it("puts the twins on a line of their own, and nothing when they closed nothing", () => {
    const out = html(<SetApartLine s={A.setApart} />);
    expect(out).toContain("advised twins, 6 arms");
    expect(out).toContain("-$2,558.76");
    expect(out).toContain("90 trades · in no figure above");
    expect(html(<SetApartLine s={{ arms: 0, trades: 0, net: 0 }} />)).toBe("");
  });

  it("puts the filtered arm on a line of its own, below the twins' (#2110)", () => {
    const out = text(html(<EarningsSession analytics={{ ...A, filtered: { arms: 2, trades: 5, net: 310 } }} loading={false} />));
    expect(out).toContain("Set apart · filtered arm, 2 arms");
    expect(out).toContain("5 trades · in no figure above");
    expect(out.indexOf("advised twins")).toBeLessThan(out.indexOf("filtered arm"));
  });

  it("puts the exit arm on a line of its own, below the filtered arm's", () => {
    const out = text(
      html(
        <EarningsSession
          analytics={{ ...A, filtered: { arms: 2, trades: 5, net: 310 }, exitArm: { arms: 1, trades: 3, net: -40 } }}
          loading={false}
        />,
      ),
    );
    expect(out).toContain("Set apart · exit arm, 1 arm");
    expect(out).toContain("3 trades · in no figure above");
    expect(out.indexOf("filtered arm")).toBeLessThan(out.indexOf("exit arm"));
  });

  it("draws the weekly chart and the strip side by side under the era's question", () => {
    const out = html(<EarningsSession analytics={A} loading={false} />);
    expect(out).toContain("Where do the strategy arms stand?");
    expect(out).toContain("weekly net · 7 arms");
    expect(out).toContain("where it stands · 7 arms");
  });

  it("charts the last 16 weeks of the era, and says how many it drew", () => {
    const long = html(<EarningsSession analytics={{ ...A, weekly: weeks(20) }} loading={false} />);
    expect(text(long)).toContain("last 16 weeks · net of costs");
    // Sixteen bars, the newest sixteen: the four oldest weeks are cut.
    expect(long.match(/<rect/g)).toHaveLength(16);
    expect(long).toContain("<title>2026-W05: $50.00</title>");
    expect(long).not.toContain("2026-W04");
    expect(long).toContain("<title>2026-W20: $200.00</title>");
    expect(text(html(<EarningsSession analytics={{ ...A, weekly: weeks(10) }} loading={false} />))).toContain(
      "last 10 weeks · net of costs",
    );
  });

  it("says what it is waiting on: a reading in flight, an era with nothing closed, the scope before the read", () => {
    expect(text(html(<EarningsSession analytics={undefined} loading={true} />))).toContain("weekly net · the strategy arms reading…");
    expect(text(html(<EarningsSession analytics={{ ...A, weekly: [] }} loading={false} />))).toContain("nothing closed in this era yet");
    expect(text(html(<EarningsSession analytics={undefined} loading={false} />))).toContain("where it stands · the strategy arms —");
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
  const WINDOW = { from: "2026-12-04", to: "2026-12-04", label: "day" };

  it("draws the closes the server split and limited, and points to the history for the rest", () => {
    stub.closes = { rows: [row({ orderId: "b" }), row({ orderId: "a", symbol: "ZZB" })], total: 30 };
    const out = html(<EarningsDayCloses mode="paper" window={WINDOW} label="Fri 4 Dec" />);
    expect(out).toContain("closed · 30 trades · strategy arms");
    expect(out).toContain("more (28)");
    expect(out).toContain('href="/earnings/history"');
    expect(out).toContain("-$5.12");
  });

  it("points to the history only when the window holds more than it draws", () => {
    stub.closes = { rows: [row({ orderId: "a" })], total: 1 };
    expect(html(<EarningsDayCloses mode="paper" window={WINDOW} label="Fri 4 Dec" />)).not.toContain("more in the");
  });

  it("asks the server for the rows it draws, 25, over the window it is given", () => {
    stub.closesCalls.length = 0;
    stub.closes = { rows: [], total: 0 };
    html(<EarningsDayCloses mode="paper" window={{ from: "2026-12-01", to: "2026-12-05", label: "week" }} label="week" />);
    expect(stub.closesCalls.at(-1)).toEqual(["paper", { from: "2026-12-01", to: "2026-12-05" }, 25]);
  });

  it("asks for the ledger of the mode the page is in", () => {
    stub.closesCalls.length = 0;
    stub.closes = { rows: [], total: 0 };
    html(<EarningsDayCloses mode="live" window={WINDOW} label="Fri 4 Dec" />);
    expect(stub.closesCalls.at(-1)?.[0]).toBe("live");
  });

  it("prints the minute a close landed on the ET clock, whatever zone the stamp is in", () => {
    stub.closes = { rows: [row({ orderId: "u", symbol: "ZZU", closedAt: "2026-12-04T15:10:00.000Z" })], total: 1 };
    expect(text(html(<EarningsDayCloses mode="paper" window={WINDOW} label="Fri 4 Dec" />))).toContain("· 10:10");
  });

  it("names each close's name, arm, exit and the minute it closed, and an arm-less one by its strategy", () => {
    stub.closes = {
      rows: [
        row({
          orderId: "a",
          symbol: "ZZA",
          arm: "strat_test:iron_condor",
          strategy: "iron_condor",
          exitReason: "stop_loss",
          closedAt: "2026-12-04T10:10:00-05:00",
        }),
        row({ orderId: "b", symbol: "ZZB", arm: null, strategy: "atm_calendar", exitReason: null, closedAt: "2026-12-04T15:45:00-05:00" }),
      ],
      total: 2,
    };
    const out = text(html(<EarningsDayCloses mode="paper" window={WINDOW} label="Fri 4 Dec" />));
    expect(out).toContain("ZZA · iron_condor stop loss · 10:10");
    expect(out).toContain("ZZB · atm_calendar n/r · 15:45");
    expect(out).not.toContain("strat_test:");
  });

  it("lays each close's money out as signed cash, costs out as negatives and a zero kept", () => {
    stub.closes = { rows: [row({ fees: 5.12, settlementFees: 0, slippage: 89.25, gross: 400, net: 305.63 })], total: 1 };
    const out = text(html(<EarningsDayCloses mode="paper" window={WINDOW} label="Fri 4 Dec" />));
    expect(out).toContain("$400.00 -$5.12 $0.00 -$89.25 $305.63");
  });

  it("asks the day's question for a day and the window's for a longer one, and says so when nothing closed", () => {
    stub.closes = { rows: [], total: 0 };
    const day = html(<EarningsDayCloses mode="paper" window={WINDOW} label="Fri 4 Dec" />);
    expect(day).toContain("What closed on Fri 4 Dec?");
    expect(day).toContain("nothing a strategy arm closed in this window");
    const week = html(<EarningsDayCloses mode="paper" window={{ ...WINDOW, label: "week" }} label="week" />);
    expect(week).toContain("What closed in this week?");
    expect(week).not.toContain("What closed on");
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

  it("leaves an advised tag the reader did not mark among the arms: the mark is the rule, not the name", () => {
    const { arms, twins } = splitArms([group("advised:x:iron_fly", 1)]);
    expect([arms.length, twins.length]).toEqual([1, 0]);
  });

  it("draws every grid on one scale, zero included, on whichever side of zero the lines fall", () => {
    const only = (...nets: number[]) => group("strat_test:a", 0, { sessionNets: nets.map((n, i) => [`2026-11-0${i + 1}`, n]) });
    expect(sharedDomain([only(100, 200)])).toEqual([0, 300]);
    expect(sharedDomain([only(-100, -200)])).toEqual([-300, 0]);
    expect(sharedDomain([only(-100, 300), only(50)])).toEqual([-100, 200]);
    expect(sharedDomain([])).toEqual([0, 0]);
  });

  it("stops a card's running line before a session with no recorded net, and so does the scale", () => {
    const g = group("strat_test:a", 0, {
      sessionNets: [
        ["2026-11-03", 400],
        ["2026-11-05", -2829.73],
      ],
      firstUnscored: { session: "2026-11-05", records: 1 },
    });
    expect(sharedDomain([g])).toEqual([0, 400]);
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

  const filtered = { setApart: "filtered" as const };

  it("puts the filtered arm in a group of its own, apart from the arms and the twins (#2110)", () => {
    const { arms, twins, filteredArms } = splitArms([
      group("strat_test:iron_fly", 1),
      group("advised:x:iron_fly", 1, twin),
      group("filtered:iron_fly", 1, filtered),
    ]);
    expect(arms.map((g) => g.tag)).toEqual(["strat_test:iron_fly"]);
    expect(twins.map((g) => g.tag)).toEqual(["advised:x:iron_fly"]);
    expect(filteredArms.map((g) => g.tag)).toEqual(["filtered:iron_fly"]);
  });

  it("labels the filtered arm as the filtered arm of its strategy, never an advised twin", () => {
    const out = text(html(<ArmCard g={group("filtered:iron_condor", 120, filtered)} />));
    expect(out).toContain("filtered arm");
    expect(out).toContain("filters on iron_condor");
    expect(out).not.toContain("advised twin");
  });

  const exitArm = { setApart: "exit" as const };

  it("puts the exit arm in a group of its own, never among the strategy cards", () => {
    const { arms, filteredArms, exitArms } = splitArms([
      group("strat_test:iron_condor", 1),
      group("filtered:iron_condor", 1, filtered),
      group("exit:protect-breakeven:iron_condor", 1, exitArm),
    ]);
    expect(arms.map((g) => g.tag)).toEqual(["strat_test:iron_condor"]);
    expect(filteredArms.map((g) => g.tag)).toEqual(["filtered:iron_condor"]);
    expect(exitArms.map((g) => g.tag)).toEqual(["exit:protect-breakeven:iron_condor"]);
  });

  it("labels the exit arm by its exit and strategy, never a twin or the filtered arm", () => {
    const out = text(html(<ArmCard g={group("exit:protect-breakeven:iron_condor", 120, exitArm)} />));
    expect(out).toContain("exit arm");
    expect(out).toContain("protect-breakeven on iron_condor");
    expect(out).not.toContain("advised twin");
    expect(out).not.toContain("filtered arm");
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

const reading = (
  tag: string,
  net: number,
  sample: number,
  nets: number[],
  over: Partial<ModulePerformanceGroup> = {},
): ModulePerformanceGroup =>
  group(tag, net, {
    reading: { net_pnl: net, sample, win_rate: 0.5, sessions: nets.length },
    sessionNets: nets.map((n, i) => [`2026-11-0${i + 1}`, n]),
    ...over,
  });

describe("earnings performance: the arm cards and the twins' cards", () => {
  const twin = { setApart: "advised" as const };

  it("draws the twins on their own scale, never the strategy arms'", () => {
    // The strategy arm runs to $5,000; the twin to $20. On its own scale the twin's line tops out at the
    // chart's top edge (y 2.0); on the arm's it would sit near the floor (y 41.8).
    stub.performance = {
      isLoading: false,
      dataUpdatedAt: 0,
      data: {
        ok: true,
        groups: [reading("strat_test:iron_fly", 5000, 2, [2500, 2500]), reading("advised:pead-gate-off:iron_fly", 20, 2, [10, 10], twin)],
      },
    };
    const out = html(<EarningsArmCards />);
    const twins = out.slice(out.indexOf("advised twins"));
    expect(twins).toContain("220.0,2.0");
    expect(twins).not.toContain("220.0,41.8");
    // And the arm's own line runs the arm's scale, to the top at $5,000.
    expect(out.slice(0, out.indexOf("advised twins"))).toContain("220.0,2.0");
  });

  it("titles the twins' section with their arms, trades and net together, rounded to the cent", () => {
    stub.performance = {
      isLoading: false,
      dataUpdatedAt: 0,
      data: {
        ok: true,
        groups: [
          reading("strat_test:iron_fly", 100, 5, [50, 50]),
          reading("advised:a:iron_fly", 0.1, 3, [0.1], twin),
          reading("advised:b:iron_fly", 0.2, 4, [0.2], twin),
        ],
      },
    };
    const out = text(html(<EarningsArmCards />));
    expect(out).toContain("one card per arm · 1 arm");
    expect(out).toContain("advised twins · 2 arms · 7 trades · $0.30 together");
    expect(out).toContain("Advised twins: each on its own, never in the strategy arms");
  });

  it("has no twins' section when no twin traded, and leaves a history arm off the cards", () => {
    stub.performance = {
      isLoading: false,
      dataUpdatedAt: 0,
      data: {
        ok: true,
        groups: [
          reading("strat_test:iron_fly", 100, 5, [50, 50]),
          reading("strat_test:old", 1, 1, [1], { standing: { kind: "history", since: null } as ModulePerformanceGroup["standing"] }),
        ],
      },
    };
    const out = html(<EarningsArmCards />);
    expect(out).not.toContain("advised twins");
    expect(out).not.toContain("set apart");
    expect(out).toContain("iron_fly");
    expect(out).not.toContain("old</a>");
    expect(text(out)).toContain("one card per arm · 1 arm");
  });

  it("holds the place while the reading is in flight and says why when it fails", () => {
    stub.performance = { data: undefined, isLoading: true, dataUpdatedAt: 0 };
    expect(html(<EarningsArmCards />)).toContain("skeleton");
    stub.performance = { data: { ok: false, groups: [], error: "ledger locked" }, isLoading: false, dataUpdatedAt: 0 };
    const failed = text(html(<EarningsArmCards />));
    expect(failed).toContain("ledger locked");
    stub.performance = { data: { ok: false, groups: [] }, isLoading: false, dataUpdatedAt: 0 };
    expect(text(html(<EarningsArmCards />))).toContain("the performance reading is unavailable");
  });
});
