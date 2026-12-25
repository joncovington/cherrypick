import { describe, expect, it } from "vitest";
import { renderToString } from "react-dom/server";
import { MemoryRouter } from "react-router-dom";
import type {
  ManageAccount,
  ManageAttention,
  ManageAttentionItem,
  ManagePayoff,
  ManageTrade,
  ManageWheel,
  ManageWheelCheck,
  ManageWheelCycle,
} from "@console/shared";
import {
  CYCLE_TABS,
  CycleBody,
  cycleKey,
  CycleCard,
  cyclesIn,
  cycleBoxId,
  NO_WHEEL,
  PriceLine,
  standWords,
  WheelCards,
  wheelHolding,
} from "../src/pages/Live/WheelCards";
import { writePref } from "../src/lib/prefs";
import { scoped } from "../src/pages/Live/AttentionCard";
import { aligned, inView, tables } from "./viewTables";

/**
 * Live → wheel draws packages/manage's wheel view and decides nothing. The guards: an account with no
 * cycle says so plainly (and why, when the view has an error); an unreconciled cycle lists its
 * problems and shows no wheel rule; shares that predate the history show no basis, never a number;
 * and "tested" is manage's flag, never re-derived from the price and the strike.
 */

function text(html: string): string {
  return html
    .replace(/<!-- -->/g, "")
    .replace(/<[^>]+>/g, " ")
    .replace(/&amp;/g, "&")
    .replace(/&#x27;/g, "'")
    .replace(/\s+/g, " ")
    .trim();
}

function check(over: Partial<ManageWheelCheck> = {}): ManageWheelCheck {
  return {
    leg: "2026-11-20 50P",
    symbol: "XYZ 261120P00050000",
    right: "P",
    strike: 50,
    expiration: "2026-11-20",
    dte: 38,
    quantity: -1,
    spot: 50,
    mid: 1.2,
    openPrice: 1,
    wide: null,
    tested: true,
    intrinsic: 0,
    extrinsic: 1.2,
    extrinsicDollars: 120,
    band: null,
    bandMissing: "no band for the name in the snapshot",
    beyondBand: null,
    restingBtc: [],
    btcPrice: null,
    markAtOrUnderBtc: null,
    ...over,
  };
}

/** The cycle's own put, near its strike, as manage's attention list writes it. */
function nearItem(over: Partial<ManageAttentionItem> = {}): ManageAttentionItem {
  return {
    underlying: "XYZ",
    symbol: "XYZ   261120P00050000",
    leg: "2026-11-20 50P",
    right: "P",
    strike: 50,
    expiration: "2026-11-20",
    dte: 38,
    quantity: -1,
    spot: 50.8,
    distance: 0.016,
    mid: 1.2,
    extrinsic: 1.2,
    level: "near",
    why: "1.6% from the strike",
    ...over,
  };
}

/** The open put cycle packages/manage's own test (test_wheel_rules) evaluates, as the reader shapes it. */
function cycle(over: Partial<ManageWheelCycle> = {}): ManageWheelCycle {
  return {
    underlying: "XYZ",
    status: "open",
    reconciled: true,
    problems: [],
    flat: false,
    start: "2026-10-01",
    startKnown: true,
    end: null,
    days: 12,
    assignments: 0,
    calledAway: 0,
    shares: 0,
    basisKnown: true,
    lots: [],
    openOptions: [{ symbol: "XYZ 261120P00050000", leg: "2026-11-20 50P", quantity: -1 }],
    contracts: ["XYZ 261120P00050000"],
    credits: 100,
    debits: 0,
    netCash: 100,
    fees: -1.1,
    netPremium: 100,
    dividends: 0,
    taxBasis: null,
    wheelBasis: null,
    breakeven: { price: 49.011, basis: "put strike less net cash" },
    optionPnl: { realised: 0, unrealised: -20 },
    stockPnl: { realised: 0, unrealised: 0 },
    pnlNet: -21.1,
    skateYield: { value: -0.128, capped: false, capital: 5000, basis: "comparison figure: net P&L / time-weighted capital x 365 / days" },
    events: [{ date: "2026-10-01", what: "open", legs: ["STO 1 2026-11-20 50P @ 1.00"], cash: 100, fees: -1.1 }],
    today: [check()],
    tradeIds: ["XYZ"],
    ...over,
  };
}

function trade(over: Partial<ManageTrade> = {}): ManageTrade {
  return {
    tradeId: "XYZ",
    tradeIdProvisional: false,
    mergedIds: [],
    underlying: "XYZ",
    spot: 50,
    kind: "credit",
    shape: "naked put",
    intent: null,
    note: null,
    cost: null,
    value: null,
    pnlGross: -20,
    pnlNet: null,
    fees: null,
    basis: "order_chain",
    chain: null,
    capture: null,
    nearestShortExpiry: "2026-11-20",
    nearestShortDte: 38,
    action: "ROLL_OR_CLOSE",
    confidence: 50,
    rule: "wheel.tested",
    reason: "tested",
    explanation: null,
    agreeing: [],
    conflicts: [],
    replaces: [],
    roll: null,
    fired: [
      {
        rule: "wheel.tested",
        action: "ROLL_OR_CLOSE",
        confidence: 50,
        reason: "the 2026-11-20 50P is tested (50 at or through the strike)",
        legs: null,
      },
      { rule: "credit.time_exit", action: "REVIEW", confidence: 75, reason: "not a wheel rule", legs: null },
    ],
    legs: [],
    opening: null,
    order: null,
    takeProfit: null,
    stop: null,
    timeExit: null,
    earnings: null,
    exDividend: null,
    profile: null,
    earningsTrade: null,
    heldForEarnings: [],
    pmcc: null,
    wheel: [
      {
        underlying: "XYZ",
        start: "2026-10-01",
        status: "open",
        problems: null,
        takeProfit: [{ leg: "2026-11-20 50P", mid: 1.2, btcPrice: 0.03, source: "the default", hit: false }],
        rolls: [
          {
            leg: "2026-11-20 50P",
            expiration: "2026-12-18",
            quotedAt: "2026-10-12T18:45:00Z",
            source: null,
            considered: [],
            why: null,
            netZero: {
              closePrice: 1.2,
              open: { strike: 47, bid: 1.7, ask: 1.9, mid: 1.8 },
              net: 0.6,
              expiration: "2026-12-18",
              legs: ["BTC 1 2026-11-20 50P @ 1.20", "STO 1 2026-12-18 47P @ 1.80 (quoted 1.70/1.90)"],
              check: {
                verdict: "ok",
                credit: 60,
                maxLossBefore: 4850,
                maxLossAfter: 4490,
                shapeBefore: "naked put",
                shapeAfter: "naked put",
                problems: [],
                notes: [],
                after: [],
              },
              checkError: null,
            },
            netZeroWhy: null,
            premiumGambit: null,
            premiumGambitWhy: "the price the short was sold at is unknown",
          },
        ],
        nextLeg: null,
      },
    ],
    ...over,
  };
}

function wheel(over: Partial<ManageWheel> = {}): ManageWheel {
  return {
    cycles: [cycle()],
    flagged: [],
    outside: {},
    leftOut: [],
    names: null,
    bandsDay: null,
    bandsMissing: "the snapshot carries no skate bands",
    error: null,
    ...over,
  };
}

function account(w: ManageWheel | null, trades: ManageTrade[] = [trade()]): ManageAccount {
  return {
    account: "****1234",
    netLiq: 100000,
    maintenance: null,
    buyingPower: null,
    riskBudget: null,
    pnlGross: null,
    counts: {},
    trades,
    excluded: [],
    portfolio: null,
    wheel: w,
    pmcc: null,
  };
}

/** The page and every lightbox tab of every cycle: what the cards hold now sits in the boxes they open. */
function everything(a: ManageAccount): string {
  const page = renderToString(
    <MemoryRouter>
      <WheelCards a={a} />
    </MemoryRouter>,
  );
  const boxes = (a.wheel?.cycles ?? []).flatMap((c) =>
    CYCLE_TABS.map((t) => renderToString(<CycleBody c={c} trades={a.trades} tab={t.id} />)),
  );
  return [page, ...boxes].join("\n");
}

function render(a: ManageAccount): string {
  return text(everything(a));
}

describe("the wheel tab", () => {
  it("leaves the cycles section out when no wheel is running, rather than drawing a card to say so", () => {
    // 2026-11-12: a card with nothing to show is hidden, and a section whose cards all are goes too.
    for (const w of [wheel({ cycles: [] }), wheel({ cycles: [], error: "the trade history is the designated account's" })]) {
      const out = render(account(w));
      expect(out).not.toContain(NO_WHEEL);
      expect(out).not.toContain("How does each cycle stand?");
    }
  });

  it("an evaluation from before the wheel view shows no cycles section either", () => {
    const out = render(account(null));
    expect(out).not.toContain("written before the wheel view");
    expect(out).not.toContain("How does each cycle stand?");
  });

  it("keeps the cycles section for a name left out or a flagged delivery, with no cycle", () => {
    const out = render(account(wheel({ cycles: [], leftOut: ["SPX"] })));
    expect(out).toContain("How does each cycle stand?");
    expect(out).toContain("left out, cash-settled");
  });

  it("an open cycle shows manage's money in the suite's layout, its check and its wheel rules", () => {
    const out = render(account(wheel()));
    expect(out).toContain("XYZ ? ");
    expect(out).toContain("net cash +$100.00");
    expect(out).toContain("fees paid $1.10");
    expect(out).toContain("breakeven 49.01 a share (put strike less net cash)");
    expect(out).toContain("P&L net -$21.10");
    expect(out).toContain("option, unrealised -$20.00");
    expect(out).toContain("comparison figure");
    expect(out).toContain("-12.8%");
    // Today's check: no band in the snapshot, said so; nothing resting.
    expect(out).toContain("no band for this name");
    expect(out).not.toContain("band not in the snapshot (no band for the name in the snapshot)");
    expect(out).toContain("none resting");
    expect(out).toContain("1.20 a share · $120.00");
    // The wheel rule that fired, and only the wheel's: the roll candidates with their verdicts.
    expect(out).toContain("wheel.tested");
    expect(out).not.toContain("credit.time_exit");
    expect(out).toContain("net-zero 0.60 cr a share");
    expect(out).toContain("check-roll ok");
    expect(out).toContain("premium gambit none: the price the short was sold at is unknown");
    expect(out).toContain("buy-to-close 0.03 (the default), marked 1.20: above it");
  });

  it("an unreconciled cycle lists its problems and shows no wheel rule", () => {
    const c = cycle({
      status: "unreconciled",
      reconciled: false,
      problems: ["a close the history never saw opened", "an unmatched delivery"],
    });
    const t = trade({
      fired: [{ rule: "wheel_data", action: "REVIEW", confidence: null, reason: "the wheel cycle does not reconcile", legs: null }],
      wheel: [
        {
          underlying: "XYZ",
          start: "2026-10-01",
          status: "unreconciled",
          problems: c.problems,
          takeProfit: null,
          rolls: null,
          nextLeg: null,
        },
      ],
    });
    const out = render(account(wheel({ cycles: [c] }), [t]));
    expect(out).toContain("unreconciled");
    expect(out).toContain("a close the history never saw opened");
    expect(out).toContain("an unmatched delivery");
    expect(out).toContain("no wheel rule judged");
    expect(out).not.toContain("wheel_data");
    expect(out).not.toContain("check-roll");
    expect(out).not.toContain("fired");
  });

  it("shares that predate the history show no basis, never a number", () => {
    const c = cycle({
      shares: 100,
      basisKnown: false,
      startKnown: false,
      // Even were a figure there, the page must not print it as a basis.
      taxBasis: 42.5,
      wheelBasis: 41.25,
      breakeven: null,
      stockPnl: { realised: null, unrealised: null },
      pnlNet: null,
      lots: [{ date: null, shares: 100, price: null, source: "before the history" }],
    });
    const out = render(account(wheel({ cycles: [c] })));
    expect(out).toContain("tax basis unknown, shares predate the history");
    expect(out).toContain("wheel basis unknown, shares predate the history");
    expect(out).not.toContain("42.50");
    expect(out).not.toContain("41.25");
    expect(out).toContain("at least 12 (shares predate the history)");
    expect(out).toContain("P&L net unknown");
  });

  it("tested is manage's flag, never worked out from the price and the strike", () => {
    // A put at 50 with the price at 60 is not tested by arithmetic; manage's flag says it is.
    const flagged = render(account(wheel({ cycles: [cycle({ today: [check({ spot: 60, tested: true })] })] })));
    expect(flagged).toMatch(/60\.00 1\.20 tested /);
    // And the other way: through the strike by arithmetic, not tested by the flag.
    const unflagged = render(account(wheel({ cycles: [cycle({ today: [check({ spot: 45, tested: false })] })] })));
    expect(unflagged).toMatch(/45\.00 1\.20 not tested /);
    // No price: neither tested nor not.
    const unknown = render(account(wheel({ cycles: [cycle({ today: [check({ spot: null, tested: null })] })] })));
    expect(unknown).toMatch(/— 1\.20 no price /);
    expect(unknown).not.toMatch(/1\.20 (not )?tested /);
  });

  it("says whose quotes a roll is priced on, from manage's own source and stamp, in ET", () => {
    // The income reading: its own stamp, never "the previous afternoon" (it can be this one).
    const income = render(account(wheel()));
    expect(income).toContain("priced on the income reading, taken 2026-10-12 14:45 ET");
    expect(income).not.toContain("previous afternoon");
    // This session's roll-out chains, with the expiries looked at; the snapshot's -0600 stamp read as ET.
    const t = trade();
    const note = t.wheel![0]!;
    note.rolls = [
      {
        ...note.rolls![0]!,
        source: "roll-out chains",
        quotedAt: "2026-10-21T14:35:47-0600",
        considered: [
          { expiration: "2026-11-27", netZero: false },
          { expiration: "2026-12-18", netZero: true },
        ],
      },
    ];
    const chains = render(account(wheel(), [t]));
    expect(chains).toContain(
      "priced on this session's roll-out chains, read 2026-10-21 16:35 ET (looked at 2026-11-27, no net-zero; 2026-12-18)",
    );
  });

  it("labels the check's underlying column as the PMCC card does", () => {
    const html = everything(account(wheel()));
    expect(html).toContain("<th>underlying</th>");
    expect(html).not.toContain("<th>price</th>");
  });

  it("lists history rows outside any cycle, and nothing when there are none", () => {
    const out = render(account(wheel({ outside: { ABC: ["2026-10-02 sold 1 2026-11-20 60C, no shares behind it"], DEF: [] } })));
    expect(out).toContain("History outside any cycle");
    expect(out).toContain("ABC: 2026-10-02 sold 1 2026-11-20 60C, no shares behind it");
    expect(out).not.toContain("DEF:");
    expect(render(account(wheel()))).not.toContain("History outside any cycle");
  });

  it("a cycle flat at a loss reads as waiting for a put, counted apart from the open ones", () => {
    const waiting = cycle({ status: "waiting", flat: true, openOptions: [], today: [], shares: 0 });
    const out = render(account(wheel({ cycles: [cycle(), waiting] })));
    expect(out).toContain("open 1");
    expect(out).toContain("waiting 1");
    // When it went flat (its last event), and that it holds nothing: it is not a live position.
    expect(out).toContain("Flat since 2026-10-01, holds nothing");
  });

  it("says once which cash-settled index names were left out, and nothing when none were", () => {
    const out = render(account(wheel({ leftOut: ["SPX", "XSP"] })));
    expect(out).toContain("left out, cash-settled (no shares are ever delivered): SPX, XSP");
    expect(render(account(wheel()))).not.toContain("left out, cash-settled");
  });
});

/**
 * The tab keeps to what the wheel holds. A name wheeled once can carry another trade (a PMCC): its legs
 * are not the wheel's, so what needs a look keeps to the cycles' own open contracts, and a payoff that
 * prices the whole name says which legs in it are not the wheel's.
 */
describe("what the wheel holds", () => {
  const pmccShort = { underlying: "XYZ", symbol: "XYZ   261218C00060000", leg: "2026-12-18 60C" };
  const wheelPut = { underlying: "XYZ", symbol: "XYZ   261120P00050000", leg: "2026-11-20 50P" };

  it("holds a running cycle's open contracts, and nothing for a complete or waiting one", () => {
    const h = wheelHolding(
      wheel({
        cycles: [
          cycle(),
          cycle({ underlying: "AAA", status: "waiting", flat: true, openOptions: [], shares: 0 }),
          cycle({ underlying: "BBB", status: "complete", openOptions: [], shares: 0 }),
        ],
      }),
    )!;
    expect(h.names).toEqual(["XYZ"]);
    expect([...h.symbols]).toEqual(["XYZ 261120P00050000"]);
    expect(wheelHolding(null)).toBeNull();
  });

  it("needs-a-look keeps the wheel's own put and leaves a PMCC's call on the same name out", () => {
    const attention = { nearPct: 0.03, expiringDays: 7, items: [], expiring: [pmccShort, wheelPut] } as unknown as ManageAttention;
    const h = wheelHolding(wheel())!;
    const kept = scoped(attention, h.names, h.symbols);
    expect(kept.expiring.map((e) => e.leg)).toEqual(["2026-11-20 50P"]);
    // By name alone, the PMCC's call came along.
    expect(scoped(attention, ["XYZ"]).expiring).toHaveLength(2);
  });
});

/** Live → wheel in the simple and detail views (2026-10-21). */
describe("the wheel check, simple and detail", () => {
  const shape = (view: "simple" | "detail") =>
    tables(inView(view, () => everything(account(wheel())))).find((t) => t.headers.includes("tested"))!;

  it("has no intrinsic column in either view, and keeps the band columns to detail", () => {
    const simple = shape("simple");
    const detail = shape("detail");
    expect(simple.headers).not.toContain("intrinsic (a share)");
    expect(detail.headers).not.toContain("intrinsic (a share)");
    for (const h of ["skate band", "strike vs band"]) {
      expect(simple.headers).not.toContain(h);
      expect(detail.headers).toContain(h);
    }
    expect(simple.headers).toContain("underlying");
    expect(aligned(simple)).toBe(true);
    expect(aligned(detail)).toBe(true);
  });
});

/** Live → wheel, the redesign (2026-11-06): needs a look first, each cycle a parent card with a lightbox. */
describe("the wheel tab, laid out by question", () => {
  const page = (a: ManageAccount): string =>
    renderToString(
      <MemoryRouter>
        <WheelCards a={a} />
      </MemoryRouter>,
    );

  it("puts needs a look first, then each cycle, and draws no payoff", () => {
    const a = account(wheel({ names: ["XYZ"] }));
    a.attention = { nearPct: 0.03, expiringDays: 7, items: [nearItem()], expiring: [] };
    a.payoff = {
      names: [{ underlying: "XYZ", pnlNow: 5, breakevens: [49], grid: [], curves: [], legs: [], spot: 50, iv: null, model: null } as never],
    };
    const out = text(page(a));
    expect(out.indexOf("What needs a look?")).toBeLessThan(out.indexOf("How does each cycle stand?"));
    expect(out).not.toContain("what if");
    expect(out).not.toContain("payoff");
    expect(out).toContain("near its strike");
  });

  it("a cycle is a parent card: net, breakeven, days and today's short, with its history behind a button", () => {
    const html = page(account(wheel()));
    const out = text(html);
    expect(out).toContain("XYZ ? ");
    expect(out).toContain("-$21.10 net XYZ at ");
    expect(out).toContain("short option 2026-11-20 50P expires in 38 days");
    // What moved into the lightbox: the history table, the money and the rules are not on the page.
    expect(html).not.toContain("<table");
    expect(out).not.toContain("wheel.tested");
    expect(out).not.toContain("tax basis");
  });

  it("an unreconciled cycle keeps its red line on the card", () => {
    const c = cycle({ status: "unreconciled", reconciled: false, problems: ["an unmatched delivery"] });
    const out = text(page(account(wheel({ cycles: [c] }))));
    expect(out).toContain("does not reconcile");
    expect(out).toContain("an unmatched delivery");
  });

  it("a cycle's lightbox has history, money and P&L, and rules", () => {
    expect(CYCLE_TABS.map((t) => t.label)).toEqual(["history", "money & P&L", "wheel rules"]);
    expect(cycleKey(cycle())).toBe("XYZ-2026-10-01");
  });

  it("opens each of the three from its own link, the tab in the address", () => {
    const at = (route: string) =>
      text(
        renderToString(
          <MemoryRouter initialEntries={[route]}>
            <WheelCards a={account(wheel())} />
          </MemoryRouter>,
        ),
      );
    const out = at("/live/wheel");
    for (const l of ["History ›", "Money ›", "Rules ›"]) expect(out).toContain(l);
    expect(cycleBoxId(cycle(), "history")).toBe("XYZ-2026-10-01");
    expect(cycleBoxId(cycle(), "money")).toBe("XYZ-2026-10-01:money");
  });

  it("marks the price against the breakeven, amber on manage's flag alone", () => {
    const line = (over: Partial<ManageWheelCheck>) => renderToString(<PriceLine c={cycle({ today: [check(over)] })} />);
    // Over the strike and flagged; under it and not: the flag decides.
    expect(line({ spot: 60, tested: true })).toContain("pa-line-mark is-out");
    expect(line({ spot: 45, tested: false })).not.toContain("is-out");
    expect(line({ spot: 60, tested: false })).toContain("49.01 even");
    // Nothing to place: no price, or no breakeven.
    expect(line({ spot: null })).toBe("");
    expect(renderToString(<PriceLine c={cycle({ breakeven: null })} />)).toBe("");
  });

  it("draws the tested short's strike, else the nearest one's", () => {
    const line = (...today: ManageWheelCheck[]) => renderToString(<PriceLine c={cycle({ today })} />);
    const far = check({ strike: 40, spot: 61, tested: false });
    const near = check({ strike: 65, spot: 61, tested: false });
    expect(line(far, near)).toContain("65 strike");
    const tested = line(near, { ...far, tested: true });
    expect(tested).toContain("40 strike");
    expect(tested).toContain("is-out");
  });

  it("says a short manage could not judge has no price, beside one it could", () => {
    const card = (...flags: Array<boolean | null>) =>
      text(
        renderToString(
          <MemoryRouter>
            <CycleCard c={cycle({ today: flags.map((tested) => check({ tested })) })} />
          </MemoryRouter>,
        ),
      );
    expect(card(false, null)).toContain("no price");
    expect(card(false, false)).not.toContain("no price");
    expect(card(true, null)).not.toContain("no price");
  });

  it("says where the stock is against the breakeven, and why there is none", () => {
    expect(standWords(cycle({ today: [check({ spot: 45 })] }))).toBe("XYZ at 45.00, below its 49.01 breakeven");
    expect(standWords(cycle({ today: [check({ spot: 60 })] }))).toBe("XYZ at 60.00, above its 49.01 breakeven");
    expect(standWords(cycle({ today: [] }))).toBe("Breakeven 49.01 a share");
    expect(standWords(cycle({ status: "complete", calledAway: 100, end: "2026-11-20" }))).toBe("Called away 2026-11-20");
  });

  it("heads each account's wheel with its name only where the page shows several", () => {
    const draw = (named: boolean) =>
      renderToString(
        <MemoryRouter>
          <WheelCards a={account(wheel())} named={named} />
        </MemoryRouter>,
      );
    expect(draw(true)).toContain('class="wh-account"');
    expect(draw(false)).not.toContain('class="wh-account"');
  });
});

describe("the wheel tab's state choice and rows", () => {
  const cycles = [
    cycle({ underlying: "AAA", status: "open", start: "2026-10-01" }),
    cycle({ underlying: "BBB", status: "waiting", start: "2026-09-11" }),
    cycle({ underlying: "CCC", status: "complete", start: "2026-06-03", end: "2026-08-21" }),
  ];
  function page(route: string, cs: ManageWheelCycle[] = cycles): string {
    return text(
      renderToString(
        <MemoryRouter initialEntries={[route]}>
          <WheelCards a={account(wheel({ cycles: cs }))} />
        </MemoryRouter>,
      ),
    );
  }

  it("opens on what is running now, with every state counted", () => {
    const out = page("/live/wheel");
    expect(out).toContain("AAA ? ");
    expect(out).toContain("BBB ? ");
    expect(out).not.toContain("CCC ? ");
    for (const s of ["active 2", "open 1", "waiting 1", "complete 1", "all 3"]) expect(out).toContain(s);
    // No unreconciled cycle, so no choice for one.
    expect(out).not.toContain("unreconciled 0");
  });

  it("takes the state from the URL", () => {
    const out = page("/live/wheel?state=complete");
    expect(out).toContain("CCC ? ");
    expect(out).not.toContain("AAA ? ");
    expect(page("/live/wheel?state=all")).toContain("CCC ? ");
    expect(page("/live/wheel?state=waiting", [cycles[0]!])).toContain("No waiting cycles.");
  });

  it("counts an unreconciled cycle as active and gives it its own choice", () => {
    const odd = cycle({ underlying: "DDD", status: "unreconciled", problems: ["history starts after the shares"] });
    expect(cyclesIn([...cycles, odd], "active").map((c) => c.underlying)).toEqual(["AAA", "BBB", "DDD"]);
    expect(page("/live/wheel", [...cycles, odd])).toContain("unreconciled 1");
  });

  it("draws one line a cycle in rows, the card opening from it", () => {
    void writePref("view.wheel", "rows");
    try {
      const html = renderToString(
        <MemoryRouter initialEntries={["/live/wheel"]}>
          <WheelCards a={account(wheel({ cycles }))} />
        </MemoryRouter>,
      );
      expect(html.match(/class="tr-row"/g)?.length).toBe(2);
      expect(text(html)).toContain("since 2026-10-01");
      // Closed rows hold no card.
      expect(text(html)).not.toContain("AAA ? ");
    } finally {
      void writePref("view.wheel", "cards");
    }
  });
});
