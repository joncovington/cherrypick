import { describe, it, expect, vi } from "vitest";
import { renderToString } from "react-dom/server";
import { MemoryRouter } from "react-router-dom";
import type { JadeLizardForm, JadeLizardPayload, JadeLizardRow } from "@console/shared";

/**
 * The jade lizard list on the page: the flag, the form each card leads with, the form filter, the
 * sorts it offers and the no-caption rule. Every figure is the builder's; the page decides nothing.
 */

function form(over: Partial<JadeLizardForm> = {}): JadeLizardForm {
  return {
    putLong: null,
    putWidth: null,
    callShort: 107,
    callLong: 108,
    callWidth: 1,
    credit: 2.1,
    creditMid: 2.15,
    creditNatural: 2.05,
    maxLoss: 9290,
    cashSecured: 9500,
    cashRequired: 9390,
    breakevenLow: 92.9,
    breakevenHigh: null,
    passes: true,
    legs: [
      { option: null, strike: 95, right: "P", qty: -1, bid: 2, ask: 2.1 },
      { option: null, strike: 107, right: "C", qty: -1, bid: 0.3, ask: 0.32 },
      { option: null, strike: 108, right: "C", qty: 1, bid: 0.2, ask: 0.22 },
    ],
    ...over,
  };
}
const DEFINED = form({
  putLong: 90,
  putWidth: 5,
  credit: 1.9,
  maxLoss: 310,
  cashSecured: null,
  cashRequired: null,
  breakevenLow: 93.1,
  legs: [...form().legs, { option: null, strike: 90, right: "P", qty: 1, bid: 0.2, ask: 0.22 }],
});

function row(over: Partial<JadeLizardRow>): JadeLizardRow {
  return {
    symbol: "AAA",
    type: "Stock",
    spot: 100,
    expiry: "2027-01-15",
    dte: 35,
    window: "30-45",
    shortPut: { strike: 95, option: null, delta: -0.25, bid: 2, ask: 2.1 },
    classic: form(),
    defined: DEFINED,
    earnings: "clear",
    earningsDate: null,
    leveraged: null,
    accountForm: null,
    accountBp: null,
    ...over,
  };
}

function base(rows: JadeLizardRow[], account: JadeLizardPayload["account"] = null): JadeLizardPayload {
  return {
    day: "2026-12-11",
    days: ["2026-12-11"],
    builtAt: "b",
    chainTakenAt: "2026-12-11T19:45:00Z",
    chainComplete: true,
    chainProblem: null,
    names: 400,
    dropped: {},
    built: true,
    account,
    rule: { putDelta: 0.25, maxLoss: 350, tested: "item 140 failed" },
    rows,
  };
}

let payload: JadeLizardPayload;
vi.mock("../src/lib/api", async (importOriginal) => ({
  ...(await importOriginal<typeof import("../src/lib/api")>()),
  useJadeLizardList: () => ({ data: payload, isLoading: false, isError: false }),
}));

const { JadeLizardTab, LIZARD_SORTS, applyFilters, returnOnCapital, FormBody, otherForm, variantLabel } =
  await import("../src/pages/Screeners/JadeLizardTab");

function render(url = "/screeners/jade-lizards"): string {
  return renderToString(
    <MemoryRouter initialEntries={[url]}>
      <JadeLizardTab />
    </MemoryRouter>,
  ).replace(/<!-- -->/g, "");
}

const ACCT = { name: "****1234", basis: "cash", availableBp: 8000 };

describe("the jade lizard list", () => {
  it("flags no tested edge and draws no caption line", () => {
    payload = base([row({})]);
    const html = render();
    expect(html).toContain(">no tested edge<");
    expect(html).not.toContain("pf-caption");
  });

  it("leads with the account's form, labelled, and shows both on an unjudged row", () => {
    payload = base([row({ symbol: "AAA", accountForm: "defined" }), row({ symbol: "BBB", accountForm: "classic" })], ACCT);
    const html = render();
    expect(html).toContain("put spread 95/90P");
    expect(html).toContain(">put spread<");
    expect(html).toContain(">cash-secured<");
    expect(html).toContain("****1234");
    payload = base([row({ symbol: "CCC" })]);
    const un = render();
    expect(un).toContain(">unmarked<");
    expect(un).toContain("put spread: put spread 95/90P");
  });

  it("filters by form, counting each hidden row once", () => {
    const rows = [
      row({ symbol: "AAA", accountForm: "defined" }),
      row({ symbol: "BBB", accountForm: "classic" }),
      row({ symbol: "CCC", defined: null }),
    ];
    const f = { allSizes: false, allEarnings: false, allTrades: false, q: "" };
    expect(applyFilters(rows, { ...f, form: "defined" }).shown.map((r) => r.symbol)).toEqual(["AAA"]);
    expect(applyFilters(rows, { ...f, form: "classic" }).shown.map((r) => r.symbol)).toEqual(["BBB", "CCC"]);
    const both = applyFilters([...rows, row({ symbol: "DDD", earnings: "in-trade", accountForm: "defined" })], { ...f, form: "classic" });
    expect(both.hidden).toEqual({ form: 2, tooLarge: 0, inTrade: 0, thin: 0, cushion: 0, unmatched: 0 });
  });

  it("never sorts by credit or return, and states return on the form's capital", () => {
    expect(LIZARD_SORTS.map((s) => s.id)).toEqual(["symbol", "max-loss", "capital", "expiry"]);
    expect(returnOnCapital(row({}), DEFINED)).toBeCloseTo(190 / 310, 6);
    // The cash-secured hold: (95 - 2.10 + 1) x 100, the put's cash net of the credit plus the call width.
    expect(returnOnCapital(row({}), form())).toBeCloseTo(210 / 9390, 6);
  });

  it("hides a row no form fits by default, and marks it when shown", () => {
    const big = row({ symbol: "BIG", accountForm: "defined", defined: null });
    const f = { form: "both" as const, allEarnings: false, allTrades: false, q: "" };
    expect(applyFilters([big, row({})], { ...f, allSizes: false }).hidden.tooLarge).toBe(1);
    payload = base([big], ACCT);
    expect(render()).not.toContain(">too large<");
    expect(render("/screeners/jade-lizards?size=all")).toContain(">too large<");
  });

  it("names the put-spread form the put spread variant, on the chip and as the lightbox's first tab", () => {
    const r = row({});
    expect(variantLabel(r, otherForm(r)!)).toBe("Put spread variant");
    payload = base([r]);
    const html = render();
    expect(html).toContain("AAA · Put spread variant");
    expect(html).not.toContain("put spread form");
  });

  it("draws the variant in the lightbox as a card: its order as the chain, every leg", () => {
    const html = renderToString(
      <MemoryRouter>
        <FormBody r={row({})} f={DEFINED} account={null} />
      </MemoryRouter>,
    );
    expect(html).toContain('class="pos-chain"');
    expect(html.match(/class="pos-leg"/g)).toHaveLength(4);
    expect(html).toContain("put spread 95/90P");
  });
});

describe("an empty jade lizard day", () => {
  it("names every reason no row was built", () => {
    payload = { ...base([]), dropped: { "no 30-45 or 28-63 day monthly": 154 } };
    expect(render()).toContain("No row this session: 154 no 30-45 or 28-63 day monthly.");
  });
});

describe("the fallback window chip", () => {
  const chips = (html: string) => (html.match(/>28-63</g) ?? []).length;

  it("shows once at the top when every row shares the window, not on each card", () => {
    payload = base([row({ symbol: "AAA", window: "28-63" }), row({ symbol: "BBB", window: "28-63" })]);
    expect(chips(render())).toBe(1);
  });

  it("stays on each card when the rows mix windows", () => {
    payload = base([row({ symbol: "AAA", window: "28-63" }), row({ symbol: "BBB", window: "30-45" })]);
    expect(chips(render())).toBe(1);
    payload = base([row({ symbol: "AAA", window: "28-63" }), row({ symbol: "BBB", window: "28-63" }), row({ symbol: "CCC" })]);
    expect(chips(render())).toBe(2);
  });
});

describe("the credit cushion filter", () => {
  const f = { form: "both" as const, allSizes: true, allEarnings: true, allTrades: true, q: "" };
  const thin = row({ symbol: "THIN", classic: form({ credit: 1.01, callWidth: 1 }) });
  const wide = row({ symbol: "WIDE", classic: form({ credit: 1.2, callWidth: 1 }) });

  it("is off by default", () => {
    expect(applyFilters([thin, wide], f).shown.map((r) => r.symbol)).toEqual(["THIN", "WIDE"]);
  });

  it("hides a row whose credit clears the call width by less than the cushion, counted once", () => {
    const out = applyFilters([thin, wide], { ...f, cushion: 0.05 });
    expect(out.shown.map((r) => r.symbol)).toEqual(["WIDE"]);
    expect(out.hidden.cushion).toBe(1);
    expect(applyFilters([row({ classic: form({ credit: 1.05, callWidth: 1 }) })], { ...f, cushion: 0.05 }).shown).toHaveLength(1);
  });

  it("reads the cushion from the page's address and names it in the summary", () => {
    payload = base([thin, wide]);
    const html = render("/screeners/jade-lizards?cushion=0.05");
    expect(html).toContain("1 under 0.05 cushion");
    expect(html).toContain("1 of 2");
  });
});
