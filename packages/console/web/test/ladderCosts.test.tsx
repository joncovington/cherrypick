import { describe, it, expect, vi } from "vitest";
import { renderToString } from "react-dom/server";
import { MemoryRouter } from "react-router-dom";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import type {
  LadderCosts,
  LadderCostsArm,
  LadderFillPair,
  LadderFills,
  LadderFillSide,
  LadderLiveCosts,
  LadderQuoteLot,
  LadderSoldOpen,
  LadderSoldSums,
} from "@console/shared";

vi.mock("../src/lib/prefs", () => ({
  useBoolPref: () => false,
  usePrefsSync: () => undefined,
  usePrefsVersion: () => 0,
  writePref: async () => undefined,
  getPref: () => undefined,
}));

const page = await import("../src/pages/Ladder/LadderCostsTab");
const { More } = await import("../src/pages/Meic/SummarySlide");

/** The costs tab, paper and live: every figure, day and price here is invented. */
const html = (el: React.ReactElement, at = "/") =>
  renderToString(
    <QueryClientProvider client={new QueryClient()}>
      <MemoryRouter initialEntries={[at]}>{el}</MemoryRouter>
    </QueryClientProvider>,
  ).replace(/<!--\s*-->/g, "");
const words = (el: React.ReactElement) =>
  html(el)
    .replace(/<[^>]+>/g, " ")
    .replace(/&#x27;/g, "'")
    .replace(/\s+/g, " ")
    .replace(/ ([.,;)])/g, "$1");

const sold = (over: Partial<LadderSoldSums> = {}): LadderSoldSums => ({
  lots: 4,
  entry: -1600,
  exit: 1661,
  gross: 61,
  fees: -0.21,
  settlement: 0,
  slippage: 0,
  net: 60.79,
  per_lot: 15.2,
  bands: [0, 4, 0, 0],
  longest_days: 2,
  on_schedule_fee: 0,
  ...over,
});
const open = (over: Partial<LadderSoldOpen> = {}): LadderSoldOpen => ({
  open: 1,
  cost: -400,
  worth: 380,
  mark: -20,
  fees: -0.5,
  net: -20.5,
  unmarked: 0,
  unmarked_cost: 0,
  bands: [0, 0, 1, 0],
  oldest_days: 6,
  overnight: null,
  ...over,
});
const arm = (name: string, over: Partial<LadderCostsArm> = {}): LadderCostsArm => ({
  arm: name,
  enabled: true,
  since: "2026-11-02",
  share_pct: 0.34,
  sold: sold(),
  open: open(),
  total: 40.29,
  ...over,
});
const quoted = (over: Partial<LadderQuoteLot> = {}): LadderQuoteLot => ({
  symbol: "SEMX",
  bought_session: "2026-11-05",
  step: 1,
  shares: 6,
  buy_price: 38,
  bought_time: "10:40",
  sell_price: 39.52,
  sold_session: "2026-11-06",
  sold_time: "13:05",
  buy_width: 0.02,
  sell_width: 0.01,
  ...over,
});
const paper = (over: Partial<LadderCosts> = {}): LadderCosts => ({
  ok: true,
  mode: "paper",
  date: "2026-12-01",
  twin_arm: "live-shadow",
  since: "2026-11-02",
  highest: { share_pct: 0.39, arms: ["session"] },
  arms: [arm("session", { share_pct: 0.39 }), arm("live-shadow")],
  quotes: { arm: "live-shadow", width: { low: 0.01, high: 0.04 }, lots: [quoted()] },
  breaks: [],
  ...over,
});
const side = (over: Partial<LadderFillSide> = {}): LadderFillSide => ({
  shares: 6,
  buy_price: 38,
  bought_time: "10:40",
  sell_price: 39.52,
  sold_session: "2026-11-06",
  sold_time: "13:05",
  ...over,
});
const pair = (over: Partial<LadderFillPair> = {}): LadderFillPair => ({
  symbol: "SEMX",
  bought_session: "2026-11-05",
  step: 1,
  live: side(),
  twin: side(),
  split: false,
  buy: { gap: 0, worth: 0 },
  sale: { gap: 0, worth: 0 },
  worth: 0,
  buy_width: 0.02,
  sell_width: 0.01,
  ...over,
});
const fills = (over: Partial<LadderFills> = {}): LadderFills => ({
  twin_arm: "live-shadow",
  follows: true,
  from: "2026-11-05",
  compared: 2,
  same: 2,
  buys: 1,
  sales: 1,
  worth: 0,
  width: { low: 0.01, high: 0.02 },
  live_only: 0,
  twin_only: 0,
  one_sold: 0,
  split: 0,
  earlier: { live: 0, twin: 0 },
  lots: [pair()],
  ...over,
});
const live = (over: Partial<LadderLiveCosts> = {}): LadderLiveCosts => ({
  ok: true,
  mode: "live",
  date: "2026-12-01",
  arm: "session",
  since: "2026-11-05",
  sold: sold(),
  open: open(),
  total: 40.29,
  share_pct: 0.34,
  fees: {
    sources: [
      { source: "broker", lots: 3, buys: -0.04, sales: -0.11, both: -0.15 },
      { source: "schedule", lots: 1, buys: -0.02, sales: -0.04, both: -0.06 },
    ],
    all: { lots: 4, buys: -0.06, sales: -0.15, both: -0.21 },
    each: { buys: -0.015, sales: -0.038, both: -0.053 },
  },
  fills: fills(),
  breaks: [],
  ...over,
});

const row = (r: LadderFillPair) => words(<page.FillRow r={r} />);

describe("live's fees", () => {
  it("runs from gross to the total, each cost on its own line", () => {
    const said = words(<page.LiveFees t={live()} />);
    expect(said).toContain("-$0.21 fees 4 lots sold. 0.34% of the gross.");
    expect(said).toContain(
      "Gross +$61.00 Fees -$0.21 Settlement fees $0.00 Slippage $0.00 Net of lots sold +$60.79 Open lots, after fees -$20.50 Total, sold and open +$40.29",
    );
  });

  it("splits them by source and side, and keeps the average to a tenth of a cent", () => {
    const said = words(<page.LiveFees t={live()} />);
    expect(said).toContain("Broker, 3 lots -$0.04 -$0.11 -$0.15 Estimate, 1 lot -$0.02 -$0.04 -$0.06 All 4 lots -$0.06 -$0.15 -$0.21");
    expect(said).toContain("Per lot, on average -1.5¢ -3.8¢ -5.3¢");
  });

  it("shows one source without repeating it as a sum, and a side never recorded as n/r", () => {
    const only = { source: null, lots: 4, buys: null, sales: null, both: -0.21 };
    const said = words(<page.LiveFees t={live({ fees: { sources: [only], all: only, each: null } })} />);
    expect(said).toContain("Source n/r, 4 lots n/r n/r -$0.21");
    expect(said).not.toContain("All 4 lots");
    expect(said).not.toContain("Per lot, on average");
  });

  it("gives no share of a gross that is none, and n/r for an open lot with no price", () => {
    const said = words(<page.LiveFees t={live({ share_pct: null, total: null, open: open({ unmarked: 1 }) })} />);
    expect(said).not.toContain("of the gross");
    expect(said).toContain("Open lots, after fees n/r Total, sold and open n/r");
    expect(said).toContain("1 open lot n/r");
  });

  it("says so when nothing has sold", () => {
    const said = words(<page.LiveFees t={live({ sold: sold({ lots: 0 }) })} />);
    expect(said).toContain("No lot sold yet");
    expect(said).not.toContain("Per lot");
  });
});

describe("live's fills beside its twin's", () => {
  it("counts the fills at the same price and says what the rest came to", () => {
    const said = words(<page.FillsCard f={fills({ compared: 20, same: 13, buys: 10, sales: 10, worth: 4.76 })} />);
    expect(said).toContain("13 of 20 fills at the same price as paper 10 buys and 10 sales.");
    expect(said).toContain("The other 7 came to $4.76 more for live than at paper's prices. The quote was 0.01 to 0.02 wide per share.");
    expect(page.worthWords({ compared: 2, same: 1, worth: -0.07 })).toBe(
      "The other one came to $0.07 less for live than at paper's prices.",
    );
    expect(page.worthWords({ compared: 2, same: 0, worth: 0 })).toBe("All 2 came to the same dollars as paper's prices.");
    expect(page.worthWords({ compared: 2, same: 2, worth: 0 })).toBe("");
  });

  it("shows how far a price was from paper's, the day paper sold and what it was worth", () => {
    const r = pair({
      live: side({ buy_price: 38.02 }),
      twin: side({ sold_session: "2026-11-09" }),
      buy: { gap: 0.02, worth: -0.12 },
      worth: -0.12,
    });
    const said = row(r);
    expect(said).toContain("paid, live 38.02 +0.02 paid, paper 38.00 sold, live 39.52 sold, paper 39.52 Nov 9");
    expect(said).toContain("worth to live -$0.12");
    // Sold the same day, so the day is not said twice.
    expect(row(pair())).toContain("sold, paper 39.52 quote width");
  });

  it("writes a price to the cent, and an order's average as far as it goes", () => {
    expect([38, 38.5, 35.325, 35.3251].map(page.priceWords)).toEqual(["38.00", "38.50", "35.325", "35.3251"]);
    const r = pair({ live: side({ sell_price: 40.195 }), sale: { gap: 0.675, worth: 4.05 }, worth: 4.05 });
    expect(row(r)).toContain("sold, live 40.195 +0.675 sold, paper 39.52");
  });

  it("marks a lot only one side has, one still open and one that split", () => {
    const paperOnly = row(pair({ live: null, buy: null, sale: null, worth: null }));
    expect(paperOnly).toContain("paper only");
    expect(paperOnly).toContain("paid, live none paid, paper 38.00");
    expect(paperOnly).toContain("worth to live none");
    const liveOnly = row(pair({ twin: null, buy: null, sale: null, worth: null, buy_width: null, sell_width: null }));
    expect(liveOnly).toContain("live only");
    expect(liveOnly).toContain("quote width at the buy none");
    const held = side({ sell_price: null, sold_session: null, sold_time: null });
    expect(row(pair({ live: held, twin: held, sale: null, sell_width: null }))).toContain(
      "sold, live open sold, paper open quote width at the buy 0.02 quote width at the sale open",
    );
    expect(row(pair({ split: true }))).toContain("split since, not compared");
    expect(row(pair({ buy_width: null }))).toContain("quote width at the buy n/r");
  });

  it("says which side has a lot alone", () => {
    expect(page.oneSide({ live_only: 1, twin_only: 2 })).toEqual({
      n: 3,
      said: "1 lot bought by live only; 2 lots bought by paper only",
    });
    expect(page.oneSide({ live_only: 0, twin_only: 0 }).n).toBe(0);
  });

  it("names what was left out of the count", () => {
    const f = fills({ live_only: 1, one_sold: 1, split: 1, follows: false, earlier: { live: 0, twin: 2 } });
    const said = words(<page.FillsCard f={f} />);
    for (const chip of [
      "1 lot on one side only",
      "1 lot sold on one side",
      "1 lot split",
      "sizes differ",
      "2 earlier paper lots left out",
      "paper's quotes",
    ])
      expect(said).toContain(chip);
    const clean = words(<page.FillsCard f={fills()} />);
    for (const chip of ["on one side", "split", "sizes differ", "left out"]) expect(clean).not.toContain(chip);
  });

  it("lists six lots and offers the rest", () => {
    const lots = Array.from({ length: 7 }, (_, i) => pair({ bought_session: `2026-11-${String(10 + i)}` }));
    const out = html(<page.FillsCard f={fills({ lots })} />);
    expect(out.match(/class="lx-name"/g)).toHaveLength(page.SHOWN);
    expect(out).toContain("All lots");
    expect(html(<page.FillsCard f={fills()} />)).not.toContain("All lots");
  });

  it("says there is nothing to compare before both have bought", () => {
    expect(words(<page.FillsCard f={null} />)).toContain("Nothing to compare yet");
    const early = words(<page.FillsCard f={fills({ lots: [], earlier: { live: 0, twin: 2 } })} />);
    expect(early).toContain("Nothing to compare yet");
    expect(early).toContain("2 earlier paper lots left out");
  });
});

describe("fees in each arm", () => {
  it("leads with live's twin and names the arm whose fees took the largest share", () => {
    const said = words(<page.ArmFees t={paper()} />);
    expect(said).toContain("-$0.21 fees on Live's paper twin 0.34% of its gross. The highest share of any arm is 0.39%, Every session.");
    expect(said.indexOf("Live's paper twin from Nov 2")).toBeLessThan(said.indexOf("Every session from Nov 2"));
    expect(said).not.toContain("every arm");
  });

  it("words the share for a twin that has the highest, a tie and no twin at all", () => {
    const twin = arm("live-shadow");
    expect(page.shareWords({ highest: { share_pct: 0.34, arms: ["live-shadow"] } }, twin)).toBe(
      "0.34% of its gross, the highest share of any arm.",
    );
    expect(page.shareWords({ highest: { share_pct: 0.4, arms: ["session", "once"] } }, undefined)).toBe(
      "The highest share of any arm is 0.40%, Every session and 1 more.",
    );
    expect(words(<page.ArmFees t={paper({ twin_arm: null })} />)).toContain("0.39% of gross went to fees, at most");
  });

  it("gives an arm with no gross no share, and one with an unpriced lot no total", () => {
    const said = words(<page.ArmFees t={paper({ arms: [arm("chain", { share_pct: null, total: null, open: open({ unmarked: 1 }) })] })} />);
    expect(said).toContain("no share");
    expect(said).toContain("1 arm with a lot n/r");
    expect(said).toContain("Open lots, after fees n/r Total, sold and open n/r");
  });
});

describe("the quote at each of the twin's fills", () => {
  it("gives the narrowest and widest, and each lot's own", () => {
    const said = words(<page.QuotesCard t={paper()} />);
    expect(said).toContain("0.01 to 0.04 quote width per share");
    expect(said).toContain("SEMX, 6 shares bought Nov 5, 10:40 AM sold Nov 6, 1:05 PM paid 38.00 sold 39.52");
  });

  it("keeps two lots bought at one moment and price apart", () => {
    expect(page.quoteKey(quoted({ step: 1 }))).not.toBe(page.quoteKey(quoted({ step: 2 })));
    expect(page.fillKey(pair({ step: 1 }))).not.toBe(page.fillKey(pair({ step: 2 })));
    expect(page.fillKey(pair({ live: null }))).not.toBe(page.fillKey(pair()));
  });

  it("names the arm where none follows live, and says so when it holds nothing", () => {
    const said = words(<page.QuotesCard t={paper({ twin_arm: null, quotes: { arm: "session", width: null, lots: [] } })} />);
    expect(said).toContain("The quote at each fill, Every session");
    expect(said).toContain("Every session has bought no lot.");
  });
});

describe("the tab's reads", () => {
  it("says what failed, and that live has not run", () => {
    expect(words(<page.LadderPaperCosts res={{ ok: false, data: null, error: "no ledger" }} />)).toContain("no ledger");
    expect(words(<page.LadderLiveCostsView res={undefined} absent />)).toContain("Live has not run on this machine");
  });

  it("sends a link that names its ledger there, whichever is open", () => {
    const href = (to: string, at: string) => /href="([^"]+)"/.exec(html(<More to={to}>x</More>, at))![1];
    expect(href("/ladder/performance?mode=paper", "/?mode=live")).toBe("/ladder/performance?mode=paper");
    expect(href("/ladder/costs?mode=live", "/?mode=live")).toBe("/ladder/costs?mode=live");
    expect(href("/ladder/history", "/?mode=live")).toBe("/ladder/history?mode=live");
  });
});
