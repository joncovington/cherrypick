import { describe, it, expect, vi } from "vitest";
import { renderToString } from "react-dom/server";
import { MemoryRouter } from "react-router-dom";
import type { ValuationBridge, ValuationHistoryYear, ValuationModel, ValuationPayload, ValuationRow } from "@console/shared";
import { slides } from "../src/lightbox/manifests/ScreenersLightbox";
import { writePref } from "../src/lib/prefs";
import { ValueInputs } from "../src/pages/Screeners/ValueInputs";
import { addUp, big, fiscalYear, groupOf, grouped, noEstimate, pair, rowNotes } from "../src/pages/Screeners/valueRows";

/**
 * The fair-value tab: each name in one group by the builder's reach, never ordered by how cheap it looks, the
 * standing no-edge chip, and a picked name whose figures add up. The page decides nothing.
 */

const year = (end: string, revenue: number, ebitMargin: number | null): ValuationHistoryYear => ({
  end, revenue, ebitMargin, daPct: 0.05, capexPct: 0.04, wcPct: 0.02, taxRate: 0.2,
}); // prettier-ignore
/** Margins 18, 21, 24 (the best), 22, 23; growth 15, 20 (the best), 10, 12. */
const HISTORY = [
  year("2022-01-01", 1e9, 0.18),
  year("2022-12-31", 1.15e9, 0.21),
  year("2023-12-30", 1.38e9, 0.24),
  year("2024-12-28", 1.518e9, 0.22),
  year("2025-12-31", 1.70016e9, 0.23),
];
const MODEL: ValuationModel = {
  capital: {
    rf: 0.0499,
    rfSource: "10-year Treasury 2026-10-27",
    erp: 0.042,
    erpMonth: "2026-10-01",
    betaRaw: 0.24,
    beta: 0.49,
    ke: 0.0706,
    coverage: 7.9,
    rating: "Aa2/AA",
    spread: 0.0055,
    ratingsAsOf: "January 2026",
    kdPreTax: 0.0554,
    kdAfterTax: 0.0415,
    marginalTax: 0.25,
    equityWeight: 0.742,
    debtWeight: 0.258,
    wacc: 0.0631,
  },
  drivers: { ebitMargin: 0.2, daPct: 0.14, capexPct: 0.027, wcPct: 0.009, wcIsLevel: true, taxRate: 0.156, historyYears: 5 },
  terminal: { fcf: 2.94e9, value: 7.71e10, reinvestmentRate: 0.396, roic: 0.0631 },
  consensus: {
    snapshot: "2026-10-25",
    years: [{ periodEnd: "2026-12-31", revenue: 4.99e10, analysts: 9, high: 5.01e10, low: 4.91e10 }],
  },
  history: [{ end: "2025-12-31", revenue: 4.82e10, ebitMargin: 0.233, daPct: 0.086, capexPct: 0.027, wcPct: -0.024, taxRate: 0.244 }],
  grid: [],
  data: {
    fiscalYearEnd: "2025-12-31",
    filed: "2026-02-11",
    latestPeriod: "2026-06-30",
    latestFiled: "2026-07-30",
    sic: "2834",
    sicDescription: "Pharmaceutical Preparations",
    source: "SEC filings",
  },
  sources: {
    revenue: "Revenues",
    interest: "InterestExpenseNonoperating",
    capex: "Dolt (not stated in the filing)",
    ebit: "derived: pretax + interest",
  },
  disagree: { interest: [1.89e9, 0] },
  impliedWacc: 0.081,
};

function row(over: Partial<ValuationRow>): ValuationRow {
  return {
    symbol: "AAA",
    type: "Stock",
    sector: "Technology",
    state: "valued",
    reason: null,
    spot: 120,
    spotDate: "2026-10-27",
    fiscalYearEnd: "2025-12-31",
    fairValue: 100,
    low: 88,
    high: 115,
    gap: 0.2,
    wacc: 0.09,
    beta: 1.1,
    betaRaw: 1.1,
    betaBroker: null,
    marketCap: 5e9,
    marketCapBroker: null,
    growthY1: 0.08,
    ebitMargin: 0.15,
    terminalShare: 0.68,
    impliedEvEbitda: 12.3,
    impliedMargin: 0.3,
    impliedGrowth: 0.24,
    impliedGrowthEdge: null,
    bestMargin: 0.24,
    bestGrowth: 0.2,
    reach: "beyond history",
    consensusUsed: true,
    terminalGrowth: 0.02,
    forecast: null,
    bridge: null,
    model: { ...MODEL, history: HISTORY },
    flags: [],
    pmcc: false,
    ...over,
  };
}

const RULE: ValuationPayload["rule"] = {
  forecastYears: 5,
  terminalGrowth: 0.02,
  riskFree: 0.04,
  riskFreeSource: "treasury 2026-10-26",
  equityPremium: 0.05,
  beta: "OLS",
  edge: "none measured",
};

const fund = (over: Partial<ValuationRow> = {}) =>
  row({
    symbol: "FND", type: "Exchange Traded Fund", sector: null, state: "not-applicable", reason: "fund", spot: null, spotDate: null,
    fairValue: null, low: null, high: null, gap: null, impliedMargin: null, impliedGrowth: null, bestMargin: null, bestGrowth: null,
    reach: null, model: null, ...over,
  }); // prettier-ignore
const under = (over: Partial<ValuationRow> = {}) =>
  row({ symbol: "UND", spot: 80, reach: "below value", impliedMargin: 0.12, impliedGrowth: -0.04, ...over });
const done = (over: Partial<ValuationRow> = {}) =>
  row({ symbol: "DON", reach: "within history", impliedMargin: 0.22, impliedGrowth: 0.15, ...over });

const BRIDGE: ValuationBridge = {
  pvForecast: 14.84e9, pvTerminal: 15.64e9, ev: 30.48e9, cash: 3.44e9, debt: 1.64e9, equity: 32.28e9, shares: 240e6,
  financeLease: 0, preferred: 0, nci: 0, basicShares: 240e6, rsu: 0, optionShares: 0,
}; // prettier-ignore

let payload: ValuationPayload | undefined;
let failed = false;
vi.mock("../src/lib/api", async (importOriginal) => ({
  ...(await importOriginal<typeof import("../src/lib/api")>()),
  useValuation: () => ({ data: payload, isLoading: payload === undefined && !failed, isError: failed }),
}));
const { ValuationHead, ValuationTab, valueHelp } = await import("../src/pages/Screeners/ValuationTab");

const at = (el: React.ReactNode, query = "") =>
  renderToString(<MemoryRouter initialEntries={[`/screeners/valuation${query}`]}>{el}</MemoryRouter>).replace(/<!-- -->/g, "");
const plain = (html: string) =>
  html.replace(/<svg.*?<\/svg>/gs, "").replace(/<[^>]+>/g, " ").replace(/&#x27;/g, "'").replace(/&amp;/g, "&").replace(/\s+/g, " "); // prettier-ignore
function base(rows: ValuationRow[], over: Partial<ValuationPayload> = {}): ValuationPayload {
  return {
    day: "2026-10-28", days: ["2026-10-28", "2026-10-27"], builtAt: "b", universe: "public list", names: rows.length,
    states: {}, rule: RULE, rows, ...over,
  }; // prettier-ignore
}
const html = (rows: ValuationRow[], query = "") => ((payload = base(rows)), at(<ValuationTab />, query));
const text = (rows: ValuationRow[], query = "") => plain(html(rows, query));
/** The names listed, in order. */
const listed = (h: string) => [...h.matchAll(/<button type="button" class="pk-row(?: is-none)?"[^>]*><b>([^<]+)</g)].map((m) => m[1]);
/** The switch beside a group, and the count before it. */
const counted = (h: string, name: string) => plain(h).match(new RegExp(`${name} (\\d+) `))?.[1];

describe("the groups", () => {
  it("are the builder's reach, and every name is in exactly one", () => {
    const rows = [under(), done(), row({}), row({ symbol: "UNR", reach: null }), fund()];
    expect(rows.map(groupOf)).toEqual(["under", "done", "beyond", "unread", "none"]);
    // The reach decides, even where the margins alone would say something else.
    expect(groupOf(row({ reach: "within history", impliedMargin: 0.9, bestMargin: 0.1 }))).toBe("done");
    for (const sort of ["least", "most", "symbol"] as const)
      expect(
        grouped(rows, sort)
          .flatMap((g) => g.rows.map((r) => r.symbol))
          .sort(),
      ).toEqual(rows.map((r) => r.symbol).sort());
    const h = html(rows);
    for (const name of ["Under the estimate", "It has done this before", "More than its best of five years", "Not compared", "No estimate"])
      expect(counted(h, name), name).toBe("1");
    expect(plain(h)).toContain("1 of 4 price needs more than the company’s best of five years of the 4 names the model can value");
    // A group that exists only in a broken file is not drawn without one.
    expect(text([row({}), fund()])).not.toContain("Not compared");
  });

  it("open least asked first, and no order follows the gap to the estimate", () => {
    const rows = [
      row({ symbol: "NON", impliedMargin: null, gap: -0.9 }),
      row({ symbol: "MOR", impliedMargin: 0.48, gap: -0.8 }),
      row({ symbol: "LES", impliedMargin: 0.3, gap: 0.9 }),
      done({ symbol: "DHI", impliedMargin: 0.23, gap: -0.5 }),
      done({ symbol: "DLO", impliedMargin: 0.1, gap: 0.5 }),
      under({ gap: -0.1 }),
    ];
    expect(listed(html(rows))).toEqual(["UND", "DLO", "DHI", "LES", "MOR", "NON"]);
    const order = (s: "least" | "most" | "symbol") => grouped(rows, s).flatMap((g) => g.rows.map((r) => r.symbol));
    expect(order("most")).toEqual(["NON", "MOR", "LES", "DHI", "DLO", "UND"]);
    expect(order("symbol")).toEqual(["UND", "DHI", "DLO", "LES", "MOR", "NON"]);
    for (const s of ["least", "most", "symbol"] as const) {
      const flipped = rows.map((r) => ({ ...r, gap: -(r.gap ?? 0) }));
      expect(grouped(flipped, s).flatMap((g) => g.rows.map((r) => r.symbol))).toEqual(order(s));
    }
  });

  it("each have a switch: the count stays, the names go", () => {
    const rows = [under(), done(), row({}), fund()];
    expect(listed(html(rows))).toEqual(["UND", "DON", "AAA"]);
    const h = html(rows, "?hide=beyond,under&none=show");
    expect(listed(h)).toEqual(["DON", "FND"]);
    expect(counted(h, "More than its best of five years")).toBe("1");
    expect(h).toContain('aria-checked="false" aria-label="show: More than its best of five years"');
    expect(h).toContain('aria-checked="true" aria-label="show: No estimate"');
    expect(text(rows, "?hide=beyond,under,done")).toContain("Every name is hidden");
    // The address the old "all" view had.
    expect(listed(html(rows, "?view=all"))).toContain("FND");
  });

  it("fold past six, open for a picked name or a search, and never fold a single name away", () => {
    const many = (n: number) => Array.from({ length: n }, (_, i) => row({ symbol: `N${String(i).padStart(2, "0")}` }));
    expect(listed(html(many(9)))).toHaveLength(6);
    expect(text(many(9))).toContain("Show the other 3");
    expect(listed(html(many(7)))).toHaveLength(7);
    expect(listed(html(many(9), "?more=beyond"))).toHaveLength(9);
    expect(listed(html(many(9), "?pick=N08"))).toHaveLength(9);
    expect(listed(html(many(9), "?q=n0"))).toHaveLength(9);
  });

  it("a search looks in every group, whatever the switches say", () => {
    const rows = [under(), row({}), fund()];
    expect(listed(html(rows, "?q=fn"))).toEqual(["FND"]);
    expect(listed(html(rows, "?q=aaa&hide=beyond"))).toEqual(["AAA"]);
    expect(text(rows, "?q=zzz")).toContain("No name matches “ZZZ”");
  });
});

describe("the PMCC names", () => {
  const rows = [row({ symbol: "MINE", pmcc: true }), fund({ symbol: "MYF", pmcc: true }), under(), fund()];
  it("are their own list, with the ones that have no estimate in it", () => {
    const h = html(rows, "?view=pmcc");
    expect(listed(h)).toEqual(["MINE", "MYF"]);
    expect(plain(h)).toContain("of your 2 PMCC names, the model can value 1");
    expect(plain(h)).toContain("A fund");
    expect(plain(h)).not.toContain("Names with no estimate");
    expect(listed(html(rows, "?view=pmcc&none=hide"))).toEqual(["MINE"]);
  });
  it("are not offered when there are none", () => {
    expect(html(rows)).toContain("PMCC names");
    expect(html([row({})], "?view=pmcc")).not.toContain("PMCC names");
    expect(listed(html([row({})], "?view=pmcc"))).toEqual(["AAA"]);
  });
});

describe("a row", () => {
  it("says what the price needs beside the best year, and when no margin is enough", () => {
    const h = html([row({}), row({ symbol: "NON", impliedMargin: null })]);
    expect(h).toContain('aria-label="AAA: needs a 30% profit margin, best year 24%"');
    expect(h).toContain('aria-label="NON: needs more than any profit margin, best year 24%"');
    expect(h).toContain(">none</b>");
  });
  it("gives two near figures a decimal, so more than its best never reads as equal to it", () => {
    expect(pair(0.244, 0.241)).toEqual({ need: "24.4%", best: "24.1%" });
    expect(pair(0.3, 0.24)).toEqual({ need: "30%", best: "24%" });
    expect(pair(-0.001, null)).toEqual({ need: "0%", best: null });
  });
  it("says growth would do it only when the builder says done and the margin is over its best", () => {
    expect(text([done({ impliedMargin: 0.3 })])).toContain("growth would do it");
    expect(text([done({ impliedMargin: null })])).toContain("growth would do it");
    expect(text([done()])).not.toContain("growth would do it");
    expect(text([row({ impliedMargin: 0.3, impliedGrowth: 0.01 })])).not.toContain("growth would do it");
  });
  it("carries only the notes that could change the answer; the picked name has them all", () => {
    const flags = ["filing_disagrees", "wc_floored", "shares_stale", "negative_base_fcf", "negative_early_fcf", "a_new_one"];
    expect(rowNotes(row({ flags })).map((n) => n.chip)).toEqual(["share count?", "cash short at first"]);
    const t = text([row({ flags })]);
    expect(t).toContain("The estimate uses the filing.");
    expect(t).toContain("Customers and suppliers fund part of the business.");
    expect(t).toContain("A new one.");
    expect(text([row({ flags: ["filing_disagrees"] })])).not.toContain("chip-warn");
  });
});

describe("the picked name", () => {
  const bars = (h: string, name: string) => h.match(new RegExp(`aria-label="${name}: ([^"]+)"`))?.[1];

  it("draws every year against what the price needs, by the year each one covers", () => {
    const h = html([row({})]);
    // The year that ended Jan 1, 2022 is 2021, or two bars would both say 2022.
    expect(bars(h, "Profit margin by year")).toBe("2021 18%, 2022 21%, 2023 24%, 2024 22%, 2025 23%; the price needs 30%");
    expect(bars(h, "Sales growth by year")).toBe("2022 15%, 2023 20%, 2024 10%, 2025 12%; the price needs 24%");
    expect(h.match(/is-best-year/g)).toHaveLength(2);
    expect(fiscalYear("2026-01-31")).toBe(2026);
    expect(plain(h)).toContain("its best year of five was 24%");
  });

  it("puts a loss under the zero line, and draws no line when no margin is enough", () => {
    const history = [year("2023-12-31", 1e9, -0.1), year("2024-12-31", 1e9, null), year("2025-12-31", 1.1e9, 0.1)];
    const h = html([row({ impliedMargin: null, bestMargin: 0.1, bestGrowth: 0.1, model: { ...MODEL, history } })]);
    expect(bars(h, "Profit margin by year")).toBe("2023 -10%, 2024 n/r, 2025 10%");
    expect(h).toContain("has-below");
    expect(h).toContain('style="bottom:0%;height:50%"'); // −10% of a −10 to 10 scale
    expect(h).toContain('style="bottom:50%;height:50%"');
    expect(plain(h)).toContain("None no profit margin is enough its best year of three was 10%");
  });

  it("says over or under when the growth is past what the model looks at", () => {
    expect(text([row({ impliedGrowth: 2, impliedGrowthEdge: "above" })])).toContain("over 200% or sales growth in fiscal 2026");
    expect(text([under({ impliedGrowth: -0.5, impliedGrowthEdge: "below" })])).toContain("under -50% or sales growth in fiscal 2026");
  });

  it("reads as enough, not needed, when the price is under the estimate", () => {
    expect(text([under()])).toContain("12% profit margin is enough");
    expect(text([row({})])).toContain("30% profit margin needed");
  });

  it("names where the growth came from", () => {
    expect(text([row({})])).toContain("8%, from analysts");
    expect(text([row({ consensusUsed: false })])).toContain("8%, from its own past years");
  });

  it("says when its price is older than the list's", () => {
    const rows = [row({ symbol: "OLD", spotDate: "2026-10-20" }), row({ symbol: "ZED" })];
    expect(text(rows, "?pick=OLD")).toContain("price Oct 20");
    expect(text(rows, "?pick=ZED")).not.toContain("price Oct 20");
    expect(text(rows)).toContain("prices Oct 27 close");
  });

  it("gives a name with no estimate its reason, and no price it does not have", () => {
    const h = text([row({}), fund()], "?none=show&pick=FND");
    expect(h).toContain("No estimate: a fund");
    expect(h).toContain("Share price n/r");
    expect(h).not.toContain("Every input and its source");
  });

  it("still opens on a file without the working", () => {
    const t = text([row({ model: null, forecast: null, bridge: null })]);
    expect(t).toContain("This day’s file does not have the yearly figures.");
    expect(t).not.toContain("How the estimate adds up");
  });
});

describe("words that must hold for every name", () => {
  it("never says no margin is enough unless the builder compared it", () => {
    for (const r of [row({ reach: null, impliedMargin: null }), under({ impliedMargin: null })]) {
      const t = text([r]);
      expect(t).not.toContain("no profit margin is enough");
      expect(t).toContain("n/r profit margin needed");
    }
    const order = grouped([under({ symbol: "NUL", impliedMargin: null }), under()], "least").flatMap((g) => g.rows.map((r) => r.symbol));
    expect(order).toEqual(["UND", "NUL"]);
  });
  it("counts the years a newer company really has", () => {
    const t = text([row({ model: { ...MODEL, history: HISTORY.slice(2) } })]);
    expect(t).toContain("its best year of three was 24%");
    expect(t).toContain("15%, its middle year of three");
    expect(t).not.toContain("not in five years");
    expect(text([row({ model: { ...MODEL, history: HISTORY.slice(1) } })])).toContain("the middle of its four years");
  });
  it("calls an ADR an ADR, not a fund", () => {
    const t = text([fund({ type: "Depository Receipt" })], "?none=show");
    expect(t).toContain("No estimate: an ADR");
    expect(t).not.toContain("only holds other investments");
    for (const type of ["Fund", "Exchange Traded Fund", null])
      expect(noEstimate({ reason: "fund", type }).label, String(type)).toBe("Funds");
  });
  it("names the order it is in", () => {
    expect(html([row({})])).toContain("Ordered by what the price needs");
    void writePref("sort.fair-value", { id: "symbol", reversed: false });
    try {
      const h = html([row({})]);
      expect(h).toContain("Each group is in name order");
      expect(h).not.toContain("Ordered by what the price needs");
    } finally {
      void writePref("sort.fair-value", undefined);
    }
  });
  it("keeps the two price labels apart when they are equal", () => {
    const h = html([under({ spot: 100 })]);
    expect(h).toContain("is-est is-left");
    expect(h).toContain('class="is-right"');
  });
  it("has a sentence for a day with nothing valued", () => {
    expect(text([fund()])).toContain("0 names the model can value");
    expect(text([fund()])).not.toContain("0 of 0");
  });
});

describe("how the estimate adds up", () => {
  const amount = (s: string) => Math.round(Number(s.replace(/[$BM,+]/g, "")) * 10);
  const sums = (b: ValuationBridge) => {
    const s = addUp(b);
    expect(s.lines.reduce((a, l) => a + amount(l.value), 0)).toBe(amount(s.equity));
    return s;
  };
  it("shows lines that add to the total, each within one of its last digit", () => {
    const s = sums(BRIDGE);
    expect(s.equity).toBe("$32.3B");
    // Rounded one by one these are 14.8 + 15.6 + 3.4 − 1.6 = 32.2, a tenth short.
    expect(s.lines.map((l) => l.value)).toEqual(["$14.9B", "$15.6B", "+$3.4B", "-$1.6B"]);
  });
  it("counts leases, preferred shares and other owners, which only some companies have", () => {
    const s = sums({ ...BRIDGE, financeLease: 1.26e9, preferred: 0.55e9, nci: 0.31e9, equity: 30.16e9 });
    expect(s.lines.map((l) => l.id)).toEqual(["years", "after", "cash", "debt", "leases", "preferred", "others"]);
    expect(addUp(BRIDGE).lines).toHaveLength(4);
  });
  it("uses millions for a small company, and never hides lines that do not add up", () => {
    const small = { ...BRIDGE, pvForecast: 2.4e8, pvTerminal: 3.1e8, cash: 5e7, debt: 0, equity: 6e8 };
    expect(sums(small).equity).toBe("$600M");
    const wrong = addUp({ ...BRIDGE, equity: 99e9 });
    expect(wrong.lines[0]!.value).toBe("$14.8B");
    expect(wrong.equity).toBe("$99.0B");
  });
  it("writes whole-company dollars short", () => {
    expect([1.381e12, 3.93e11, 1.08e10, 9.5e8, -2e9].map(big)).toEqual(["$1.38T", "$393B", "$10.8B", "$950M", "-$2.0B"]);
  });
});

describe("the names with no estimate", () => {
  /** Every reason the builder and the model can write (fundamentals valuation.py, core valuation.py). */
  const REASONS = [
    "fund", "a bank", "a lender", "an insurer", "a broker or exchange", "real estate", "a trust or holding company", "financials", "captive_finance", "foreign_filer",
    "no_price", "stale_results", "no_beta", "no annual statements published by the session", "too_few_years", "no_revenue",
    "no_operating_profit", "no_growth_read", "no_rating_table", "no_shares", "wacc_near_growth", "non_positive_ev", "negative_equity",
    "debt_dominated", "negative_terminal_fcf",
  ]; // prettier-ignore
  it("have words for every reason, and an unknown one shows as written", () => {
    for (const r of REASONS)
      expect(noEstimate({ reason: r, type: "Exchange Traded Fund" }).why, r).not.toBe("The model has no value for it.");
    expect(noEstimate({ reason: "something_new", type: null }).label).toBe("Something new");
    expect(noEstimate({ reason: null, type: null }).label).toBe("Reason not recorded");
  });
  it("are counted once, by reason", () => {
    const rows = [
      row({}),
      fund(),
      fund({ symbol: "F2" }),
      fund({ symbol: "BK", reason: "a bank" }),
      fund({ symbol: "LN", reason: "a lender" }),
    ];
    const t = text(rows);
    expect(t).toContain("4 of 5 names have none");
    expect(t).toMatch(/Banks, insurers and other finance 2 /);
    expect(t).toMatch(/Funds 2 /);
  });
});

describe("the standing word that nothing here has an edge", () => {
  it("is on the tab whatever it shows", () => {
    const head = slides.find((s) => s.id === "valuation")!.head!;
    for (const p of [base([row({})]), base([], { day: null, days: [] }), undefined]) {
      payload = p;
      expect(at(head())).toContain("no tested edge");
      expect(at(<ValuationHead />)).toContain("no tested edge");
    }
    const t = plain(renderToString(<MemoryRouter>{valueHelp(undefined).body}</MemoryRouter>));
    expect(t).toContain("Tested 2018–26: no edge");
    expect(t).toContain("Cheap names did no better than expensive ones.");
  });
});

describe("a day with nothing to show", () => {
  it("says so", () => {
    payload = base([], { day: null, days: [] });
    expect(plain(at(<ValuationTab />))).toContain("No estimates built yet");
    payload = undefined;
    failed = true;
    expect(plain(at(<ValuationTab />))).toContain("The estimates could not be read");
    failed = false;
  });
});

describe("every input and its source", () => {
  const inputs = (r: ValuationRow) => plain(renderToString(<ValueInputs r={r} rule={RULE} />).replace(/<!-- -->/g, ""));
  it("lists each with where it came from", () => {
    const t = inputs(row({ bridge: { ...BRIDGE, financeLease: 1.26e9 }, betaBroker: 1.9 }));
    for (const s of [
      "SEC filing of 2026-02-11: Revenues",
      "SEC filing of 2026-02-11: InterestExpenseNonoperating",
      "Dolt annual statements (the filing does not state it)",
      "derived from the filing: pretax + interest",
      "Damodaran implied ERP, 2026-10-01",
      "Aa2/AA synthetic rating from interest coverage (Damodaran's table, January 2026)",
      "9 analysts",
      "interest: the filing states $1.9B, Dolt $0; the value uses the filing.",
      "Finance leases $1.3B",
      "Beta, the broker’s 1.90",
      "Business value over EBITDA 12.3×",
      "treasury 2026-10-26",
    ])
      expect(t, s).toContain(s);
  });
  it("says when the file does not have the working, and keeps the cross-checks", () => {
    const t = inputs(row({ model: null }));
    expect(t).toContain("This day’s file does not have the model’s working.");
    expect(t).toContain("Cross-checks");
  });
  it("stays off the page until it is opened", () => {
    expect(html([row({})])).toContain("Every input and its source");
    expect(html([row({})])).not.toContain("Cross-checks");
  });
});
