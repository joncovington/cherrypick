import { afterEach, beforeEach, describe, it, expect, vi } from "vitest";
import { renderToString } from "react-dom/server";
import { MemoryRouter } from "react-router-dom";
import type { ManageTimeSpreads, TimeSpreadStructure, TimeSpreadTerm, TimeSpreadTrade, TimeSpreadsPayload } from "@console/shared";
import { joinAccount } from "../src/lib/timeSpreadView";
import { writePref } from "../src/lib/prefs";
import { exitPlan } from "./fixtures/exitPlan";

/**
 * The time-spreads tab: the join to the account's sizing, what each switch hides, which spread a name is read by,
 * and a day with none. Made-up names and figures; the tab decides nothing, so these are about what it shows.
 */

function row(over: Partial<TimeSpreadStructure>): TimeSpreadStructure {
  const name = over.underlying ?? "AAA";
  const label = over.label ?? `put calendar 2026-11-13/2026-12-18 100/100P`;
  return {
    underlying: name,
    kind: "put calendar",
    direction: "neutral",
    label,
    front: "2026-11-13",
    back: "2026-12-18",
    spot: 101.5,
    ratio: 1.3,
    ivRank: 0.5,
    sector: "Tech",
    earningsDate: "2026-12-01",
    longLeg: { strike: 100, right: (over.kind ?? "put").includes("call") ? "C" : "P", option: `${name}-L-${label}` },
    shortLeg: { strike: 100, right: (over.kind ?? "put").includes("call") ? "C" : "P", option: `${name}-S-${label}` },
    entryQuotes: [
      [4.1, 4.3],
      [1.6, 1.7],
    ],
    debitMid: 2.5,
    debitNatural: 2.7,
    gap: null,
    debitShareOfGap: null,
    frontIv: 0.6,
    backIv: 0.45,
    netDelta: 1.2,
    thetaDay: 9.5,
    pnlFlat: 120,
    pnlUp5: -40,
    pnlDown10: -150,
    losesUnchanged: false,
    breakeven: [94.1, 106.2],
    priceStop: [91, null],
    takeProfit: 3.2,
    valueStop: 1.28,
    rollBy: "2026-11-10",
    maxLoss: 250,
    units: null,
    binding: null,
    heldName: false,
    heldSector: false,
    bpAfterPct: null,
    ...over,
  };
}

const A = row({ underlying: "AAA" });
const B = row({ underlying: "AAA", kind: "call diagonal", direction: "bullish", label: "call diagonal 110/105C", debitMid: 1.5 });
const C = row({ underlying: "BBB", kind: "put diagonal", direction: "bearish", label: "put diagonal 90/95P", debitMid: 4, ratio: 1.1 });
const D = row({ underlying: "CCC", kind: "call calendar", label: "call calendar 50/50C", debitMid: 0.8 });

function account(over: Partial<ManageTimeSpreads> = {}): ManageTimeSpreads {
  return {
    sourceSession: "2026-11-06",
    takenAt: null,
    order: null,
    edge: null,
    deltaFilter: null,
    bpCapPct: 0.6,
    fits: [{ ...A, units: 2, heldSector: true }],
    fitsTotal: 1,
    tooBig: [{ ...C, units: 0, binding: "per-trade risk", heldName: true }],
    tooBigTotal: 2,
    dropped: {},
    error: null,
    ...over,
  };
}

describe("joinAccount", () => {
  it("marks each row by underlying + label: fits with its units, or the cap that stops it", () => {
    const got = joinAccount([A, C], account());
    expect(got[0]).toMatchObject({ state: "fits", units: 2, heldSector: true });
    expect(got[1]).toMatchObject({ state: "stopped", binding: "per-trade risk", heldName: true });
  });

  it("falls back to the two option symbols when the label differs", () => {
    const renamed = { ...A, label: "renamed" };
    expect(joinAccount([renamed], account())[0]).toMatchObject({ state: "fits", units: 2 });
  });

  it("calls a row the evaluation does not itemise stopped-unlisted while its too-big total exceeds the list, else absent", () => {
    expect(joinAccount([D], account())[0]!.state).toBe("stopped-unlisted");
    expect(joinAccount([D], account({ tooBigTotal: 1 }))[0]!.state).toBe("absent");
  });

  it("leaves every row unmarked without an evaluation", () => {
    expect(joinAccount([A, C], null).map((v) => v.state)).toEqual(["unmarked", "unmarked"]);
  });

  it("does not treat a zero-unit row in fits as fitting", () => {
    expect(joinAccount([A], account({ fits: [{ ...A, units: 0 }] }))[0]!.state).toBe("stopped");
  });
});

/** The money after fees for a debit of `debit` dollars, `flat` if the share stays put. */
function trade(debit: number, flat: number, over: Partial<TimeSpreadTrade> = {}): TimeSpreadTrade {
  return {
    feeOpen: 2.24,
    feeClose: 0.24,
    maxLoss: debit + 2.24,
    flat,
    flatVolDown: flat - 30,
    volDrop: 0.05,
    best: flat + 20,
    bestAt: 100,
    breakeven: [94, 106.5],
    curve: [
      [85, -debit, -debit],
      [100, flat + 20, flat - 10],
      [101.5, flat, flat - 30],
      [115, -debit + 10, -debit],
    ],
    ...over,
  };
}
const leg = (strike: number, right: "C" | "P", option: string) => ({ strike, right, option });

/** AAA: a cheap calendar and a dearer diagonal, both sized. BBB: over the limit. CCC: too big. DDD: loses flat. */
const A1 = row({ underlying: "AAA", label: "a1", maxLoss: 200, trade: trade(200, 40) });
const A2 = row({
  underlying: "AAA",
  label: "a2",
  kind: "call diagonal",
  direction: "bullish",
  shortLeg: leg(110, "C", "a2s"),
  longLeg: leg(95, "C", "a2l"),
  maxLoss: 280,
  trade: trade(280, 15, { breakeven: [97, null] }),
});
const B1 = row({ underlying: "BBB", label: "b1", maxLoss: 299, trade: trade(299, 70) });
const C1 = row({ underlying: "CCC", label: "c1", maxLoss: 90, trade: trade(90, 20) });
const D1 = row({ underlying: "DDD", label: "d1", maxLoss: 60, trade: trade(60, -12), leveraged: "leveraged" });
const ALL = [D1, C1, B1, A2, A1];

const term = (symbol: string, over: Partial<TimeSpreadTerm> = {}): TimeSpreadTerm => ({
  symbol,
  ratio: 1.3,
  ivRank: 0.5,
  front: { expiration: "2026-11-13", dte: 7, iv: 0.6 },
  back: { expiration: "2026-12-18", dte: 42, iv: 0.46 },
  earningsDate: null,
  sector: null,
  fund: false,
  passes: true,
  why: [],
  ...over,
});
const failed = (symbol: string, ratio: number | null, ...why: string[]) => term(symbol, { ratio, passes: false, why });

let payload: TimeSpreadsPayload | undefined;
let isError = false;
vi.mock("../src/lib/api", async (importOriginal) => ({
  ...(await importOriginal<typeof import("../src/lib/api")>()),
  useTimeSpreads: () => ({ data: payload, isLoading: payload === undefined && !isError, isError, dataUpdatedAt: 0 }),
}));
const { TimeHead, TimeSpreadsTab, timeHelp } = await import("../src/pages/Screeners/TimeSpreadsTab");
const { between, capWords, crossed, reportWords, timeOrder } = await import("../src/pages/Screeners/TimeTrade");
const { NO_SPREAD, TIME_SORTS, applyFilters, byName, namesDropped, nearestNames, outranked } =
  await import("../src/pages/Screeners/timeRows");

const sized = (over: Partial<ManageTimeSpreads> = {}) =>
  account({
    fits: [A1, A2, B1, D1].map((s) => ({ ...s, units: 1 })),
    fitsTotal: 4,
    tooBig: [{ ...C1, units: 0, binding: "per-trade risk", heldName: true }],
    tooBigTotal: 1,
    ...over,
  });

function base(over: Partial<TimeSpreadsPayload> = {}): TimeSpreadsPayload {
  return {
    day: "2026-11-06",
    days: ["2026-11-06", "2026-11-05"],
    takenAt: "2026-11-06T15:30:00+00:00",
    complete: true,
    problem: null,
    order: null,
    universe: 7,
    read: 7,
    passing: 5,
    shortlist: ["AAA", "BBB", "CCC", "DDD", "EEE"],
    terms: [
      ...["AAA", "BBB", "CCC", "DDD", "EEE"].map((s) => term(s)),
      failed("FFF", 1.02, "front/back ratio under 1.15", "IV rank under 30%"),
      failed("GGG", 1.1, "front/back ratio under 1.15"),
    ],
    structures: ALL,
    dropped: { "fails the leg bars as one order": 3 },
    rule: { minRatio: 1.15, minIvRank: 0.3 },
    history: [
      { day: "2026-11-04", names: 0 },
      { day: "2026-11-05", names: 2 },
      { day: "2026-11-06", names: 4 },
    ],
    account: sized(),
    accountNote: null,
    error: null,
    ...over,
  };
}
const EMPTY: Partial<TimeSpreadsPayload> = {
  structures: [],
  passing: 0,
  terms: [failed("FFF", 1.02, "front/back ratio under 1.15", "IV rank under 30%"), failed("GGG", 1.1, "front/back ratio under 1.15")],
  universe: 2,
  read: 2,
  history: [
    { day: "2026-11-05", names: 2 },
    { day: "2026-11-06", names: 0 },
  ],
};

const html = (url = "/x") =>
  renderToString(
    <MemoryRouter initialEntries={[url]}>
      <TimeHead />
      <TimeSpreadsTab />
    </MemoryRouter>,
  ).replace(/<!-- -->/g, "");
const plain = (h: string) =>
  h
    .replace(/<[^>]+>/g, " ")
    .replace(/&#x27;/g, "'")
    .replace(/\s+/g, " ");
const page = (url?: string) => plain(html(url));
/** The rows in order, as "AAA: 100P put calendar". */
const rows = (url?: string) => [...html(url).matchAll(/class="pk-row"[^>]*aria-label="([^"]+)"/g)].map((m) => m[1]!);
const pressed = (url?: string) => /class="pk-row" aria-pressed="true" aria-label="([^"]+)"/.exec(html(url))?.[1];

beforeEach(() => {
  payload = base();
  isError = false;
});
afterEach(() => {
  void writePref("sort.time-spreads", undefined);
  void writePref("maxLoss.time-spreads", undefined);
});

describe("what is left", () => {
  const views = joinAccount(ALL, sized());
  const off = { allRisk: false, allSizes: false, hideFlatLosers: false, hideLeveraged: false, limit: 300, q: "" };

  it("counts every spread once, under the first reason that hides it, for every mix of switches", () => {
    for (let bits = 0; bits < 16; bits += 1)
      for (const q of ["", "A", "ZZZ"])
        for (const limit of [null, 100, 300]) {
          const f = { allRisk: !!(bits & 1), allSizes: !!(bits & 2), hideFlatLosers: !!(bits & 4), hideLeveraged: !!(bits & 8), limit, q };
          const got = applyFilters(views, f);
          expect(got.shown.length + Object.values(got.hidden).reduce((a, b) => a + b, 0)).toBe(ALL.length);
        }
    expect(applyFilters(views, off).hidden).toEqual({ over: 1, big: 1, flat: 0, leveraged: 0, unmatched: 0 });
  });

  it("judges the limit after the opening fee: a $299 debit can lose more than $300", () => {
    expect(applyFilters(views, off).over.map((v) => v.s.underlying)).toEqual(["BBB"]);
  });

  it("offers back only what one reason alone hides", () => {
    expect(applyFilters(views, off).big.map((v) => v.s.underlying)).toEqual(["CCC"]);
    expect(applyFilters(views, { ...off, q: "AAA" }).big).toEqual([]);
    expect(applyFilters(views, { ...off, q: "AAA" }).over).toEqual([]);
  });

  it("keeps a spread the account never sized, or with no loss to judge", () => {
    const got = applyFilters(joinAccount([row({ underlying: "HHH", maxLoss: null })], null), off);
    expect(got.shown).toHaveLength(1);
  });

  it("reads a name by its cheapest spread that is shown, and counts the others", () => {
    const got = byName(applyFilters(views, off).shown);
    expect(got.find((r) => r.v.s.underlying === "AAA")).toMatchObject({ v: { s: { label: "a1" } }, more: 1 });
  });

  it("never sorts by the volatility gap, theta or the estimate", () => {
    expect(TIME_SORTS.map((s) => s.id)).toEqual(["symbol", "debit", "front"]);
  });

  it("says why a name has no spread, once each", () => {
    const d = base();
    expect(namesDropped(d.terms, new Set(["AAA", "BBB", "CCC", "DDD"]), d.shortlist)).toEqual({
      [NO_SPREAD]: 1,
      "Front week not priced rich enough": 2,
    });
    expect(namesDropped([term("AAA"), term("BBB")], new Set(["AAA"]), ["AAA"])).toEqual({ [outranked(1)]: 1 });
    expect(namesDropped([failed("ZZZ", 1, "a new reason")], new Set(), [])).toEqual({ "a new reason": 1 });
  });

  it("puts the nearest name first and leaves out one with no ratio", () => {
    expect(nearestNames([failed("LOW", 0.9), failed("NONE", null), failed("TOP", 1.1)], 8).map((t) => t.symbol)).toEqual(["TOP", "LOW"]);
  });
});

describe("the time-spreads tab", () => {
  it("says no tested edge in every state", () => {
    const states: Array<Partial<TimeSpreadsPayload>> = [
      {},
      EMPTY,
      { day: null, days: [], structures: [], error: "no time-spread scan yet" },
      { error: "the scan could not be read", structures: [] },
    ];
    for (const s of states) {
      payload = base(s);
      expect(page()).toContain("no tested edge");
    }
    expect(page("/x?q=ZZZ")).toContain("no tested edge");
    payload = undefined;
    expect(page()).toContain("no tested edge");
    isError = true;
    expect(page()).toContain("no tested edge");
    expect(page()).toContain("The scan could not be read");
  });

  it("shows one row a name, A to Z, by its cheapest spread that fits", () => {
    expect(rows()).toEqual(["AAA: 100P put calendar", "DDD: 100P put calendar"]);
    const t = page();
    expect(t).toContain("3 of 5 spreads fit");
    expect(t).toContain("on 2 names, losing $300 at most each");
    expect(t).toContain("put calendar, +1");
    expect(t).toContain("-$202.24");
  });

  it("keeps a saved Cheapest order, and a saved order it no longer has falls back to A to Z", () => {
    void writePref("sort.time-spreads", { id: "debit", reversed: false });
    expect(rows().map((r) => r.slice(0, 3))).toEqual(["DDD", "AAA"]);
    void writePref("sort.time-spreads", { id: "ratio", reversed: false });
    expect(rows().map((r) => r.slice(0, 3))).toEqual(["AAA", "DDD"]);
  });

  it("brings each reason's spreads back with its switch, marked with the reason", () => {
    expect(rows("/x?risk=all").map((r) => r.slice(0, 3))).toEqual(["AAA", "BBB", "DDD"]);
    expect(page("/x?risk=all")).toContain("over limit");
    expect(page("/x?risk=all")).toContain("spreads shown");
    expect(rows("/x?size=all").map((r) => r.slice(0, 3))).toEqual(["AAA", "CCC", "DDD"]);
    const big = html("/x?size=all");
    expect(big).toContain("Too big for the account: it risks more than the account allows on one trade.");
    expect(big).toContain("you hold this name");
    expect(rows("/x?flat=hide").map((r) => r.slice(0, 3))).toEqual(["AAA"]);
    expect(rows("/x?leveraged=hide").map((r) => r.slice(0, 3))).toEqual(["AAA"]);
    expect(page()).toContain("leveraged fund");
    expect(page()).toContain("loses if it stays put");
  });

  it("remembers the loss limit, and the address outranks it", () => {
    void writePref("maxLoss.time-spreads", 100);
    expect(page()).toContain("Can lose more than $100");
    expect(page("/x?loss=500")).toContain("Can lose more than $500");
    expect(page("/x?loss=0")).not.toContain("Can lose more than");
  });

  it("chooses the list by kind and direction, so what they leave out is not counted as hidden", () => {
    expect(page("/x?structure=diagonal")).toContain("1 of 1 spreads fit");
    expect(rows("/x?structure=diagonal")).toEqual(["AAA: 110/95C call diagonal"]);
    expect(page("/x?direction=bullish")).toContain("1 of 1 spreads fit");
    expect(page("/x?direction=bearish")).toContain("No spread of this kind on this day’s list");
  });

  it("draws a picked spread that is not the cheapest, and never carries it to another name", () => {
    expect(page("/x?pick=AAA&spread=110-95C")).toContain("AAA 110/95 call diagonal");
    expect(page("/x?pick=AAA&spread=110-95C")).toContain("above 97");
    // DDD takes AAA's place once AAA is searched away: the spread picked on AAA must not follow.
    expect(page("/x?pick=AAA&spread=110-95C&q=DDD")).toContain("DDD 100 put calendar");
    expect(pressed("/x?pick=DDD&spread=110-95C")).toBe("DDD: 100P put calendar");
    // Nor when that name has a spread on the same strikes.
    payload = base({ structures: [...ALL, { ...A2, underlying: "DDD", label: "d2", trade: trade(280, 15) }], account: null });
    expect(page("/x?pick=AAA&spread=110-95C&q=DDD")).toContain("DDD 100 put calendar");
  });

  it("keeps the money adding up, after fees, on the picked spread", () => {
    const t = page("/x?pick=AAA");
    expect(t).toContain("Entry, 1 put calendar at 2.00 db -$200.00");
    expect(t).toContain("Opening fees, estimated -$2.24");
    expect(t).toContain("Most it can lose -$202.24");
    expect(t).toContain("Closing fees, estimated -$0.24 If the share stays put, closed Nov 13, after both fees +$40.00");
    expect(t).toContain("The same, volatility down 5 points +$10.00");
    expect(t).toContain("Makes money on Nov 13 between 94.00 and 106.50");
    expect(t).toContain("The front week is 1.30 times the back month; the rule wants 1.15.");
    expect(html("/x?pick=AAA")).toContain('class="is-lower"');
  });

  it("offers the order in words, with no price in it", () => {
    expect(timeOrder(A1)).toBe("Buy 1 AAA Nov 13 / Dec 18 100 put calendar to open");
    expect(timeOrder(A2)).toBe("Buy 1 AAA Nov 13 110 / Dec 18 95 call diagonal to open");
    expect(html()).not.toMatch(/<button[^>]*>(place|stage|send)/i);
  });

  it("shows an older scan before fees, says so, and draws no graph", () => {
    payload = base({ structures: [row({ underlying: "AAA", label: "a1", maxLoss: 200, pnlFlat: 45 })], account: null });
    const h = html();
    expect(h).toContain(">before fees<");
    expect(plain(h)).toContain("-$200.00");
    expect(h).not.toContain("pk-pay-plot");
    expect(plain(h)).toContain("Leveraged funds not known");
    // The limit was read without the fee, so nothing may say it was counted.
    expect(plain(h)).toContain("losing $300 at most each, before fees");
    expect(h).not.toContain("with the opening fee");
    expect(plain(h)).not.toContain("Opening fees");
  });

  it("does not say a spread fits when nothing sized it", () => {
    payload = base({ account: null, accountNote: "no manage evaluation for 2026-11-06" });
    expect(page()).toContain("4 of 5 spreads shown");
    expect(page()).toContain("not sized");
    expect(html()).not.toContain("fits 1");
  });

  it("says when the sizing read another day's scan, and when the account is past its stress limit", () => {
    payload = base({ account: sized({ sourceSession: "2026-11-05", stressHold: true }) });
    expect(page()).toContain("sized on Nov 5");
    expect(page()).toContain("account over its stress limit");
  });

  it("says what stops the spreads when none is left, and offers them", () => {
    payload = base({ structures: [C1, B1] });
    const t = page();
    expect(t).toContain("1 spread is inside your $300 limit, but too big for the account: it risks more than the account allows");
    expect(t).toContain("Show the 1 too big for the account");
    expect(t).toContain("Show all 2");
    // With the limit's switch off, one past the limit is among them: nothing may say they are inside it.
    payload = base({ structures: [C1, B1], account: sized({ fits: [], tooBig: [], tooBigTotal: 2 }) });
    expect(page("/x?risk=all")).toContain("2 spreads are left, but too big for the account");
    payload = base({ structures: [B1] });
    expect(page()).toContain("BBB comes closest to your limit: one of its spreads can lose $301.24, over $300.");
  });

  it("on a day with none, says why, how near the names came and the last day with some", () => {
    payload = base(EMPTY);
    const t = page();
    expect(t).toContain("0 of 2 names have a spread");
    expect(t).toContain("no name passed");
    expect(t).toMatch(/Go to Thu, Nov 5, the last day with spreads/);
    expect(t).toContain("not rich enough, options cheap");
    expect(t.indexOf("GGG")).toBeLessThan(t.indexOf("FFF"));
    expect(t).toContain("1.15, what the rule needs");
    expect(t).toContain("1 of 2 sessions had at least one");
    payload = base({ ...EMPTY, passing: 1, terms: [term("AAA"), ...EMPTY.terms!], shortlist: ["AAA"], universe: 5 });
    expect(page()).toContain("1 name passed, but no spread was usable");
    expect(page()).toContain("Not read that day");
  });

  it("marks a name whose next report has no date, and not a fund", () => {
    expect(page()).not.toContain("earnings date?");
    payload = base({ structures: [{ ...A1, earningsDate: null }] });
    expect(page()).toContain("earnings date?");
    payload = base({ structures: [{ ...A1, earningsDate: null }], terms: [term("AAA", { fund: true })] });
    expect(page()).not.toContain("earnings date?");
  });

  it("offers no jump when no scan it has found any", () => {
    payload = base({
      ...EMPTY,
      history: [
        { day: "2026-11-05", names: 0 },
        { day: "2026-11-06", names: 0 },
      ],
    });
    expect(page()).not.toContain("the last day with spreads");
  });

  it("keeps the audit of what was left out behind the ?", () => {
    const h = plain(renderToString(<MemoryRouter>{timeHelp(base()).body}</MemoryRouter>));
    expect(h).toContain("3 fails the leg bars as one order");
    expect(h).toContain("item 54");
  });
});

describe("the picked trade's words", () => {
  it("says which side a trade does not lose on", () => {
    expect(between([94, 106])).toBe("94.00 and 106.00");
    expect(between([null, 106])).toBe("below 106.00");
    expect(between(null)).toBeNull();
  });

  it("puts the zero crossing on the line, so gain and loss meet at it", () => {
    expect(
      crossed([
        [0, -10],
        [10, 10],
      ]),
    ).toEqual([
      [0, -10],
      [5, 0],
      [10, 10],
    ]);
  });

  it("never reads a past report as a date still to come", () => {
    expect(reportWords(row({ earningsDate: "2027-01-20" }), null)).toBe("after both expiries, Jan 20");
    expect(reportWords(row({ earningsDate: "2026-10-01" }), null)).toBe("last one Oct 1, next not posted");
    expect(reportWords(row({ earningsDate: null }), term("AAA", { fund: true }))).toBe("none, a fund");
    expect(reportWords(row({ earningsDate: null }), null)).toBe("date not posted");
  });

  it("shows a cap it does not know as manage wrote it", () => {
    expect(capWords("a new cap")).toBe("a new cap");
  });
});

describe("the exit plan on the card", () => {
  it("takes the place of the old levels, and names the option that expires", () => {
    const plan = exitPlan({ kind: "debit", timeExit: { ...exitPlan().timeExit!, rule: "expiry", count: 3 } });
    payload = base({ structures: [{ ...A1, exitPlan: plan }] });
    const t = page();
    expect(t).toMatch(/Exit plan .*Take the gain buy back at 0\.78/);
    expect(t).toMatch(/before the short (put|call) expires/);
    expect(t).not.toMatch(/Take profit at|Give up at|Close or roll by/);
  });
});
