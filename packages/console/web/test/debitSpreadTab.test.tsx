import { describe, it, expect, vi } from "vitest";
import { renderToString } from "react-dom/server";
import { MemoryRouter } from "react-router-dom";
import type { DebitSpreadAccount, DebitSpreadPayload, DebitSpreadRow, DebitSpreadWidth } from "@console/shared";

/**
 * The debit-spread list on the page: which width a card leads with, the size and earnings filters, the
 * chips, and the sorts it offers. The rows and the budget are the builder's and manage's.
 */

function width(size: number, maxLoss: number, over: Partial<DebitSpreadWidth> = {}): DebitSpreadWidth {
  return {
    short: { strike: 105 + size, delta: 0.3, bid: 1, ask: 1.1 },
    width: size,
    debit: maxLoss / 100,
    debitMid: maxLoss / 100 - 0.01,
    debitNatural: maxLoss / 100 + 0.01,
    rewardRisk: (size * 100 - maxLoss) / maxLoss,
    breakeven: 105 + maxLoss / 100,
    maxLoss,
    maxProfitDollars: size * 100 - maxLoss,
    passes: true,
    ...over,
  };
}

function row(over: Partial<DebitSpreadRow> = {}): DebitSpreadRow {
  return {
    symbol: "AAA",
    type: "Stock",
    spread: "call",
    setups: ["breakout"],
    conflict: false,
    spot: 103,
    expiry: "2027-02-05",
    dte: 37,
    window: "30-45",
    ivRank: 12,
    ivRankSource: "dolt",
    ivRankDate: "2026-12-28",
    ivIndex: 0.21,
    hv30: 0.18,
    long: { strike: 105, delta: 0.45, bid: 3, ask: 3.1 },
    widths: [width(5, 200), width(10, 300), width(15, 420)],
    earnings: "clear",
    earningsDate: null,
    earningsEstimated: null,
    exDividend: null,
    exDividendDate: null,
    leveraged: null,
    fair: null,
    ...over,
  };
}

const ACCT: DebitSpreadAccount = { name: "****1234", capPct: 0.03, availableBp: 5000, dollars: 420 };

function base(rows: DebitSpreadRow[], account: DebitSpreadAccount | null = ACCT): DebitSpreadPayload {
  return {
    day: "2026-12-29",
    days: ["2026-12-29"],
    builtAt: "b",
    chainTakenAt: "2026-12-29T19:45:00Z",
    chainComplete: true,
    chainProblem: null,
    names: 100,
    dropped: {},
    built: true,
    account,
    rule: { recentSessions: 5, ivRankMax: 20, longDelta: 0.45, shortDelta: 0.25, minReward: 1, tested: "item 172" },
    rows,
  };
}

let payload: DebitSpreadPayload;
vi.mock("../src/lib/api", async (importOriginal) => ({
  ...(await importOriginal<typeof import("../src/lib/api")>()),
  useDebitSpreadList: () => ({ data: payload, isLoading: false, isError: false }),
}));

const { DebitSpreadTab, WidthsBody, applyFilters, debitSorts, lead, spreadModel } = await import("../src/pages/Screeners/DebitSpreadTab");

const page = (el: React.ReactNode, url = "/screeners/debit-spreads") =>
  renderToString(<MemoryRouter initialEntries={[url]}>{el}</MemoryRouter>).replace(/<!-- -->/g, "");
const render = (query = "") => page(<DebitSpreadTab />, `/screeners/debit-spreads${query}`);

const F = { dollars: 420, allSizes: false, earnings: "any" as const, side: "both" as const, q: "" };
const led = (r: DebitSpreadRow, dollars: number | null) => {
  const l = lead(r, dollars);
  return l === null ? null : [l.width.width, l.sizing];
};

describe("the width a card leads with", () => {
  it("is the widest within the budget, and a max loss equal to it fits", () => {
    expect(led(row(), 420)).toEqual([15, "fits"]);
    expect(led(row(), 419.99)).toEqual([10, "fits"]);
    expect(led(row(), 200)).toEqual([5, "fits"]);
  });

  it("is the narrowest, marked too big, when none fits", () => {
    expect(led(row(), 199.99)).toEqual([5, "too-big"]);
    expect(led(row(), 0)).toEqual([5, "too-big"]);
  });

  it("is the narrowest, never a fit, when the amount is unknown", () => {
    expect(led(row(), null)).toEqual([5, "not-sized"]);
  });

  it("never is one that fails the leg bars", () => {
    const thin = row({ widths: [width(5, 200, { passes: false }), width(10, 300), width(15, 400, { passes: false })] });
    expect(led(thin, 420)).toEqual([10, "fits"]);
    expect(led(thin, 250)).toEqual([10, "too-big"]);
    expect(led(row({ widths: [width(5, 200, { passes: false })] }), 420)).toBeNull();
  });
});

describe("the filters", () => {
  const names = (rows: DebitSpreadRow[], f: Partial<Parameters<typeof applyFilters>[1]>) =>
    applyFilters(rows, { ...F, ...f }).shown.map((r) => r.symbol);

  it("hides what is too big by default and counts it, and never hides a row for want of an amount", () => {
    const big = row({ symbol: "BIG", widths: [width(20, 900)] });
    expect(names([row(), big], {})).toEqual(["AAA"]);
    expect(applyFilters([row(), big], F).hidden.tooBig).toBe(1);
    expect(names([row(), big], { allSizes: true })).toEqual(["AAA", "BIG"]);
    expect(names([row(), big], { dollars: null })).toEqual(["AAA", "BIG"]);
  });

  it("splits by earnings in the cycle, an unknown date shown under without and any", () => {
    const rows = (["in-trade", "clear", "unknown", "none"] as const).map((e) => row({ symbol: e, earnings: e }));
    expect(names(rows, { earnings: "without" })).toEqual(["clear", "unknown", "none"]);
    expect(names(rows, { earnings: "with" })).toEqual(["in-trade"]);
    expect(names(rows, { earnings: "any" })).toEqual(["in-trade", "clear", "unknown", "none"]);
    expect(applyFilters(rows, { ...F, earnings: "with" }).hidden.earnings).toBe(3);
  });

  it("counts a row hidden twice over once", () => {
    const both = row({ earnings: "in-trade", widths: [width(20, 900)] });
    expect(applyFilters([both], { ...F, earnings: "without" }).hidden).toEqual({ side: 0, tooBig: 1, earnings: 0, unmatched: 0 });
  });
});

describe("the page", () => {
  it("flags no tested edge, draws no caption line, and names the account it is sized to", () => {
    payload = base([row()]);
    const html = render();
    expect(html).toContain(">no tested edge<");
    expect(html).not.toContain("pf-caption");
    expect(html).toContain("sized to ****1234 · $420");
    expect(html).toContain("buy 105/120C");
    expect(html).toContain("max profit $1,080");
  });

  it("hides earnings in the cycle by default and chips it when shown", () => {
    payload = base([row({ symbol: "ERN", earnings: "in-trade", earningsDate: "2027-01-28" }), row({ symbol: "UNK", earnings: "unknown" })]);
    const html = render();
    expect(html).toContain("hidden: 1 earnings");
    expect(html).toContain(">earnings unknown<");
    expect(html).not.toContain(">earnings<");
    expect(render("?earnings=any")).toContain(">earnings<");
  });

  it("marks a too-big row when sizes are shown, and an unsized one as not sized", () => {
    payload = base([row({ widths: [width(20, 900)] })]);
    expect(render()).toContain("hidden: 1 too big");
    expect(render("?size=all")).toContain(">too big<");
    payload = base([row()], null);
    const html = render();
    expect(html).toContain(">not sized<");
    expect(html).toContain("buy 105/110C");
  });

  it("chips a conflict, an ex-dividend date and a daily-reset fund", () => {
    payload = base([row({ conflict: true, exDividend: "in-trade", exDividendDate: "2027-01-20", leveraged: "leveraged" })]);
    const html = render();
    for (const c of ["conflict", "ex-div", "leveraged"]) expect(html).toContain(`>${c}<`);
  });

  it("says the fallback window once when every row shares it", () => {
    const n = (html: string) => (html.match(/>28-63</g) ?? []).length;
    payload = base([row({ symbol: "AAA", window: "28-63" }), row({ symbol: "BBB", window: "28-63" })]);
    expect(n(render())).toBe(1);
    payload = base([row({ symbol: "AAA", window: "28-63" }), row({ symbol: "BBB" }), row({ symbol: "CCC", window: "28-63" })]);
    expect(n(render())).toBe(2);
  });

  it("says why there is no row: a half day, a list from before it existed, or the drops", () => {
    payload = { ...base([]), dropped: { "half-day session": 100 } };
    expect(render()).toContain(">half day<");
    payload = { ...base([]), built: false };
    expect(render()).toContain("it was built before the list existed");
    payload = { ...base([]), dropped: { "no fresh setup entry": 84 } };
    expect(render()).toContain("No row this session: 84 no fresh setup entry.");
  });

  it("lists every width in the lightbox, marking the shown, the too big and the thin", () => {
    const r = row({ widths: [width(5, 200, { passes: false }), width(10, 300), width(15, 500)] });
    const html = page(<WidthsBody r={r} account={ACCT} />);
    expect(html.match(/<tr>/g)).toHaveLength(4);
    for (const c of ["thin", "shown", "too big"]) expect(html).toContain(`>${c}<`);
  });

  it("never sorts by reward or max profit", () => {
    expect(debitSorts(420).map((s) => s.id)).toEqual(["symbol", "max-loss", "expiry"]);
  });

  it("a debit on a quarter cent shows all of it, so it agrees with the max loss beside it", () => {
    const shown = (debit: number) => spreadModel(row({ widths: [width(5, debit * 100)] }), ACCT, null)!.open!.price;
    expect([1.1325, 1.135, 1.13, 2].map(shown)).toEqual(["1.1325 db", "1.135 db", "1.13 db", "2.00 db"]);
  });
});
