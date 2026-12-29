import { describe, it, expect, vi } from "vitest";
import { renderToString } from "react-dom/server";
import { MemoryRouter } from "react-router-dom";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import type {
  LadderArmStep,
  LadderDecisions,
  LadderDecisionsArm,
  LadderLiveDecisions,
  LadderLiveStep,
  LadderLogEntry,
  LadderOrderRow,
} from "@console/shared";

vi.mock("../src/lib/prefs", () => ({
  useBoolPref: () => false,
  usePrefsSync: () => undefined,
  usePrefsVersion: () => 0,
  writePref: async () => undefined,
  getPref: () => undefined,
}));

const page = await import("../src/pages/Ladder/LadderDecisionsTab");
const say = await import("../src/pages/Ladder/ladderDecisionWords");

/** The decisions tab, paper and live: every fund, price, count and time here is invented. */
const html = (el: React.ReactElement) =>
  renderToString(
    <QueryClientProvider client={new QueryClient()}>
      <MemoryRouter>{el}</MemoryRouter>
    </QueryClientProvider>,
  ).replace(/<!--\s*-->/g, "");
const words = (el: React.ReactElement) =>
  html(el)
    .replace(/<[^>]+>/g, " ")
    .replace(/&#x27;/g, "'")
    .replace(/\s+/g, " ")
    .replace(/ ([.,])/g, "$1");

const DAY = "2026-12-15";
const entry = (over: Partial<LadderLogEntry>): LadderLogEntry => ({
  at: "10:12",
  to: null,
  kind: "bought",
  code: null,
  symbol: "BBBX",
  side: null,
  shares: 5,
  price: 37.6,
  value: -188,
  checks: null,
  orders: 1,
  routine: false,
  ...over,
});
const step = (n: number, price: number, over: Partial<LadderLiveStep> = {}): LadderLiveStep => ({
  step: n,
  price,
  state: "waiting",
  at: null,
  why: null,
  shares: null,
  value: null,
  ...over,
});
const order = (over: Partial<LadderOrderRow> = {}): LadderOrderRow => ({
  side: "buy",
  symbol: "BBBX",
  shares: 5,
  price: 37.6,
  step: 1,
  placed_date: DAY,
  placed_at: "09:00",
  end: "day_end",
  ended_date: DAY,
  fill_price: null,
  ...over,
});
const common = {
  ok: true as const,
  date: DAY,
  sessions: { all: [DAY], prev: null, next: null, latest: DAY },
  today: { date: DAY, session: true },
  hours: { start: "09:00", end: "19:00" },
  half_day: false,
};
const live = (over: Partial<LadderLiveDecisions> = {}): LadderLiveDecisions => ({
  ...common,
  mode: "live",
  arm: "session",
  dry_run: false,
  since: "2026-12-02",
  funds: [
    {
      symbol: "BBBX",
      low: 37.4,
      low_at: "10:11",
      ref_close: 40,
      bid: 38.1,
      steps: [step(1, 37.6, { state: "bought", at: "10:12", shares: 5, value: -188 }), step(2, 35.34)],
    },
  ],
  skips_known: true,
  skips: [],
  skip_sessions: 9,
  counted: true,
  idle_sessions: [],
  log: [entry({})],
  orders: [order({ end: "filled", fill_price: 37.6 }), order(), order({ end: "cancel_refused" }), order({ side: "sell", end: "resting" })],
  alerts: [],
  watch: { from: "09:00", to: "14:40", until: "19:00", minutes: 340, full: 340, gaps: [], lanes: [], scattered: [] },
  ...over,
});
const armStep = (over: Partial<LadderArmStep> = {}): LadderArmStep => ({
  state: "waiting",
  price: 47,
  at: null,
  why: null,
  held: 1,
  cap: 3,
  bought: 0,
  ...over,
});
const arm = (name: string, over: Partial<LadderDecisionsArm> = {}): LadderDecisionsArm => ({
  arm: name,
  enabled: true,
  since: "2026-11-03",
  sessions: 28,
  steps: { AAAX: armStep(), BBBX: armStep({ state: "bought", price: 37.6, at: "10:12", held: 2, bought: 1 }) },
  skips: { name_cap_full: 0, arm_cap_full: 0, group_cap_full: 0, dollar_ceiling: 0, lot_too_small: 0 },
  log: [entry({})],
  ...over,
});
const paper = (arms: LadderDecisionsArm[], over: Partial<LadderDecisions> = {}): LadderDecisions => ({
  ...common,
  mode: "paper",
  live_arm: "session",
  twin_arm: "live-shadow",
  funds: [
    { symbol: "AAAX", low: 49, low_at: "10:00" },
    { symbol: "BBBX", low: 37.4, low_at: "10:11" },
  ],
  arms,
  skipped: 0,
  watch: { from: "09:00", to: "14:40", until: "19:00", minutes: 340, full: 325, checked: 340, gaps: [], quotes: { AAAX: [], BBBX: [] } },
  ...over,
});
const wrap = <T,>(data: T) => ({ ok: true, data, error: null });
const liveWords = (d: LadderLiveDecisions) => words(<page.LadderLiveDecisionsView res={wrap(d)} />);
const paperEl = (d: LadderDecisions, picked: string | null = null) => (
  <page.LadderPaperDecisionsView res={wrap(d)} arm={picked} onArm={() => undefined} />
);

describe("live: buys skipped", () => {
  it("says what the price reached, and names each step's state", () => {
    const out = liveWords(live());
    expect(out).toContain("0 buys skipped The price reached 1 step, and a lot was bought there.");
    expect(out).toContain("Step 1 37.60 Bought at 10:12 AM 5 shares, -$188.00");
    expect(out).toContain("Step 2 35.34 Not reached day low 37.40, 5.8% above it");
    expect(out).toContain("In 9 sessions, every step the price reached has a lot.");
  });

  it("names a skipped buy, its reason and its day", () => {
    const skip = { date: "2026-12-09", symbol: "BBBX", at: "13:14", step: 1, price: 36.1, low: 35.9, why: "settled_cash_short" };
    const out = liveWords(live({ skips: [skip] }));
    expect(out).toContain("1 buy skipped The price reached a buy step and no lot was bought, in 9 sessions.");
    expect(out).toContain("Not enough settled cash 1");
    expect(out).toContain("Dec 9 1:14 PM step 36.10 Not enough settled cash low 35.90");
  });

  it("never reads zero skips where they cannot be worked out, or before the first order", () => {
    const none = liveWords(live({ skips_known: false }));
    expect(none.match(/Not known/g)).toHaveLength(2);
    expect(none).not.toContain("buys skipped The price");
    const before = liveWords(live({ since: null, orders: [], skip_sessions: 0 }));
    expect(before).toContain("Live has sent no order.");
    expect(before).not.toContain("every step the price reached has a lot");
  });

  it("never reads zero skips for a session live could not buy in", () => {
    const day = (over: Partial<LadderLiveDecisions>) => liveWords(live({ counted: false, ...over }));
    expect(day({})).toContain("Not counted No check has been able to place an order yet. The price reached 1 step");
    expect(day({ half_day: true })).toContain("Not counted It buys nothing on a half day.");
    expect(day({ date: "2026-12-01" })).toContain("Not counted Live had sent no order yet.");
    expect(day({ date: "2026-12-10" })).toContain("Not counted No check in this session could place an order.");
    expect(day({}).match(/0 buys skipped/g)).toHaveLength(1); // the card since live began
  });

  it("says a full fund rests no buy at a step still ahead", () => {
    const s = step(2, 35.34, { why: "name_cap_full" });
    expect(say.stepWords(s, 37.4, [s], true)).toEqual(["Not reached", "waits for a sale"]);
    expect(say.stepWords(s, 37.4, [s], false)).toEqual(["Not reached", ""]);
    expect(say.stepWords(step(2, 35.34), null, [], false)[0]).toBe("No price");
  });

  it("names the sessions it left out because live could not buy in them", () => {
    expect(liveWords(live({ idle_sessions: ["2026-12-03", "2026-12-04"] }))).toContain("2 sessions not counted");
  });

  it("does not call a reached step with no lot 'not reached'", () => {
    const steps = [step(1, 38, { state: "skipped", at: "10:00", why: "no_check" }), step(2, 37.5), step(3, 35)];
    expect(say.stepWords(steps[0]!, 37.4, steps, true)).toEqual(["at 10:00 AM", "No check ran"]);
    expect(say.stepWords(steps[1]!, 37.4, steps, true)).toEqual(["Reached", "after step 1 was skipped"]);
    expect(say.stepWords(steps[2]!, 37.4, steps, true)[0]).toBe("Not reached");
    expect(say.stepWords(step(1, 38), 37.4, [], true)).toEqual(["Reached", "no fill on record yet"]);
    expect(say.stepWords(step(1, 38), 37.4, [], false)).toEqual(["Reached", "no lot on record"]);
    expect(page.stepsSaid({ funds: [{ ...live().funds[0]!, steps }] })).toBe("The price reached 2 steps. No lot was bought.");
  });

  it("folds the far steps into one row and keeps every reached one", () => {
    const steps = [38, 37.5, 35, 33, 31, 29].map((p, i) => step(i + 1, p));
    const [shown, rest] = page.shownSteps(steps, 37.4);
    expect(shown.map((s) => s.step)).toEqual([1, 2, 3, 4]);
    expect(rest.map((s) => s.step)).toEqual([5, 6]);
    expect(page.shownSteps(steps.slice(0, 5), 37.4)[1]).toEqual([]);
  });

  it("never says a step was not reached on a session with no price", () => {
    const steps = [38, 36, 34, 32, 30].map((p, i) => step(i + 1, p));
    const out = liveWords(live({ funds: [{ ...live().funds[0]!, low: null, bid: null, steps }] }));
    expect(out).toContain("3–5 34.00 No price");
    expect(out).not.toContain("Not reached");
  });

  it("leaves out a price label that would touch another", () => {
    expect(page.labelled([100, 95, 80], (v) => v)).toEqual([100, 80]);
  });
});

describe("live: the log and the orders", () => {
  it("keeps its daily notes, and a note an alert repeats, for the whole log", () => {
    const log = [
      entry({}),
      entry({ kind: "no_buy", code: "name_cap_full", routine: true }),
      entry({ kind: "no_buy", code: "cash_unreadable", at: "11:00", to: "11:05" }),
      entry({ kind: "alert", code: "cash_unreadable", at: "11:00", to: "11:05" }),
      entry({ kind: "no_buy", code: "drawdown_breaker" }),
    ];
    expect(page.mainLog(log).map((e) => [e.kind, e.code])).toEqual([
      ["bought", null],
      ["alert", "cash_unreadable"],
      ["no_buy", "drawdown_breaker"],
    ]);
    expect(liveWords(live({ log }))).toContain("Every entry 5");
    expect(liveWords(live())).not.toContain("Every entry");
  });

  it("spells every kind of entry", () => {
    const of = (over: Partial<LadderLogEntry>) => say.logWords(entry(over), true);
    expect(of({}).what).toBe("5 BBBX at 37.60, -$188.00");
    expect(of({ kind: "sold", price: 39.1, value: 7.46, code: "target_gain" })).toMatchObject({
      what: "5 BBBX at 39.10, +$7.46 net",
      more: "At its gain target.",
    });
    expect(of({ kind: "sold", value: null }).what).toContain("net n/r");
    expect(of({ kind: "place", side: "buy", code: "level" }).what).toBe("Buy resting: 5 BBBX at 37.60");
    expect(of({ kind: "place", side: "buy", code: "level", orders: 2, prices: [37.6, 35.34] }).what).toBe(
      "2 buys resting: BBBX at 37.60, 35.34",
    );
    expect(of({ kind: "cancel", side: "buy", code: "drawdown_breaker" }).more).toBe("Open lots past the loss limit.");
    expect(of({ kind: "refused", side: "buy", code: "cancel_buy" })).toMatchObject({
      tone: "bad",
      what: "Cancel of buy not taken: 5 BBBX at 37.60",
    });
    // An order it did not send is never called resting.
    expect(of({ kind: "would_place", side: "buy", code: "level" }).what).toBe("Buy it would have placed: 5 BBBX at 37.60");
    expect(of({ kind: "no_buy", code: "a_new_code", checks: 3, to: "10:20", price: null }).what).toBe("BBBX: A new code");
    expect(of({ kind: "alert", code: "partial_buy", symbol: null }).what).toBe("Only part of a buy filled");
  });

  it("counts the buys by how they ended, and lists the refused cancels behind the chip", () => {
    const out = liveWords(live());
    expect(out).toContain("1 of 3 buy orders filled.");
    expect(out).toContain("Cancelled at 7:00 PM 1");
    expect(out).toContain("Expired after a refused cancel 1");
    expect(out).toContain("1 cancel refused");
    expect(out).toContain("Every order 4");
    expect(say.byEnd([order(), order({ end: "new_end" }), order({ end: "filled" })]).map(([e]) => e)).toEqual([
      "filled",
      "day_end",
      "new_end",
    ]);
  });
});

describe("the loop through the day", () => {
  const gaps = [
    { from: "11:00", to: "11:07", kind: "broker_unread", minutes: 7 },
    { from: "11:00", to: "11:07", kind: "cash_unreadable", minutes: 7 },
    { from: "13:30", to: "13:38", kind: "no_check", minutes: 8 },
  ];

  it("counts a stretch once when two notes cover it", () => {
    expect(say.foldGaps(gaps)).toHaveLength(2);
    const out = liveWords(live({ watch: { ...live().watch, full: 325, gaps } }));
    expect(out).toContain("325 of 340 minutes checked in full, 9:00 AM to 2:40 PM");
    expect(out).toContain("2 gaps");
    expect(out).toContain("11:00 AM – 11:07 AM The broker could not be read, so nothing was placed or cancelled. Cash could not be read");
  });

  it("says its count is a ceiling when trouble came and went", () => {
    const scattered = [{ from: "10:00", to: "15:10", kind: "cash_unreadable", symbol: null, checks: 20 }];
    const out = liveWords(live({ watch: { ...live().watch, full: 338, gaps, scattered } }));
    expect(out).toContain("338 of 340 minutes checked in full at most, 9:00 AM");
    expect(out).toContain(
      "10:00 AM – 3:10 PM Cash could not be read, so no new buys. On 20 checks in this time; which ones is not recorded.",
    );
    expect(liveWords(live())).not.toContain("at most");
    const quote = { ...scattered[0]!, kind: "no_quote", symbol: "BBBX" };
    expect(liveWords(live({ watch: { ...live().watch, gaps, scattered: [quote] } }))).toContain("BBBX: No fresh quote. On 20 checks");
  });

  it("draws the line at now only while the day runs", () => {
    expect(html(<page.LadderLiveDecisionsView res={wrap(live())} />)).toContain("is-now");
    expect(html(<page.LadderLiveDecisionsView res={wrap(live({ watch: { ...live().watch, to: "19:00" } }))} />)).not.toContain("is-now");
    const past = live({ today: { date: "2026-12-16", session: true } });
    expect(html(<page.LadderLiveDecisionsView res={wrap(past)} />)).not.toContain("is-now");
  });

  it("says what stopped buys, but not what the missed stretches already say", () => {
    const log = [entry({ kind: "no_buy", code: "cash_unreadable" }), entry({ kind: "no_buy", code: "halted" })];
    const stopped = liveWords(live({ log, watch: { ...live().watch, gaps } })).split("What stopped buys")[1]!;
    expect(stopped).toContain("The halt flag was up");
    expect(stopped).not.toContain("Cash could not be read");
  });

  it("has not started before the day's hours", () => {
    const out = liveWords(
      live({ watch: { from: "09:00", to: "09:00", until: "19:00", minutes: 0, full: 0, gaps: [], lanes: [], scattered: [] } }),
    );
    expect(out).toContain("Not started");
    expect(out).not.toContain("0 of 0");
  });
});

describe("a past session", () => {
  it("is named by its date, never as today", () => {
    const out = liveWords(live({ today: { date: "2026-12-16", session: true } }));
    expect(out).toContain("Buys skipped, Dec 15");
    expect(out).toContain("What did it do on Dec 15, and since Dec 2?");
    expect(out).not.toContain("Buys skipped today");
    expect(out).not.toContain("bid now");
  });
});

describe("paper", () => {
  it("lists every arm at its step on each fund", () => {
    const d = paper([
      arm("session"),
      arm("live-shadow", { steps: { AAAX: armStep({ state: "not_traded", price: null, cap: null }), BBBX: arm("x").steps["BBBX"]! } }),
    ]);
    const out = words(paperEl(d));
    expect(out).toContain("0 buys skipped Two arms bought BBBX. No other step was reached.");
    expect(out).toContain("Every session AAAX 47.00 Not reached Low 49.00. Holds 1 of 3 BBBX 37.60 Bought 10:12 AM. Holds 2 of 3");
    expect(out).toContain("Live's paper twin AAAX – Not traded not one of its funds");
    // The twin's log until another arm is picked.
    expect(out).toContain("Today's log: Live's paper twin");
    expect(words(paperEl(d, "session"))).toContain("Today's log: Every session");
  });

  it("says a skipped step with its limit, and never denies a step the price got to", () => {
    const skipped = armStep({ state: "skipped", at: "11:20", why: "arm_cap_full", held: 3 });
    expect(page.armStep(skipped, 46)).toEqual({
      words: "Skipped",
      tone: "lc-warn",
      more: "11:20 AM. At its lot cap across funds. Holds 3 of 3, full",
    });
    const of = (steps: Record<string, LadderArmStep>) => say.paperSays({ arms: [arm("session", { steps })], funds: paper([]).funds });
    expect(of({ AAAX: skipped, BBBX: armStep({ price: 30 }) })).toBe("One arm skipped a buy in AAAX. No other step was reached.");
    expect(of({ AAAX: armStep(), BBBX: armStep({ price: 30 }) })).toBe("The price reached no arm's step.");
    expect(of({ AAAX: skipped, BBBX: armStep({ price: 38 }) })).toBe("One arm skipped a buy in AAAX.");
    // An arm that bought one step and was refused the next did both.
    const both = armStep({ ...skipped, bought: 1, price: null });
    expect(page.armStep(both, 46).words).toBe("Bought 1, then skipped");
    expect(of({ AAAX: both, BBBX: armStep({ price: 30 }) })).toBe(
      "One arm bought AAAX. One arm skipped a buy in AAAX. No other step was reached.",
    );
    expect(page.armStep(armStep({ state: "not_traded", price: null, why: "arm_off" }), 46).more).toBe("this arm is off now");
    expect(page.armStep(armStep({ state: "not_traded", price: null, why: "not_begun" }), 46).more).toBe("no record of this arm yet");
    // A step the price did reach with nothing on record is said, never "not reached".
    expect(page.armStep(armStep(), 46).words).toBe("Reached");
    expect(page.armStep(armStep(), null).words).toBe("No price");
  });

  it("stacks each arm's skips by the limit, with a legend of only the limits met", () => {
    const d = paper([arm("session", { skips: { ...arm("x").skips, name_cap_full: 3, dollar_ceiling: 1 } }), arm("chain")]);
    const out = html(paperEl(d));
    expect(out).toContain('aria-label="Every session: 3 at its lot cap for the fund, 1 at its dollar limit"');
    expect(out).toContain('aria-label="From the last lot: none"');
    expect(words(paperEl(d))).toContain("Every session 28 sessions 4");
    expect(out).not.toContain("lot too small");
  });

  it("keeps a stopped arm's skips, and its row only on a session it has a log for", () => {
    const old = arm("once", { enabled: false, log: [], skips: { ...arm("x").skips, name_cap_full: 2 } });
    const d = paper([arm("session"), old]);
    expect(page.shownArms(d).map((a) => a.arm)).toEqual(["session"]);
    expect(words(paperEl(d))).toContain("One lot a session 28 sessions, stopped 2");
  });

  it("draws no quote lane for a fund the loop did not read that session", () => {
    const d = paper([arm("session")]);
    const out = words(paperEl({ ...d, watch: { ...d.watch, quotes: { BBBX: [] } } }));
    expect(out).toContain("BBBX quote");
    expect(out).not.toContain("AAAX quote");
    expect(out).toContain("a fresh quote for BBBX,");
  });

  it("ends the day where its hours do", () => {
    const half = live({ half_day: true, watch: { ...live().watch, to: "17:00", until: "17:00" } });
    const el = html(<page.LadderLiveDecisionsView res={wrap(half)} />);
    expect(el).not.toContain("is-now");
    expect(el).not.toContain("6 PM");
  });

  it("counts minutes with a quote for every fund, and says how many the loop checked", () => {
    expect(words(paperEl(paper([arm("session")])))).toContain(
      "325 of 340 minutes had a fresh quote for both funds, 9:00 AM to 2:40 PM. The loop checked all 340.",
    );
  });
});

describe("a read that did not answer", () => {
  it("says so, and an absent ledger says that instead", () => {
    expect(words(<page.LadderLiveDecisionsView res={{ ok: false, data: null, error: "no answer" }} />)).toContain(
      "live's decisions could not be read",
    );
    expect(words(<page.LadderLiveDecisionsView res={undefined} absent />)).toContain("Live has not run on this machine");
    expect(words(<page.LadderPaperDecisionsView res={undefined} absent arm={null} onArm={() => undefined} />)).toContain(
      "No paper record yet",
    );
    expect(words(paperEl(paper([])))).toContain("No arm is running");
  });
});
