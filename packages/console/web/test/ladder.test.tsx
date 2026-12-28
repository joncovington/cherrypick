import { describe, it, expect, vi } from "vitest";
import { renderToString } from "react-dom/server";
import { MemoryRouter } from "react-router-dom";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import type { LadderArmSummary, LadderHistoryRow, LadderOpenLot, LadderPayload, LadderStatus, LadderSummary } from "@console/shared";

vi.mock("../src/lib/prefs", () => ({
  useBoolPref: () => false,
  usePrefsSync: () => undefined,
  usePrefsVersion: () => 0,
  writePref: async () => undefined,
  getPref: () => undefined,
}));

const { LadderToday, LadderPositions, LadderArms, LadderHelp, LadderLotsBody } = await import("../src/pages/Ladder/LadderPages");
const { heldLots, lotModel, markedLots, targetText, targetsText, whenEt } = await import("../src/pages/Ladder/ladderModels");
const { LADDER_SLIDES } = await import("../src/lightbox/navGroups");
const { isModuleVisible } = await import("../src/lib/visibility");

const html = (el: React.ReactElement) =>
  renderToString(
    <QueryClientProvider client={new QueryClient()}>
      <MemoryRouter>{el}</MemoryRouter>
    </QueryClientProvider>,
  ).replace(/<!--\s*-->/g, "");

const lot = (over: Partial<LadderOpenLot> = {}): LadderOpenLot => ({
  positionId: "once:TQQQ:2026-11-19:1",
  arm: "once",
  symbol: "TQQQ",
  quantity: 20,
  buyPrice: 46.5,
  buySession: "2026-11-19",
  buyTime: "2026-11-19T16:01:31-05:00",
  entryValue: -930,
  targetPrice: 48.36,
  targetStage: "gain",
  lastBid: 46.1,
  lastMarkTime: "2026-11-19T19:59:46-05:00",
  markSource: "session",
  valueAtBid: 922,
  unrealisedAtBid: -8,
  daysHeld: 1,
  hospital: false,
  ...over,
});

const payload = (over: Partial<LadderPayload> = {}): LadderPayload => ({
  arms: [
    { arm: "chain", summary: "chain summary text", entry: "chain", target: "fixed", enabled: true },
    { arm: "session-decay", summary: "fifth arm text", entry: "session", target: "decay", enabled: true },
  ],
  session: "2026-11-20",
  dbPresent: true,
  today: "2026-11-20",
  openLots: [
    lot(),
    lot({
      positionId: "decay:SOXL:2026-10-20:1",
      arm: "decay",
      symbol: "SOXL",
      buySession: "2026-10-20",
      daysHeld: 31,
      hospital: true,
      targetStage: "breakeven",
      lastBid: null,
      valueAtBid: null,
      unrealisedAtBid: null,
    }),
  ],
  measurementBreaks: [],
  lastIteration: { ranAt: 1, phase: "session", status: "ok", ageSeconds: 42 },
  ...over,
});

const status = (over: Partial<LadderStatus> = {}): LadderStatus => ({
  ok: true,
  error: null,
  date: "2026-11-20",
  hours: "08:15-20:00 ET",
  inHours: true,
  arms: { chain: { entry: "chain", target: "fixed" }, session: { entry: "session", target: "fixed" } },
  funds: { TQQQ: { bid: 47.41, ask: 47.42, refClose: 49.01, nextBuy: { chain: 45.34, session: null } } },
  ...over,
});

const arm = (over: Partial<LadderArmSummary> = {}): LadderArmSummary => ({
  lots: 8,
  closed: 6,
  open: 2,
  netPnl: 262.99,
  grossPnl: 263.38,
  fees: 0.39,
  unrealisedAtBid: -62.05,
  soldWithin18d: 6,
  inHospital: 0,
  medianHoldDays: 1,
  longestClosedHoldDays: 3,
  oldestOpenDays: 0,
  symbols: ["SOXL", "TQQQ"],
  ...over,
});

const sold: LadderHistoryRow = {
  positionId: "session:TQQQ:2026-11-12:1",
  arm: "session",
  symbol: "TQQQ",
  buySession: "2026-11-12",
  buyTime: "2026-11-12T10:00:00-05:00",
  buyPrice: 40,
  buyLevel: 40.5,
  refClose: 43,
  sellSession: "2026-11-14",
  sellTime: "2026-11-14T09:30:00-05:00",
  sellPrice: 41.6,
  targetPrice: 41.6,
  exitReason: "target_gain",
  holdDays: 2,
  netPct: 3.99,
  quantity: 20,
  price: -40,
  entryCash: -800,
  exitCash: 832,
  exitKind: "closed",
  grossPnl: 32,
  fees: 0.05,
  settlementFees: 0,
  slippage: 0,
  netPnl: 31.95,
};

describe("ladder's today tab", () => {
  it("says the module has not run when there is no store", () => {
    expect(html(<LadderToday data={{ ...payload(), dbPresent: false }} />)).toContain("has not run on this machine");
  });

  it("states that the rule is not a tested edge", () => {
    expect(html(<LadderToday data={payload()} />)).toContain("Not a tested edge");
  });
});

describe("ladder's open lots", () => {
  it("lists a lot's arm, fund, shares and price, target, days, bid and value, and flags the old one", () => {
    const out = html(<LadderPositions data={payload()} />);
    expect(out).toContain("20 × 46.50");
    expect(out).toContain("48.36 · +4%");
    expect(out).toContain("$922.00");
    expect(out).toContain("11-19 16:01");
    expect(out).toContain("31 days");
    expect(out).toContain("hospital");
    expect(out.match(/chip-warn/g)?.length).toBe(1);
  });

  it("names the decay arm's stepped target", () => {
    expect(targetText({ targetPrice: 55.8, targetStage: "breakeven" })).toBe("55.80 · breakeven");
  });

  it("gives one target where the arms holding a lot agree, else each arm's (#1740)", () => {
    const h = (arm: string, targetPrice: number, targetStage: string | null) => ({ arm, positionId: arm, targetPrice, targetStage });
    expect(targetsText([h("chain", 42.5, "gain"), h("session", 42.5, "gain")])).toBe("42.50 · +4%");
    expect(targetsText([h("chain", 42.5, "gain"), h("decay", 40.86, "breakeven")])).toBe("chain 42.50 · +4%; decay 40.86 · breakeven");
  });

  it("lists a lot several arms hold once, with each arm and its own subtotal, at the bid, gross (#1740)", () => {
    const shared = (arm: string, over: Partial<LadderOpenLot> = {}) =>
      lot({
        positionId: `${arm}:SOXL:2026-12-04:1`,
        arm,
        symbol: "SOXL",
        quantity: 22,
        buyPrice: 40.86,
        buySession: "2026-12-04",
        buyTime: "2026-12-04T08:15:43-05:00",
        entryValue: -898.92,
        lastBid: 36.1,
        valueAtBid: 794.2,
        unrealisedAtBid: -104.72,
        ...over,
      });
    const second = {
      positionId: "session:SOXL:2026-12-04:2",
      quantity: 24,
      entryValue: -980.64,
      valueAtBid: 866.4,
      unrealisedAtBid: -114.24,
    };
    const summary: LadderSummary = {
      ok: true,
      error: null,
      arms: { chain: arm({ open: 1, unrealisedAtBid: -104.72 }), session: arm({ open: 2, unrealisedAtBid: -218.96 }) },
      openLots: {},
    };
    const out = html(
      <LadderPositions data={payload({ openLots: [shared("chain"), shared("session"), shared("session", second)] })} summary={summary} />,
    );
    expect(out.match(/22 × 40\.86/g)?.length).toBe(1);
    expect(out.match(/24 × 40\.86/g)?.length).toBe(1);
    expect(out).toContain("open lots · at the bid, gross");
    expect(out).toContain("(-$104.72 each)"); // a lot two arms hold: each arm's figure
    expect(out).toContain("(-$114.24)</span>"); // one arm's lot: no "each"
    expect(out).toMatch(/class="chip"[^>]*>chain<\/span><span class="chip"[^>]*>session<\/span>/);
    // Per-arm subtotals, the module's own (`ladder summary`): chain holds one lot, session two.
    expect(out).toMatch(/chain<\/td><td[^>]*>1<\/td>.*?-\$104\.72/s);
    expect(out).toMatch(/session<\/td><td[^>]*>2<\/td>.*?-\$218\.96/s);
    expect(out).not.toMatch(/<\/td><span/); // every figure sits in a cell, never straight in the row
  });

  it("keeps two fills of the same fund, price and shares at different times apart (#1740)", () => {
    const at = (buyTime: string) =>
      lot({ positionId: buyTime, symbol: "SOXL", quantity: 22, buyPrice: 40.86, buySession: "2026-12-04", buyTime });
    expect(heldLots([at("2026-12-04T08:15:43-05:00"), at("2026-12-04T09:30:00-05:00")])).toHaveLength(2);
    const other = { ...at("2026-12-04T08:15:43-05:00"), arm: "session" };
    expect(heldLots([at("2026-12-04T08:15:43-05:00"), other])).toHaveLength(1);
  });

  it("never folds two lots of one arm, or lots marked apart, into one row (#1740)", () => {
    const at = (arm: string, over: Partial<LadderOpenLot> = {}) =>
      lot({
        positionId: `${arm}:${String(Math.random())}`,
        arm,
        symbol: "SOXL",
        quantity: 22,
        buyPrice: 40.86,
        buySession: "2026-12-04",
        buyTime: "2026-12-04T08:15:43-05:00",
        lastBid: 36.1,
        lastMarkTime: "2026-12-04T19:59:00-05:00",
        ...over,
      });
    // Two lots of the same arm, same fill: two rows, the arm once in each.
    const twice = heldLots([at("session"), at("session"), at("chain")]);
    expect(twice.map((r) => r.holders.map((h) => h.arm))).toEqual([["session", "chain"], ["session"]]);
    // A holder marked at another bid, or at another time, is its own row.
    expect(heldLots([at("session"), at("chain", { lastBid: 36.2 })])).toHaveLength(2);
    expect(heldLots([at("session"), at("chain", { lastMarkTime: "2026-12-04T19:58:00-05:00" })])).toHaveLength(2);
  });

  it("says so in the by-arm card when the module's summary could not be read (#1740)", () => {
    const out = html(
      <LadderPositions data={payload()} summary={{ ok: false, error: "ladder summary timed out", arms: {}, openLots: {} }} />,
    );
    expect(out).toContain("open, by arm · at the bid, gross");
    expect(out).toContain("ladder summary timed out");
  });

  it("marks each row at the summary's mark, so off-session a lot reads its overnight bid and the arms add up to the rows", () => {
    const night = "2026-11-20T23:40:05-05:00";
    const summary: LadderSummary = {
      ok: true,
      error: null,
      arms: { once: arm({ open: 1, unrealisedAtBid: -2 }) },
      openLots: {
        "once:TQQQ:2026-11-19:1": { symbol: "TQQQ", bid: 46.4, at: night, source: "overnight", valueAtBid: 928, changeAtBid: -2 },
      },
    };
    const [one] = markedLots([lot()], summary);
    expect(one).toMatchObject({ lastBid: 46.4, lastMarkTime: night, markSource: "overnight", valueAtBid: 928, unrealisedAtBid: -2 });
    const out = html(<LadderPositions data={payload({ openLots: [lot()] })} summary={summary} />);
    expect(out).toContain("46.40");
    expect(out).toContain("overnight bid · 11-20 23:40 ET");
    expect(out).toContain("$928.00");
    // Loading or failed: the ledger's recorded bid, labelled as such, never a blank.
    for (const s of [undefined, { ok: false, error: "x", arms: {}, openLots: {} }] as const) {
      const rec = html(<LadderPositions data={payload({ openLots: [lot()] })} summary={s} />);
      expect(rec).toContain("46.10");
      expect(rec).toContain("the recorded bid, 11-19 19:59 ET");
      expect(rec).not.toContain("overnight bid");
    }
  });

  it("says no lot is held on an empty book", () => {
    expect(html(<LadderPositions data={payload({ openLots: [] })} />)).toContain("no lot is held");
  });
});

describe("ladder's arms tab", () => {
  const summary = (): LadderSummary => ({
    ok: true,
    error: null,
    arms: { chain: arm(), session: arm({ netPnl: -10, unrealisedAtBid: 4, inHospital: 2 }) },
    openLots: {},
  });

  it("shows realised and unrealised and the two together, in the module's order", () => {
    const out = html(<LadderArms summary={summary()} status={status()} />);
    expect(out.indexOf("chain")).toBeLessThan(out.indexOf("session"));
    expect(out).toContain("$262.99");
    expect(out).toContain("-$62.05");
    expect(out).toContain("$200.94"); // 262.99 - 62.05
    expect(out).toContain("-$6.00"); // -10 + 4
  });

  it("describes every declared arm from the config, a fifth included, with no code change", () => {
    const out = html(<LadderArms summary={summary()} status={status()} decl={payload().arms} />);
    expect(out).toContain("fifth arm text");
    expect(out).toContain("session-decay");
    expect(out).toContain("chain summary text");
  });

  it("says the module's summary could not be read", () => {
    expect(
      html(<LadderArms summary={{ ok: false, error: "ladder read unavailable — boom", arms: {}, openLots: {} }} status={undefined} />),
    ).toContain("ladder read unavailable — boom");
  });
});

describe("ladder's help", () => {
  it("says plainly that the rule is not a tested edge and names the four arms and the verdicts", () => {
    const out = html(<LadderHelp status={status()} />);
    expect(out).toContain("not a tested edge");
    for (const arm of ["session", "chain", "once", "decay"]) expect(out).toContain(arm);
    expect(out).toContain("Item 26");
    expect(out).toContain("Item 27");
    expect(out).toContain("Item 95");
    expect(out).toContain("Holm");
    expect(out).toContain("Item 96");
    expect(out).toContain("no gain on TQQQ");
    expect(out).toContain("Item 135, on SOXL alone: failed every arm");
    // A later test re-ran the falling target too, so item 27's pass never stands as the last word.
    expect(out).toContain("Item 129, at real stock quotes: failed every arm");
    expect(out.indexOf("Item 129")).toBeGreaterThan(out.indexOf("Item 27"));
    expect(out).toContain("$0.0008 per share");
  });

  it("writes rates with per, never a", () => {
    const out = html(<LadderHelp status={status()} />);
    expect(out).not.toMatch(/\b(a|one lot a) (session|day|minute|share)\b/);
  });
});

describe("ladder's models", () => {
  it("writes a time on the ET clock from the offset the module wrote", () => {
    expect(whenEt("2026-11-19", "2026-11-19T16:01:31-05:00")).toBe("11-19 16:01");
    expect(whenEt("2026-11-19", "2026-11-19T21:01:31Z")).toBe("11-19 16:01");
  });

  it("draws a sold lot as the buy and the sale, with the costs apart", () => {
    const m = lotModel(sold);
    expect(m.legs[0]).toMatchObject({ buy: true, tag: "BUY", text: "20 TQQQ @ 40.00" });
    expect(m.legs[0]!.quote).toContain("filled lower on a gap");
    expect(m.cash).toBe(31.95);
    expect(m.after.join(" ")).toContain("exit +$832.00");
    expect(m.after.join(" ")).toContain("fees $0.05");
    expect(m.side[0]).toBe("net +3.99% of cost");
  });
});

describe("ladder's place in the console", () => {
  it("has a tab for each page the spec names", () => {
    expect(LADDER_SLIDES.map((s) => s.id)).toEqual([
      "summary",
      "positions",
      "history",
      "arms",
      "decisions",
      "performance",
      "costs",
      "changes",
      "guide",
    ]);
  });

  it("is hidden when the suite says its module is off, shown when unknown", () => {
    const off = {
      ok: true,
      capabilities: {},
      modules: { ladder: { configured: false, enabled: false, missing: [] } },
      services: {},
      features: {},
    } as never;
    expect(isModuleVisible("ladder", off)).toBe(false);
    expect(isModuleVisible("ladder", undefined)).toBe(true);
  });
});

describe("ladder's history, one row per lot (#1740)", () => {
  const second = { ...sold, positionId: "decay:TQQQ:2026-11-12:1", arm: "decay", netPnl: 31.95 };
  const lots = [
    {
      key: "k",
      row: sold,
      holders: [
        { arm: "decay", positionId: second.positionId, netPnl: 31.95 },
        { arm: "session", positionId: sold.positionId, netPnl: 31.95 },
      ],
    },
  ];
  const body = (over: Record<string, unknown> = {}) =>
    html(
      <LadderLotsBody
        arms={["chain", "decay", "session"]}
        arm={null}
        onArm={() => undefined}
        history={{ rows: [sold, second], lots, counts: { lots: 1, armLots: 2 }, totals: null }}
        halfDays={new Set<string>()}
        loading={false}
        {...over}
      />,
    );

  it("lists a lot once with a chip for each arm holding it and its net each", () => {
    const out = body();
    expect(out.match(/lh-holder"/g)?.length).toBe(2);
    expect(out).toContain("decay");
    expect(out).toContain("TQQQ ×20");
  });

  it("offers an arm dropdown, all arms first, like the other modules", () => {
    const out = body();
    expect(out).toContain("<select");
    expect(out).toContain(">all arms<");
    expect(out).toContain(">chain<");
  });

  it("totals no money across arms: counts and pick an arm, in the chip", () => {
    const out = body();
    expect(out).toContain("1 lot, 2 arm-lots");
    expect(out).toContain("pick an arm for its totals");
    expect(out).not.toContain("$31.95 net");
  });

  it("gives a picked arm's own totals", () => {
    const t = { positions: 1, gross: 32, fees: 0.05, settlementFees: 0, slippage: 0, net: 31.95 };
    const out = body({
      arm: "session",
      history: { rows: [sold], lots: [{ ...lots[0], holders: [lots[0]!.holders[1]!] }], counts: { lots: 1, armLots: 1 }, totals: t },
    });
    expect(out).not.toContain("pick an arm for its totals");
    expect(out).toContain("$31.95");
  });

  it("marks a lot sold on a half day", () => {
    expect(body({ halfDays: new Set(["2026-11-14"]) })).toContain("½ day");
    expect(body()).not.toContain("½ day");
  });
});
