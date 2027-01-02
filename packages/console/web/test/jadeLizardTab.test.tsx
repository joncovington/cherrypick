import { beforeEach, describe, it, expect, vi } from "vitest";
import { renderToString } from "react-dom/server";
import { MemoryRouter } from "react-router-dom";
import type { JadeLizardForm, JadeLizardPayload, JadeLizardRow, JadeLizardTerms } from "@console/shared";
import { exitPlan } from "./fixtures/exitPlan";
import { LATE, REFRESHED } from "./fixtures/listRefresh";

/**
 * The jade lizard tab: the form each name is read in, what each switch hides, the picked trade's money, and a day
 * with none. Made-up names and figures; the tab decides nothing, so these are about what it shows.
 */

/** A put spread 95/91 and calls 107/108: credit 1.06, $4.49 to open. */
function terms(over: Partial<JadeLizardTerms> = {}): JadeLizardTerms {
  return {
    feeOpen: 4.49,
    netCredit: 101.51,
    maxLoss: 298.49,
    hold: 294,
    keptAbove: 1.51,
    breakeven: 93.9849,
    breakevenHigh: null,
    points: [
      [91, -298.49],
      [95, 101.51],
      [107, 101.51],
      [108, 1.51],
    ],
    ...over,
  };
}
const BARE = {
  callShort: 107,
  callLong: 108,
  callWidth: 1,
  creditMid: null,
  creditNatural: null,
  breakevenLow: 94,
  breakevenHigh: null,
  passes: true,
  legs: [
    { option: null, strike: 95, right: "P" as const, qty: -1, bid: 2, ask: 2.1 },
    { option: null, strike: 107, right: "C" as const, qty: -1, bid: 0.3, ask: 0.32 },
    { option: null, strike: 108, right: "C" as const, qty: 1, bid: 0.2, ask: 0.22 },
  ],
};
const spread = (over: Partial<JadeLizardForm> = {}): JadeLizardForm => ({
  ...BARE,
  putLong: 91,
  putWidth: 4,
  credit: 1.06,
  maxLoss: 294,
  cashSecured: null,
  cashRequired: null,
  grossCredit: 106,
  grossAbove: 6,
  trade: terms(),
  ...over,
});
const secured = (over: Partial<JadeLizardForm> = {}): JadeLizardForm => ({
  ...BARE,
  putLong: null,
  putWidth: null,
  credit: 1.3,
  maxLoss: 9370,
  cashSecured: 9500,
  cashRequired: 9470,
  grossCredit: 130,
  grossAbove: 30,
  trade: terms({
    feeOpen: 3.37,
    netCredit: 126.63,
    maxLoss: 9373.37,
    hold: 9470,
    keptAbove: 26.63,
    breakeven: 93.7337,
    points: [
      [76, -1773.37],
      [95, 126.63],
      [107, 126.63],
      [108, 26.63],
    ],
  }),
  ...over,
});

const row = (symbol: string, over: Partial<JadeLizardRow> = {}): JadeLizardRow => ({
  symbol,
  type: "Stock",
  spot: 100,
  expiry: "2027-01-15",
  dte: 35,
  window: "30-45",
  shortPut: { strike: 95, option: null, delta: -0.25, bid: 2, ask: 2.1, iv: 0.41, probPast: 0.27 },
  classic: secured(),
  defined: spread(),
  earnings: "clear",
  earningsDate: "2027-02-10",
  earningsEstimated: false,
  fair: null,
  leveraged: null,
  accountForm: "defined",
  accountBp: 9470,
  ...over,
});

const loses = (kept: number) =>
  spread({ trade: terms({ keptAbove: kept, breakevenHigh: 107.9, points: [...terms().points.slice(0, 3), [108, kept]] }) });
const TOO_BIG = { defined: null };
const ACCOUNT = { name: "****1234", basis: "cash", availableBp: 20000 };

function base(rows: JadeLizardRow[], over: Partial<JadeLizardPayload> = {}): JadeLizardPayload {
  return {
    day: "2026-12-11",
    days: ["2026-12-11", "2026-12-10"],
    builtAt: "b",
    chainTakenAt: "2026-12-11T19:45:00Z",
    chainComplete: true,
    chainProblem: null,
    names: 400,
    dropped: { "no call spread clears its width": 12 },
    built: true,
    account: ACCOUNT,
    rule: { putDelta: 0.25, maxLoss: 350, tested: "item 140 failed" },
    rows,
    ...over,
  };
}

let payload: JadeLizardPayload | undefined;
let failed = false;
vi.mock("../src/lib/api", async (importOriginal) => ({
  ...(await importOriginal<typeof import("../src/lib/api")>()),
  useJadeLizardList: () => ({ data: payload, isLoading: payload === undefined && !failed, isError: failed }),
}));

const { JadeHead, JadeLizardTab, lizardHelp } = await import("../src/pages/Screeners/JadeLizardTab");
const { lizardOrder } = await import("../src/pages/Screeners/JadeTrade");
const { LEAST_STEPS, LIZARD_SORTS, applyFilters, closest, leastKept, opens, readAs } = await import("../src/pages/Screeners/jadeRows");

const html = (query = "") =>
  renderToString(
    <MemoryRouter initialEntries={[`/screeners/jade-lizards${query}`]}>
      <JadeHead />
      <JadeLizardTab />
    </MemoryRouter>,
  ).replace(/<!-- -->/g, "");
const text = (query = "") =>
  html(query)
    .replace(/<[^>]+>/g, " ")
    .replace(/&#x27;/g, "'")
    .replace(/\s+/g, " ");
/** The names listed, in order, with what each row says it is. */
const listed = (query = "") => [...html(query).matchAll(/class="pk-row"[^>]*aria-label="([^"]+)"/g)].map((m) => m[1]!);
const names = (query = "") => listed(query).map((l) => l.split(":")[0]);

beforeEach(() => {
  failed = false;
  payload = base([row("AAA")]);
});

const OFF = {
  available: 20000,
  allSizes: false,
  allEarnings: false,
  allTrades: false,
  allAbove: false,
  hideLeveraged: false,
  least: 0,
  q: "",
};

describe("the form a name is read in", () => {
  const rows = [row("SPREAD"), row("CASH", { accountForm: "classic" }), row("BIG", TOO_BIG), row("UNREAD", { accountForm: null })];
  const read = (want: "all" | "classic" | "defined") =>
    readAs(rows, want).map((l) => [l.row.symbol, l.form.putLong === null ? "cash" : "spread"]);

  it("is the account's; cash-secured where no put spread exists or nothing judged it", () => {
    expect(read("all")).toEqual([
      ["SPREAD", "spread"],
      ["CASH", "cash"],
      ["BIG", "cash"],
      ["UNREAD", "cash"],
    ]);
  });

  it("splits every judged name between the two forms, and reads an unjudged one either way", () => {
    expect(read("defined").map((x) => x[0])).toEqual(["SPREAD", "UNREAD"]);
    expect(read("classic").map((x) => x[0])).toEqual(["CASH", "BIG", "UNREAD"]);
  });
});

describe("what hides a name", () => {
  const rows = [
    row("FITS"),
    row("BIG", { ...TOO_BIG, earnings: "in-trade" }),
    row("EARN", { earnings: "in-trade" }),
    row("THIN", { defined: spread({ passes: false }) }),
    row("LOSE", { defined: loses(-2.49) }),
    row("LEV", { leveraged: "leveraged" }),
  ];

  it("counts each name once, under the first reason, for every mix of switches", () => {
    const all = readAs(rows, "all");
    for (let mask = 0; mask < 32; mask++)
      for (const least of [0, 5])
        for (const q of ["", "E"]) {
          const bit = (n: number) => (mask & (1 << n)) !== 0;
          const on = {
            available: null,
            allSizes: bit(0),
            allEarnings: bit(1),
            allTrades: bit(2),
            allAbove: bit(3),
            hideLeveraged: bit(4),
            least,
            q,
          };
          const { shown, hidden } = applyFilters(all, on);
          expect(shown.length + Object.values(hidden).reduce((a, b) => a + b, 0)).toBe(all.length);
        }
    expect(applyFilters(all, OFF).hidden).toEqual({ fit: 1, earnings: 1, thin: 1, above: 1, leveraged: 0, least: 0, search: 0 });
  });

  it("brings each reason's names back with its switch, marked with the reason", () => {
    payload = base(rows);
    expect(names()).toEqual(["FITS", "LEV"]);
    expect(names("?leveraged=hide")).toEqual(["FITS"]);
    expect(names("?above=all")).toEqual(["FITS", "LEV", "LOSE"]);
    expect(text("?above=all")).toContain("loses $2.49 above");
    expect(text("?above=all")).toContain("1 shown");
    expect(names("?trade=all")).toEqual(["FITS", "LEV", "THIN"]);
    expect(html("?trade=all")).toMatch(/class="chip chip-warn"[^>]*>thin</);
    expect(names("?earnings=all")).toEqual(["EARN", "FITS", "LEV"]);
    expect(names("?size=all")).toEqual(["FITS", "LEV"]); // BIG still reports before expiry
    expect(names("?size=all&earnings=all")).toEqual(["BIG", "EARN", "FITS", "LEV"]);
    expect(text("?size=all&earnings=all")).toContain("needs $9,470");
  });

  it("hides what keeps too little above the calls, and says the least in force", () => {
    payload = base([row("LITTLE"), row("MORE", { accountForm: "classic" })]);
    expect(names("?least=5")).toEqual(["MORE"]);
    expect(text("?least=5")).toContain("Keeps under $5 above 1");
    expect(text()).toContain("Least kept above $0");
    expect(text()).toContain("keeps only $1.51 above");
  });

  it("puts a least between two stops on the one below", () => {
    expect([leastKept("7"), leastKept(null), leastKept("x"), leastKept("-4"), leastKept("9999")]).toEqual([5, 0, 0, 0, LEAST_STEPS.at(-1)]);
  });

  it("keeps one that ends level above the calls, and a cash account's name with no put spread", () => {
    payload = base([row("LEVEL", { defined: loses(0) }), row("CASH", { ...TOO_BIG, accountForm: "classic" })]);
    expect(names()).toEqual(["CASH", "LEVEL"]);
  });

  it("does not call a put spread a fit when it uses more than the account has free", () => {
    payload = base([row("AAA")], { account: { ...ACCOUNT, availableBp: 293 } });
    expect(names()).toEqual([]);
    expect(text()).toContain("as a put spread it uses $294 of buying power, more than the account has free");
    expect(text("?size=all")).toContain("needs $294");
    expect(text("?size=all")).toContain("does not fit");
    payload = base([row("AAA")], { account: { ...ACCOUNT, availableBp: 294 } });
    expect(names()).toEqual(["AAA"]);
  });

  it("does not say fit when the free buying power is not known", () => {
    expect(text()).toContain("names fit");
    payload = base([row("AAA")], { account: { ...ACCOUNT, basis: "margin", availableBp: null } });
    expect(text()).toContain("1 of 1 names shown");
  });

  it("never prints a loss above as money kept", () => {
    payload = base([row("A", { defined: loses(-1) })]);
    expect(text("?above=all&least=5")).toContain("it would lose $1.00");
  });

  it("says no loss above from $0 kept, and nothing about being assigned", () => {
    payload = base([row("LEVEL", { defined: loses(0) })]);
    expect(text()).toContain("no loss above");
    expect(html()).not.toMatch(/assign/i);
    payload = base([row("LOSE", { defined: loses(-1) })]);
    expect(text("?above=all")).not.toContain("no loss above");
  });

  it("finds a name", () => {
    payload = base(rows);
    expect(names("?q=fit")).toEqual(["FITS"]);
    expect(text("?q=fit")).toContain("Not matching “FIT” 1");
  });
});

describe("the list", () => {
  it("is A to Z, and never offers an order by credit or what is kept", () => {
    payload = base([row("ZED"), row("ABE")]);
    expect(names()).toEqual(["ABE", "ZED"]);
    expect(LIZARD_SORTS.map((s) => s.label)).toEqual(["A to Z", "Smallest loss", "Least buying power", "Soonest expiry"]);
  });

  it("names the strikes sold first in each pair", () => {
    payload = base([row("AAA"), row("BBB", { accountForm: "classic" })]);
    expect(listed()).toEqual(["AAA: 95/91P 107/108C, put spread", "BBB: 95P 107/108C, cash-secured"]);
  });

  it("says they fit, and that none loses above, only when that is so of every one shown", () => {
    expect(text()).toContain("1 of 1 names fit none loses money if the share jumps");
    payload = base([row("AAA"), row("BIG", TOO_BIG)]);
    expect(text("?size=all")).toContain("2 of 2 names shown");
    expect(text("?size=all")).toContain("Jade lizards that are left");
    payload = base([row("AAA"), row("UNREAD", { accountForm: null })]);
    expect(text()).toContain("2 of 2 names shown");
    expect(text()).toContain("not sized");
    payload = base([row("AAA"), row("LOSE", { defined: loses(-1) })]);
    expect(text("?above=all")).not.toContain("none loses money");
    expect(text("?above=all")).toContain("2 of 2 names shown");
  });

  it("with no account to size to, says so once and shows every name cash-secured", () => {
    payload = base([row("AAA", { accountForm: null })], { account: null });
    expect(text()).toContain("names shown");
    expect(text().match(/not sized/g)).toHaveLength(1);
    expect(listed()).toEqual(["AAA: 95P 107/108C, cash-secured"]);
  });

  it("says a later monthly once for the day, or on each row when only some are", () => {
    payload = base([row("AAA", { window: "28-63" }), row("BBB", { window: "28-63" })]);
    expect(text().match(/later monthly/g)).toHaveLength(1);
    payload = base([row("AAA", { window: "28-63" }), row("BBB"), row("CCC", { window: "28-63" })]);
    expect(text().match(/later monthly/g)).toHaveLength(2);
  });
});

describe("the picked trade", () => {
  it("adds up: entry less fees is the credit, and every figure is after them", () => {
    const t = text();
    expect(t).toContain("AAA jade lizard, put spread");
    expect(t).toContain("Entry, 1 jade lizard at 1.06 cr +$106.00 Opening fees, estimated -$4.49 Credit after fees +$101.51");
    expect(t).toContain("Most it can lose -$298.49 Kept if it ends above 108 +$1.51 Buying power it uses $294.00");
    expect(t).toContain("Breaks even at 93.98, nothing above");
    expect(t).toContain("about 1 time in 4, from the option’s price");
    expect(t).toContain("lost if it ends below 91");
  });

  it("names both breakevens and the loss when it loses above", () => {
    payload = base([row("LOSE", { defined: loses(-2.49) })]);
    const t = text("?above=all");
    expect(t).toContain("between 95 and 107; above 108 you lose $2.49");
    expect(t).toContain("Lost if it ends above 108 -$2.49");
    expect(t).toContain("93.98 and 107.90");
    expect(t).not.toContain("no loss above");
  });

  it("shows both forms, the account's marked, and follows the one picked", () => {
    expect(text()).toContain("Put spread +$101.51 -$298.49 +$1.51 your account Cash-secured +$126.63 -$9,373.37 +$26.63 needs $9,470");
    const other = text("?pick=AAA&way=classic");
    expect(other).toContain("AAA jade lizard, cash-secured");
    expect(other).toContain("lost if the share goes to zero");
    payload = base([row("AAA", { accountForm: "classic" })]);
    expect(text()).toContain("holds less");
  });

  it("never carries a picked form to another name", () => {
    expect(text("?pick=GONE&way=classic")).toContain("AAA jade lizard, put spread");
  });

  it("draws the loss above the calls below the zero line", () => {
    const zero = (q: string) => Number(/class="is-zero"[^>]*y1="([\d.]+)"/.exec(html(q))![1]);
    const end = (q: string) => Number(/class="is-line" points="[^"]*,([\d.]+)"/.exec(html(q))![1]);
    expect(end("")).toBeLessThan(zero(""));
    payload = base([row("LOSE", { defined: loses(-60) })]);
    expect(end("?above=all")).toBeGreaterThan(zero("?above=all"));
  });

  it("marks the strikes sold and dashes the ones bought", () => {
    const h = html();
    expect(h.match(/pk-mark is-bought/g)).toHaveLength(2);
    expect(h).toContain("put you sell");
    expect(h).toContain("call you sell");
    expect(html("?pick=AAA&way=classic").match(/pk-mark is-bought/g)).toHaveLength(1);
  });

  it("gives the order in words, with no price in it", () => {
    expect(lizardOrder(row("AAA"), spread())).toBe("Sell 1 AAA Jan 15 95/91 put spread and 107/108 call spread to open, as one order");
    expect(lizardOrder(row("AAA"), secured())).toBe("Sell 1 AAA Jan 15 95 put and 107/108 call spread to open, as one order");
  });
});

describe("a list built before fees were counted", () => {
  const old = () => row("OLD", { classic: secured({ trade: null }), defined: spread({ trade: null }) });

  it("says so, draws no graph, and never claims it is safe above", () => {
    payload = base([old()]);
    const t = text();
    expect(t).toContain("before fees");
    expect(t).toContain("1 of 1 names shown");
    expect(t).toContain("+$106.00");
    expect(t).not.toContain("none loses money");
    expect(t).not.toContain("no loss above");
    expect(t).not.toContain("Loses money above the calls");
    expect(t).not.toContain("keeps only");
    expect(html()).not.toContain("pk-pay-plot");
  });

  it("still sizes the cash-secured form by what the account was judged on", () => {
    payload = base([row("OLD", { classic: secured({ trade: null, cashRequired: null }), defined: null, accountBp: 9471 })]);
    expect(text("?size=all")).toContain("needs $9,471");
  });
});

describe("a day with none", () => {
  it("names the closest: one reason away, the least lost above first", () => {
    const rows = [
      row("BIG", TOO_BIG),
      row("FAR", { defined: loses(-9) }),
      row("NEAR", { defined: loses(-2.49) }),
      row("BOTH", { defined: loses(-1), earnings: "in-trade" }),
    ];
    expect(closest(readAs(rows, "all"), OFF)).toMatchObject({ miss: "above", lizard: { row: { symbol: "NEAR" } } });
    payload = base(rows);
    const t = text();
    expect(t).toContain("0 of 4");
    expect(t).toContain("NEAR comes closest: it would lose $2.49 if the share ends above 108, after opening fees.");
    expect(t).toContain("Show NEAR anyway");
    expect(t).toContain("Show all 4");
  });

  it("says each other way one can just miss", () => {
    const only = (r: JadeLizardRow, q = "") => {
      payload = base([r]);
      return text(q);
    };
    expect(only(row("A", { earnings: "in-trade", earningsDate: "2027-01-08" }))).toContain("the company reports before expiry, on Jan 8");
    expect(only(row("A", { defined: spread({ passes: false }) }))).toContain("it trades too little to open as one order");
    expect(only(row("A", TOO_BIG))).toContain(
      "the account takes the put spread, which the list does not have for it, and cash-secured it needs $9,470",
    );
    expect(only(row("A"), "?least=10")).toContain("it keeps $1.51 if the share ends above 108, under your $10");
  });

  it("opens the switch that hid the closest one", () => {
    const one = (r: JadeLizardRow, q = "") => {
      payload = base([r]);
      const near = closest(readAs([r], "all"), { ...OFF, least: q.includes("least") ? 5 : 0 })!;
      const open = new URLSearchParams(q);
      for (const [k, v] of Object.entries(opens(near.lizard, near.miss, 5))) {
        if (v === null) open.delete(k);
        else open.set(k, v);
      }
      expect(names(`?${q}`)).toEqual([]);
      expect(names(`?${open}`)).toEqual([r.symbol]);
      return near.miss;
    };
    expect(one(row("A", TOO_BIG))).toBe("fit");
    expect(one(row("A", { earnings: "in-trade" }))).toBe("earnings");
    expect(one(row("A", { defined: spread({ passes: false }) }))).toBe("thin");
    expect(one(row("A", { defined: loses(-1) }))).toBe("above");
    expect(one(row("A"), "least=5")).toBe("least");
    expect(one(row("A", { defined: loses(-1) }), "least=5")).toBe("above");
  });

  it("counts a loss above and a least kept as one miss", () => {
    expect(closest(readAs([row("A", { defined: loses(-1) })], "all"), { ...OFF, least: 5 })?.miss).toBe("above");
  });

  it("names none when every one misses twice", () => {
    payload = base([row("A", { defined: loses(-1), earnings: "in-trade" })]);
    expect(text()).toContain("The switches above say why each one is hidden.");
    expect(text()).not.toContain("anyway");
    expect(text()).toContain("Show all 1");
  });

  it("does not say none fits when a search or a missing account left the page empty", () => {
    payload = base([row("A")]);
    expect(text("?q=zzz")).toContain("0 of 1 names shown");
    expect(text("?q=zzz")).toContain("No name left");
    payload = base([row("A", { accountForm: null, earnings: "in-trade" })], { account: null });
    expect(text()).toContain("No name left");
    expect(text()).not.toContain("that fit");
  });

  it("says why a day has no row at all", () => {
    payload = base([], { dropped: { "half-day session": 400 } });
    expect(text()).toContain("Half day, no list");
    payload = base([], { dropped: { "no 30-45 or 28-63 day monthly": 400 } });
    expect(text()).toContain("No jade lizard on this day’s list");
    expect(text()).toContain("No monthly in range");
    payload = base([], { built: false });
    expect(text()).toContain("No jade lizard list for this day");
  });

  it("says a segment is empty when every name is read in the other form", () => {
    expect(text("?form=classic")).toContain("No cash-secured jade lizard on this day’s list");
  });
});

describe("the standing words", () => {
  it("says no tested edge in every state", () => {
    const states: Array<[JadeLizardPayload | undefined, boolean]> = [
      [base([row("A")]), false],
      [base([row("A", TOO_BIG)]), false],
      [base([], { built: false }), false],
      [base([], { day: null, days: [] }), false],
      [undefined, false],
      [undefined, true],
    ];
    for (const [p, bad] of states) {
      payload = p;
      failed = bad;
      expect(text()).toContain("no tested edge");
    }
    expect(text()).toContain("The list could not be read");
  });

  it("states the rule and the failed test behind the ?", () => {
    const h = renderToString(<MemoryRouter>{lizardHelp(payload).body}</MemoryRouter>).replace(/<!-- -->/g, "");
    expect(h).toContain("Item 140");
    expect(h).toContain("$350 before fees");
  });
});

describe("the exit plan on the card", () => {
  it("is the picked form's; only the cash-secured one can lose more than its stop", () => {
    const of = (form: JadeLizardForm) => ({ ...form, exitPlan: exitPlan() });
    payload = base([row("AAA", { classic: of(secured()), defined: of(spread()) })], { planAccount: { name: null, netLiq: 10000 } });
    expect(text()).toMatch(/Exit plan .*risks \d\.\d% of account .*Take the gain buy back at 0\.78/);
    expect(text()).not.toContain("can lose more");
    expect(text("?pick=AAA&way=classic")).toContain("can lose more");
    expect(text()).toContain("exit at 0.78 or 3.12, out by Jan 29");
  });
});

describe("a list refreshed during the day", () => {
  it("reads no form as the account's, and says when that is checked", () => {
    const unjudged = [row("AAA", { accountForm: null, accountBp: null })];
    payload = base(unjudged, { ...REFRESHED, account: null });
    expect(text()).toMatch(/1 of 1 names shown checked against your account after 3:10 PM/);
    expect(text()).toContain("today so far Refreshed through the day");
    expect(text()).toContain("What fits your account is checked then. Until then names show cash-secured.");
    expect(text()).not.toMatch(/not sized|No form fits the account|your account Fits/);
    payload = base(unjudged, { account: null });
    expect(text()).toContain("not sized");
    expect(text()).toContain("No form fits the account");
    // With no name on it there is no first card, and the prices still carry their time and state.
    payload = base([], { ...LATE, account: null });
    expect(text()).toContain("refresh is late Two refreshes brought nothing");
    expect(text()).toContain("priced Jan 4, 10:45 AM");
    payload = base(unjudged, { ...LATE, account: null });
    expect(text()).toContain("refresh is late Two refreshes brought nothing");
  });
});
