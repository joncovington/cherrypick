import { describe, expect, it } from "vitest";
import { renderToString } from "react-dom/server";
import type { ReactElement } from "react";
import type { ManageAccount, ManageCandidates, ManagePnlSource, ManagePortfolio, ManageStressTrade } from "@console/shared";
import { AddingTradesCard } from "../src/pages/Live/IncomeCard";
import { BandsHistoryBody } from "../src/pages/Live/BandsHistory";
import {
  LimitTiles,
  NameDayCard,
  ReportsCard,
  SourceCard,
  SourceList,
  StressLimitCard,
  StressTrades,
  expiresAfter,
} from "../src/pages/Live/LimitCards";
import { limitText, limitValue } from "../src/pages/Live/LimitsCard";
import { zeroDteChip } from "../src/pages/Live/ManagePage";
import { cashRoomRows, guidanceHome } from "../src/pages/Live/PortfolioCards";

/**
 * The portfolio tab's limits. The guards: amber follows manage's own flags, the rows shown add up to the
 * total beside them, a trade with a caveat is never folded into "others", what is unread says so, and an
 * evaluation from before the figures draws no empty card.
 */

const render = (el: ReactElement) => renderToString(el).replace(/<!-- -->/g, "");
const text = (html: string) => html.replace(/<[^>]+>/g, " ").replace(/\s+/g, " ");

function trade(i: number, pnl: number | null, over: Partial<ManageStressTrade> = {}): ManageStressTrade {
  return {
    tradeId: `T${i}-261218-1`,
    underlying: `T${i}`,
    shape: "iron condor",
    expiration: "2026-12-18",
    pnl,
    estimated: false,
    notPriced: [],
    ...over,
  };
}

const TRADES = [
  ...[-900, -800, -700, -600, -500, -400, -300, -200].map((v, i) => trade(i, v)),
  trade(8, -100, { estimated: true }),
  trade(9, null, { notPriced: ["-1 48P"] }),
];

function book(over: { stress?: object; name?: object; p?: Partial<ManagePortfolio> } = {}): ManagePortfolio {
  return {
    benchmark: "SPY",
    netLiq: 18000,
    complete: true,
    unmodelledLegs: [],
    noBeta: [],
    guidance: [],
    ruleConfidence: null,
    ruleEvidence: [],
    underlyings: [
      { underlying: "AAA", bwd: 5, normalDay: { movePct: 0.02, side: "down", dollars: 99, pctNetLiq: 0.0055, partial: false } },
      { underlying: "BBB", bwd: -2, normalDay: { movePct: 0.01, side: "up", dollars: 20, pctNetLiq: 0.0011, partial: true } },
      { underlying: "CCC", bwd: null, normalDay: null },
    ],
    ladder: null,
    bands: {
      delta: { low: -10, high: 20, value: -4, inside: true, basis: "theta", leverage: null, leverageLow: null, leverageHigh: null },
      theta: { low: 0, high: 0.005, value: 0.001, inside: true },
      dispersion: null,
      buyingPower: { low: 0, high: 0.8, value: 0.62, inside: true, vix: null, basis: "cash" },
      stockExposure: null,
      spreadRisk: null,
      cashStress: {
        low: -0.2,
        high: null,
        value: -0.25,
        inside: false,
        move: -0.2,
        ivShift: 0.1,
        pnl: -4500,
        leftOut: [],
        modelled: -4400,
        estimated: -100,
        trades: TRADES,
        notPriced: ["T9-261218-1"],
        after: [{ expiration: "2026-12-18", pnl: -900, value: -0.05, trades: 1, inside: true }],
        ...over.stress,
      },
      nameDay: { low: 0, high: 0.005, value: 0.0055, underlying: "AAA", inside: false, over: ["AAA"], leftOut: ["CCC"], ...over.name },
    },
    ...over.p,
  } as unknown as ManagePortfolio;
}

describe("the limits at a glance", () => {
  it("draws five tiles and takes over from manage's flag, never from the figure", () => {
    const html = render(<LimitTiles p={book()} />);
    expect(html.match(/class="pa-gl[ "]/g)).toHaveLength(5);
    expect(html.match(/pa-gl is-over/g)).toHaveLength(2);
    expect(text(html)).toContain("Largest name, AAA 0.55% limit 0.50% over");
    // The same figures under a flag that says inside carry no amber.
    expect(render(<LimitTiles p={book({ stress: { inside: true }, name: { inside: true } })} />)).not.toContain("is-over");
  });

  it("says no reading rather than inside where a band was not judged", () => {
    const html = render(<LimitTiles p={book({ stress: { value: null, inside: null, pnl: null } })} />);
    expect(text(html)).toContain("Stress loss — limit 20% no reading");
  });
});

describe("the sixth tile", () => {
  type Limits = NonNullable<ManageAccount["limits"]>;
  const row = (id: string, over: object = {}) => ({
    id,
    label: id,
    unit: "share",
    value: 0.3,
    low: null,
    high: 0.25,
    source: "guidance band",
    state: "over",
    ...over,
  });
  const day = row("day_loss", { label: "the day's P&L", unit: "$", value: -500, low: -350, high: null, source: "share of net liq" });
  const tiles = (rows: object[], p = book()) => render(<LimitTiles p={p} limits={{ rows } as unknown as Limits} />);
  const count = (html: string) => html.match(/class="pa-gl[ "]/g)!.length;

  it("is drawn only while a limit the five do not show is past", () => {
    expect(count(tiles([{ ...day, state: "within" }, row("vega", { state: "near" })]))).toBe(5);
    const one = tiles([day]);
    expect(count(one)).toBe(6);
    expect(text(one)).toContain("The day&#x27;s P&amp;L -$500.00 down to -$350.00 over");
  });

  it("does not repeat what a tile already judges, but shows your own limit where the tile's band says inside", () => {
    const same = ["stress", "name_day", "delta", "theta", "buying_power"].map((id) => row(id));
    expect(count(tiles(same))).toBe(5);
    const yours = row("delta", { label: "delta, beta-weighted", unit: "shares", value: -4, low: -3, high: 3, source: "yours" });
    expect(text(tiles([yours]))).toContain("Your limit: delta, beta-weighted -4.0 -3.0 to 3.0 over");
    // The delta tile is itself outside: one tile says it.
    const p = book();
    const out = { ...p, bands: { ...p.bands!, delta: { ...p.bands!.delta, inside: false } } };
    expect(count(tiles([yours], out))).toBe(5);
  });

  it("counts a cash account's stock and spread caps, and names them all when there are several", () => {
    const p = book();
    const cash = { ...p, bands: { ...p.bands!, stockExposure: { low: 0, high: 0.5, value: 0.61, inside: false } } } as ManagePortfolio;
    expect(text(tiles([], cash))).toContain("Stock exposure 61% up to 50% over");
    const two = tiles([day], cash);
    expect(count(two)).toBe(6);
    expect(text(two)).toContain("Other limits 2 over stock exposure and the day&#x27;s P&amp;L over");
  });
});

describe("the stress limit card", () => {
  it("states the loss, how far over, and the next expiry's step", () => {
    const t = text(render(<StressLimitCard p={book()} />));
    expect(t).toContain("−25.0% of net liq if SPY falls 20%");
    // 4,500 lost against 20% of 18,000.
    expect(t).toContain("over the 20% limit by $900");
    expect(t).toContain("After 18 Dec 5.0%");
    expect(t).toContain("1 not priced");
  });

  it("says new ideas are held only where the evaluation held them", () => {
    const guidance = [{ rule: "portfolio.stress", confidence: null, evidence: null, reason: "over", drivers: [] }];
    const note = "New ideas are held back until";
    const withHold = (stressHold?: boolean) =>
      render(<StressLimitCard p={book({ p: { guidance, candidates: { stressHold } } as unknown as Partial<ManagePortfolio> })} />);
    expect(withHold(true)).toContain(note);
    expect(withHold()).toContain("over limit");
    expect(withHold()).not.toContain(note);
  });

  it("calls a gain at the shock a gain, not a loss of nothing", () => {
    const after = [{ expiration: "2026-12-18", pnl: 90, value: 0.005, trades: 1, inside: true }];
    const p = book({ stress: { value: 0.012, pnl: 216, inside: true, after } });
    expect(text(render(<StressLimitCard p={p} />))).toContain("After 18 Dec gain 0.5%");
    expect(text(render(<StressLimitCard p={p} />))).toContain("+1.2% of net liq if SPY falls 20%");
    expect(text(render(<LimitTiles p={p} />))).toContain("Stress loss gain 1.2%");
  });

  it("adds its rows up to the total, and keeps a trade with a caveat out of the others", () => {
    const t = text(render(<StressTrades s={book().bands!.cashStress!} />));
    // Six rows, two folded (300 + 200), the estimated one and the unpriced one on their own.
    expect(t).toContain("2 others -$500");
    expect(t).toMatch(/T8 iron condor|T8 Iron condor/);
    expect(t).toContain("estimated -$100");
    expect(t).toMatch(/T9 .* not priced —/);
    expect(t).toContain("Total -$4,500");
    const every = text(render(<StressTrades s={book().bands!.cashStress!} limit={null} />));
    expect(every).not.toContain("others");
  });

  it("draws nothing on margin, and no trade list on an evaluation from before the split", () => {
    const p = book();
    expect(render(<StressLimitCard p={{ ...p, bands: { ...p.bands!, cashStress: null } }} />)).toBe("");
    const old = render(<StressLimitCard p={book({ stress: { trades: [], after: [], notPriced: [] } })} />);
    expect(old).toContain("−25.0%");
    expect(old).not.toContain("Trades that make up the loss");
  });
});

describe("one name's normal day", () => {
  it("lists the names largest first, amber only the ones manage names, and says which were not read", () => {
    const html = render(<NameDayCard p={book()} />);
    expect(html.match(/class="is-over"/g)).toHaveLength(1);
    expect(text(html)).toMatch(/AAA -\$99 0\.55% \+5\.0 sh BBB \* -\$20 0\.11%/);
    expect(text(html)).toContain("Limit, 0.50% of net liq, $90");
    expect(text(html)).toContain("1 not read");
    expect(render(<NameDayCard p={book({ name: { over: [] } })} />)).not.toContain("is-over");
  });

  it("says a name is over even with its rule switched off, and names the benchmark it reads", () => {
    expect(render(<NameDayCard p={book()} />)).toContain("AAA over");
    const t = text(render(<NameDayCard p={book({ p: { benchmark: "QQQ" } })} />));
    expect(t).toContain("QQQ delta");
    expect(t).not.toContain("SPY delta");
  });

  it("is not drawn on an evaluation from before it", () => {
    const p = book();
    expect(render(<NameDayCard p={{ ...p, bands: { ...p.bands!, nameDay: null } }} />)).toBe("");
  });
});

describe("where a rule's chip sits", () => {
  it("sends each to its card, and to the shocks when that card is not drawn", () => {
    const p = book();
    expect(guidanceHome("portfolio.stress", p)).toBe("stressLimit");
    expect(guidanceHome("portfolio.name_day", p)).toBe("nameDay");
    expect(guidanceHome("portfolio.earnings_exposure", p)).toBe("stress");
    const bare = { ...p, bands: { ...p.bands!, cashStress: null, nameDay: null } };
    expect(guidanceHome("portfolio.stress", bare)).toBe("stress");
    expect(guidanceHome("portfolio.name_day", bare)).toBe("stress");
  });

  it("lists the stress once in room to act: manage's own row where it wrote one", () => {
    expect(cashRoomRows(book())).toHaveLength(1);
    const limits = { rows: [{ id: "stress" }] } as unknown as NonNullable<ManageAccount["limits"]>;
    expect(cashRoomRows(book(), limits)).toHaveLength(0);
  });
});

describe("a limit under one percent", () => {
  it("never prints a figure past it the same as the limit", () => {
    const row = {
      id: "name_day",
      label: "one name's normal day / net liq (AAA)",
      unit: "share",
      value: 0.0052,
      low: null,
      high: 0.005,
      source: "guidance band",
      state: "over",
    };
    expect([limitValue(row), limitText(row)]).toEqual(["0.52%", "up to 0.50%"]);
    const big = { ...row, value: 0.304, high: 0.25 };
    expect([limitValue(big), limitText(big)]).toEqual(["30.4%", "up to 25.0%"]);
  });
});

describe("reports before it expires", () => {
  it("counts the days from the report to the expiry", () => {
    expect(expiresAfter("2026-10-28", "2026-10-28")).toBe("expires the same day");
    expect(expiresAfter("2026-10-28", "2026-10-29")).toBe("expires the next day");
    expect(expiresAfter("2026-10-28", "2026-11-07")).toBe("expires 10 days later");
  });

  it("says when each reports, and does not guess a time the broker left blank", () => {
    const r = (tradeId: string, timeOfDay: string | null) => ({
      tradeId,
      underlying: tradeId,
      date: "2026-10-28",
      timeOfDay,
      expiration: "2026-10-30",
      downside: -90,
    });
    const ladder = {
      expiries: [],
      earnings: {
        trades: ["AAA", "BBB"],
        theta: 1,
        thetaShare: 0.5,
        downside: -180,
        byDate: [],
        reports: [r("AAA", "AMC"), r("BBB", null)],
      },
    };
    const t = text(render(<ReportsCard p={book({ p: { ladder } })} />));
    expect(t).toContain("AAA 28 Oct, after the close expires 2 days later -$90");
    expect(t).toMatch(/BBB 28 Oct expires/);
  });
});

const m = (gross: number, fees: number, settlement: number) => ({ gross, fees, settlement, net: gross - fees - settlement });
const PERIOD = {
  id: "quarter",
  partial: false,
  from: "2026-09-30",
  to: "2026-12-24",
  positions: m(800, 200, 10),
  zeroDte: m(-600, 100, 15),
  byName: [{ underlying: "AAA", ...m(800, 200, 10) }],
  byDay: [{ day: "2026-12-22", underlying: "SPX", ...m(-600, 100, 15) }],
  netLiqChange: -100,
  deposits: 0,
  income: 5,
  unexplained: 20,
  error: null,
};

describe("P&L by source", () => {
  const source = (over: object = {}): ManagePnlSource => ({
    periods: [
      { ...PERIOD, id: "week", error: "a leg has no mark: AAA", positions: null, zeroDte: null },
      { ...PERIOD, ...over },
    ],
    months: [{ ...PERIOD, id: "2026-12" }],
    zeroDteUnderlyings: ["SPX", "XSP"],
    error: null,
  });

  it("opens on three months and shows every row that takes it to the net liq change", () => {
    const t = text(render(<SourceCard s={source()} />));
    // 590 - 715 + 5 + 20 = -100.
    expect(t).toContain("+$800.00 -$200.00 -$10.00 +$590.00");
    expect(t).toContain("-$600.00 -$100.00 -$15.00 -$715.00");
    expect(t).toContain("Dividends and interest");
    expect(t).toMatch(/Not explained .*\+\$20\.00/);
    // The two sides have their own subtotal, so every row's net is its own gross less its costs.
    expect(t).toContain("Both sides +$200.00 -$300.00 -$25.00 -$125.00");
    expect(t).toContain("no deposits or withdrawals — — — -$100.00");
    const flat = text(render(<SourceCard s={source({ income: 0, unexplained: 0, netLiqChange: -125 })} />));
    expect(flat).not.toContain("Both sides");
    expect(flat).toContain("no deposits or withdrawals +$200.00 -$300.00 -$25.00 -$125.00");
    expect(t).toContain("+$20.00 not explained");
  });

  it("raises no chip over a rounding gap, and says when the record is shorter than the period", () => {
    const t = text(render(<SourceCard s={source({ unexplained: -0.07, partial: true, from: "2026-10-13" })} />));
    expect(t).not.toContain("-$0.07 not explained");
    expect(t).toContain("-$0.07");
    expect(t).toContain("from 13 Oct");
  });

  it("gives a period that could not be read its reason and no figure", () => {
    const one = { ...source(), periods: [source().periods[0]!], months: [] };
    const t = text(render(<SourceCard s={one} />));
    expect(t).toContain("a leg has no mark: AAA");
    expect(t).not.toContain("$0.00");
    expect(render(<SourceCard s={null} />)).toBe("");
  });

  it("lists each side's parts down to its own total", () => {
    expect(text(render(<SourceList x={PERIOD} by="day" />))).toContain("22 Dec, SPX -$600.00 -$100.00 -$15.00 -$715.00 Total -$600.00");
    expect(text(render(<SourceList x={PERIOD} by="name" />))).toContain("AAA +$800.00");
  });
});

describe("what waits on the stress limit", () => {
  it("says new ideas are held, and where each would leave the stress", () => {
    const waiting = {
      underlying: "AAA",
      kind: "put_spread",
      alternativeTo: null,
      expiry: "2027-02-19",
      dte: 57,
      legs: [],
      units: 0,
      binding: "stress limit",
      perUnit: { credit: 1, natural: 1, cash: 100, maxLoss: -400, buyingPower: 400, stressLoss: -400, theta: 1, bwd: 1 },
      ifRoom: {
        units: 1,
        binding: null,
        bpAfterPct: 0.6,
        bpCapPct: 0.8,
        bpLevel: "ok",
        thetaAfterPct: 0.001,
        thetaCeilingPct: 0.005,
        thetaOver: false,
      },
      stressAfterPct: -0.272,
      odds: null,
      alternative: null,
      leveraged: null,
      heldSameExpiry: false,
      earningsUnknown: false,
    };
    const c = {
      stressHold: true,
      fits: [],
      fitsTotal: 0,
      waiting: [waiting],
      waitingTotal: 1,
      tooBig: [],
      tooBigTotal: 0,
      excluded: {},
      caps: null,
      exEarnings: null,
      error: null,
      bpWarnOver: null,
    };
    const t = text(render(<AddingTradesCard c={c as unknown as ManageCandidates} t={null} netLiq={18000} />));
    expect(t).toContain("over stress limit");
    expect(t).toContain("Waiting for the stress limit");
    expect(t).toContain("stress after 27.2%");
    expect(t).not.toContain("buying power after");
    const free = text(render(<AddingTradesCard c={{ ...c, stressHold: false } as unknown as ManageCandidates} t={null} netLiq={18000} />));
    expect(free).toContain("Waiting for room");
    expect(free).not.toContain("stress limit");
  });
});

describe("the 0DTE left out", () => {
  const acct = (excluded: ManageAccount["excluded"]) => [{ excluded } as unknown as ManageAccount];

  it("names the legs held, and none already expired", () => {
    const html = text(
      render(
        <>
          {zeroDteChip(
            acct([
              { underlying: "SPX", legs: 4, reason: "" },
              { underlying: "XSP", legs: 2, reason: "" },
              { underlying: "SPX", legs: 8, reason: "", expired: 8 },
              { underlying: "SPX", legs: 6, reason: "", expired: 4 },
            ]),
          )}
        </>,
      ),
    );
    expect(html).toContain("6 SPX and 2 XSP 0DTE legs left out of the greeks");
    expect(zeroDteChip(acct([{ underlying: "SPX", legs: 8, reason: "", expired: 8 }]))).toBeNull();
  });
});

describe("the stress over time", () => {
  it("draws a strip against a limit with no top, and none where no session had one", () => {
    const s = (session: string, value: number, inside: boolean) => ({
      session,
      netLiq: 1,
      theta: 1,
      delta: null,
      thetaPct: null,
      buyingPower: null,
      stress: { low: -0.2, high: null, value, inside },
    });
    const html = render(<BandsHistoryBody sessions={[s("2026-12-22", -0.1, true), s("2026-12-23", -0.25, false)]} />);
    expect(html.match(/<svg/g)).toHaveLength(1);
    // The zone runs from no loss (the top) down to the limit, even with every session past it.
    const past = render(<BandsHistoryBody sessions={[s("2026-12-22", -0.3, false), s("2026-12-23", -0.4, false)]} />);
    expect(past.match(/points="([^"]*)" class="bh-band"/)![1]).toMatch(/^6\.0,6\.0 .* 6\.0,32\.0$/);
    expect(html).toContain("2026-12-23: −25.0%, limit −20.0% (outside)");
  });

  it("shades no zone where a session had no band at all", () => {
    const none = { low: null, high: null, value: 4, inside: null };
    const cap = { low: 0, high: null, value: 0.3, inside: null };
    const s = (session: string) => ({ session, netLiq: 1, theta: 1, delta: none, thetaPct: null, buyingPower: cap });
    const html = render(<BandsHistoryBody sessions={[s("2026-12-22"), s("2026-12-23")]} />);
    expect(html.match(/<svg/g)).toHaveLength(2);
    expect(html).not.toMatch(/points="[^"]*,6\.0[^"]*" class="bh-band"/);
  });
});
