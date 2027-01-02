import { describe, it, expect, vi } from "vitest";
import { renderToString } from "react-dom/server";
import { MemoryRouter } from "react-router-dom";
import type { CreditSpreadPayload, CreditSpreadPrice, CreditSpreadRow } from "@console/shared";
import { sortRows } from "../src/components/FilterSort";
import { slides } from "../src/lightbox/manifests/ScreenersLightbox";
import { writePref } from "../src/lib/prefs";
import { exitPlan } from "./fixtures/exitPlan";
import { LATE, REFRESHED } from "./fixtures/listRefresh";

/**
 * Our credit-spread list on the page: what each switch hides, which spread a setup is read by, and what the
 * picked one makes or loses. Every figure is the builder's, so the tests are about the cuts and the wording.
 */

/** One spread as the builder prices it: `width` wide, `share` of it as credit, a $2.24 fee. */
function price(width: number, share: number, over: Partial<CreditSpreadPrice> = {}): CreditSpreadPrice {
  const credit = Math.round(width * share * 1e4) / 1e4;
  const net = Math.round((credit * 100 - 2.24) * 100) / 100;
  return {
    long: 96 - width,
    longDelta: -0.3,
    width,
    credit,
    creditMid: credit,
    creditWidth: share,
    maxLoss: width - credit,
    creditMaxLoss: credit / (width - credit),
    passes: true,
    grossCredit: credit * 100,
    grossLoss: (width - credit) * 100,
    trade: {
      feeOpen: 2.24,
      netCredit: net,
      maxLoss: width * 100 - net,
      margin: (width - credit) * 100,
      breakeven: 96 - net / 100,
      riskPerCredit: net > 0 ? Math.round(((width * 100 - net) / net) * 100) / 100 : null,
    },
    ...over,
  };
}
const gross = (p: CreditSpreadPrice): CreditSpreadPrice => ({ ...p, trade: null });

function row(over: Partial<CreditSpreadRow>): CreditSpreadRow {
  const pick = price(2, 0.37);
  return {
    symbol: "AAA",
    type: "Stock",
    spread: "put",
    setups: ["pullback"],
    signals: [{ setup: "pullback", date: "2026-10-21", ago: 2 }],
    conflict: false,
    spot: 100,
    expiry: "2026-11-20",
    dte: 28,
    window: "30-45",
    move: 5.13,
    short: { strike: 96, delta: -0.398, iv: 0.31, bid: 1.9, ask: 1.98, probPast: 0.34 },
    pick,
    widths: [
      { unit: "strikes", size: 1, price: price(1, 0.45) },
      { unit: "strikes", size: 5, price: null },
      { unit: "move", size: 0.5, price: pick },
    ],
    earnings: "clear",
    earningsDate: "2027-01-28",
    earningsEstimated: false,
    exDividend: null,
    exDividendDate: null,
    leveraged: null,
    fair: null,
    ...over,
  };
}
/** The rule's pick is 10 wide and loses $652; a 5-wide one loses $325 and a 3-wide $185. */
const wide = (over: Partial<CreditSpreadRow> = {}) =>
  row({
    symbol: "WIDE",
    pick: price(10, 0.35),
    widths: [
      { unit: "strikes", size: 1, price: price(3, 0.39) },
      { unit: "strikes", size: 2, price: price(5, 0.355) },
      { unit: "strikes", size: 3, price: price(7, 0.36) },
    ],
    ...over,
  });
const none = (over: Partial<CreditSpreadRow> = {}) =>
  row({
    symbol: "NONE",
    pick: null,
    widths: [
      { unit: "strikes", size: 1, price: price(1, 0.2) },
      { unit: "strikes", size: 2, price: price(2, 0.296) },
      { unit: "strikes", size: 5, price: price(5, 0.12) },
    ],
    ...over,
  });

function base(rows: CreditSpreadRow[]): CreditSpreadPayload {
  return {
    day: "2026-10-23",
    days: ["2026-10-23", "2026-10-22"],
    builtAt: "b",
    chainTakenAt: "2026-10-23T18:45:00Z",
    chainComplete: true,
    chainProblem: null,
    names: 488,
    dropped: { "no fresh setup entry": 370, "a reason added later": 3 },
    built: true,
    rule: {
      shortDelta: 0.4,
      creditShare: [0.3, 0.4],
      recentSessions: 5,
      tested: "item 17",
      maxLoss: 350,
      selections: [
        { id: "credit-share", label: "30-40% credit rule", rule: "widest" },
        { id: "reversion-d20-s5", label: "mean-reversion puts, 0.20 delta", rule: "five strikes" },
      ],
    },
    rows,
  };
}

let payload: CreditSpreadPayload | undefined;
let failed = false;
vi.mock("../src/lib/api", async (importOriginal) => ({
  ...(await importOriginal<typeof import("../src/lib/api")>()),
  useCreditSpreadList: () => ({ data: payload, isLoading: payload === undefined && !failed, isError: failed }),
}));

const { CreditHead, CreditSpreadTab, creditHelp } = await import("../src/pages/Screeners/CreditSpreadTab");
const { CREDIT_SORTS, LOSS_STEPS, applyFilters, lossLimit, lossOf, narrowerFit, nearestWidth, widthsOf } =
  await import("../src/pages/Screeners/creditRows");

const plain = (html: string) =>
  html
    .replace(/<!-- -->/g, "")
    .replace(/<svg.*?<\/svg>/gs, "")
    .replace(/<[^>]+>/g, " ")
    .replace(/&#x27;/g, "'")
    .replace(/\s+/g, " ");
const draw = (q = "") =>
  renderToString(
    <MemoryRouter initialEntries={[`/screeners/credit-spreads${q}`]}>
      <CreditSpreadTab />
    </MemoryRouter>,
  ).replace(/<!-- -->/g, "");
const page = (rows: CreditSpreadRow[], q = "") => {
  payload = base(rows);
  return draw(q);
};
/** Each row on the list, in order, as "AAA: 96/94 put spread". */
const listed = (html: string) => [...html.matchAll(/class="pk-row" aria-pressed="\w+" aria-label="([^"]+)"/g)].map((m) => m[1]!);
const names = (html: string) => listed(html).map((s) => s.split(":")[0]);
/** The count beside a reason: hidden while its switch is on, "n shown" while it is off. */
const counted = (html: string, label: string) =>
  new RegExp(`${label.replace(/[$?]/g, "\\$&")} (\\d+(?: shown)?|none|\\$[\\d,]+)`).exec(plain(html))?.[1];
const chips = (html: string) => [...html.matchAll(/<span class="chip[^"]*"[^>]*>([^<]+)</g)].map((m) => m[1]);

describe("the credit-spread list", () => {
  it("always says no edge was found, with rows, without, and while loading", () => {
    const head = slides.find((s) => s.id === "credit-spreads")!.head!;
    for (const p of [base([row({})]), base([]), { ...base([]), built: false }, undefined]) {
      payload = p;
      const html = renderToString(<MemoryRouter>{head()}</MemoryRouter>);
      expect(html).toContain(">no tested edge<");
      expect(html).toContain('aria-label="About credit spreads"');
    }
    expect(plain(renderToString(<MemoryRouter>{creditHelp(base([])).body}</MemoryRouter>))).toContain(
      "tested every setup, side, short and width on 2020–2025 and none passed after costs",
    );
    expect(CreditHead).toBeDefined();
  });

  it("hides thin, earnings, no 30–40% width and over the limit, each with its count and a way back", () => {
    const rows = [
      row({ symbol: "KEEP" }),
      row({ symbol: "THIN", pick: price(2, 0.37, { passes: false }) }),
      row({ symbol: "ERNS", earnings: "in-trade", earningsDate: "2026-11-05" }),
      none(),
      wide(),
    ];
    const html = page(rows);
    expect(names(html)).toEqual(["KEEP"]);
    expect(plain(html)).toContain("1 of 5 setups fit one contract each, losing $350 at most");
    for (const [label, key, name, chip] of [
      ["Too thin to trade", "trade", "THIN", "thin"],
      ["Earnings before expiry", "earnings", "ERNS", "earnings Nov 5"],
      ["No width pays 30–40%", "widths", "NONE", "pays 29.6%"],
      ["Can lose more than $350", "risk", "WIDE", "over limit"],
    ] as const) {
      expect(counted(html, label), label).toBe("1");
      const back = page(rows, `?${key}=all`);
      expect(names(back).sort(), label).toEqual(["KEEP", name].sort());
      expect(chips(back), label).toContain(chip);
      expect(counted(back, label), label).toBe("1 shown");
    }
  });

  it("never says a setup fits once the limit or the rule is off", () => {
    expect(plain(page([row({}), wide()], "?risk=all"))).toContain("2 of 2 setups shown one contract each ");
    expect(plain(page([none()], "?widths=all"))).toContain("1 of 1 setups shown");
    expect(plain(page([none()], "?widths=all"))).toContain("Spreads that are left");
  });

  it("counts every hidden setup once, whatever is on", () => {
    const rows: CreditSpreadRow[] = [];
    for (let m = 0; m < 64; m++)
      rows.push(
        (m & 1 ? none : m & 2 ? wide : row)({
          symbol: `S${m}`,
          earnings: m & 4 ? "in-trade" : "clear",
          leveraged: m & 8 ? "3x" : null,
          ...(m & 16 && !(m & 1) ? { pick: price(m & 2 ? 10 : 2, 0.35, { passes: false }) } : {}),
        }),
      );
    for (let m = 0; m < 128; m++) {
      const f = {
        allTrades: !!(m & 1),
        allEarnings: !!(m & 2),
        allWidths: !!(m & 4),
        allRisk: !!(m & 8),
        narrow: !!(m & 16),
        hideLeveraged: !!(m & 32),
        limit: 350,
        q: m & 64 ? "S1" : "",
      };
      const { shown, hidden, over } = applyFilters(rows, f, [0.3, 0.4]);
      expect(Object.values(hidden).reduce((a, b) => a + b, 0) + shown.length).toBe(64);
      expect(over.length).toBeLessThanOrEqual(hidden.over);
      // Each one named as over the limit comes back when the limit is turned off.
      const back = applyFilters(rows, { ...f, allRisk: true }, [0.3, 0.4]).shown.map((s) => s.row.symbol);
      expect(over.every((s) => back.includes(s.row.symbol))).toBe(true);
      // Nothing the rule or the limit picked is shown over it while the switch is on.
      if (!f.allRisk) expect(shown.every((s) => s.source === "nearest" || lossOf(s.price!) <= 350)).toBe(true);
    }
  });

  it("never calls a setup with no 30–40% width thin or over the limit: it has no pick to judge", () => {
    const only = none({ widths: [{ unit: "strikes", size: 1, price: price(10, 0.2, { passes: false }) }] });
    const html = page([only]);
    expect(counted(html, "Too thin to trade")).toBe("0");
    expect(counted(html, "Can lose more than $350")).toBe("0");
    expect(counted(html, "No width pays 30–40%")).toBe("1");
    // Brought back, it stays through both and carries their marks.
    expect(chips(page([only], "?widths=all"))).toEqual(expect.arrayContaining(["pays 20.0%", "thin", "over limit"]));
  });

  it("reads a setup over the limit by the widest narrower spread that fits, only when asked", () => {
    const rows = [row({}), wide()];
    const html = page(rows);
    expect(listed(html)).toEqual(["AAA: 96/94 put spread"]);
    expect(plain(html)).toContain("Show 1 that fits with a narrower width");
    const on = page(rows, "?narrow=show");
    expect(listed(on)).toEqual(["AAA: 96/94 put spread", "WIDE: 96/91 put spread"]); // not the 93, narrower still
    expect(chips(on)).toContain("narrower width");
    expect(counted(on, "Can lose more than $350")).toBe("0");
    expect(plain(on)).toContain("Hide the 1 on a narrower width");
    expect(plain(on)).toContain("2 of 2 setups fit");
  });

  it("offers no narrower width that is thin, pays under 30%, or is over the limit itself", () => {
    const share: [number, number] = [0.3, 0.4];
    const w = (p: CreditSpreadPrice) => wide({ widths: [{ unit: "strikes", size: 1, price: p }] });
    expect(narrowerFit(w(price(5, 0.355)), 350, share)?.width).toBe(5);
    expect(narrowerFit(w(price(2, 0.45)), 350, share)?.width).toBe(2); // pays more than the rule's largest
    expect(narrowerFit(w(price(5, 0.355, { passes: false })), 350, share)).toBeNull();
    expect(narrowerFit(w(price(4, 0.29)), 350, share)).toBeNull();
    expect(narrowerFit(w(price(7, 0.36)), 350, share)).toBeNull();
    expect(narrowerFit(row({ widths: [{ unit: "strikes", size: 1, price: price(1, 0.4) }] }), 350, share)).toBeNull(); // the pick fits
    expect(plain(page([w(price(4, 0.29))]))).not.toContain("narrower width");
  });

  it("judges the limit after fees, and a loss equal to it is within it", () => {
    // 5 wide at exactly 30%: $350 before the $2.24 fee, $352.24 after.
    expect(names(page([row({ pick: price(5, 0.3) })]))).toEqual([]);
    const at = price(5, 0.3);
    expect(names(page([row({ pick: { ...at, trade: { ...at.trade!, maxLoss: 350 } } })]))).toEqual(["AAA"]);
  });

  it("starts at the list's own limit, then the remembered one, and never rounds up to a looser stop", () => {
    expect(lossLimit(null, undefined, 350)).toBe(350);
    expect(lossLimit(null, 500, 350)).toBe(500);
    expect(lossLimit("200", 500, 350)).toBe(200);
    expect(lossLimit("349", undefined, null)).toBe(300);
    expect(lossLimit("7", undefined, null)).toBe(LOSS_STEPS[0]);
    expect(lossLimit(null, 0, 350)).toBeNull(); // the slider's last stop: no limit
    expect(lossLimit("junk", "-4", 350)).toBe(350);
    expect(lossLimit(null, undefined, null)).toBeNull();
    void writePref("maxLoss.credit-spreads", 1000);
    try {
      const html = page([wide()]);
      expect(names(html)).toEqual(["WIDE"]);
      expect(counted(html, "Loss limit")).toBe("$1,000");
    } finally {
      void writePref("maxLoss.credit-spreads", undefined);
    }
    const off = page([wide()], "?loss=0");
    expect(names(off)).toEqual(["WIDE"]);
    expect(plain(off)).not.toContain("Can lose more than");
    expect(plain(off)).toContain("setups shown"); // with no limit nothing is said to fit
  });

  it("keeps name order by default, and offers no order by credit or its share", () => {
    const rows = [row({ symbol: "AAA" }), row({ symbol: "ZZZ", pick: price(3, 0.4) })];
    expect(names(page(rows))).toEqual(["AAA", "ZZZ"]);
    expect(CREDIT_SORTS.map((s) => s.label)).toEqual(["A to Z", "Largest loss", "Narrowest", "Soonest expiry"]);
    const { shown } = applyFilters(rows, { ...ON, limit: null }, [0.3, 0.4]);
    expect(sortRows(shown, CREDIT_SORTS[1], false).map((s) => s.row.symbol)).toEqual(["ZZZ", "AAA"]);
  });

  it("shows one side when asked, and tells a name's two setups apart", () => {
    const put = row({ symbol: "BOTH", conflict: true });
    const call = row({
      symbol: "BOTH",
      spread: "call",
      conflict: true,
      signals: [{ setup: "reversion-short", date: "2026-10-23", ago: 0 }],
      short: { strike: 104, delta: 0.4, iv: 0.3, bid: 1, ask: 1.1, probPast: 0.36 },
      pick: { ...price(2, 0.35), long: 106 },
      widths: [],
      exDividend: "in-trade",
      exDividendDate: "2026-11-02",
    });
    const html = page([put, call], "?pick=BOTH-call");
    expect(listed(html)).toEqual(["BOTH: 96/94 put spread", "BOTH: 104/106 call spread"]);
    expect(html.match(/aria-pressed="true" aria-label="BOTH: /g)).toHaveLength(1);
    expect(plain(html)).toContain("Sell 1 BOTH Nov 20 104/106 call spread to open");
    expect(chips(html)).toEqual(expect.arrayContaining(["both sides", "ex-dividend Nov 2"]));
    expect(plain(html)).toContain("mean reversion, down, last close");
    expect(plain(html)).toContain("Ex-dividend before expiry, Nov 2");
    expect(plain(html)).toContain("1 of 488 names"); // one name, though two setups
    const calls = page([put, call], "?side=call");
    expect(listed(calls)).toEqual(["BOTH: 104/106 call spread"]);
    expect(plain(calls)).toContain("1 of 1 setups fit"); // the other side is not on this list, so not hidden from it
  });

  it("hides leveraged funds only when asked, and finds a name", () => {
    const rows = [row({}), row({ symbol: "TQQQ", leveraged: "3x" })];
    expect(names(page(rows))).toEqual(["AAA", "TQQQ"]);
    expect(names(page(rows, "?leveraged=hide"))).toEqual(["AAA"]);
    expect(names(page(rows, "?q=tq"))).toEqual(["TQQQ"]);
    expect(counted(page(rows, "?q=tq"), "Not matching “TQ”")).toBe("1");
  });

  it("says a later monthly once at the top when every setup is on one, else on its own row", () => {
    const late = { window: "28-63" as const, expiry: "2026-12-18", dte: 56 };
    const count = (html: string) => html.match(/>later monthly</g)?.length ?? 0;
    expect(count(page([row({})]))).toBe(0);
    expect(count(page([row({ ...late }), row({ ...late, symbol: "BBB" })]))).toBe(1);
    const mixed = page([row({ ...late }), row({ symbol: "BBB" })]);
    expect(count(mixed)).toBe(1);
    expect(chips(mixed)).toContain("later monthly");
    expect(count(page([row({ ...late, earnings: "in-trade" })]))).toBe(1); // nothing left to show, still said
  });
});

const ON = {
  allTrades: false,
  allEarnings: false,
  allWidths: false,
  allRisk: false,
  limit: 350,
  narrow: false,
  hideLeveraged: false,
  q: "",
};

describe("the picked spread", () => {
  it("shows what it makes and loses after the fee, and rows that add up", () => {
    const text = plain(page([row({})]));
    // 2 wide at 37%: $74.00 less $2.24.
    expect(text).toContain("+$71.76 if it ends above 96 the option’s price puts it below 96 about 1 time in 3");
    expect(text).toContain("-$128.24 if it ends below 94 the most one contract can lose");
    expect(text).toContain("Entry, 1 put spread at 0.74 cr +$74.00 Opening fees, estimated -$2.24 Credit after fees +$71.76");
    expect(text).toContain("Risked for each $1 of credit $1.79");
    expect(text).toContain("Buying power it uses $126.00");
    expect(text).toContain("Breaks even at 95.28");
    expect(text).toContain("within $350");
    expect(text).toContain("Sell 1 AAA Nov 20 96/94 put spread to open");
  });

  it("puts no price in the order it copies", () => {
    const order = /Sell 1 AAA[^<]*/.exec(page([row({})]))![0];
    expect(order).toBe("Sell 1 AAA Nov 20 96/94 put spread to open");
  });

  it("draws the loss below the strike bought for a put spread and above it for a call spread", () => {
    const line = (html: string) =>
      /class="is-line" points="([^"]+)"/
        .exec(html)![1]!
        .split(" ")
        .map((p) => p.split(",").map(Number) as [number, number]);
    const put = line(page([row({})]));
    expect(put[0]![0]).toBe(0); // the flat loss runs to the left edge
    expect(put[0]![1]).toBeGreaterThan(put[3]![1]); // lower on the page than the credit
    const call = line(
      page([row({ spread: "call", short: { ...row({}).short, strike: 104 }, pick: { ...price(2, 0.35), long: 106 }, widths: [] })]),
    );
    expect(call[0]![0]).toBe(100);
    expect(call[0]![1]).toBeGreaterThan(call[3]![1]);
  });

  it("lists every priced width once, the rule's own included, and reads the one picked", () => {
    const r = wide({
      widths: [...wide().widths, { unit: "move", size: 0.25, price: price(5, 0.355) }, { unit: "move", size: 1, price: null }],
    });
    expect(widthsOf(r).map((p) => p.width)).toEqual([3, 5, 7, 10]);
    const html = page([r], "?risk=all");
    const widths = [...html.matchAll(/class="pk-width" aria-pressed="(\w+)" aria-label="([^"]+)"/g)].map((m) => [m[2], m[1]]);
    expect(widths).toEqual([
      ["WIDE 96/93 put spread", "false"],
      ["WIDE 96/91 put spread", "false"],
      ["WIDE 96/89 put spread", "false"],
      ["WIDE 96/86 put spread", "true"],
    ]);
    expect(html.match(/>rule’s pick</g)).toHaveLength(1);
    const hand = page([r], "?risk=all&pick=WIDE-put&width=91");
    expect(plain(hand)).toContain("WIDE 96/91 put spread");
    expect(plain(hand)).toContain("-$324.74 if it ends below 91");
    expect(plain(hand)).toContain("Sell 1 WIDE Nov 20 96/91 put spread to open");
    expect(listed(hand)).toEqual(["WIDE: 96/86 put spread"]); // the list keeps the rule's
  });

  it("drops a picked width once its setup is hidden, rather than putting it on another name", () => {
    const other = row({ symbol: "ZZZ", widths: [{ unit: "strikes", size: 5, price: price(5, 0.36) }] });
    const html = page([wide(), other], "?pick=WIDE-put&width=91");
    expect(plain(html)).toContain("ZZZ 96/94 put spread");
    expect(html).not.toContain("Sell 1 ZZZ Nov 20 96/91");
  });

  it("draws no gain where the fee eats the credit", () => {
    const html = page([row({ widths: [{ unit: "strikes", size: 1, price: price(1, 0.01) }] })], "?pick=AAA-put&width=95");
    expect(html).not.toContain('class="is-gain"');
    expect(html).toContain('class="is-loss"');
    expect(plain(html)).toContain("Risked for each $1 of credit no credit left");
    expect(plain(html)).toContain("Breaks even at never, the fee takes the credit");
    expect(html).not.toContain("zero at");
  });

  it("says a list built before fees is before them, and draws no graph from it", () => {
    const p = gross(price(2, 0.37));
    const html = page([row({ pick: p, widths: [{ unit: "strikes", size: 1, price: gross(price(1, 0.45)) }] })]);
    expect(html).toContain(">before fees<");
    expect(plain(html)).toContain("+$74.00 before fees");
    expect(html).not.toContain("pk-pay-plot");
    expect(plain(html)).not.toContain("Credit after fees");
    expect(page([row({})])).not.toContain(">before fees<");
  });

  it("shows the closest width as short of the rule, never as its pick", () => {
    expect(nearestWidth(none(), [0.3, 0.4])!.width).toBe(2);
    const html = page([none()], "?widths=all");
    expect(chips(html)).toEqual(expect.arrayContaining(["pays 29.6%", "no 30–40% width"]));
    expect(html).not.toContain("rule’s pick</span>");
  });

  it("says when no spread could be priced", () => {
    const html = page([row({ pick: null, widths: [{ unit: "strikes", size: 5, price: null }] })], "?widths=all");
    expect(chips(html)).toContain("no spread priced");
    expect(plain(html)).toContain("No spread could be priced");
    expect(html).not.toContain("Sell 1");
  });

  it("offers no widths under a rule that sells another strike: they are measured from this one's", () => {
    const sel = { "reversion-d20-s5": { short: { ...row({}).short, strike: 90 }, price: { ...price(5, 0.35), long: 85 } } };
    const html = page([row({ selections: sel })], "?selection=reversion-d20-s5");
    expect(listed(html)).toEqual(["AAA: 90/85 put spread"]);
    expect(html).not.toContain("Other widths");
    expect(plain(html)).not.toContain("No width pays");
    const same = { "reversion-d20-s5": { short: row({}).short, price: price(2, 0.35) } };
    expect(page([row({ selections: same })], "?selection=reversion-d20-s5")).toContain("Other widths");
  });
});

describe("a day with nothing to show", () => {
  it("names the setup closest to the limit by what it can lose, and how to see it", () => {
    const text = plain(page([wide(), wide({ symbol: "NEAR", pick: price(6, 0.3) }), none()]));
    expect(text).toContain("0 of 3 setups fit");
    expect(text).toContain("No setup fits NEAR comes closest to your limit: its spread can lose $422, over $350.");
    expect(text).toContain("Show the 2 over your limit");
    expect(text).toContain("Show all 3");
  });

  it("never offers a setup that something else would still hide", () => {
    for (const q of ["?q=nobody", "?leveraged=hide"]) {
      const text = plain(page([wide({ leveraged: "3x" }), row({ earnings: "in-trade" })], q));
      expect(text).toContain("No setup fits The switches above");
      expect(text).not.toContain("over your limit");
    }
  });

  it("points at the switches when none is over the limit", () => {
    const text = plain(page([row({ earnings: "in-trade" })]));
    expect(text).toContain("No setup fits The switches above say why each one is hidden.");
    expect(text).toContain("Show it anyway");
    expect(text).not.toContain("over your limit");
  });

  it("tells an empty list, a one-sided one and a missing one apart", () => {
    expect(plain(page([]))).toContain("No setup on this day’s list");
    expect(plain(page([row({})], "?side=call"))).toContain("No call spread on this day’s list Every setup that day pointed the other way.");
    payload = { ...base([]), built: false };
    const missing = plain(draw());
    expect(missing).toContain("No credit-spread list for this day");
    expect(missing).not.toContain("setups fit");
    payload = { ...base([]), day: null, days: [] };
    expect(plain(draw())).toContain("No list built yet");
  });

  it("says why the rest of the names have no row, a new reason as the builder wrote it", () => {
    const text = plain(page([]));
    expect(text).toContain("0 of 488 names listed");
    expect(text).toContain("No new setup 370 a reason added later 3");
  });

  it("says when the list could not be read", () => {
    payload = undefined;
    failed = true;
    try {
      expect(plain(draw())).toContain("The list could not be read");
    } finally {
      failed = false;
    }
  });
});

describe("the exit plan on the card", () => {
  it("is the picked width's own", () => {
    const [near, far] = [price(1, 0.45, { exitPlan: exitPlan() }), price(2, 0.37)];
    const r = row({ pick: near, widths: [near, far].map((p, i) => ({ unit: "strikes" as const, size: i + 1, price: p })) });
    payload = { ...base([r]), planAccount: { name: null, netLiq: 10000 } };
    expect(plain(draw())).toMatch(/Exit plan .*risks 0\.6% of account .*Take the gain buy back at 0\.78/);
    expect(plain(draw())).toContain("exit at 0.78 or 3.12, out by Jan 29");
  });

  it("says so where the day has none", () => {
    payload = base([row({})]);
    expect(plain(draw())).toContain("No plan saved for this trade");
  });
});

describe("a list refreshed during the day", () => {
  it("says so beside its prices, and promises no account check this tab never makes", () => {
    payload = { ...base([row({})]), ...REFRESHED };
    const t = plain(draw());
    expect(t).toContain("today so far Refreshed through the day");
    expect(t).toContain("replaces this one at 3:10 PM. Exit plans come with it.");
    expect(t).toContain("priced Jan 4, 11:45 AM");
    expect(t).not.toContain("against your account");
    payload = { ...base([row({})]), ...LATE };
    expect(plain(draw())).toContain("refresh is late Two refreshes brought nothing");
  });
});
