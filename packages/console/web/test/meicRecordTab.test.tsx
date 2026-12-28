import { describe, expect, it } from "vitest";
import { renderToString } from "react-dom/server";
import { MemoryRouter } from "react-router-dom";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import type { MeicCut, MeicRecord, MeicRecordArm, MeicRecordDay, MeicRecordMarket } from "@console/shared";
import { changesOn, countedArms, pathFacts, pathOf, periodsOf, roundAxis, tickWord, ticksOf } from "../src/lib/meicRecord";
import { CutsCard, MovesCard, RecordBody, WinsCard, answered, recordRead, verdict } from "../src/pages/Meic/MeicRecord";

/** MEIC's performance tab: the figures it works out itself, and what each card says of the arm picked. */

const html = (el: React.ReactElement) =>
  renderToString(
    <QueryClientProvider client={new QueryClient()}>
      <MemoryRouter>{el}</MemoryRouter>
    </QueryClientProvider>,
  ).replace(/<!--\s*-->/g, "");
const text = (el: React.ReactElement) =>
  html(el)
    .replace(/<[^>]+>/g, " ")
    .replace(/&#x27;/g, "'")
    .replace(/\s+/g, " ");

const cut = (over: Partial<MeicCut> = {}): MeicCut => ({
  condors: 40,
  sessions: 20,
  net: 800,
  perCondor: 20,
  range: [-10, 50],
  sign: "unclear",
  ...over,
});
const arm = (name: string, over: Partial<MeicRecordArm> = {}): MeicRecordArm => ({
  ...cut(),
  arm: name,
  group: null,
  retired: false,
  vsControl: { sessions: 20, diff: 5, range: [-3, 13], sign: "unclear" },
  ...over,
});
const day = (date: string, net: number | null, condors = 2): MeicRecordDay => ({ date, net, condors });
const DAYS = [day("2026-11-30", 300), day("2026-12-01", -500), day("2026-12-02", 100), day("2026-12-09", 900)];
const record = (over: Partial<MeicRecord> = {}, own: Partial<MeicRecord["own"]> = {}): MeicRecord => ({
  mode: "paper",
  arms: [
    arm("pm", { sign: "up", range: [5, 35], vsControl: { sessions: 20, diff: 9, range: [2, 16], sign: "up" } }),
    arm("bp", { perCondor: -4, net: -160 }),
    arm("control", { group: "control", vsControl: null }),
    arm("advised:old", { group: "advised" }),
    arm("gone", { retired: true, sessions: 2, range: null, sign: "few" }),
  ],
  pool: cut({ condors: 120 }),
  since: "2026-11-30",
  own: {
    ...cut(),
    gross: 1000,
    fees: 200,
    oneLot: true,
    days: DAYS,
    outcomes: { wins: 30, losses: 10, avgWin: 60, avgLoss: -100, breakEvenPct: 62.5, profitFactor: 1.8 },
    ratios: { sharpe: 1.234, sortino: 2, calmar: 3, recovery: 4, sessions: 40, thin: false },
    byEntry: [{ key: "early", ...cut() }],
    changes: [],
    unread: [],
    ...own,
  },
  ...over,
});
const market = (over: Partial<MeicRecordMarket> = {}): MeicRecordMarket => ({
  mode: "paper",
  moves: {
    error: null,
    priced: 38,
    unpriced: 2,
    winners: { n: 29, q: [-90, -40, -10] },
    losers: { n: 9, q: [10, 30, 70] },
    losersAhead: 3,
  },
  trend: { error: null, cuts: [{ key: "range", ...cut({ sign: "up", range: [4, 36] }) }] },
  ...over,
});
const body = (
  x: MeicRecord,
  o: { arm?: string | null; market?: MeicRecordMarket | null; loading?: boolean; live?: boolean; error?: string } = {},
) => (
  <RecordBody
    x={x}
    market={o.market === undefined ? market() : o.market}
    marketError={o.error ?? null}
    arm={o.arm ?? null}
    onArm={o.live === true ? null : () => undefined}
    onPaper={o.live === true ? () => undefined : undefined}
    loading={o.loading}
  />
);

describe("what the page asks for", () => {
  const scope = { day: null, symbol: "XSP", profile: "bp", era: "sample" };
  it("carries every filter in the address, and in the name the answer is kept under", () => {
    for (const what of ["record", "record/market"] as const) {
      const one = recordRead(what, "paper", scope);
      expect(one.url).toBe(`/api/meic/${what}?mode=paper&symbol=XSP&era=sample&profile=bp`);
      const others = [
        recordRead(what, "live", scope),
        recordRead(what, "paper", { ...scope, symbol: null }),
        recordRead(what, "paper", { ...scope, era: "ALL" }),
        recordRead(what, "paper", { ...scope, profile: null }),
      ];
      for (const o of others) {
        expect(o.url).not.toBe(one.url);
        expect(o.key).not.toEqual(one.key);
      }
      // Only another arm of the same ledger, symbol and era may stand in while the next one loads.
      expect(others.map((o) => o.key[2] === one.key[2])).toEqual([false, false, false, true]);
    }
  });
});

it("takes the last arm's answer for no answer", () => {
  expect(answered({ data: 1, isPlaceholderData: true })).toBeNull();
  expect(answered({ data: 1, isPlaceholderData: false })).toBe(1);
  expect(answered({ isPlaceholderData: false })).toBeNull();
});

describe("the path", () => {
  it("adds the days up, and starts its high at zero", () => {
    expect(pathOf([day("a", -50), day("b", 80), day("c", -10)]).map((p) => [p.soFar, p.below])).toEqual([
      [-50, -50],
      [30, 0],
      [20, -10],
    ]);
  });
  it("loses no cents to rounding", () => {
    const path = pathOf(Array.from({ length: 100 }, (_, i) => day(String(i), 0.004)));
    expect(path[99]!.soFar).toBe(0.4);
    expect(
      periodsOf(
        Array.from({ length: 5 }, (_, i) => day(`2026-12-0${String(7 + (i % 3))}`, 0.004)),
        "week",
      )[0]!.net,
    ).toBe(0.02);
  });
  it("stops before a day without a net", () => {
    expect(pathOf([day("a", 5), day("b", null), day("c", 5)])).toHaveLength(1);
  });
  it("says how deep it fell, how long since the high, and what a bad day costs", () => {
    const facts = pathFacts(pathOf(DAYS))!;
    expect(facts).toMatchObject({ deepest: -500, at: 1, since: 0, worstTenth: -500 });
    expect(facts.worst.date).toBe("2026-12-01");
    expect(pathFacts(pathOf(DAYS.slice(0, 3)))!.since).toBe(2);
    const twenty = pathOf(Array.from({ length: 20 }, (_, i) => day(String(i), i - 10)));
    expect(pathFacts(twenty)!.worstTenth).toBe(-9.5);
    expect(pathFacts([])).toBeNull();
  });
  it("marks a change on its first session, once a session, and none before the record", () => {
    const path = pathOf(DAYS);
    const c = (date: string, key: string) => ({ date, key, note: null });
    expect(changesOn(path, [c("2026-12-03", "stop_rule_changed")])).toEqual([
      { i: 3, date: "2026-12-03", words: "stop rule changed", all: "stop rule changed" },
    ]);
    expect(changesOn(path, [c("2026-12-02", "gate_changed"), c("2026-12-02", "stop_changed")])).toMatchObject([
      { i: 2, words: "2 rules changed", all: "gate changed, stop changed" },
    ]);
    expect(changesOn(path, [c("2026-11-01", "gate_changed"), c("2027-01-01", "gate_changed")])).toEqual([]);
  });
});

describe("the periods and the scales", () => {
  it("adds days up by week from Monday, and by month", () => {
    expect(periodsOf(DAYS, "week").map((p) => [p.start, p.net, p.condors])).toEqual([
      ["2026-11-30", -100, 6],
      ["2026-12-07", 900, 2],
    ]);
    expect(periodsOf([day("2026-12-06", 1), day("2026-12-07", 2)], "week").map((p) => p.start)).toEqual(["2026-11-30", "2026-12-07"]);
    expect(periodsOf(DAYS, "month").map((p) => [p.start, p.net])).toEqual([
      ["2026-11-01", 300],
      ["2026-12-01", 500],
    ]);
    expect(periodsOf(DAYS, "day")).toHaveLength(4);
    expect(periodsOf([day("2026-12-07", 1), day("2026-12-08", null)], "week")[0]!.net).toBeNull();
  });
  it("holds every figure on a round axis", () => {
    expect([roundAxis([12, -161]), roundAxis([99]), roundAxis([]), roundAxis([-30])]).toEqual([200, 100, 1, 30]);
    expect(ticksOf(-1070, 153)).toEqual([-1250, -1000, -750, -500, -250, 0, 250]);
    expect(ticksOf(0, 0)[0]).toBe(0);
    expect(ticksOf(200, 900)[0]).toBe(0);
  });
  it("names a gridline in full", () => {
    expect([-1250, 0, 2500, 250, 20000].map(tickWord)).toEqual(["-$1.25k", "$0", "+$2.5k", "+$250", "+$20k"]);
  });
});

describe("the arm list", () => {
  it("counts the arms clear of zero, and what of the rest", () => {
    const signs = (...s: Array<MeicRecordArm["sign"]>) => verdict(s.map((sign, i) => arm(String(i), { sign })));
    expect(signs("up", "unclear", "few")).toEqual({ up: 1, of: 3, rest: "the other 2 can't be told yet" });
    expect(signs("unclear", null).rest).toBe("none can be told yet");
    expect(signs("up", "down", "unclear").rest).toBe("1 clearly losing, 1 can't be told yet");
    expect(signs("up").rest).toBe("");
  });
  it("counts retired arms only where every arm has retired", () => {
    const { arms } = record();
    expect(countedArms(arms).counted.map((a) => a.arm)).toEqual(["pm", "bp"]);
    expect(countedArms(arms).retired.map((a) => a.arm)).toEqual(["gone"]);
    const old = arms.map((a) => ({ ...a, retired: true }));
    expect(countedArms(old)).toMatchObject({ counted: [{ arm: "pm" }, { arm: "bp" }, { arm: "gone" }], retired: [] });
  });
  it("leads with them, says who is pooled, and folds past studies and retired arms until picked", () => {
    const all = text(body(record()));
    expect(all).toContain("1 of 2 arms clearly making money the other 1 can't be told yet");
    expect(all).toContain("all 2 arms and 1 retired 20 120");
    expect(all).toContain("since Nov 30");
    expect(all).toContain("+$9.00 ahead");
    expect(all).toContain("1 past study");
    expect(all).toContain("1 retired arm");
    expect(all).not.toContain("old 20 40");
    expect(all).not.toContain("gone");
    expect(text(body(record(), { arm: "advised:old" }))).toContain("old 20 40");
    expect(text(body(record(), { arm: "gone" }))).toContain("gone retired 2 40");
  });
  it("reads one live arm alone, against nothing", () => {
    const one = body(record({ mode: "live", arms: [arm("pm", { vsControl: null })] }), { live: true, arm: "pm" });
    const live = text(one);
    expect(html(one)).not.toContain("rc-novs");
    expect(live).toContain("Is it clearly making money?");
    expect(live).toContain("+$20.00 net per condor can't be told yet: its 90% range holds zero");
    expect(live).not.toMatch(/all \d arms|Against control|\$\S+ ahead/);
    const none = text(body(record({ mode: "live", arms: [] }, { condors: 0, days: [] }), { live: true, arm: "pm" }));
    expect(none).toContain("No live condor has closed here yet");
    expect(none).toContain("Open the paper record");
    expect(none).not.toContain("How it got there");
  });
});

describe("the cards of the arm picked", () => {
  it("each name the arm they read, and so does every question", () => {
    const one = text(body(record(), { arm: "bp" }));
    expect(one).toContain("What did bp go through to get there?");
    for (const title of ["How it got there", "Wins against losses", "Before the end", "Net by week", "By time and trend"]) {
      const from = one.indexOf(title);
      expect([title, one.slice(from, from + 90)]).toEqual([title, expect.stringMatching(/ bp /)]);
    }
    expect(text(body(record()))).toContain("What did the arms go through to get there?");
  });
  it("wait while another arm loads, and never show one's prices under another's name", () => {
    const wait = text(body(record(), { arm: "bp", loading: true }));
    expect(wait).toContain("1 of 2");
    expect(wait).not.toMatch(/How it got there|of condors won/);
    const half = text(body(record(), { arm: "bp", market: null }));
    expect(half).toContain("75.0% of condors won");
    expect(half).toContain("before 11:00");
    expect(half).not.toMatch(/at their worst|sideways/);
  });
  it("say why where core could not answer", () => {
    const bad = text(body(record(), { market: null, error: "no core here" }));
    expect(bad).toContain("the prices could not be read: no core here");
    expect(bad).toContain("the SPX trend could not be read: no core here");
  });
  it("set the wins against what they must be, and keep the other ratios behind a press", () => {
    const wins = text(<WinsCard x={record()} arm={null} colour="red" />);
    expect(wins).toContain("75.0% of condors won it takes 62.5% to break even");
    expect(wins).toContain("Made for each $1 lost $1.80");
    expect(wins).toContain("Sharpe, a year 1.23");
    expect(wins).toContain("Every ratio");
    expect(wins).not.toContain("Sortino, a year 2");
    const thin = { sharpe: 5, sortino: null, calmar: null, recovery: null, sessions: 8, thin: true };
    expect(html(<WinsCard x={record({}, { ratios: thin })} arm={null} colour="red" />)).toContain('title="only 8 sessions"');
    expect(html(<WinsCard x={record()} arm={null} colour="red" />)).toContain("is-worthless");
    const short = { wins: 6, losses: 4, avgWin: 10, avgLoss: -30, breakEvenPct: 75, profitFactor: 0.5 };
    expect(html(<WinsCard x={record({}, { outcomes: short })} arm={null} colour="red" />)).toContain("is-stopped");
  });
  it("say how far condors moved, and when none has prices", () => {
    const moved = text(<MovesCard m={market().moves} arm={null} colour="red" />);
    expect(moved).toContain("Winners 29 condors, at their worst -$40.00");
    expect(moved).toContain("Losers 9 condors, at their best +$30.00");
    expect(moved).toContain("Losers once ahead by half their credit 33%");
    expect(moved).toContain("Condors with no usable prices 2");
    const none = { error: null, priced: 0, unpriced: 7, winners: null, losers: null, losersAhead: 0 };
    expect(text(<MovesCard m={none} arm={null} colour="red" />)).toContain("No prices for these condors None of these 7 condors");
  });
  it("cut by time and trend, coloring only a range clear of zero, and warn only where a reading is missing", () => {
    const cuts = <CutsCard x={record()} trend={market().trend} arm={null} colour="red" />;
    expect(text(cuts)).toContain("sideways 20");
    expect(html(cuts).match(/rg-range is-worthless/g)).toHaveLength(1);
    expect(text(cuts)).not.toContain("readings missing");
    const gaps = record({}, { unread: [{ reading: "gex", condors: 3 }] });
    expect(text(<CutsCard x={gaps} trend={market().trend} arm={null} colour="red" />)).toContain("readings missing");
  });
  it("read n/r where a condor has no fees, and say where the chart stops", () => {
    const gap = record(
      {},
      {
        net: null,
        fees: null,
        perCondor: null,
        range: null,
        sign: null,
        outcomes: null,
        days: [DAYS[0]!, day("2026-12-01", null), DAYS[2]!],
      },
    );
    const all = text(body(gap));
    expect(all).toContain("fees missing");
    expect(all).toMatch(/n\/r net 40 condors/);
    expect(all).toContain("Furthest below its high n/r");
    expect(all).toContain("Best week n/r");
    expect(all).toContain("a win cannot be told from a loss");
  });
});
