import { describe, it, expect, vi } from "vitest";
import { renderToString } from "react-dom/server";
import { MemoryRouter } from "react-router-dom";
import type { IncomeListPayload, IncomeListRow } from "@console/shared";
import { sortRows } from "../src/components/FilterSort";
import { exitPlan } from "./fixtures/exitPlan";
import { LATE, LATE_NONE, REFRESH, REFRESHED } from "./fixtures/listRefresh";

/**
 * Our own income lists on the page: what the defaults hide, the order, and the standing note. The
 * page decides nothing -- every figure is the builder's -- so the tests are about the cuts.
 */

function row(over: Partial<IncomeListRow>): IncomeListRow {
  return {
    symbol: "AAA",
    type: "Stock",
    spot: 100,
    expiry: "2026-12-18",
    dte: 59,
    window: null,
    strike: 88,
    delta: -0.16,
    iv: 0.3,
    bid: 1.2,
    ask: 1.3,
    mid: 1.25,
    working: 1.225,
    premium: 122.5,
    returnFraction: 0.0139,
    annualFraction: 0.0861,
    distanceFraction: -0.12,
    openInterest: 900,
    volume: 40,
    passes: true,
    quiet: false,
    earnings: "clear",
    earningsDate: "2027-01-28",
    earningsEstimated: false,
    exDividendInTrade: null,
    exDividend: null,
    exDividendDate: null,
    leveraged: null,
    fit: null,
    cashNeeded: null,
    trade: {
      feeOpen: 1.14,
      netCredit: 121.36,
      netReturn: 0.013791,
      maxProfit: 121.36,
      breakeven: 86.7864,
      downFraction: 0.2,
      downPrice: 70.4,
      downNet: -1638.64,
      zeroNet: -8678.64,
      probPastStrike: 0.18,
    },
    fair: null,
    ...over,
  };
}

let payload: IncomeListPayload;
vi.mock("../src/lib/api", async (importOriginal) => ({
  ...(await importOriginal<typeof import("../src/lib/api")>()),
  useIncomeList: () => ({ data: payload, isLoading: false, isError: false }),
  // No skate run: the lens says so in the caption and adds no line (tests/skateLens.test.tsx covers it).
  useSkate: () => ({ data: undefined, isLoading: false, isError: false }),
}));

const { OwnListTab, IncomeHead, IncomeListsTab, INCOME_LIST_SORTS, applyFilters, incomeHelp, creditOf } =
  await import("../src/pages/Screeners/OwnListTab");
const { slides } = await import("../src/lightbox/manifests/ScreenersLightbox");
const { odds, orderText, priceTicks } = await import("../src/pages/Screeners/IncomeTrade");

function render(url = "/screeners/short-puts", list: "short-puts" | "covered-calls" = "short-puts"): string {
  return renderToString(
    <MemoryRouter initialEntries={[url]}>
      <OwnListTab list={list} />
    </MemoryRouter>,
  ).replace(/<!-- -->/g, "");
}

/** The ? box's text for a list (it is drawn only while open, so the tests render its body). */
function helpText(list: "short-puts" | "covered-calls"): string {
  return renderToString(<>{incomeHelp(list).body}</>)
    .replace(/<!-- -->/g, "")
    .replace(/<[^>]+>/g, " ")
    .replace(/\s+/g, " ");
}

function base(rows: IncomeListRow[]): IncomeListPayload {
  return {
    list: "short-puts",
    day: "2026-10-20",
    days: ["2026-10-20"],
    builtAt: "b",
    chainTakenAt: "2026-10-20T18:45:00Z",
    chainComplete: true,
    chainProblem: null,
    names: rows.length,
    dropped: {},
    targetDelta: 0.16,
    rows,
    fitBasis: null,
  };
}

/** The names on the page, in order: each row's aria-label starts with its symbol. */
const symbols = (html: string) => [...html.matchAll(/aria-label="([A-Z0-9]+): [\d.]+ (?:put|call)"/g)].map((m) => m[1]);
/** The words of the card with this title. */
function card(html: string, title: string): string {
  const at = html.search(new RegExp(`<h2[^>]*>(?:<[^>]+>)*${title}`));
  expect(at, `no card ${title}`).toBeGreaterThan(-1);
  const next = html.indexOf('class="card-head"', at);
  return html
    .slice(at, next === -1 ? undefined : next)
    .replace(/<[^>]+>/g, " ")
    .replace(/\s+/g, " ");
}
const JUDGED = { session: "2026-10-20", availableBp: 8051.34, basis: "cash", account: "****1234" };

describe("what is left, and why", () => {
  it("hides what does not fit once manage has judged it, says what it did not check, and brings it back marked", () => {
    payload = {
      ...base([
        row({ symbol: "FITS", fit: true, cashNeeded: 8678 }),
        row({ symbol: "BIGG", fit: false, cashNeeded: 9100 }),
        row({ symbol: "UNJD", fit: null }),
      ]),
      fitBasis: JUDGED,
    };
    const html = render();
    expect(symbols(html)).toEqual(["FITS", "UNJD"]);
    const left = card(html, "What is left, and why");
    expect(left).toContain("1 of 3 puts fit $8,051 free in the account, 1 not checked");
    expect(left).toContain("Needs more cash than you have 1");
    expect(left).toContain("account ****1234");
    expect(card(html, "Short puts that are left")).toMatch(/FITS 100.00 88P 12.0% \$8,678/);
    expect(card(html, "Short puts that are left")).toMatch(/UNJD 100.00 88P 12.0% n\/r \+\$121.36 not checked/);
    const all = render("/screeners/short-puts?fit=all");
    expect(symbols(all)).toContain("BIGG");
    expect(all).toContain(">too much cash<");
    expect(card(all, "What is left, and why")).toContain("Needs more cash than you have 1 shown");
  });

  it("says nothing fits, or does not, when the account reading judged none of the names", () => {
    const rows = [row({ symbol: "AAA", cashNeeded: 8678 }), row({ symbol: "BBB", cashNeeded: 8678 })];
    payload = { ...base(rows), fitBasis: { ...JUDGED, availableBp: null } };
    const html = render();
    expect(card(html, "What is left, and why")).toContain("2 of 2 puts shown the account’s free cash was not read, none checked");
    expect(card(html, "Short puts that are left")).toContain("none checked");
    expect(html).not.toContain(" fit<");
  });

  it("calls it margin on a margin account", () => {
    payload = { ...base([row({ fit: true, cashNeeded: 1500 })]), fitBasis: { ...JUDGED, basis: "margin" } };
    const html = render();
    expect(html).toContain(">Margin<");
    expect(html).toContain("hide: needs more margin than you have");
    expect(html).toContain("Margin it ties up");
    expect(html).toContain("Needs more margin than you have");
    expect(html).not.toMatch(/Cash needed<|Cash it ties up/);
  });

  it("offers no account reason, and no cash, when nothing judged the session", () => {
    payload = base([row({})]);
    const html = render();
    expect(html).not.toContain("Needs more cash");
    expect(html).not.toContain("Cash needed</span>");
    expect(html).not.toContain("Cash it ties up");
    expect(html).toContain("nothing has checked this day against your account");
  });

  it("judges the smallest credit after fees, keeps an unquoted name, and is off by default", () => {
    const net = (n: number) => ({ ...row({}).trade!, netCredit: n });
    payload = base([
      row({ symbol: "BIGP" }),
      row({ symbol: "EDGE", premium: 25.5, trade: net(24.36) }), // over the floor only before fees
      row({ symbol: "NOQT", premium: null, working: null, passes: null, trade: null }),
      row({ symbol: "OLDP", premium: 25.5, trade: null }), // an older list: all there is, before fees
    ]);
    expect(symbols(render())).toEqual(["BIGP", "EDGE", "NOQT", "OLDP"]);
    const html = render("/screeners/short-puts?premium=25");
    expect(symbols(html)).toEqual(["BIGP", "NOQT", "OLDP"]);
    expect(card(html, "What is left, and why")).toContain("Credit under $25 1");
    // A value between stops reads as the stop below it, so the slider and the URL always agree.
    expect(render("/screeners/short-puts?premium=60")).toContain("Credit under $50");
    expect(render("/screeners/short-puts?premium=junk")).toContain('aria-valuetext="any"');
  });

  it("counts every hidden row once, under the first reason from the top", () => {
    const rows: IncomeListRow[] = [];
    for (let m = 0; m < 32; m++) {
      rows.push(
        row({
          symbol: `S${m}`,
          passes: m & 1 ? false : true,
          earnings: m & 2 ? "in-trade" : "clear",
          fit: m & 4 ? false : true,
          leveraged: m & 8 ? "leveraged" : null,
          trade: { ...row({}).trade!, netCredit: m & 16 ? 10 : 200 },
        }),
      );
    }
    for (const q of ["", "S1"])
      for (const minPremium of [0, 25])
        for (const allTrades of [false, true])
          for (const hideLeveraged of [false, true]) {
            const { shown, hidden } = applyFilters(rows, { allTrades, allEarnings: false, allFit: false, minPremium, q, hideLeveraged });
            expect(Object.values(hidden).reduce((a, b) => a + b, 0)).toBe(rows.length - shown.length);
          }
    const f = { allTrades: false, allEarnings: false, allFit: false, minPremium: 25, q: "", hideLeveraged: true };
    expect(applyFilters(rows, f).hidden).toEqual({ thin: 16, inTrade: 8, unfit: 4, leveraged: 2, small: 1, unmatched: 0 });
    payload = { ...base(rows), fitBasis: JUDGED };
    expect(card(render("/screeners/short-puts?premium=25&leveraged=hide"), "What is left, and why")).toMatch(
      /1 of 32 puts fit.*Too thin to trade 16 Earnings before expiry 8 Needs more cash than you have 4 Leveraged funds 2 Credit under \$25 1/,
    );
    expect(helpText("short-puts")).toContain("counted once");
  });

  it("hides a thin option and earnings inside the trade, each brought back marked by its switch", () => {
    payload = base([
      row({ symbol: "KEEP" }),
      row({ symbol: "THIN", passes: false }),
      row({ symbol: "ERNS", earnings: "in-trade", earningsDate: "2026-11-05" }),
      row({ symbol: "UNKN", earnings: "unknown", earningsDate: null }),
    ]);
    const html = render();
    expect(symbols(html)).toEqual(["KEEP", "UNKN"]); // an unknown date stays, marked
    expect(html).toContain(">earnings date?<");
    const all = render("/screeners/short-puts?trade=all&earnings=all");
    expect(symbols(all)).toEqual(["ERNS", "KEEP", "THIN", "UNKN"]);
    expect(all).toContain(">thin<");
    expect(all).toContain(">earnings Nov 5<");
    expect(all).toMatch(/aria-checked="false" aria-label="hide: too thin to trade"/);
  });

  it("keeps leveraged funds unless asked, and marks them", () => {
    payload = base([
      row({ symbol: "TQQQ", leveraged: "leveraged" }),
      row({ symbol: "SQQQ", leveraged: "inverse" }),
      row({ symbol: "AAA" }),
    ]);
    const off = render();
    expect(symbols(off)).toEqual(["AAA", "SQQQ", "TQQQ"]);
    expect(off).toContain(">inverse fund<");
    expect(card(off, "What is left, and why")).toContain("Leveraged funds 2 shown");
    expect(symbols(render("/screeners/short-puts?leveraged=hide"))).toEqual(["AAA"]);
  });

  it("finds a name, and says how to clear the search", () => {
    payload = base([row({ symbol: "AAA" }), row({ symbol: "BBB" })]);
    const html = render("/screeners/short-puts?q=bb");
    expect(symbols(html)).toEqual(["BBB"]);
    expect(card(html, "What is left, and why")).toContain("Not matching “BB” 1 Clear");
  });

  it("says when nothing has been built, when nothing is left, and when the reading was cut short", () => {
    payload = { ...base([]), day: null, days: [] };
    expect(render()).toContain("No list built yet");
    payload = base([row({ passes: false })]);
    expect(render()).toContain("No put is left");
    payload = { ...base([row({})]), chainComplete: false, chainProblem: "chain listings stopped" };
    expect(render()).toContain("(chain listings stopped)");
  });

  it("says plainly when no call fits because the account holds no free lot", () => {
    payload = {
      ...base([row({ symbol: "AAA", fit: false, delta: 0.16, strike: 110 }), row({ symbol: "BBB", fit: false, delta: 0.16, strike: 110 })]),
      list: "covered-calls",
      fitBasis: JUDGED,
    };
    const html = render("/screeners/covered-calls", "covered-calls");
    expect(html).toContain("No free lot of 100 shares</b>");
    expect(html).toContain("Show the 2 anyway");
    expect(html).toContain("0 of 2");
    expect(html).not.toContain("No call is left");
    // A call nothing checked does not read as one that fits.
    const two = payload.rows;
    payload = { ...payload, rows: [...two, row({ symbol: "UNJD", fit: null, delta: 0.16, strike: 110 })] };
    const some = render("/screeners/covered-calls", "covered-calls");
    expect(some).toContain("0 of 3");
    expect(some).toContain("Show the 3 anyway");
    // The filters below the lot check still apply to what the button brings back.
    expect(render("/screeners/covered-calls?q=bb", "covered-calls")).toContain("Show the 1 anyway");
    expect(render("/screeners/covered-calls?q=zz", "covered-calls")).toContain("No call is left");
    payload = { ...payload, rows: two };
    const all = render("/screeners/covered-calls?fit=all", "covered-calls");
    expect(symbols(all)).toEqual(["AAA", "BBB"]);
    // Said once in the head where every row has it, not on each row.
    expect(all).toContain("no free lot for any");
    expect(card(all, "Covered calls that are left")).not.toMatch(/no free lot(?! for any)/);
  });
});

describe("the names", () => {
  it("keeps name order by default, and offers no order by credit or yield", () => {
    payload = base([row({ symbol: "AAA", annualFraction: 0.01 }), row({ symbol: "ZZZ", annualFraction: 0.5 })]);
    expect(symbols(render())).toEqual(["AAA", "ZZZ"]);
    expect(INCOME_LIST_SORTS.map((s) => s.id)).toEqual(["symbol", "expiry", "distance", "delta"]);
    const rows = [row({ symbol: "NEAR", distanceFraction: -0.05 }), row({ symbol: "FAR", distanceFraction: -0.2 })];
    const far = INCOME_LIST_SORTS.find((s) => s.id === "distance");
    expect(sortRows(rows, far, false).map((r) => r.symbol)).toEqual(["FAR", "NEAR"]);
  });

  it("hangs that flag on the tab itself", () => {
    const tab = slides.find((s) => s.id === "income")!;
    expect(renderToString(<MemoryRouter>{tab.head?.()}</MemoryRouter>)).toContain("no tested edge");
  });

  it("flags the rule as untested beside the title, each list in its own words, rows or none", () => {
    const head = (url: string) =>
      renderToString(
        <MemoryRouter initialEntries={[url]}>
          <IncomeHead />
        </MemoryRouter>,
      ).replace(/<!-- -->/g, "");
    expect(head("/screeners/income")).toContain(">no tested edge</button>");
    expect(head("/screeners/income")).toContain("In the history study (52 names");
    expect(head("/screeners/income?list=calls")).toContain(">not refuted, not an edge</button>");
    expect(head("/screeners/covered-calls")).toContain(">not refuted, not an edge</button>");
    expect(helpText("short-puts")).toContain("No tested edge");
    expect(helpText("covered-calls")).toContain("Not refuted, not an edge");
    expect(helpText("short-puts")).toContain("tested 2018–26: no edge");
  });

  it("draws twelve, then the rest when asked or when the picked name is among them", () => {
    payload = base(Array.from({ length: 15 }, (_, i) => row({ symbol: `N${String(i).padStart(2, "0")}` })));
    expect(symbols(render())).toHaveLength(12);
    expect(render()).toContain(">All 15<");
    expect(symbols(render("/screeners/short-puts?names=all"))).toHaveLength(15);
    expect(symbols(render("/screeners/short-puts?pick=N13"))).toHaveLength(15);
  });

  it("says a list from before the fee was counted is before fees, and draws no loss for it", () => {
    payload = base([row({ trade: null })]);
    const html = render();
    expect(html).toContain(">before fees</button>");
    expect(html).toContain("+$122.50");
    expect(html).not.toContain("pk-pay");
    expect(html).not.toContain("Credit after fees");
    expect(creditOf(row({ trade: null }))).toBe(122.5);
    payload = base([row({})]);
    expect(render()).not.toContain(">before fees</button>");
  });

  it("names why the rest have no row, in plain words, and an unknown reason as written", () => {
    payload = { ...base([row({})]), names: 9, dropped: { "the put fails the leg bars": 2, "something new": 6 } };
    expect(card(render(), "Names that never made the list")).toMatch(/1 of 9 names listed.*something new 6 This put trades too little 2/);
  });
});

describe("the picked trade", () => {
  it("is the first name until one is picked, and falls back when the picked one is hidden", () => {
    payload = base([row({ symbol: "AAA" }), row({ symbol: "BBB" }), row({ symbol: "CCC", passes: false })]);
    expect(render()).toContain("Sell 1 AAA Dec 18 88 put to open");
    expect(render("/screeners/short-puts?pick=BBB")).toContain("Sell 1 BBB Dec 18 88 put to open");
    expect(render("/screeners/short-puts?pick=CCC")).toContain("Sell 1 AAA Dec 18 88 put to open");
  });

  it("shows a put's money after the fee, every figure the builder's", () => {
    payload = { ...base([row({ fit: true, cashNeeded: 8677.5 })]), fitBasis: JUDGED };
    const words = card(render(), "AAA 88 put");
    expect(words).toContain("+$121.36 if it ends above 88");
    expect(words).toContain("the option’s price puts it below 88 about 1 time in 6");
    expect(words).toMatch(
      /Entry, 1 put at 1.225 cr \+\$122.50 Opening fee, estimated -\$1.14 Credit after fees \+\$121.36 Cash it ties up \$8,677.50 Credit as a share of the strike 1.38% Breaks even at 86.79 If it ends 20% under the strike, 70.40 -\$1,638.64 Most it can lose, share at zero -\$8,678.64/,
    );
    expect(words).toContain("Earnings after expiry, Jan 28");
    expect(words).not.toContain("Ex-dividend");
  });

  it("counts a call's shares, says where they are sold, and reads each ex-dividend state", () => {
    const trade = { ...row({}).trade!, maxProfit: 1121.36, breakeven: 98.7864, downPrice: 80, downNet: -1878.64, zeroNet: -9878.64 };
    const call = (over: Partial<IncomeListRow>) => {
      payload = { ...base([row({ strike: 110, delta: 0.16, distanceFraction: 0.1, trade, ...over })]), list: "covered-calls" };
      return card(render("/screeners/covered-calls", "covered-calls"), "AAA 110 call");
    };
    const words = call({ exDividend: "in-trade", exDividendDate: "2026-11-10" });
    expect(words).toContain("+$121.36 for the call if it ends below 110");
    expect(words).toContain("above 110 about 1 time in 6, and your shares are sold there");
    expect(words).toContain("If the shares are sold at 110 +$1,121.36");
    expect(words).toContain("If the share falls 20%, to 80.00 -$1,878.64");
    expect(words).toContain("Ex-dividend before expiry, Nov 10");
    expect(call({ exDividend: "after", exDividendDate: "2026-12-30" })).toContain("Ex-dividend after expiry, Dec 30");
    expect(call({ exDividend: "past", exDividendDate: "2026-08-17" })).toContain("Ex-dividend last one Aug 17, next not posted");
    expect(call({ exDividendInTrade: false })).toContain("Ex-dividend date not posted"); // an older false never meant clear
    expect(call({ exDividendInTrade: true })).toContain("Ex-dividend before expiry");
  });

  it("shows fair value here only, states a name with none, and never orders by it", () => {
    const fair = { fairValue: 80, fairLow: 60, fairHigh: 95, fairGap: 0.25, fairState: "valued" as const, fairFlags: ["terminal_heavy"] };
    payload = base([row({ symbol: "AAA", fair }), row({ symbol: "ZZZ", fair: { ...fair, fairGap: -0.3333 } })]);
    const html = render();
    expect(symbols(html)).toEqual(["AAA", "ZZZ"]);
    expect(html).toContain("25% over a model value of 80.00 †");
    expect(html).not.toContain("33% under");
    payload = base([row({ fair: { ...fair, fairValue: null, fairGap: null, fairState: "not-applicable", fairFlags: [] } })]);
    expect(render()).toContain("a fund, a bank or a REIT: no fair value");
  });

  it("writes the order with no price, the odds in words, and round axis prices inside the graph", () => {
    expect(orderText(row({ strike: 28.5 }))).toBe("Sell 1 AAA Dec 18 28.5 put to open");
    expect([0.18, 0.25, 0.45, 0.004].map(odds)).toEqual([
      "about 1 time in 6",
      "about 1 time in 4",
      "about 45 times in 100",
      "less than 1 time in 100",
    ]);
    expect(priceTicks(70.4, 107.4)).toEqual([80, 90, 100]);
  });
});

describe("one tab, two lists", () => {
  it("switches between them, and `?list=` picks one", () => {
    payload = { ...base([row({ delta: 0.16, strike: 110 })]), list: "covered-calls" };
    const html = renderToString(
      <MemoryRouter initialEntries={["/screeners/income?list=calls"]}>
        <IncomeListsTab />
      </MemoryRouter>,
    ).replace(/<!-- -->/g, "");
    expect(html).toMatch(/class="mode-btn active" aria-pressed="true">covered calls</);
    expect(html).toContain("AAA 110 call");
  });
});

describe("the exit plan on the card", () => {
  const WHY = "Why you sell this put";

  it("asks a put's seller whether they would own the shares, and starts at no", () => {
    payload = base([row({ exitPlan: exitPlan() })]);
    const h = render();
    expect(h).toMatch(/aria-pressed="true"[^>]*>Premium only</);
    expect(h).toMatch(/aria-pressed="false"[^>]*>Willing to own</);
    expect(h).toContain("can lose more");
    expect(h).toContain("exit at 0.78 or 3.12, out by Jan 29");
  });

  it("asks nothing of a covered call, or of a put with no plan", () => {
    payload = base([row({ delta: 0.16, strike: 110, exitPlan: exitPlan({ stop: null }) })]);
    expect(render()).not.toContain(WHY);
    expect(render()).toContain("the shares carry the loss");
    payload = base([row({})]);
    expect(render()).not.toContain(WHY);
    expect(render()).toContain("No plan saved for this trade");
  });
});

describe("a list refreshed during the day", () => {
  const words = (over: Partial<IncomeListPayload>, url?: string) => {
    payload = { ...base([row({ symbol: "AAA" }), row({ symbol: "ERN", earnings: "in-trade" })]), ...over };
    return render(url)
      .replace(/<[^>]+>/g, " ")
      .replace(/\s+/g, " ");
  };

  it("says it is today so far, when it is read again and when the recorded one takes over", () => {
    const t = words(REFRESHED);
    expect(t).toContain("1 of 2 puts shown checked against your account after 3:10 PM");
    expect(t).toContain("today so far Refreshed through the day The list is read again at 10:45, 11:45, 12:45 and 1:45.");
    expect(t).toContain(
      "The list kept for the record is read at 2:45 and replaces this one at 3:10 PM. What fits your account is checked then.",
    );
    expect(t).toContain("priced Jan 4, 11:45 AM");
    expect(t).not.toMatch(/Cash needed|afternoon reading’s prices|more cash than you have|refresh is late/);
  });

  it("puts its day in front of the recorded ones, so the last of them is a step back", () => {
    words(REFRESHED);
    const options = (html: string) =>
      [...html.matchAll(/<option value="(20[^"]+)"( selected="")?/g)].map((m) => [m[1], m[2] !== undefined]);
    expect(options(render())).toEqual([
      ["2027-01-04", true],
      ["2026-12-31", false],
      ["2026-12-30", false],
    ]);
    // On a recorded day the refreshed one is still ahead of it, and nothing else on the page speaks of it.
    const back = words({ day: "2026-12-31", days: REFRESHED.days, refresh: { ...REFRESH, shown: false, current: false } });
    expect(options(render())[0]).toEqual(["2027-01-04", false]);
    expect(back).toContain("nothing has checked this day against your account");
    expect(back).not.toMatch(/today so far|refresh is late/);
  });

  it("says a refresh is late, which ones, and how old the prices are", () => {
    const t = words(LATE);
    expect(t).toContain(
      "refresh is late Two refreshes brought nothing The 11:45 and 12:45 refreshes did not finish, so these prices are from 10:45.",
    );
    expect(t).toContain("The next one is due at 1:45. The list for the record at 3:10 PM does not depend on them.");
    expect(t).not.toContain("today so far");
    expect(words(LATE_NONE)).toContain("The 11:45 and 12:45 refreshes did not finish, so these prices are from Dec 31.");
    expect(words({ ...LATE, refresh: { ...LATE.refresh, next: null, late: { slots: [] } } })).toContain(
      "The last two refreshes did not finish, so these prices are from 10:45. The list for the record",
    );
  });

  it("promises no recorded list on a day that will have none", () => {
    const t = words({ ...REFRESHED, refresh: { ...REFRESH, record: null } });
    expect(t).toContain("refreshed list Not the list for the record There is no list for the record for this day");
    expect(t).toContain("nothing has checked this day against your account");
    expect(t).not.toMatch(/3:10|today so far/);
  });

  it("names no read or list whose time has passed as still to come", () => {
    const late = { ...REFRESH.record!, overdue: true };
    const over = words({ ...REFRESHED, refresh: { ...REFRESH, next: null } });
    expect(over).toContain("The last read of the day was due at 1:45. The list kept for the record is read at 2:45");
    const t = words({ ...REFRESHED, refresh: { ...REFRESH, next: null, record: late } });
    expect(t).toContain("was due at 3:10 PM and is not here. If it is built it replaces this one.");
    expect(t).toContain("not checked against your account");
    expect(t).not.toMatch(/after 3:10 PM|is checked then/);
  });

  it("never promises another day's list a check", () => {
    const t = words({ ...LATE, refresh: { ...LATE.refresh, current: false } });
    expect(t).toContain("nothing has checked this day against your account");
    expect(t).not.toContain("checked against your account after");
  });

  it("a recorded list reads as it did", () => {
    expect(words({ refresh: null })).toBe(words({}));
    expect(words({})).toContain("These are the afternoon reading’s prices. Get a new one before you send an order.");
  });
});
