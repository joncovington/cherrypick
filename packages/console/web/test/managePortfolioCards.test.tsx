import { beforeEach, describe, expect, it } from "vitest";
import { renderToString } from "react-dom/server";
import type { ReactElement } from "react";
import type {
  ManageAccount,
  ManageCandidate,
  ManageCandidateRoom,
  ManageCandidates,
  ManageDeltaIdea,
  ManageDeltaIdeas,
  ManagePortfolio,
} from "@console/shared";
import { AddingTradesCard, IncomeCard, netPrice, perTradeCap } from "../src/pages/Live/IncomeCard";
import {
  BandDial,
  BandLine,
  BrokerCheckBody,
  ContributionBars,
  DeltaIdeasBody,
  HedgeBody,
  RoomCard,
  cashRoomRows,
  deltaIdeasFirst,
  guidanceChips,
  guidanceHome,
  placesApart,
} from "../src/pages/Live/PortfolioCards";
import { incomeHelp } from "../src/pages/Live/IncomeCard";
import { ReportsCard } from "../src/pages/Live/LimitCards";
import { PortfolioLayout } from "../src/pages/Live/PortfolioLayout";
import {
  BuyingPowerCard,
  LadderCard,
  MatrixIdeas,
  RiskGraphCard,
  RiskMatrixCard,
  ScenarioCards,
  matrixHelp,
} from "../src/pages/Live/ScenarioCards";
import { inView, tables } from "./viewTables";
import { writePref } from "../src/lib/prefs";

// The income list starts at a $50 floor when none is remembered; these tests read every row, so
// they remember 0 (off). The default has its own test below.
beforeEach(() => {
  void writePref("minPremium.live-income", 0);
});

/**
 * The portfolio cards draw packages/manage's reading and decide nothing. The guards: in-band or
 * outside is the reading's flag, never the dial's own arithmetic; long and short delta carry no tone;
 * a hedge appears only when the reading carries one; an evaluation without a reading draws nothing.
 */

/** Rendered HTML without the text separators React writes between adjacent strings. */
function render(el: ReactElement): string {
  return renderToString(el).replace(/<!-- -->/g, "");
}

/** The portfolio tab's cards for one account holding `p` (PortfolioLayout), outside any lightbox
 *  provider, so no lightbox button is drawn. */
function cards(p: ManagePortfolio | null): string {
  const a = {
    account: "****0000",
    netLiq: p?.netLiq ?? null,
    trades: [],
    portfolio: p,
    premium: null,
    limits: null,
  } as unknown as ManageAccount;
  return render(<PortfolioLayout a={a} />);
}

function reading(over: Partial<ManagePortfolio> = {}): ManagePortfolio {
  return {
    benchmark: "SPY",
    benchmarkSpot: 763.28,
    complete: true,
    unmodelledLegs: [],
    noBeta: [],
    accountKind: { marginOrCash: "Cash", typeName: "Traditional IRA" },
    netLiq: 14273.72,
    bwd: 5.85,
    bwdDollarsPer1pct: 44.63,
    theta: 43.68,
    thetaPctNetLiq: 0.00306,
    thetaExFront: 43.68,
    frontDte: 2,
    vega30: -8.87,
    breakeven: { kind: "short_gamma", points: 15.22, pct: 0.01994 },
    expectedMovePct: 0.01026,
    expectedMove: 7.83,
    realisedMove: 4.17,
    buyingPowerUsed: 7622.5,
    buyingPowerUsedPct: 0.534,
    stress: [
      { shock: -0.1, pnl: -1569.16, pctNetLiq: -0.1099, leftOut: [] },
      { shock: 0.05, pnl: 23.12, pctNetLiq: 0.0016, leftOut: [] },
    ],
    bands: {
      delta: { low: -21.84, high: 32.76, basis: "theta", value: 5.85, inside: true },
      theta: { low: 0.001, high: 0.003, value: 0.00306, inside: false },
      buyingPower: { low: 0, high: 0.3, value: 0.534, inside: false, vix: 19.99, basis: "vix" },
      stockExposure: null,
      spreadRisk: null,
      cashStress: null,
    },
    vix: 19.99,
    scenarios: {
      moves: [-0.1, 0, 0.1],
      ivShiftWeighting: "term",
      matrix: [
        { ivShift: -0.05, pnl: [-1759, 34, -74] },
        { ivShift: 0, pnl: [-1570, 0, -106] },
        { ivShift: 0.05, pnl: [-1437, -48, -102] },
      ],
      graph: {
        moves: [-0.15, -0.05, 0, 0.05, 0.15],
        curves: [
          { horizonDays: 0, pnl: [-2580, -537, 0, 23, -227] },
          { horizonDays: 4, pnl: [-2533, -180, 537, 143, -4] },
        ],
      },
      leftOut: [],
      horizons: [],
      realistic: null,
    },
    ideas: [],
    deltaIdeas: null,
    ladder: {
      expiries: [
        { expiration: "2026-10-23", trades: ["RTX", "NFLX", "UAL", "CLF"], downside: -1064, downsideUnknown: 0, theta: 15.16 },
        { expiration: "2026-11-20", trades: ["META", "GOOGL"], downside: -6837, downsideUnknown: 1, theta: 77.27 },
      ],
      earnings: {
        trades: ["RTX", "META"],
        theta: 35,
        thetaShare: 0.724,
        downside: -4292.5,
        byDate: [
          { date: "2026-10-21", trades: ["RTX"], downside: -1292.5 },
          { date: "2026-10-28", trades: ["META"], downside: -3000 },
        ],
      },
    },
    guidance: [
      {
        rule: "portfolio.theta",
        confidence: 40,
        reason: "above the ceiling",
        drivers: [{ underlying: "GOOGL", figures: [{ kind: "theta", value: 9.06 }] }],
      },
    ],
    ruleConfidence: { low: 40, high: 40 },
    underlyings: [
      { underlying: "SPY", beta: 1, bwd: -9.13, theta: 5.93, vega30: 9.84, bwdShare: 0.164, thetaShare: 0.128, betaDoubt: null },
      { underlying: "META", beta: 1.6, bwd: 6.22, theta: 6.42, vega30: -10.06, bwdShare: 0.112, thetaShare: 0.138, betaDoubt: null },
      {
        underlying: "FXI",
        beta: 0.27,
        bwd: -0.61,
        theta: -1.34,
        vega30: 3.93,
        bwdShare: 0.011,
        thetaShare: 0.029,
        betaDoubt: "opposite signs",
      },
    ],
    hedges: null,
    candidates: null,
    timeSpreads: null,
    brokerCheck: null,
    ...over,
  };
}

describe("BandDial", () => {
  it("takes in-band from the reading's flag, never from where the needle sits", () => {
    // 5.85 sits inside -21.84..32.76 numerically; the flag says outside, and the flag wins.
    const html = render(<BandDial band={{ low: -21.84, high: 32.76, value: 5.85, inside: false }} unit="SPY sh" label="delta" />);
    expect(html).toContain("pf-needle-out");
    const inside = render(<BandDial band={{ low: -21.84, high: 32.76, value: 99, inside: true }} unit="SPY sh" label="delta" />);
    expect(inside).not.toContain("pf-needle-out");
  });

  it("writes the true value even when the needle pins the scale", () => {
    const html = render(<BandDial band={{ low: -5, high: 5, value: 400, inside: false }} unit="SPY sh" label="delta" />);
    expect(html).toContain("+400.0");
  });

  it("says there is nothing to place rather than drawing a needle at zero", () => {
    const html = render(<BandDial band={{ low: -5, high: 5, value: null, inside: null }} unit="SPY sh" label="delta" />);
    expect(html).toContain("no delta to place");
    expect(html).not.toContain("<svg");
  });
});

describe("BandLine", () => {
  const line = (band: Parameters<typeof BandLine>[0]["band"], over = {}) => render(<BandLine band={band} label="delta" {...over} />);

  it("takes amber from the reading's flag, never from where the marker sits", () => {
    // 5.85 sits inside -21.84..32.76 numerically; the flag says outside, and the flag wins.
    expect(line({ low: -21.84, high: 32.76, value: 5.85, inside: false })).toContain("pa-line-mark is-out");
    expect(line({ low: -21.84, high: 32.76, value: 99, inside: true })).not.toContain("is-out");
  });

  it("holds the marker on the scale and says the true figure", () => {
    const html = line({ low: -5, high: 5, value: 1e6, inside: false }, { reach: 10 });
    expect(html).toContain("left:100.00%");
    expect(html).toContain('aria-label="delta +1000000.0, band −5.0 to +5.0"');
  });

  it("gives two edges too close to print apart one label, and leaves out an end that would run into an edge", () => {
    const html = line({ low: -1, high: 1, value: 0, inside: true }, { reach: 50 });
    expect(html).toContain("−1.0 to +1.0");
    expect(html).not.toContain(">0<"); // zero sits under that label
    const cap = line({ low: 0, high: 95, value: 20, inside: true }, { reach: 100, signedScale: false, highTick: "95% cap" });
    expect(cap).toContain("95% cap");
    expect(cap).not.toContain("is-end");
  });

  it("says there is nothing to place rather than marking zero", () => {
    const html = line({ low: -5, high: 5, value: null, inside: null });
    expect(html).toContain("no delta to place");
    expect(html).not.toContain("pa-line-mark");
  });
});

describe("the portfolio layout", () => {
  it("draws nothing for an evaluation written before the reading existed", () => {
    expect(cards(null)).toBe("");
  });

  it("draws the check against the broker's model untoned, in its lightbox and not on the page", () => {
    expect(cards(reading())).not.toContain("against the broker");
    const html = render(
      <BrokerCheckBody
        p={reading({
          brokerCheck: {
            legsCompared: 30,
            legsLeftOut: ["-1 GOOGL 370C"],
            bwdOurs: 5.85,
            bwdBroker: 7.1,
            bwdGap: -1.21,
            thetaOurs: 43.68,
            thetaBroker: 41.2,
            thetaGap: 2.48,
            underlyings: [{ underlying: "META", legs: 4, bwdGap: -0.8, thetaGap: 0.4 }],
            legsOnBrokerIv: 7,
            expiring: null,
          },
        })}
      />,
    );
    expect(html).toContain("−1.2 sh"); // the delta gap
    expect(html).toContain("30 legs on both models");
    expect(html).toContain("the broker&#x27;s IV on 7 with a wide quote");
    expect(html).toContain("-1 GOOGL 370C");
    expect(html).not.toContain("expiring today");
  });

  it("shows the legs expiring today as their own line under the check", () => {
    const html = render(
      <BrokerCheckBody
        p={reading({
          brokerCheck: {
            legsCompared: 38,
            legsLeftOut: [],
            bwdOurs: 19.18,
            bwdBroker: 24.77,
            bwdGap: -5.59,
            thetaOurs: 13.14,
            thetaBroker: 27.62,
            thetaGap: -14.48,
            underlyings: [],
            legsOnBrokerIv: null,
            expiring: {
              legs: ["-2 2026-10-21 160C", "+1 2026-10-21 162.5C"],
              bwdOurs: 0,
              bwdBroker: -30.69,
              bwdGap: 30.69,
              thetaOurs: 180.5,
              thetaBroker: 554.55,
              thetaGap: -374.05,
            },
          },
        })}
      />,
    );
    expect(html).toContain("expiring today, not in the figures above");
    expect(html).toContain("-2 2026-10-21 160C, +1 2026-10-21 162.5C");
    expect(html).toContain("+30.7 sh");
    expect(html).not.toContain("wide quote"); // an older evaluation has no count, so says nothing
  });

  it("shows each band's chip from the reading and the guidance it fired", () => {
    const html = cards(reading());
    expect(html).toContain("inside the −21.8 to +32.8 band"); // delta
    expect(html).toContain("outside band"); // theta
    expect(html).toContain("portfolio.theta");
    expect(html).toContain("SPY −10%");
    expect(html).not.toContain("Traditional IRA"); // the account-type tile is gone (2026-10-21)
  });

  it("states the theta the band reads beside the whole book's, and only the whole on an older reading", () => {
    const split = cards(reading({ theta: 213.02, thetaExFront: 1.63, frontDte: 2 }));
    expect(split).toContain("<dt>without legs 2 days or less from expiry</dt><dd>+$1.63 per day</dd>");
    expect(split).toContain("+$213.02");
    // The band's share is of the smaller figure, and the sentence says so.
    expect(split).toContain("of net liq per day without the legs about to expire");
    const old = cards(reading({ thetaExFront: null, frontDte: null }));
    expect(old).toContain("+$43.68<");
    expect(old).not.toContain("without legs");
    expect(old).not.toContain("per day without the legs");
  });

  it("states each guidance driver in its own unit, and a concentration driver as both shares", () => {
    const html = cards(
      reading({
        guidance: [
          {
            rule: "portfolio.theta",
            confidence: 40,
            reason: "above",
            drivers: [{ underlying: "GOOGL", figures: [{ kind: "theta", value: 9.06 }] }],
          },
          {
            rule: "portfolio.delta",
            confidence: 40,
            reason: "outside",
            drivers: [{ underlying: "META", figures: [{ kind: "bwd", value: 6.22 }] }],
          },
          {
            rule: "portfolio.concentration",
            confidence: 40,
            reason: "over 25%",
            drivers: [
              {
                underlying: "SPY",
                figures: [
                  { kind: "bwd_share", value: 0.31 },
                  { kind: "theta_share", value: 0.128 },
                ],
              },
            ],
          },
        ],
      }),
    );
    expect(html).toContain("+$9.06/day");
    expect(html).toContain("+6.2 SPY sh");
    expect(html).toContain("31% of delta · 13% of theta");
    expect(html).not.toContain("+0.3<"); // never a share printed as a signed number
  });

  it("puts each guidance item as a chip on the card it judges, with no guidance card of its own", () => {
    const g = (rule: string, reason = rule) => ({ rule, confidence: 40, reason, drivers: [] });
    const p = reading({
      guidance: [
        g("portfolio.theta", "theta under the floor"),
        g("portfolio.delta", "delta outside"),
        g("portfolio.concentration"),
        g("portfolio.buying_power"),
        g("portfolio.expiry_concentration", "13 trades expiring 2027-01-15"),
        g("portfolio.expiry_concentration", "4 trades expiring 2027-02-19"),
        g("portfolio.stress"),
        g("portfolio.something_new"),
      ],
    });
    expect(guidanceHome("portfolio.theta", p)).toBe("income");
    expect(guidanceHome("portfolio.delta", p)).toBe("direction");
    expect(guidanceHome("portfolio.concentration", p)).toBe("deltaFrom");
    expect(guidanceHome("portfolio.buying_power", p)).toBe("room");
    expect(guidanceHome("portfolio.expiry_concentration", p)).toBe("expiries");
    expect(guidanceHome("portfolio.stress", p)).toBe("stress");
    // A rule the page does not know is never dropped; nor is an expiry with no ladder to sit on.
    expect(guidanceHome("portfolio.something_new", p)).toBe("stress");
    expect(guidanceHome("portfolio.expiry_concentration", reading({ ladder: null }))).toBe("stress");
    // Two items of one rule share a chip, and its hover card holds both.
    const expiries = render(<>{guidanceChips(p, "expiries")}</>);
    expect(expiries.match(/warn-chip-btn/g)).toHaveLength(1);
    expect(expiries).toContain("one expiry ×2");
    expect(expiries).toContain("13 trades expiring 2027-01-15");
    expect(expiries).toContain("4 trades expiring 2027-02-19");
    // On the page: each chip in its card's head, top right, and no guidance card.
    const html = cards(p);
    expect(html).not.toContain("portfolio guidance");
    expect(html).not.toContain("What needs my attention?");
    const head = (title: string) => {
      const at = html.indexOf(`<h2>${title}</h2>`);
      return html.slice(at, html.indexOf("view-fade", at));
    };
    expect(head("Income")).toContain("card-warns");
    expect(head("Income")).toContain("theta under the floor");
    expect(head("Direction")).toContain("delta outside");
    expect(head("Where the delta comes from")).toContain("concentration");
    expect(head("Room to act")).toContain("buying power");
    expect(head("What expires when")).toContain("one expiry ×2");
    expect(head("If the market moves")).toContain("something new");
  });

  it("states the ruleset's own confidence in each guidance chip's hover card", () => {
    const hover = (r: ManagePortfolio) => render(<>{guidanceChips(r, "income")}</>);
    const at55 = hover(reading({ ruleConfidence: { low: 55, high: 55 } }));
    expect(at55).toContain("Retail heuristic at confidence 55: no published evidence stands behind this band.");
    expect(hover(reading({ ruleConfidence: { low: 35, high: 40 } }))).toContain("at confidence 35–40");
    expect(hover(reading({ ruleConfidence: null }))).toContain("Retail heuristic: no published evidence");
    expect(hover(reading())).toContain('class="chip chip-warn warn-chip-btn"');
  });

  it("puts 'outside band' at the top right, and says inside in the card's own sentence with no chip", () => {
    const html = cards(reading());
    const head = (title: string) =>
      html.slice(html.indexOf(`<h2>${title}</h2>`), html.indexOf("view-fade", html.indexOf(`<h2>${title}</h2>`)));
    expect(head("Income")).toMatch(/card-warns">.*outside band/);
    expect(head("Direction")).not.toContain("chip");
  });

  it("puts a book read in part in a chip on the stress card", () => {
    const html = render(<>{guidanceChips(reading({ complete: false, noBeta: ["XYZ"] }), "stress")}</>);
    expect(html).toContain(">partial<");
    expect(html).toContain("XYZ (no beta)");
  });

  it("draws long and short delta without a sign tone", () => {
    const html = cards(reading());
    const delta = html.slice(html.indexOf("Where the delta comes from"), html.indexOf("Am I being paid enough?"));
    expect(delta).toContain("pa-bars is-split");
    expect(delta).not.toContain("pnl-pos");
    expect(delta).not.toContain("pnl-neg");
    expect(delta).toMatch(/>FXI<span class="pa-doubt"[^>]*> ⚠</);
    // Whose beta, and why, is on the chip at the card's top right.
    expect(delta).toMatch(/card-warns">.*>beta check<.*opposite signs/);
  });

  it("sums the names past the cut into one row, so the rows add up to the book", () => {
    const base = reading();
    const extra = Array.from({ length: 14 }, (_, i) => ({ ...base.underlyings[0]!, underlying: `N${i}`, bwd: 14 - i, betaDoubt: null }));
    const html = cards(reading({ underlyings: extra }));
    const delta = html.slice(html.indexOf("Where the delta comes from"), html.indexOf("Am I being paid enough?"));
    // Five names on the card (14 down to 10), the other nine (9 down to 1) as one row of +45.
    expect(delta).toContain("9 others");
    expect(delta).toContain("+45.0 sh");
    expect(delta).not.toContain(">N13<");
    // The lightbox lists every name, and no others row.
    const every = render(<ContributionBars p={reading({ underlyings: extra })} figure="bwd" limit={null} />);
    expect(every).toContain("N13");
    expect(every).not.toContain("others");
  });

  it("shows a hedge only when the reading carries one, each as a trade card with its natural price beside the mid", () => {
    expect(cards(reading())).not.toContain("brings it to");
    expect(render(<HedgeBody p={reading()} />)).toBe("");
    const hedged = reading({
      hedges: {
        target: 27.3,
        need: -4.76,
        root: "XSP",
        expiration: "2026-12-18",
        dte: 60,
        error: null,
        suggestions: [
          {
            kind: "credit",
            structure: "call credit spread",
            error: null,
            units: 1,
            legs: [
              { label: "XSP 2026-12-18 785C", quantity: -1, bid: 4.56, ask: 5.86, mid: 5.21, delta: 0.29 },
              { label: "XSP 2026-12-18 790C", quantity: 1, bid: 3.0, ask: 4.27, mid: 3.635, delta: 0.23 },
            ],
            priceLabel: "1.58 cr",
            natural: 0.29,
            cash: 157.5,
            maxLoss: 342.5,
            bwdChange: -6.42,
            thetaChange: 2.76,
            pastCap: false,
            after: { bwd: -0.57, inBand: true, theta: 46.44, thetaPctNetLiq: 0.00325, breakevenPct: 0.0182, buyingPowerUsedPct: 0.558 },
          },
          {
            kind: "debit",
            structure: "put debit spread",
            error: "one spread ties up $158, past the 50% buying-power cap ($0 left)",
            units: null,
            legs: [],
            priceLabel: null,
            natural: null,
            cash: null,
            maxLoss: null,
            bwdChange: null,
            thetaChange: null,
            pastCap: false,
            after: null,
          },
        ],
      },
    });
    const html = render(<HedgeBody p={hedged} />);
    expect(html).toContain("tc-card");
    expect(html).toContain("1.58 cr");
    expect(html).toContain("natural 0.29 cr");
    // The order chain's style: STO / BTO, the expiry, strike and mid; the quote right-aligned.
    expect(html).toContain("in band after");
    // The one manage could not size is said, not drawn as a card.
    expect(html).toContain("buying-power cap");
    expect(html.match(/tc-card/g)?.length).toBe(1);
    // While delta is outside its band, the direction card carries the hedge's headline.
    expect(cards(hedged)).toContain("brings it to −0.6 sh");
  });

  it("draws each delta idea as a roll order with its flags, the drivers above, and an unquoted roll named", () => {
    const idea: ManageDeltaIdea = {
      kind: "untested_side",
      tradeId: "AAA-261105-1",
      underlying: "AAA",
      shape: "iron condor",
      header: "Roll the put side up to 62P",
      explanation: "The puts are the untested side.",
      legs: [
        { action: "BTC", quantity: 1, label: "2026-12-11 55P", mid: 0.4, bid: 0.38, ask: 0.42, delta: -0.08 },
        { action: "STC", quantity: 1, label: "2026-12-11 53P", mid: 0.25, bid: 0.23, ask: 0.27, delta: -0.05 },
        { action: "STO", quantity: 1, label: "2026-12-11 62P", mid: 1.6, bid: 1.55, ask: 1.65, delta: -0.3 },
        { action: "BTO", quantity: 1, label: "2026-12-11 60P", mid: 1.05, bid: 1.0, ask: 1.1, delta: -0.22 },
      ],
      price: 0.4,
      natural: 0.25,
      cash: 40,
      bwdChange: 2.5,
      afterBwd: -7.5,
      inBandAfter: true,
      thetaChange: 0.3,
      buyingPowerChange: 0,
      plainBwdChange: null,
      newExpiry: "2026-12-11",
      flags: [{ key: "rule_off", text: "your ruleset has roll.untested_side off" }],
    };
    const d: ManageDeltaIdeas = {
      bwd: -10,
      benchmark: "SPY",
      band: [-40, 60],
      inside: true,
      drivers: [
        {
          tradeId: "BBB-261106-1",
          underlying: "BBB",
          shape: "calendar",
          bwd: -6,
          pmcc: false,
          reason: "the 40P short is 5.0% below spot (42.1)",
        },
      ],
      add: [idea],
      cut: [],
      together: { add: { ideas: 1, bwdChange: 2.5, afterBwd: -7.5, cash: 40 }, cut: null },
      unquoted: [{ tradeId: "BBB-261106-1", underlying: "BBB", why: "no quoted expiry to roll the 11-20 40P short to" }],
      error: null,
    };
    const add = render(<DeltaIdeasBody d={d} direction="add" />);
    expect(add).toContain("what drives it");
    expect(add).toContain("the 40P short is 5.0% below spot");
    // The roll is one order: the held legs closed first, in the order chain's tags.
    expect(add.indexOf("BTC")).toBeLessThan(add.indexOf("STO"));
    expect(add).toContain("STC");
    expect(add).toContain("rule off");
    expect(add).toContain("your ruleset has roll.untested_side off");
    expect(add).toContain("moves delta +2.5 to −7.5 SPY sh");
    expect(add).toContain("no buying power moves");
    expect(add).toContain("no quoted expiry to roll the 11-20 40P short to");
    expect(render(<DeltaIdeasBody d={d} direction="cut" />)).toContain("moves delta down for a credit");
    // Short of the band's middle, the add tab opens first.
    expect(deltaIdeasFirst(d)).toBe("add");
    expect(deltaIdeasFirst({ ...d, bwd: 60 })).toBe("cut");
  });

  it("says when a debit hedge is offered past the cap", () => {
    const base = reading();
    const pastCap = reading({
      hedges: {
        target: 1,
        need: -4.76,
        root: "XSP",
        expiration: "2026-11-20",
        dte: 33,
        error: null,
        suggestions: [
          {
            kind: "debit",
            structure: "put debit spread",
            error: null,
            units: 1,
            legs: [],
            priceLabel: "1.58 db",
            natural: -2.66,
            cash: -158,
            maxLoss: 158,
            bwdChange: -4.75,
            thetaChange: 0.12,
            pastCap: true,
            after: { bwd: 1.1, inBand: true, theta: 43.8, thetaPctNetLiq: 0.003, breakevenPct: 0.022, buyingPowerUsedPct: 0.5451 },
          },
        ],
      },
    });
    expect(render(<HedgeBody p={base} />)).not.toContain("past the buying-power cap");
    expect(render(<HedgeBody p={pastCap} />)).toContain("past the buying-power cap: offered anyway");
  });
});

describe("ScenarioCards", () => {
  it("takes buying power's in/out from the reading's flag and names the VIX behind the cap", () => {
    const html = render(<BuyingPowerCard p={reading()} />);
    expect(html).toContain("outside band");
    expect(html).toContain("VIX 20.0 allows up to 30%");
    // A cap the reading did not set is not invented.
    const blind = reading({
      bands: { ...reading().bands!, buyingPower: { low: 0, high: null, value: 0.534, inside: null, vix: null, basis: "vix" } },
    });
    expect(render(<BuyingPowerCard p={blind} />)).toContain("no VIX reading");
  });

  it("holds a cash account to its flat total and lists its parts, any part outside putting the card out", () => {
    const cash = (stockInside: boolean) =>
      reading({
        bands: {
          ...reading().bands!,
          buyingPower: { low: 0, high: 0.8, value: 0.534, inside: true, vix: 19.99, basis: "cash" },
          stockExposure: { low: 0, high: 0.65, value: stockInside ? 0.3 : 0.7, inside: stockInside, puts: 3000, shares: 0 },
          spreadRisk: { low: 0, high: 0.35, value: 0.25, inside: true, dollars: 2500 },
          cashStress: { low: -0.2, high: null, value: -0.17, inside: true, move: -0.2, ivShift: 0.1, pnl: -1700, leftOut: [] },
        },
      });
    const bp = render(<BuyingPowerCard p={cash(true)} />);
    expect(bp).toContain("cash account: up to 80% in use");
    expect(bp).not.toContain("VIX 20.0 allows");
    const rows = cashRoomRows(cash(true)).map((r) => `${r.label}: ${r.now}, ${r.allowed}`);
    expect(rows).toEqual([
      "stock: short puts at strike, and shares: 30%, up to 65%",
      "spreads, the most they can lose: 25%, up to 35%",
      "SPY −20%, IV +10: −17%, −20% or better",
    ]);
    const inside = render(<RoomCard p={cash(true)} limits={null} />);
    expect(inside).toContain("under the 80% cap for a cash account");
    expect(inside).not.toContain("chip-warn");
    const out = render(<RoomCard p={cash(false)} limits={null} />);
    expect(out).toContain("1 outside");
    // The one past its limit leads the table and is the only one flagged.
    expect(out.indexOf("stock: short puts")).toBeLessThan(out.indexOf("spreads, the most"));
    expect(out.match(/chip chip-warn">outside</g)).toHaveLength(1);
    // Margin shows none of the parts.
    expect(cashRoomRows(reading())).toEqual([]);
  });

  it("lists your limits past first in amber, a near one quietly, and counts those with none set", () => {
    const row = (id: string, label: string, state: string, value: number | null, high: number | null) => ({
      id,
      label,
      unit: "share",
      value,
      low: null,
      high,
      source: high === null ? "none" : "yours",
      state,
    });
    const limits = {
      rows: [
        row("delta", "delta, beta-weighted", "near", 0.09, 0.1),
        row("vega", "vega, per vol point", "no limit", 1, null),
        row("per_name", "one name's worst case / net liq (KO)", "over", 0.3, 0.25),
        row("buying_power", "buying power used / net liq", "over", 0.5, 0.3),
      ],
      unknownNames: [],
      dayLoss: { pnl: null, alert: null, crossed: null, why: null },
    };
    const html = render(<RoomCard p={reading()} limits={limits} />);
    // Buying power itself is over its cap here, so it counts beside the one-name limit.
    expect(html).toContain("2 outside");
    expect(html).toContain("over the 30% cap at VIX 20.0");
    expect(html.indexOf("one name&#x27;s worst case, KO")).toBeLessThan(html.indexOf("delta, beta-weighted"));
    expect(html).toContain('<span class="chip muted">near</span>');
    expect(html).not.toContain("vega, per vol point");
  });

  it("shows a buying-power limit of your own where it is not the cap the card uses, and counts it", () => {
    const own = {
      id: "buying_power",
      label: "buying power used / net liq",
      unit: "share",
      value: 0.5,
      low: null,
      high: 0.25,
      source: "yours",
      state: "over",
    };
    const limits = { rows: [own], unknownNames: [], dayLoss: { pnl: null, alert: null, crossed: null, why: null } };
    const html = render(<RoomCard p={reading()} limits={limits} />);
    expect(html).toContain(">buying power used<");
    expect(html).toContain("2 outside");
  });

  it("never prints buying power the same as a cap it is over", () => {
    const p = reading();
    const band = { ...p.bands!.buyingPower!, value: 0.304, high: 0.3, inside: false };
    const html = render(<RoomCard p={{ ...p, bands: { ...p.bands!, buyingPower: band } }} limits={null} />);
    expect(html).toContain("30.4%");
    expect(html).toContain("over the 30.0% cap");
  });

  it("names a reporting trade by its symbol, not its ID", () => {
    const l = reading().ladder!;
    const byDate = [{ date: "2026-10-21", trades: ["KO-261216-1", "KO-261217-1"], downside: -10 }];
    const html = render(<ReportsCard p={reading({ ladder: { ...l, earnings: { ...l.earnings, byDate } } })} />);
    expect(html).toMatch(/<b>KO<\/b><small>21 Oct</);
  });

  it("tints the matrix by sign, outlines the column at no move and orders IV-up on top", () => {
    const html = render(<RiskMatrixCard p={reading()} />);
    expect(html.indexOf("IV +5 pts")).toBeLessThan(html.indexOf("IV unchanged"));
    expect(html.indexOf("IV unchanged")).toBeLessThan(html.indexOf("IV −5 pts"));
    // The whole column at no move is outlined: a cell a line, in the wide grid and in the phone's.
    const lines = html.match(/<th scope="row"[^>]*>IV /g)!.length;
    expect(lines).toBeGreaterThan(2);
    expect(html.match(/pf-matrix-origin/g)).toHaveLength(lines * 2);
    expect(html).toContain("var(--neg)");
    expect(html).toContain("-$1,437");
    // How the IV rows are weighted is behind the ?.
    expect(html).not.toContain("scaled to each leg");
    const s = reading().scenarios!;
    const h = { horizonDays: 0, windowDays: null, matrix: s.matrix, realistic: null };
    expect(render(<>{matrixHelp(s, h, null, false).body}</>)).toContain("scaled to each leg");
  });

  it("draws one line per horizon with a hover column per move", () => {
    const html = render(<RiskGraphCard p={reading()} />);
    expect(html.match(/<polyline/g)).toHaveLength(2);
    expect(html.match(/<rect /g)).toHaveLength(5);
    expect(html).toContain("at nearest expiry (+4d): +$537");
  });

  it("lists what expires when, and leaves the reports to their own card", () => {
    const html = render(<LadderCard ladder={reading().ladder} />);
    expect(html).toMatch(/20 Nov<\/span><small>2 trades, theta \+\$77\.27/);
    expect(html).toContain("(+1 not modelled)");
    expect(html).not.toContain("72% of theta");
    const reports = render(<ReportsCard p={reading()} />);
    expect(reports).toContain("72% of theta");
    expect(reports).toContain("2 to decide");
    expect(reports).toMatch(/<b>RTX<\/b><small>21 Oct</);
    expect(reports).toMatch(/<b>META<\/b><small>28 Oct</);
    expect(render(<LadderCard ladder={null} />)).toBe("");
  });

  it("names a date carrying only long legs of trades filed elsewhere, rather than 0 trades", () => {
    const l = reading().ladder!;
    const lone = { expiration: "2029-01-19", trades: [], downside: 0, downsideUnknown: 0, theta: -0.77 };
    const html = render(<LadderCard ladder={{ ...l, expiries: [...l.expiries, lone] }} />);
    // Past the first date's year, the year is said.
    expect(html).toMatch(/19 Jan 2029<\/span><small>long legs only/);
    expect(html).not.toContain("0 trades");
  });

  it("draws nothing it has no reading for", () => {
    const html = render(<ScenarioCards p={reading({ scenarios: null, ladder: null })} />);
    expect(html).not.toContain("Risk matrix");
    expect(html).not.toContain("risk graph");
    expect(html).toContain("buying power");
  });
});

function candidate(over: Partial<ManageCandidate> = {}): ManageCandidate {
  return {
    underlying: "AAPL",
    kind: "call_spread",
    alternativeTo: null,
    expiry: "2026-11-20",
    dte: 33,
    legs: [
      { strike: 345, right: "C", quantity: -1, bid: 3.4, ask: 3.6, delta: 0.45 },
      { strike: 350, right: "C", quantity: 1, bid: 0.95, ask: 1.1, delta: 0.33 },
    ],
    units: 2,
    binding: "per-trade risk",
    perUnit: { credit: 2.47, natural: 2.3, cash: 247, maxLoss: 253, buyingPower: 253, stressLoss: 253, theta: 0.93, bwd: 1.5 },
    thetaPerBp: 0.0037,
    earningsDate: "2026-12-04",
    earningsUnknown: false,
    alternative: null,
    ifRoom: null,
    leveraged: null,
    heldSameExpiry: false,
    odds: null,
    ...over,
  };
}

function room(over: Partial<ManageCandidateRoom> = {}): ManageCandidateRoom {
  return {
    units: 2,
    binding: "per-trade risk",
    bpAfterPct: 0.35,
    bpCapPct: 0.3,
    bpLevel: "over",
    thetaAfterPct: 0.002,
    thetaCeilingPct: 0.003,
    thetaOver: false,
    ...over,
  };
}

function income(over: Partial<ManageCandidates> = {}): ManageCandidates {
  return {
    sourceSession: "2026-10-19",
    takenAt: "2026-10-19T18:45:00+00:00",
    accountBasis: "cash",
    names: 458,
    excluded: { "earnings inside the trade": 120 },
    fits: [candidate()],
    fitsTotal: 1,
    tooBig: [],
    tooBigTotal: 0,
    waiting: [],
    waitingTotal: 0,
    bpUsedPct: 0.25,
    bpCapPct: 0.3,
    bpWarnOver: 0.1,
    error: null,
    caps: { perTradeRiskPct: 0.03, notionalPerNamePct: 0.25, maxNameThetaShare: 0.25 },
    exEarnings: null,
    ...over,
  };
}

describe("IncomeCard", () => {
  it("badges a candidate on a declared daily-reset fund", () => {
    const html = render(<IncomeCard c={income({ fits: [candidate({ underlying: "TSLL", leveraged: "leveraged" }), candidate()] })} />);
    expect(html).toMatch(/>TSLL<.*?class="pos-card-chips">.*?<span class="chip"[^>]*>leveraged</);
    expect(html.match(/>leveraged</g)?.length).toBe(1);
  });

  it("shows each spread's odds, says it has no tested edge, and lists by symbol", () => {
    const odds = { pLoss: 0.2, pMaxLoss: 0.11, breakEven: 23.66, entryCost: 4.74, entryCostShare: 0.13 };
    const html = render(
      <IncomeCard c={income({ fits: [candidate({ kind: "put_spread", odds }), candidate({ kind: "short_put" })], fitsTotal: 60 })} />,
    );
    expect(html).toContain("odds 20% / 11% · b/e 23.66 · cost 13%");
    expect(html).toContain("No tested edge.");
    expect(html).toContain("the first 2 of 60 that fit, by symbol");
    expect(html).not.toContain("theta per dollar");
  });

  it("badges a candidate on a name already held on the same expiry", () => {
    const html = render(<IncomeCard c={income({ fits: [candidate({ underlying: "NKE", heldSameExpiry: true }), candidate()] })} />);
    expect(html).toMatch(/>NKE<.*?class="pos-card-chips">.*?<span class="chip"[^>]*>held · same expiry</);
    expect(html.match(/held · same expiry</g)?.length).toBe(1);
  });

  it("shows each fit's whole position in the suite's money layout, in the package's order", () => {
    const unknown = candidate({ underlying: "AAL", kind: "short_put", earningsDate: null, earningsUnknown: true });
    const html = render(<IncomeCard c={income({ fits: [candidate(), unknown] })} />);
    expect(html.indexOf("AAPL")).toBeLessThan(html.indexOf("AAL"));
    expect(html).toContain("2.47 cr"); // the per-share net price, marked
    expect(html).toContain("+$494.00"); // cash: 2 contracts x $247 received
    expect(html).toContain("$506.00"); // risk: 2 x $253
    // Each fit is a position-style card: its legs at the fitted size, what it does to the book, the next cap.
    expect(html).toContain('is-sell">STO</span><span>2 2026-11-20 345C @ 3.50</span><span class="tc-leg-quote">3.4 / 3.6 · Δ 0.45</span>');
    expect(html).toContain("delta +3.0 SPY sh");
    expect(html).toContain("theta +$1.86 per day");
    expect(html).toContain("next stops at: per-trade risk");
    expect(html).toContain("re-quote before sending");
    expect(html).toContain("120 earnings inside the trade");
    // An earnings date nobody knows is a chip on the name; a known one (after expiry, or the trade
    // would have been dropped) is not shown at all.
    expect(html).toMatch(/>AAL<.*?class="pos-card-chips">.*?<span class="chip chip-warn"[^>]*>earnings unknown</);
    expect(html.match(/earnings unknown</g)?.length).toBe(1);
    const known = render(<IncomeCard c={income({ fits: [candidate()] })} />);
    expect(known).not.toContain("earnings unknown");
    expect(known).not.toContain("2026-12-04");
  });

  it("names a narrowed trade and what stopped the one that did not fit", () => {
    const wide = candidate({
      units: 0,
      legs: [
        { strike: 345, right: "C", quantity: -1, bid: 3.4, ask: 3.6, delta: 0.45 },
        { strike: 365, right: "C", quantity: 1, bid: 0.2, ask: 0.3, delta: 0.12 },
      ],
      alternative: candidate({ alternativeTo: "call_spread", units: 1 }),
    });
    const fromPut = candidate({ kind: "put_spread", alternativeTo: "short_put" });
    const html = render(
      <IncomeCard c={income({ fits: [candidate({ alternativeTo: "call_spread" }), fromPut], tooBig: [wide], tooBigTotal: 1 })} />,
    );
    expect(html).toContain("narrowed to fit"); // a spread narrowed from its own wider self
    expect(html).toContain("the short put, with a long bought under it to fit");
    expect(html).toContain("stopped by <em>per-trade risk</em>");
    expect(html).toContain("narrowed to −345C / +350C: fits 1");
  });

  it("shows a short put's risk as the stress loss its cap was applied to, not its strike", () => {
    const put = candidate({
      underlying: "AAL",
      kind: "short_put",
      units: 1,
      legs: [{ strike: 11, right: "P", quantity: -1, bid: 0.31, ask: 0.35, delta: -0.4 }],
      perUnit: { credit: 0.33, natural: 0.31, cash: 33, maxLoss: 1067, buyingPower: 1067, stressLoss: 251.07, theta: 0.87, bwd: null },
    });
    const html = render(<IncomeCard c={income({ fits: [put] })} />);
    expect(html).toContain("$251.07");
    expect(html).not.toContain("$1,067.00"); // never as risk, and no buying-power column (2026-10-21)
  });

  it("draws a trade against the cap it was sized under, the shared one where the row carries none", () => {
    const caps = income().caps;
    expect(perTradeCap(caps, 10_000, 0.01)).toBe(100);
    expect(perTradeCap(caps, 10_000, null)).toBe(300);
    expect(perTradeCap(caps, 10_000)).toBe(300);
    expect(perTradeCap(caps, null, 0.01)).toBeNull();
  });

  it("states the caps the evaluation's ruleset set for this account, not fixed numbers", () => {
    const margin = render(
      <IncomeCard
        c={income({ accountBasis: "margin", caps: { perTradeRiskPct: 0.02, notionalPerNamePct: 0.5, maxNameThetaShare: 0.2 } })}
      />,
    );
    expect(margin).toContain("one trade&#x27;s risk 2% of net liq");
    expect(margin).toContain("a short put&#x27;s strike 50% of net liq (margin)");
    expect(margin).toContain("no name over 20% of the theta");
    expect(margin).not.toContain("25%");
    const shaped = render(
      <IncomeCard
        c={income({
          caps: { perTradeRiskPct: 0.03, riskByShape: { "debit spread": 0.01 }, notionalPerNamePct: 0.25, maxNameThetaShare: 0.25 },
        })}
      />,
    );
    expect(shaped).toContain("one trade&#x27;s risk 3% of net liq (debit spread 1%)");
    // An evaluation with no ruleset embedded names no number rather than a default.
    const bare = render(<IncomeCard c={income({ caps: null })} />);
    expect(bare).toContain("a short put&#x27;s strike of net liq (cash)");
    expect(bare.replace(/style="[^"]*"/g, "")).not.toMatch(/\d+%/);
  });

  it("lists trades waiting for room, sized as if there were room, with a chip graded by the buying power left", () => {
    const amber = candidate({ underlying: "XLF", units: 0, binding: "buying power", ifRoom: room() });
    const red = candidate({
      underlying: "TLT",
      kind: "put_spread",
      units: 0,
      binding: "theta ceiling",
      ifRoom: room({ units: 1, bpAfterPct: 0.452, bpLevel: "far_over", thetaOver: true, thetaAfterPct: 0.0148 }),
    });
    const ownCap = candidate({ underlying: "AMZN", units: 0, binding: "per-trade risk" });
    const html = render(
      <IncomeCard
        c={income({
          fits: [],
          fitsTotal: 0,
          waiting: [amber, red],
          waitingTotal: 2,
          tooBig: [amber, red, ownCap],
          tooBigTotal: 3,
          bpUsedPct: 0.43,
        })}
      />,
    );
    expect(html).toContain("nothing fits today: 2 are waiting for room below");
    expect(html).toContain("waiting for room: 2 stopped only by buying power, the theta ceiling or the expiry&#x27;s concentration");
    expect(html).toContain("buying power used 43% · cap 30% at today&#x27;s VIX (amber within 10% of it, red past that)");
    // Each waiting trade is a card at its if-room size, its chip graded by where taking it today leaves buying power.
    expect(html).toContain('class="chip chip-warn" title="buying power after taking it today: over the cap">buying power after 35%');
    expect(html).toContain('class="chip chip-bad" title="buying power after taking it today: far over the cap">buying power after 45%');
    expect(html).toContain("income · waiting for room");
    expect(html).toContain("next stops at: per-trade risk"); // the if-room binding, not today's
    expect(html).toContain("θ over");
    expect(html).toContain("+$494.00"); // cash for the 2 contracts it would take, not the 0 it takes today
    // The too-big list keeps only what a cap on the trade itself stops: a waiting row is not listed twice.
    expect(html).toContain("1 more stopped by a cap on the trade itself");
    expect(html).toContain("<strong>AMZN</strong>");
    expect(html).not.toContain("<strong>XLF</strong>");
  });

  it("offers the ex-earnings toggle only where manage wrote a list, disabled with its reason when refused", () => {
    expect(render(<IncomeCard c={income()} />)).not.toContain("ex earnings buying power");
    const list = income({ bpUsedPct: 0.2 });
    const on = render(
      <IncomeCard c={income({ exEarnings: { trades: ["NFLX", "UAL"], unpriced: [], dollars: 595, error: null, list } })} />,
    );
    expect(on).toContain("ex earnings buying power");
    expect(on).not.toMatch(/<input[^>]*disabled/);
    // Off by default: the whole book's list, not the freed one.
    expect(on).not.toContain("treated as free");
    const refused = render(
      <IncomeCard
        c={income({ exEarnings: { trades: ["TSLA"], unpriced: ["TSLA"], dollars: null, error: "no bounded max loss", list: null } })}
      />,
    );
    expect(refused).toMatch(/<input[^>]*disabled/);
    expect(refused).toContain("no bounded max loss");
  });

  it("draws no waiting table from an evaluation without one", () => {
    const html = render(<IncomeCard c={income()} />);
    expect(html).not.toContain("waiting for room");
  });

  it("says nothing fits, or why there is no list, rather than drawing an empty table", () => {
    expect(render(<IncomeCard c={income({ fits: [], fitsTotal: 0 })} />)).toContain("nothing fits today");
    expect(render(<IncomeCard c={income({ error: "no income reading yet" })} />)).toContain("no income reading yet");
    expect(render(<IncomeCard c={null} />)).toBe("");
  });
});

describe("risk matrix tone", () => {
  it("leaves a zero cell untinted: it is neither a gain nor a loss", () => {
    const flat = reading({
      scenarios: {
        moves: [-0.1, 0, 0.1],
        ivShiftWeighting: "term",
        matrix: [{ ivShift: 0, pnl: [0, 0.4, -0.3] }],
        graph: { moves: [-0.1, 0, 0.1], curves: [{ horizonDays: 0, pnl: [0, 0, 0] }] },
        leftOut: [],
        horizons: [],
        realistic: null,
      },
    });
    const html = render(<RiskMatrixCard p={flat} />);
    expect(html).not.toContain("var(--pos)");
    expect(html).not.toContain("var(--neg)");
  });
});

describe("risk matrix horizons, history row and ideas", () => {
  const base = reading().scenarios!;
  const withHistory = reading({
    scenarios: {
      ...base,
      horizons: [
        { horizonDays: 0, windowDays: 5, matrix: base.matrix, realistic: null },
        {
          horizonDays: 7,
          windowDays: 5,
          matrix: base.matrix,
          realistic: { ivShift: [0.08, 0, -0.03], vixMultiple: [1.4, 1, 0.85], windows: [30, null, 20], pnl: [-850, 0, -880] },
        },
        { horizonDays: 21, windowDays: 14, matrix: base.matrix, realistic: null },
      ],
      realistic: { enabled: true, source: "cboe", since: "2006-01-01", through: "2026-10-30", vix: 20, error: null },
    },
    ideas: [
      {
        key: "index_bucket",
        header: "AAA and BBB are one bet",
        subheader: "Two trades can lose $900 together",
        explanation: "These indexes rise and fall together.",
        trades: ["AAA-1"],
        effect: {
          change: "closing the AAA iron condor",
          basis: "realistic",
          moves: [-0.1, 0, 0.1],
          before: [-850, 0, -880],
          after: [-600, 0, -1000],
          worstBefore: -880,
          worstAfter: -600,
          thetaBefore: 40,
          thetaAfter: 30,
        },
      },
      {
        key: "expiry_cluster",
        header: "Two trades expire on 18 December",
        subheader: "Together $700",
        explanation: "Spread them.",
        trades: [],
        effect: null,
      },
    ],
  });

  it("offers each horizon, opening a week on, and draws the history row with how it was read", () => {
    const html = render(<RiskMatrixCard p={withHistory} />);
    expect(html.match(/class="mode-btn[^"]*"/g)).toHaveLength(3);
    expect(html.match(/aria-pressed="true"/g)).toHaveLength(1);
    expect(html).toMatch(/class="mode-btn active" aria-pressed="true"[^>]*>\+7 days</);
    expect(html).toContain("+21 days");
    expect(html).toContain("IV as history moves it");
    expect(html).toContain("over 30 windows of 5 trading days since 2006");
    expect(html).toContain("VIX ended ×1.40 (median), so IV +8 pts");
    // The caption that restated the horizon and the hover is gone: the toggle and the ? say it.
    expect(html).not.toContain("with nothing done ·");
    expect(html).not.toContain("hover a history cell");
  });

  it("opens on the first horizon when the ruleset has no 7-day one", () => {
    const noWeek = reading({
      scenarios: {
        ...base,
        horizons: [
          { horizonDays: 0, windowDays: 5, matrix: base.matrix, realistic: null },
          { horizonDays: 21, windowDays: 14, matrix: base.matrix, realistic: null },
        ],
      },
    });
    const html = render(<RiskMatrixCard p={noWeek} />);
    expect(html).toMatch(/class="mode-btn active" aria-pressed="true"[^>]*>now</);
    expect(html).toContain("time held still");
  });

  it("names the one horizon when there is no toggle to say it", () => {
    const html = render(<RiskMatrixCard p={reading({ scenarios: { ...base, horizons: [] } })} />);
    expect(html).not.toContain("mode-toggle");
    expect(html).toContain('<span class="chip" title="time held still">now</span>');
  });

  it("says why there is no history row rather than leaving it out silently", () => {
    const html = render(
      <RiskMatrixCard
        p={reading({
          scenarios: {
            ...base,
            realistic: {
              enabled: true,
              source: null,
              since: "2006-01-01",
              through: null,
              vix: 25,
              error: "no SPX/VIX history in the snapshot",
            },
          },
        })}
      />,
    );
    expect(html).not.toContain("IV as history moves it");
    expect(html).toMatch(/card-warns">.*no history row.*no SPX\/VIX history in the snapshot/);
  });

  it("keeps the ideas off the matrix card, for its lightbox, each with its header, figures and what the change does", () => {
    const card = render(<RiskMatrixCard p={withHistory} />);
    expect(card).not.toContain("AAA and BBB are one bet");
    expect(card).not.toContain("no published evidence");
    const html = render(<MatrixIdeas ideas={withHistory.ideas} benchmark="SPY" />);
    expect(html).toContain("AAA and BBB are one bet");
    expect(html).toContain("Two trades can lose $900 together");
    expect(html).toContain("closing the AAA iron condor, on the history row, now:");
    // Better than now is green, worse red; a cell that does not move carries no tone.
    expect(html).toContain('-$880 → <span class="pf-better">-$600</span>');
    expect(html).toContain('-$880 → <span class="pf-worse">-$1,000</span>');
    expect(html).toContain('$40 → <span class="pf-worse">$30</span>');
    // An idea with no model has no figures.
    expect(html).toContain("Two trades expire on 18 December");
    expect(render(<MatrixIdeas ideas={[]} benchmark="SPY" />)).toBe("");
  });
});

describe("a reading and its bounds never print alike", () => {
  it("shows a theta just outside its ceiling to the places that tell them apart (2026-10-21: 0.304% read 0.30%)", () => {
    const p = reading({
      thetaPctNetLiq: 0.00304,
      bands: { ...reading().bands!, theta: { low: 0.001, high: 0.003, value: 0.00304, inside: false } },
    });
    const html = cards(p);
    expect(html).toContain("0.304");
    expect(html).toContain("outside the 0.100% to 0.300% band");
    expect(html).toContain("outside band");
    // Two places where two already differ.
    expect(cards(reading())).toContain("outside the 0.10% to 0.30% band");
  });

  it("adds places only until the value and a bound it does not equal differ", () => {
    expect(placesApart(0.304, [0.1, 0.3])).toBe(3);
    expect(placesApart(0.31, [0.1, 0.3])).toBe(2);
    expect(placesApart(0.3, [0.1, 0.3])).toBe(2); // equal to the bound: nothing to tell apart
    expect(placesApart(null, [0.1, 0.3])).toBe(2);
    expect(placesApart(32.76001, [-21.84, 32.76], 1)).toBe(5);
  });
});

describe("income candidates' price and cash agree", () => {
  it("shows the per-share price the cash is, to the half cent (AGNC 0.095 beside +$9.50)", () => {
    const agnc = candidate({
      underlying: "AGNC",
      kind: "put_spread",
      units: 1,
      legs: [
        { strike: 8, right: "P", quantity: -1, bid: 0.12, ask: 0.16, delta: -0.2 },
        { strike: 7, right: "P", quantity: 1, bid: 0.02, ask: 0.06, delta: -0.08 },
      ],
      perUnit: { credit: 0.1, natural: 0.06, cash: 9.5, maxLoss: 90.5, buyingPower: 90.5, stressLoss: 90.5, theta: 0.12, bwd: 0.21 },
    });
    const html = render(<IncomeCard c={income({ fits: [agnc] })} />);
    expect(html).toContain("0.095 cr");
    expect(html).not.toContain(">0.10 cr<");
    expect(html).toContain("+$9.50");
    expect(netPrice(candidate())).toBe("2.47 cr"); // a whole cent keeps two places
  });

  it("says widened, not narrowed, where an older evaluation offered a wider spread as the one that fits", () => {
    const narrow = candidate({
      kind: "put_spread",
      units: 0,
      binding: "buying power",
      legs: [
        { strike: 12, right: "P", quantity: -1, bid: 0.38, ask: 0.42, delta: -0.2 },
        { strike: 11, right: "P", quantity: 1, bid: 0.2, ask: 0.24, delta: -0.1 },
      ],
      alternative: candidate({
        kind: "put_spread",
        alternativeTo: "put_spread",
        units: 0,
        binding: "buying power",
        legs: [
          { strike: 12, right: "P", quantity: -1, bid: 0.38, ask: 0.42, delta: -0.2 },
          { strike: 8, right: "P", quantity: 1, bid: 0.04, ask: 0.08, delta: -0.03 },
        ],
      }),
    });
    const html = render(<IncomeCard c={income({ tooBig: [narrow], tooBigTotal: 1 })} />);
    expect(html).toContain("widened to −12P / +8P");
    expect(html).not.toContain("narrowed to −12P");
  });
});

/** Live → portfolio in the simple and detail views (2026-10-21). */
describe("the portfolio tab, simple and detail", () => {
  const check = {
    legsCompared: 30,
    legsLeftOut: [],
    bwdOurs: 5.85,
    bwdBroker: 7.1,
    bwdGap: -1.21,
    thetaOurs: 43.68,
    thetaBroker: 41.2,
    thetaGap: 2.48,
    underlyings: [],
    legsOnBrokerIv: 0,
    expiring: null,
  };
  const both = () => cards(reading({ brokerCheck: check }));

  it("keeps the vega and realized tiles to detail, shows the matrix in both, and the broker check in neither", () => {
    const simple = inView("simple", both);
    const detail = inView("detail", both);
    for (const hidden of ["vega, 30-day weighted", "realized move, 30 days", "implied 1-day move", "vol expansion"]) {
      expect(simple).not.toContain(hidden);
      expect(detail).toContain(hidden);
    }
    // Names moved apart sits beside the beta shocks in both views; an evaluation without it shows a dash.
    for (const html of [simple, detail]) expect(html).toContain("names apart");
    // An evaluation from before the leverage figure says nothing, never NaN.
    expect(simple).toContain("times the account");
    expect(simple).not.toContain("NaN");
    for (const html of [simple, detail]) {
      expect(html).toContain("Risk matrix");
      // A lightbox's, opened from where the delta comes from.
      expect(html).not.toContain("delta, broker&#x27;s greeks");
      expect(html).not.toContain("Traditional IRA");
    }
    // The tiles stay even: four in simple, eight in detail.
    expect(simple).toContain("pf-tiles-4");
    expect(detail).toContain("pf-tiles-8");
  });

  it("draws the fits and the waiting trades as cards, no table, in both views", () => {
    const c = income({ fits: [candidate()], waiting: [candidate({ ifRoom: room() })], waitingTotal: 1 });
    const simple = tables(inView("simple", () => render(<IncomeCard c={c} />)));
    const detail = tables(inView("detail", () => render(<IncomeCard c={c} />)));
    expect(simple).toHaveLength(0);
    expect(detail).toHaveLength(0);
    expect(inView("simple", () => render(<IncomeCard c={c} />)).match(/tc-card/g)?.length).toBe(2);
  });

  it("hides a candidate under the remembered premium floor and says how many", () => {
    const small = candidate({ underlying: "SMLP", perUnit: { ...candidate().perUnit, cash: 18 } });
    const c = income({ fits: [candidate({ underlying: "BIGP" }), small] });
    expect(render(<IncomeCard c={c} />)).toContain("SMLP");
    writePref("minPremium.live-income", 25);
    try {
      const html = render(<IncomeCard c={c} />);
      expect(html).toContain("BIGP");
      expect(html).not.toContain("SMLP");
      expect(html).toContain('<span class="premium-slider-hidden" aria-live="polite">1 hidden</span>');
      expect(html).toContain("Premium ≥ $25");
    } finally {
      writePref("minPremium.live-income", 0);
    }
  });

  it("starts the income list at a $50 floor until one is remembered, and a remembered 0 stays off", () => {
    const small = candidate({ underlying: "SMLP", perUnit: { ...candidate().perUnit, cash: 18 } });
    const c = income({ fits: [candidate({ underlying: "BIGP" }), small] });
    void writePref("minPremium.live-income", undefined);
    const fresh = render(<IncomeCard c={c} />);
    expect(fresh).toContain("Premium ≥ $50");
    // The count's slot is there at every floor, so the row keeps its width while the slider moves.
    void writePref("minPremium.live-income", 0);
    expect(render(<IncomeCard c={c} />)).toContain("none hidden");
    void writePref("minPremium.live-income", undefined);
    expect(fresh).toContain("BIGP");
    expect(fresh).not.toContain("SMLP");
    void writePref("minPremium.live-income", 0);
    expect(render(<IncomeCard c={c} />)).toContain("SMLP");
  });

  it("puts the per-share price and the size on each fit's card, in the simple view too", () => {
    const html = inView("simple", () => render(<IncomeCard c={income()} />));
    expect(html).toContain("2.47 cr at mid × 2");
  });

  it("opens adding trades on income whenever there is an income list, on time spreads only without one", () => {
    const none = income({ fits: [], fitsTotal: 0 });
    const spreads = {
      sourceSession: "2026-11-06",
      takenAt: null,
      order: null,
      edge: null,
      deltaFilter: null,
      bpCapPct: 0.6,
      fits: [],
      fitsTotal: 0,
      tooBig: [],
      tooBigTotal: 0,
      dropped: {},
      error: null,
    };
    const one = {
      ...spreads,
      fits: [
        {
          underlying: "BBB",
          kind: "calendar",
          direction: "neutral" as const,
          label: "put calendar",
          front: "2026-11-20",
          back: "2026-12-18",
          spot: 50,
          ratio: 1.3,
          ivRank: null,
          sector: null,
          earningsDate: null,
          longLeg: { strike: 50, right: "P" as const, option: null },
          shortLeg: { strike: 50, right: "P" as const, option: null },
          entryQuotes: null,
          debitMid: 1.2,
          debitNatural: 1.3,
          gap: null,
          debitShareOfGap: null,
          frontIv: 0.4,
          backIv: 0.3,
          netDelta: 0,
          thetaDay: 3,
          pnlFlat: 40,
          pnlUp5: 0,
          pnlDown10: -50,
          losesUnchanged: false,
          breakeven: null,
          priceStop: null,
          takeProfit: null,
          valueStop: null,
          rollBy: null,
          maxLoss: 120,
          units: 1,
          binding: null,
          heldName: false,
          heldSector: false,
          bpAfterPct: 0.3,
        },
      ],
      fitsTotal: 1,
    };
    const pressed = (html: string) => html.match(/aria-pressed="true"[^>]*>([^<\d]+)/)?.[1]?.trim();
    expect(pressed(render(<AddingTradesCard c={income()} t={one} netLiq={10000} />))).toBe("income");
    expect(pressed(render(<AddingTradesCard c={none} t={one} netLiq={10000} />))).toBe("income");
    expect(pressed(render(<AddingTradesCard c={null} t={one} netLiq={10000} />))).toBe("time spreads");
    const html = render(<AddingTradesCard c={null} t={one} netLiq={10000} />);
    // A time spread's theta and profits are one unit's dollars (TimeSpreadTable), not per share.
    expect(html).toContain("theta +$3.00 per day");
    expect(html).toMatch(/tr-cash pnl-neg">[-−]\$120\.00</); // the debit for one unit: 1.20 a share
  });
});

describe("card help: the explanation behind the ?", () => {
  it("draws the adding-trades card with its ? and amber flag, and its explanation only in the help", () => {
    const c = income();
    const html = render(<AddingTradesCard c={c} t={null} netLiq={10000} />);
    expect(html).toContain('aria-label="About Adding trades"');
    expect(html).toContain("no tested edge</button>");
    expect(html).not.toContain("No tested edge.");
    expect(html).not.toContain("re-quote before sending ·");
    const help = render(<>{incomeHelp(c).body}</>);
    expect(help).toContain("No tested edge");
    expect(help).toContain("458 tradable names");
    expect(help).toContain("120 earnings inside the trade");
    expect(help).toContain("One trade&#x27;s risk 3% of net liq");
  });

  it("keeps the standalone income card's captions, where there is no ?", () => {
    const html = render(<IncomeCard c={income()} />);
    expect(html).toContain("No tested edge.");
    expect(html).not.toContain("help-q");
  });
});
