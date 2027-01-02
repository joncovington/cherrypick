import { describe, it, expect, vi } from "vitest";
import { renderToString } from "react-dom/server";
import { MemoryRouter } from "react-router-dom";
import type { DebitSpreadAccount, DebitSpreadPayload, DebitSpreadRow, DebitSpreadWidth } from "@console/shared";
import { sortRows } from "../src/components/FilterSort";
import { slides } from "../src/lightbox/manifests/ScreenersLightbox";
import { exitPlan } from "./fixtures/exitPlan";
import { LATE, REFRESHED } from "./fixtures/listRefresh";

/**
 * The debit-spread list on the page: which width a spread is read by, what each switch hides, what the picked one
 * costs and can make, and a day with none that fits. Every figure is the builder's or manage's, so the tests are
 * about the cuts and the wording.
 */

const FEE = 2.24;
/** One width as the builder prices it: `size` wide, `paid` dollars before the $2.24 fee, on a 105 long call. */
function width(size: number, paid: number, over: Partial<DebitSpreadWidth> = {}): DebitSpreadWidth {
  const cost = Math.round((paid + FEE) * 100) / 100;
  const maxProfit = Math.round((size * 100 - cost) * 100) / 100;
  return {
    short: { strike: 105 + size, delta: 0.3, bid: 1, ask: 1.1 },
    width: size,
    debit: paid / 100,
    debitMid: paid / 100 - 0.01,
    debitNatural: paid / 100 + 0.01,
    rewardRisk: (size * 100 - paid) / paid,
    breakeven: 105 + paid / 100,
    maxLoss: paid,
    maxProfitDollars: size * 100 - paid,
    passes: true,
    trade: {
      feeOpen: FEE,
      cost,
      maxProfit,
      profitPerDollar: Math.round((maxProfit / cost) * 100) / 100,
      breakeven: 105 + cost / 100,
      move: (105 + cost / 100) / 103 - 1,
      probPast: 0.28,
    },
    ...over,
  };
}
const gross = (w: DebitSpreadWidth): DebitSpreadWidth => ({ ...w, trade: null });

function row(over: Partial<DebitSpreadRow> = {}): DebitSpreadRow {
  return {
    symbol: "AAA",
    type: "Stock",
    spread: "call",
    setups: ["breakout"],
    signals: [{ setup: "breakout", date: "2026-12-24", ago: 2 }],
    conflict: false,
    spot: 103,
    expiry: "2027-02-05",
    dte: 37,
    window: "30-45",
    ivRank: 12.4,
    ivRankSource: "dolt",
    ivRankDate: "2026-12-28",
    ivIndex: 0.21,
    hv30: 0.18,
    long: { strike: 105, delta: 0.45, bid: 3, ask: 3.1 },
    widths: [width(5, 200), width(10, 300), width(15, 420)],
    earnings: "clear",
    earningsDate: "2027-02-20",
    earningsEstimated: false,
    exDividend: "after",
    exDividendDate: "2027-03-01",
    leveraged: null,
    fair: null,
    ...over,
  };
}
const put = (over: Partial<DebitSpreadRow> = {}) =>
  row({
    symbol: "PUT",
    spread: "put",
    spot: 103,
    signals: [{ setup: "trend-short", date: "2026-12-28", ago: 0 }],
    long: { strike: 100, delta: -0.45, bid: 3, ask: 3.1 },
    widths: [width(5, 200, { short: { strike: 95, delta: -0.3, bid: 1, ask: 1.1 } })],
    exDividend: null,
    exDividendDate: null,
    ...over,
  });
const big = (over: Partial<DebitSpreadRow> = {}) => row({ symbol: "BIG", widths: [width(20, 900), width(30, 1300)], ...over });

const ACCT: DebitSpreadAccount = { name: "****1234", capPct: 0.03, availableBp: 5000, dollars: 350 };

function base(rows: DebitSpreadRow[], over: Partial<DebitSpreadPayload> = {}): DebitSpreadPayload {
  return {
    day: "2026-12-29",
    days: ["2026-12-29", "2026-12-28"],
    builtAt: "b",
    chainTakenAt: "2026-12-29T19:45:00Z",
    chainComplete: true,
    chainProblem: null,
    names: 100,
    dropped: { "no fresh setup entry": 84, "IV rank 20 or over": 7, "a reason added later": 3 },
    built: true,
    account: ACCT,
    lastFit: null,
    rule: { recentSessions: 5, ivRankMax: 20, longDelta: 0.45, shortDelta: 0.25, minReward: 1, tested: "failed" },
    rows,
    ...over,
  };
}

let payload: DebitSpreadPayload | undefined;
let failed = false;
vi.mock("../src/lib/api", async (importOriginal) => ({
  ...(await importOriginal<typeof import("../src/lib/api")>()),
  useDebitSpreadList: () => ({ data: payload, isLoading: payload === undefined && !failed, isError: failed }),
}));

const { DebitHead, DebitSpreadTab, debitHelp } = await import("../src/pages/Screeners/DebitSpreadTab");
const { DEBIT_SORTS, applyFilters, costOf, lead, madeOf } = await import("../src/pages/Screeners/debitRows");

const at = (el: React.ReactNode, query = "") =>
  renderToString(<MemoryRouter initialEntries={[`/screeners/debit-spreads${query}`]}>{el}</MemoryRouter>).replace(/<!-- -->/g, "");
const plain = (html: string) =>
  html
    .replace(/<svg.*?<\/svg>/gs, "")
    .replace(/<[^>]+>/g, " ")
    .replace(/&#x27;/g, "'")
    .replace(/&amp;/g, "&")
    .replace(/\s+/g, " ");
const html = (p: DebitSpreadPayload | undefined, query = "") => ((payload = p), at(<DebitSpreadTab />, query));
const text = (p: DebitSpreadPayload | undefined, query = "") => plain(html(p, query));

describe("the width a spread is read by", () => {
  const led = (r: DebitSpreadRow, dollars: number | null) => {
    const l = lead(r, dollars);
    return [l.width.width, l.sizing];
  };

  it("is the widest whose cost after its fee is within the amount, equal to it included", () => {
    expect(led(row(), 422.24)).toEqual([15, "fits"]);
    expect(led(row(), 422.23)).toEqual([10, "fits"]);
    // $300 before the fee is $302.24 after it: a $300 limit does not take it.
    expect(led(row(), 300)).toEqual([5, "fits"]);
  });

  it("is the narrowest, marked, when none fits or the amount is unknown", () => {
    expect(led(row(), 202.23)).toEqual([5, "too-big"]);
    expect(led(row(), 0)).toEqual([5, "too-big"]);
    expect(led(row(), null)).toEqual([5, "not-sized"]);
  });

  it("never is one that fails the leg bars while another trades; a list from before the bars has none to fail", () => {
    const thin = row({ widths: [width(5, 200, { passes: false }), width(10, 300), width(15, 320, { passes: false })] });
    expect(led(thin, 350)).toEqual([10, "fits"]);
    expect(led(thin, 250)).toEqual([10, "too-big"]);
    expect(led(row({ widths: [width(5, 200, { passes: null })] }), 350)).toEqual([5, "fits"]);
    expect(led(row({ widths: [width(5, 200, { passes: false })] }), 350)).toEqual([5, "fits"]);
  });

  it("reads the figures before the fee on an older list", () => {
    expect([costOf(width(5, 200)), madeOf(width(5, 200))]).toEqual([202.24, 297.76]);
    expect([costOf(gross(width(5, 200))), madeOf(gross(width(5, 200)))]).toEqual([200, 300]);
  });
});

describe("the filters", () => {
  const F = { dollars: 350 as number | null, allSizes: false, allEarnings: false, hideLeveraged: false, q: "" };
  const split = (rows: DebitSpreadRow[], f: Partial<typeof F> = {}) => {
    const { shown, hidden } = applyFilters(rows, { ...F, ...f });
    return [shown.map((s) => s.row.symbol), hidden.map((s) => `${s.row.symbol}:${s.by}`)];
  };

  it("counts each hidden spread once, under the first reason", () => {
    const rows = [
      row(),
      big({ earnings: "in-trade" }),
      row({ symbol: "ERN", earnings: "in-trade", leveraged: "inverse" }),
      row({ symbol: "LEV", leveraged: "leveraged" }),
    ];
    expect(split(rows)).toEqual([
      ["AAA", "LEV"],
      ["BIG:cost", "ERN:earnings"],
    ]);
    expect(split(rows, { hideLeveraged: true, q: "AA" })).toEqual([["AAA"], ["BIG:cost", "ERN:earnings", "LEV:leveraged"]]);
    expect(split(rows, { allSizes: true, allEarnings: true })[0]).toEqual(["AAA", "BIG", "ERN", "LEV"]);
    expect(split(rows, { q: "LEV" })[1]).toContain("AAA:search");
  });

  it("keeps a name with no date posted, and hides nothing for cost with no amount known", () => {
    expect(split([row({ earnings: "unknown" }), row({ symbol: "F", earnings: "none" })])[0]).toEqual(["AAA", "F"]);
    expect(split([big()], { dollars: null })[0]).toEqual(["BIG"]);
  });

  it("sorts by name, cost or expiry, never by what a spread can make", () => {
    expect(DEBIT_SORTS.map((s) => s.id)).toEqual(["symbol", "cost", "expiry"]);
    const { shown } = applyFilters([row({ symbol: "B" }), row({ symbol: "A", widths: [width(5, 250)] })], F);
    const order = (id: string) =>
      sortRows(
        shown,
        DEBIT_SORTS.find((s) => s.id === id),
        false,
      ).map((s) => s.row.symbol);
    expect(order("symbol")).toEqual(["A", "B"]);
    expect(order("cost")).toEqual(["A", "B"]);
  });
});

describe("a day with spreads that fit", () => {
  it("counts them against the account's own limit, and gives each after its fee", () => {
    const t = text(base([row(), put(), big(), row({ symbol: "ERN", earnings: "in-trade" })]));
    expect(t).toContain("2 of 4 spreads fit each costs $350 or less, and that is all it can lose");
    expect(t).toContain("up to $350 per spread");
    expect(t).toContain("Costs more than $350 1");
    expect(t).toContain("Earnings before expiry 1");
    expect(t).toContain("Spreads that fit");
    expect(t).toMatch(/AAA 103\.00 105\/115C breakout, 2 sessions ago 12 -\$302\.24 \+\$697\.76/);
    expect(t).not.toContain("last day one fit");
  });

  it("names the account's limit to the cent and masks the account", () => {
    const h = html(base([row()], { account: { ...ACCT, dollars: 344.66 } }));
    expect(plain(h)).toContain("up to $344.66 per spread");
    expect(h).toContain("3% of the value of account ****1234, and never more than its free buying power.");
  });

  it("leads the picked one with its cost, and its money adds up", () => {
    const t = text(base([row()]));
    expect(t).toContain("AAA 105/115 call spread");
    expect(t).toContain("-$302.24 what it costs and the most it can lose, if it ends below 105");
    expect(t).toContain("+$697.76 if it ends above 115 the option’s price puts it there about 1 time in 4");
    expect(t).toMatch(/Entry, 1 call spread at 3\.00 db -\$300\.00 Opening fees, estimated -\$2\.24 Most it can lose -\$302\.24/);
    expect(t).toContain("Most it can make +$697.76");
    expect(t).toContain("Breaks even at 108.02");
    expect(t).toContain("The share must rise 4.9% by Feb 5");
    expect(t).toContain("Buy 1 AAA Feb 5 105/115 call spread to open");
    expect(t).toContain("loses if it stays put");
  });

  it("turns every word over for a put spread", () => {
    const t = text(base([put()]));
    expect(t).toContain("if it ends above 100");
    expect(t).toContain("if it ends below 95");
    expect(t).toContain("The share must fall");
    expect(t).not.toContain("Ex-dividend");
  });

  it("draws the line from the loss at the strike bought to the profit at the strike sold", () => {
    expect(html(base([row()]))).toContain("At expiry: +$698 at 115 or above, zero at 108.02, -$302 at 105 or below");
    expect(html(base([put()]))).toContain("At expiry: +$298 at 95 or below");
    // A call spread's line runs up from the left, flat to the strike bought; a put spread's from the right.
    const line = (r: DebitSpreadRow) =>
      /<polyline[^>]*points="([^"]+)"/
        .exec(html(base([r])))![1]!
        .split(" ")
        .map((xy) => xy.split(",").map(Number) as [number, number]);
    for (const [r, from, to] of [
      [row(), 0, 100],
      [put(), 100, 0],
    ] as const) {
      const [a, bought, sold, z] = line(r);
      expect([a![0], z![0]]).toEqual([from, to]);
      expect(a![1]).toBe(bought![1]);
      expect(sold![1]).toBe(z![1]);
      expect(Math.sign(sold![0] - bought![0])).toBe(Math.sign(to - from));
      expect(sold![1]).toBeLessThan(bought![1]);
    }
  });

  it("lists every width with its chips, and redraws on the one picked, only on the spread it was picked on", () => {
    const r = row({ widths: [width(5, 200, { passes: false }), width(10, 300), width(15, 420)] });
    const t = text(base([r]));
    expect(t).toMatch(/\$5 110C -\$202\.24 \+\$297\.76 \$1\.47 thin/);
    expect(t).toMatch(/\$10 115C -\$302\.24 \+\$697\.76 \$2\.31 widest fit/);
    expect(t).toMatch(/\$15 120C -\$422\.24 \+\$1,077\.76 \$2\.55 over budget/);
    expect(text(base([r]), "?pick=AAA-call&width=120")).toContain("Buy 1 AAA Feb 5 105/120 call spread");
    expect(html(base([r]), "?pick=GONE-call&width=120")).toContain("AAA 105/115 call spread");
    expect(text(base([r]), "?pick=GONE-call&width=120")).not.toContain("Buy 1 AAA Feb 5 105/120");
  });

  it("says why it is listed: the rank with its own date, the setup, and the two volatilities", () => {
    const h = html(base([row()]));
    expect(plain(h)).toContain("IV rank, Dec 28 12 where its volatility sits in the past year 20, the rule needs less");
    expect(plain(h)).toContain(
      "Setup: breakout, 2 sessions ago. The options price in 21% per year; over the last 30 days the share moved at 18%",
    );
    expect(h).toContain("IV rank 12 of 100, the rule needs under 20");
    expect(text(base([row({ hv30: null })]))).toContain("the share moved at n/r");
  });

  it("marks both sides of a name as two rows and picks each on its own", () => {
    const two = base([row({ conflict: true }), put({ symbol: "AAA", conflict: true })]);
    expect(text(two).match(/setups both ways/g)).toHaveLength(2);
    expect(text(two, "?pick=AAA-put")).toContain("Buy 1 AAA Feb 5 100/95 put spread");
  });

  it("chips what a row needs said", () => {
    const t = text(base([row({ earnings: "unknown", exDividend: "in-trade", exDividendDate: "2027-01-20", leveraged: "leveraged" })]));
    for (const c of ["earnings date?", "ex-dividend Jan 20", "leveraged fund"]) expect(t).toContain(c);
  });
});

describe("turned off, unsized and older lists", () => {
  it("marks a spread back from a switch, and stops saying they fit", () => {
    const t = text(base([row(), big()]), "?size=all");
    expect(t).toContain("2 of 2 spreads shown one contract each");
    expect(t).toContain("Spreads that are left");
    expect(t).toContain("over budget");
    expect(t).toContain("1 shown");
  });

  it("with no amount says so, hides nothing for cost and never says one fits", () => {
    for (const account of [null, { ...ACCT, dollars: null }]) {
      const t = text(base([big()], { account }));
      expect(t.match(/not sized/g)!.length).toBeGreaterThan(1);
      expect(t).toContain("1 of 1 spreads shown");
      expect(t).not.toContain("Costs more than");
      expect(t).not.toMatch(/widest fit|over budget|\d spreads fit|Spreads that fit/);
    }
  });

  it("never says none fits an amount it does not have", () => {
    const t = text(base([], { account: null }));
    expect(t).toContain("0 of 0 spreads shown nothing was listed");
    expect(t).not.toContain("at most on one");
  });

  it("says fit only of what was checked, and of all that were", () => {
    const fit = (p: DebitSpreadPayload, query = "") => /\d spreads fit|Spreads that fit|widest fit/.test(text(p, query));
    const five = base([row(), row({ symbol: "BBB" }), row({ symbol: "LEV", leveraged: "inverse" })]);
    expect(fit(five)).toBe(true);
    expect(text(five, "?q=bbb")).toContain("1 of 3 spreads shown one contract each");
    expect(text(five, "?q=zzz")).toContain("0 of 3 spreads shown the filters beside this hide every one");
    expect(text(five, "?leveraged=hide")).toContain("2 of 3 spreads shown");
    expect(text(base([row({ earnings: "in-trade" })]), "?earnings=all")).toContain("1 of 1 spreads shown");
    expect(fit(base([row({ earnings: "in-trade" })]), "?earnings=all")).toBe(false);
    // $349 before the fee is over $350 with it, and a list from before the fee cannot say which.
    expect(fit(base([row({ widths: [gross(width(10, 349)), gross(width(15, 420))] })]))).toBe(false);
  });

  it("does not say a fee was counted on a list built before they were", () => {
    const old = base([row({ widths: [gross(width(10, 300))] }), big({ widths: [gross(width(20, 900))] })]);
    for (const p of [old, base([row(), big()])]) {
      const counted = p !== old;
      const words = html(p) + plain(at(debitHelp(p).body));
      expect(words.includes("with its opening fee.")).toBe(counted);
      expect(words.includes("after the opening fee")).toBe(counted);
    }
  });

  it("before fees says so and draws no graph", () => {
    const h = html(base([row({ widths: [gross(width(5, 200)), gross(width(10, 300))] })]));
    expect(plain(h)).toContain("before fees");
    expect(plain(h)).toContain("-$300.00");
    expect(h).not.toContain("pk-pay");
    expect(plain(h)).not.toContain("Opening fees");
    expect(plain(h)).not.toContain("Per $1");
  });

  it("says a shared later monthly once, and marks the one row on it when it is not shared", () => {
    const n = (p: DebitSpreadPayload) => (html(p).match(/>later monthly</g) ?? []).length;
    expect(n(base([row({ window: "28-63" }), put({ window: "28-63" })]))).toBe(1);
    expect(n(base([row({ window: "28-63" }), put()]))).toBe(1);
    expect(n(base([row(), put({ window: null })]))).toBe(0);
  });
});

describe("a day when none fits", () => {
  const quiet = base([row({ symbol: "ERN", earnings: "in-trade", earningsDate: "2027-01-28" }), big()], { lastFit: "2026-12-28" });

  it("names every hidden spread, its cost and why, in name order, and the last day one fit", () => {
    const t = text(quiet);
    expect(t).toContain("0 of 2 spreads fit the account spends $350 at most on one");
    expect(t).toContain("What was hidden, and why?");
    expect(t).toMatch(/BIG 105\/125C costs more than the limit -\$902\.24.*ERN 105\/115C reports Jan 28 -\$302\.24/);
    expect(t).toContain("$350, the most for one");
    expect(t).toContain("Show all 2 anyway");
    expect(t).toContain("Go to Mon, Dec 28, the last day one fit");
    expect(text({ ...quiet, days: ["2026-12-30", "2026-12-29"] })).toContain("the last day before this that one fit");
    expect(text(base([row({ leveraged: "inverse" })]), "?leveraged=hide")).toContain("105/115C inverse fund");
  });

  it("does not send the reader to another day while this one shows something", () => {
    expect(text(quiet, "?size=all")).not.toContain("last day one fit");
  });

  it("names only those a search matches", () => {
    const t = text(quiet, "?q=big");
    expect(t).toContain("BIG 105/125C");
    expect(t).not.toContain("ERN 105");
    expect(text(quiet, "?q=zzz")).toContain("No spread on “ZZZ”");
    const call = text(base([row(), put()]), "?side=put&q=aaa");
    expect(call).toContain("No put spread on “AAA” No put spread on this day’s list matches the search.");
  });

  it("says a half day, an empty list, and a side with none", () => {
    expect(text(base([], { dropped: { "half-day session": 100 } }))).toContain("No list on a half day");
    expect(text(base([]))).toContain("No spread on this day’s list");
    expect(text(base([row()]), "?side=put")).toContain("No put spread on this day’s list");
  });
});

describe("the page around them", () => {
  it("keeps the amber flag and says both studies failed", () => {
    payload = base([row()]);
    const head = plain(at(<DebitHead />));
    expect(head).toContain("no tested edge");
    const words = plain(at(debitHelp(payload).body));
    expect(words).toContain("all three failed");
    expect(words).toContain("$350 that day");
    expect(slides.find((s) => s.id === "debit-spreads")?.head).toBeDefined();
  });

  it("says nothing about assignment fees", () => {
    const all = text(base([row({ exDividend: "in-trade" }), put()])) + plain(at(debitHelp(payload).body));
    expect(all).not.toMatch(/assignment fee/i);
  });

  it("gives each drop its words, and one it does not know as written", () => {
    const t = text(base([row()]));
    expect(t).toContain("No new setup 84");
    expect(t).toContain("Options not cheap 7");
    expect(t).toContain("a reason added later 3");
    expect(t).toContain("1 of 100 names listed");
  });

  it("waits, says it could not read, and says a day from before the list", () => {
    expect(html(undefined)).toContain("wait");
    failed = true;
    expect(text(undefined)).toContain("The list could not be read");
    failed = false;
    expect(text(base([], { built: false }))).toContain("No debit-spread list for this day");
    expect(text(base([], { day: null }))).toContain("No list built yet");
  });
});

describe("the exit plan on the card", () => {
  it("is the picked width's, and the order carries it", () => {
    const planned = width(5, 200, { exitPlan: exitPlan({ kind: "debit" }) });
    const t = text(base([row({ widths: [planned] })], { planAccount: { name: null, netLiq: 10000 } }));
    expect(t).toContain("Take the gain buy back at 0.78");
    expect(t).toContain(`risks ${(costOf(planned) / 100).toFixed(1)}% of account`);
    expect(t).toContain("exit at 0.78 or 3.12, out by Jan 29");
  });

  it("says so where the day has none", () => {
    expect(text(base([row()]))).toContain("No plan saved for this trade");
  });
});

describe("a list refreshed during the day", () => {
  it("names no amount for the account, hides nothing for cost and says when that is checked", () => {
    const t = text(base([row(), big()], { ...REFRESHED, account: null }));
    expect(t).toContain("2 of 2 spreads shown checked against your account after 3:10 PM");
    expect(t).toContain("today so far Refreshed through the day");
    expect(t).toContain("What fits your account is checked then. Until then each name shows its narrowest spread.");
    expect(t).not.toMatch(/not sized|per spread|Costs more than/);
    // A recorded day with no reading of the account still says so.
    expect(text(base([row()], { account: null }))).toContain("not sized");
    expect(text(base([row()], { ...LATE, account: null }))).toContain("refresh is late Two refreshes brought nothing");
  });
});
