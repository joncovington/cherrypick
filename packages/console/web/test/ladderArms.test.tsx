import { describe, it, expect, vi } from "vitest";
import { renderToString } from "react-dom/server";
import { MemoryRouter } from "react-router-dom";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import type {
  LadderArms,
  LadderArmsRow,
  LadderBesideSide,
  LadderLevel,
  LadderLevels,
  LadderLiveArms,
  LadderLiveStatus,
  LadderRule,
  LadderSoldOpen,
  LadderSoldSums,
} from "@console/shared";

vi.mock("../src/lib/prefs", () => ({
  useBoolPref: () => false,
  usePrefsSync: () => undefined,
  usePrefsVersion: () => 0,
  writePref: async () => undefined,
  getPref: () => undefined,
}));

const page = await import("../src/pages/Ladder/LadderArmsTab");

/** The arms tab, paper and live: every fund, price, limit and time here is invented. */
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

const FIXED: LadderRule["target"] = { rule: "fixed", gain: 0.05, hold_days: null, breakeven_days: null, floor: null };
const FALLS: LadderRule["target"] = { rule: "decay", gain: 0.05, hold_days: 20, breakeven_days: 90, floor: 0.9 };
const step = (price: number, over: Partial<LadderLevel> = {}): LadderLevel => ({
  price,
  reached: false,
  bought_date: null,
  bought_time: null,
  waits: null,
  ...over,
});
const levels = (start: number | null, steps: LadderLevel[], last = false): LadderLevels => ({ start, from_last_lot: last, steps });
const sold = (over: Partial<LadderSoldSums> = {}): LadderSoldSums => ({
  lots: 4,
  entry: -1600,
  exit: 1661,
  gross: 61,
  fees: -1,
  settlement: 0,
  slippage: 0,
  net: 60,
  per_lot: 15,
  bands: [0, 4, 0, 0],
  longest_days: 2,
  on_schedule_fee: 0,
  ...over,
});
const open = (over: Partial<LadderSoldOpen> = {}): LadderSoldOpen => ({
  open: 1,
  cost: -400,
  worth: 380,
  mark: -20,
  fees: -0.5,
  net: -20.5,
  unmarked: 0,
  unmarked_cost: 0,
  bands: [0, 0, 1, 0],
  oldest_days: 9,
  overnight: null,
  ...over,
});
const row = (arm: string, over: Partial<LadderArmsRow> = {}): LadderArmsRow => ({
  arm,
  enabled: true,
  since: "2026-11-03",
  rule: { entry: "session", drop: 0.06, target: FIXED },
  levels: {
    AAAX: levels(50, [step(47), step(44.18)]),
    BBBX: levels(40, [step(37.6, { reached: true, bought_date: "2026-12-15", bought_time: "10:12" }), step(35.34)]),
  },
  next_buys: {
    AAAX: { price: 47, waits: null, below_pct: 4.1 },
    BBBX: { price: 35.34, waits: null, below_pct: 7.2 },
  },
  next_sale: { symbol: "BBBX", price: 39.48, to_go_pct: 3.3 },
  stages: { gain: 1, breakeven: 0, floor: 0 },
  room: {
    lots: 4,
    dollars: null,
    open: 1,
    taken: 1,
    per_fund: [
      { symbol: "AAAX", open: 0, taken: 0, lots: 2, lot_dollars: 700 },
      { symbol: "BBBX", open: 1, taken: 1, lots: 2, lot_dollars: 700 },
    ],
    used_dollars: 400,
    resting_buys: 0,
    resting_dollars: 0,
    more: 3,
    binds: null,
  },
  held: { BBBX: 1 },
  lots: [],
  sold: sold(),
  open: open(),
  total: 39.5,
  ...over,
});
const paper = (arms: LadderArmsRow[], over: Partial<LadderArms> = {}): LadderArms => ({
  ok: true,
  mode: "paper",
  date: "2026-12-15",
  session: { date: "2026-12-15", half_day: false },
  hours: { start: "09:00", end: "19:00" },
  live_arm: "session",
  live_funds: ["BBBX"],
  twin_arm: "live-shadow",
  funds: [
    { symbol: "AAAX", bid: { bid: 49, date: "2026-12-15", time: "14:40", source: "session" }, low: null },
    {
      symbol: "BBBX",
      bid: { bid: 38.1, date: "2026-12-15", time: "14:40", source: "session" },
      low: { price: 37.2, date: "2026-12-15", time: "10:05" },
    },
  ],
  arms,
  ...over,
});
const show = (t: LadderArms) => <page.LadderPaperArms res={{ ok: true, data: t, error: null }} />;

describe("the arms by rule", () => {
  it("folds arms that share a rule and its start, and draws the longest ladder of them", () => {
    const twin = row("live-shadow", { levels: { BBBX: levels(40, [step(37.6), step(35.34), step(33.22)]) } });
    const got = page.ruleRows(paper([row("session"), row("once", { rule: { entry: "once", drop: 0.06, target: FIXED } }), twin]));
    expect(got.map((r) => [r.entry, r.arms.map((a) => a.arm), r.symbol, r.levels!.steps.length])).toEqual([
      ["session", ["live-shadow", "session"], "BBBX", 3],
      ["once", ["once"], "BBBX", 2],
    ]);
  });

  it("keeps apart arms whose step differs, and arms that start from different lots", () => {
    const chain = (arm: string, start: number, drop = 0.06) =>
      row(arm, { rule: { entry: "chain", drop, target: FIXED }, levels: { AAAX: levels(start, [step(start * 0.94)], true) } });
    expect(page.ruleRows(paper([chain("a", 50), chain("b", 50), chain("c", 48), chain("d", 50, 0.1)]))).toHaveLength(3);
  });

  it("keeps apart an arm with a fund at its own percentages, and names them", () => {
    const own = row("own", { rule: { entry: "session", drop: 0.06, target: FIXED, levels: { AAAX: { drop: 0.03, gain: 0.02 } } } });
    const t = paper([row("session"), own]);
    expect(page.ruleRows(t).map((r) => r.own)).toEqual([[], ["AAAX: 3% under"]]);
    const listed = row("listed", {
      rule: { entry: "session", drop: 0.06, target: FIXED, symbols: ["AAAX"] },
      levels: { AAAX: levels(50, [step(47)]) },
    });
    expect(page.ruleRows(paper([row("session"), listed])).map((r) => [r.symbol, r.own])).toEqual([
      ["BBBX", []],
      ["AAAX", ["AAAX only"]],
    ]);
    const out = words(show(t));
    expect(out).toContain("AAAX: 3% under");
    expect(out).toContain("AAAX: 2% over cost");
  });

  it("says an arm by its listed funds' own percentage where all of them share one", () => {
    const rule = { entry: "session", drop: 0.06, target: FIXED, symbols: ["AAAX"], levels: { AAAX: { drop: 0.03, gain: 0.02 } } };
    const t = paper([row("own", { rule, levels: { AAAX: levels(50, [step(48.5)]) } })]);
    expect(page.ruleRows(t).map((r) => [r.drop, r.own])).toEqual([[0.03, ["AAAX only"]]]);
    const out = words(show(t));
    expect(out).toContain("2% over what the lot cost");
    expect(out).not.toMatch(/\b[56]%/);
  });

  it("leaves out a fund whose own percentage is the arm's", () => {
    const rule = { entry: "session", drop: 0.06, target: FIXED, levels: { AAAX: { drop: 0.03, gain: 0.05 } } };
    const t = paper([row("session"), row("own", { rule })]);
    expect(words(show(t))).not.toContain("AAAX: 5% over cost");
  });

  it("says each rule in its own numbers, never fixed ones", () => {
    const out = words(show(paper([row("session"), row("decay", { rule: { entry: "once", drop: 0.06, target: FALLS } })])));
    expect(out).toContain("Each further lot is one 6% step lower.");
    expect(out).toContain("At most one buy a day in each fund, 6% under yesterday's close.");
    expect(out).toContain("5% over cost to day 20, breakeven after fees to day 90, then 90% of cost.");
    expect(out).not.toMatch(/7%|4%|day 30|day 120|95%/);
  });

  it("gives a rule it has no words for its own name, and still lists its arm", () => {
    const out = words(show(paper([row("newarm", { rule: { entry: "some_rule", drop: 0.06, target: FIXED } })])));
    expect(out).toContain("some rule");
    expect(out).toContain("newarm");
  });

  it("says whose day the levels are for, and its low only when there is one", () => {
    expect(words(show(paper([row("session")])))).toContain("Today's low: BBBX 37.20");
    const next = paper([row("session")], { session: { date: "2026-12-16", half_day: true } });
    next.funds = next.funds.map((f) => ({ ...f, low: null }));
    const out = words(show(next));
    expect(out).toContain("Buy levels, Dec 16");
    expect(out).toContain("half day, no buys");
    expect(out).not.toContain("Today's low");
  });

  it("lists the arms' sizes only where they agree", () => {
    const other = row("chain");
    expect(words(show(paper([row("session"), other])))).toContain("2 per fund, 4 in all");
    other.room = { ...other.room!, lots: 9 };
    const out = words(show(paper([row("session"), other])));
    expect(out).toContain("caps differ");
    expect(out).toContain("From the last lot: 2 per fund, 9 in all");
  });
});

describe("holdings and results", () => {
  it("shows each arm's own figures and adds nothing across arms", () => {
    const out = words(show(paper([row("session"), row("once", { total: 11.25, sold: sold({ net: 31.75 }) })])));
    for (const v of ["+$60.00", "-$20.00", "-$0.50", "+$39.50", "+$31.75", "+$11.25"]) expect(out).toContain(v);
    expect(out).not.toContain("50.75"); // 39.50 + 11.25
    expect(out).toContain("2 of 2 arms are down on their open lots");
  });

  it("reads n/r, with no total and no mark on the bar, for an arm with an unpriced lot", () => {
    const a = row("session", { total: null, open: open({ unmarked: 1, mark: null, fees: null, net: null }) });
    const out = html(show(paper([a])));
    expect(out).toContain("1 open lot with no bid on record");
    expect(out.match(/n\/r</g)!.length).toBeGreaterThanOrEqual(3);
    expect(out).not.toContain('class="is-total"');
    // One lot priced and one not: the module sums the priced one, and the page must not show that as the arm's.
    const part = row("session", { total: null, open: open({ unmarked: 1, mark: 37.31, fees: -8.17, net: 29.14 }) });
    const partly = html(show(paper([part])));
    expect(partly).not.toContain("37.31");
    expect(partly).not.toContain("8.17");
    expect(partly).not.toContain('class="is-total"');
    // Priced again, the bar has its mark.
    expect(html(show(paper([row("session")])))).toContain('class="is-total"');
  });

  it("counts only the arms it can price, and never says 0 of 0", () => {
    const bare = row("once", { total: null, open: open({ unmarked: 1, mark: null, fees: null, net: null }) });
    expect(words(show(paper([row("session"), bare])))).toContain("1 of 1 arm with priced open lots is down");
    const none = words(show(paper([bare])));
    expect(none).toContain("every arm with open lots holds one with no bid on record");
    expect(none).not.toContain("0 of 0");
  });

  it("draws a brand-new ledger without a broken bar", () => {
    const fresh = row("session", { held: {}, next_sale: null, open: null, sold: sold({ lots: 0, net: 0 }), total: 0 });
    expect(html(show(paper([fresh])))).not.toMatch(/NaN|Infinity/);
  });

  it("says no lot is open rather than that none is down", () => {
    const flat = row("session", {
      held: {},
      next_sale: null,
      open: open({ open: 0, mark: 0, fees: 0, net: 0, oldest_days: null }),
      total: 60,
    });
    const out = words(show(paper([flat])));
    expect(out).toContain("No lot is open in any arm");
    expect(out).toContain("none open");
    expect(out).toContain("no open lot");
  });

  it("keeps an arm that is switched off, with its lots and no rule", () => {
    const off = row("old", { enabled: false, rule: null, levels: {}, next_buys: {}, room: null });
    const out = words(show(paper([row("session"), off])));
    expect(out).toContain("What does the arm do?");
    expect(out).toContain("old switched off");
    expect(page.stopped(off, "BBBX", [])).toEqual(["switched off", "it buys nothing"]);
  });

  it("puts round ends around every figure with zero inside", () => {
    expect(page.dollarEnds([1085, 1182, -412])).toEqual([-500, 1500]);
    expect(page.dollarEnds([12.4])).toEqual([0, 14]);
    expect(page.dollarEnds([-3])).toEqual([-3, 0]);
    expect(page.dollarEnds([])).toEqual([0, 0]);
  });
});

describe("what each waits for", () => {
  const full = (waits: string, taken: number) => {
    const a = row("session", { next_buys: { BBBX: { price: 35.34, waits, below_pct: 7.2 }, AAAX: null } });
    a.room!.per_fund[1]!.taken = taken;
    return a;
  };
  it("names what stops a buy, and nothing when one rests", () => {
    const why = (a: LadderArmsRow, s = "BBBX") => page.stopped(a, s, ["BBBX"]);
    expect(why(row("session"))).toBeNull();
    const listed = { entry: "session", drop: 0.06, target: FIXED, symbols: ["AAAX"] };
    expect(why(row("x", { rule: listed, levels: { AAAX: levels(50, []) } }))).toEqual(["not traded", "it buys AAAX only"]);
    expect(why(row("x", { rule: listed, levels: {} }))).toEqual(["not traded", "none of its funds is on"]);
    expect(why(full("name_cap_full", 2))).toEqual(["full, 2 of 2", "needs a sale first"]);
    expect(why({ ...full("arm_cap_full", 1), room: { ...row("x").room!, taken: 4 } })).toEqual(["full, 4 of 4", "needs a sale first"]);
    expect(why(full("dollar_ceiling", 1))).toEqual(["at its dollar limit", "needs a sale first"]);
    expect(why(full("half_day_no_entries", 1))![0]).toBe("half day, no buys");
    expect(why(full("x", 1), "AAAX")).toEqual(["bought today", "one a day per fund"]);
    expect(why(row("session", { levels: { AAAX: levels(null, []) }, next_buys: { AAAX: null } }), "AAAX")![0]).toBe("no close yet");
    expect(why(row("live-shadow", { levels: {} }))).toEqual(["not traded", "live buys BBBX only"]);
  });

  it("leads with the nearest buy that can fill, and every arm waiting at it", () => {
    const blocked = row("chain", { next_buys: { AAAX: { price: 48.9, waits: "name_cap_full", below_pct: 0.2 } } });
    const got = page.nearestBuy(paper([blocked, row("session"), row("once")]))!;
    expect(got).toEqual({ arms: ["session", "once"], symbol: "AAAX", price: 47, below: 4.1 });
    expect(page.nearestBuy(paper([blocked]))).toBeNull();
    expect(words(show(paper([blocked])))).toContain("No buy is waiting for a price");
  });

  it("asks why only when something is stopped", () => {
    expect(words(show(paper([row("session")])))).toContain("What is each waiting for?");
    expect(words(show(paper([full("name_cap_full", 2)])))).toContain("Why can't each buy now, and what is it waiting for?");
  });

  it("tags an overnight bid and gives its day once it is not today's", () => {
    const t = paper([row("session")]);
    t.funds[0]!.bid = { bid: 49, date: "2026-12-14", time: "23:10", source: "overnight" };
    t.funds[1]!.bid = null;
    expect(words(show(t))).toContain("overnight bid, Dec 14, 11:10 PM");
  });

  it("counts the lots a falling target has lowered", () => {
    const at = (breakeven: number, floor: number) => [row("decay", { stages: { gain: 2, breakeven, floor } })];
    expect(page.fallenWords(at(0, 0), FALLS)).toBe("Now: no lot is past day 20.");
    expect(page.fallenWords(at(2, 0), FALLS)).toBe("Now: 2 lots are past day 20 and wait at breakeven. None is past day 90.");
    expect(page.fallenWords(at(1, 1), FALLS)).toBe("Now: 1 lot is past day 20 and waits at breakeven. 1 lot is past day 90.");
    expect(page.fallenWords(at(0, 3), FALLS)).toBe("Now: 3 lots are past day 90.");
  });
});

const side = (over: Partial<LadderBesideSide> = {}): LadderBesideSide => ({
  since: "2026-12-01",
  sold: sold(),
  open: open(),
  total: 39.5,
  left_out: { net: 0, days: [] },
  ...over,
});
const live = (over: Partial<LadderLiveArms> = {}): LadderLiveArms => ({
  ok: true,
  mode: "live",
  date: "2026-12-15",
  session: { date: "2026-12-15", half_day: false },
  hours: { start: "09:00", end: "19:00" },
  arm: "session",
  dry_run: false,
  rule: { entry: "session", drop: 0.06, target: FIXED },
  funds: [{ symbol: "BBBX", bid: { bid: 38.1, date: "2026-12-15", time: "14:40", source: "session" }, low: null }],
  levels: {
    BBBX: levels(40, [
      step(37.6, { reached: true, bought_date: "2026-12-15", bought_time: "10:12" }),
      step(35.34, { waits: "name_cap_full" }),
    ]),
  },
  next_buys: { BBBX: { price: 35.34, waits: "name_cap_full", below_pct: 7.2 } },
  lots: [],
  room: {
    lots: 1,
    dollars: 900,
    open: 1,
    taken: 1,
    per_fund: [{ symbol: "BBBX", open: 1, taken: 1, lots: 1, lot_dollars: 450 }],
    used_dollars: 413.6,
    resting_buys: 0,
    resting_dollars: 0,
    more: 0,
    binds: "lots",
  },
  beside: { twin_arm: "live-shadow", follows: true, from: "2026-12-01", live: side(), twin: side() },
  ...over,
});
const showLive = (t: LadderLiveArms, status?: LadderLiveStatus) => (
  <page.LadderLiveArmsView res={{ ok: true, data: t, error: null }} status={status} />
);

describe("live's rule", () => {
  it("asks why it cannot buy only when a limit stops every fund", () => {
    const out = words(showLive(live()));
    expect(out).toContain("What rule does live trade, and why can't it buy now?");
    expect(out).toContain("bought 10:12 AM");
    expect(out).toContain("waits for a sale");
    expect(out).toContain("It holds 1 lot, the most it may.");
    const free = live({ next_buys: { BBBX: { price: 35.34, waits: null, below_pct: 7.2 } } });
    expect(words(showLive(free))).toContain("and where does it buy next?");
    expect(page.liveStopped({ next_buys: {} })).toBe(false);
  });

  it("shows the limits, and an arm it could not read as not known", () => {
    const out = words(showLive(live()));
    expect(out).toContain("$413.60 used, of a $900.00 ceiling");
    expect(out).toContain("$450.00, whole shares");
    const status = (over: object) => ({ ok: true, armedToday: true, standing: true, ...over }) as unknown as LadderLiveStatus;
    expect(page.armRow(undefined)).toBe("not known");
    expect(page.armRow(status({ ok: false }))).toBe("not known");
    expect(page.armRow(status({ armedToday: null }))).toBe("not known");
    expect(page.armRow(status({ armedToday: false }))).toBe("not armed");
    expect(page.armRow(status({}))).toBe("standing until disarmed");
    expect(page.armRow(status({ standing: false }))).toBe("for today only");
  });

  it("shows no rule and no limits when live's settings give none", () => {
    const out = words(showLive(live({ rule: null, levels: {}, next_buys: {}, room: null })));
    expect(out).toContain("No rule to show");
    expect(out).toContain("No limits to show");
  });
});

describe("live beside its paper twin", () => {
  it("says they match only when both totals are known and equal", () => {
    expect(words(showLive(live()))).toContain("The twin's is the same.");
    const off = live({ beside: { twin_arm: "t", follows: true, from: "2026-12-01", live: side(), twin: side({ total: 39.49 }) } });
    expect(words(showLive(off))).not.toContain("The twin's is the same.");
    const nr = side({ total: null, open: open({ unmarked: 1 }) });
    const unknown = words(showLive(live({ beside: { twin_arm: "t", follows: true, from: "2026-12-01", live: nr, twin: nr } })));
    expect(unknown).not.toContain("The twin's is the same.");
    expect(unknown).toContain("a lot n/r");
  });

  it("names what is left out, on whichever side it is", () => {
    const cut = { net: 17.4, days: ["2026-11-09", "2026-11-19"] };
    const twin = live({ beside: { twin_arm: "t", follows: true, from: "2026-12-01", live: side(), twin: side({ left_out: cut }) } });
    expect(words(showLive(twin))).toContain("Left out: the twin's 2 sales before then (Nov 9 and Nov 19, +$17.40 ).");
    const own = live({ beside: { twin_arm: "t", follows: true, from: "2026-12-01", live: side({ left_out: cut }), twin: side() } });
    expect(words(showLive(own))).toContain("Left out: live's 2 sales");
    expect(words(showLive(live()))).not.toContain("Left out");
  });

  it("says the sizes differ when no paper arm follows live's", () => {
    const own = words(showLive(live({ beside: { twin_arm: "session", follows: false, from: "2026-12-01", live: side(), twin: side() } })));
    expect(own).toContain("sizes differ");
    expect(own).not.toContain("rule and sizes");
    expect(words(showLive(live()))).not.toContain("sizes differ");
  });

  it("has nothing to compare before live's first order", () => {
    const none = words(showLive(live({ beside: null })));
    expect(none).toContain("Nothing to compare yet");
    expect(none).not.toContain("sizes differ");
    expect(html(showLive(live({ beside: null })))).not.toContain("and sizes");
  });
});

describe("a read that did not come", () => {
  it("says so, and never draws empty cards", () => {
    const bad = { ok: false as const, data: null, error: "no answer" };
    expect(words(<page.LadderPaperArms res={bad} />)).toContain("the arms could not be read");
    expect(words(<page.LadderLiveArmsView res={bad} status={undefined} />)).toContain("live's rule could not be read");
    expect(words(<page.LadderPaperArms res={undefined} absent />)).toContain("has not run on this machine");
    expect(words(<page.LadderLiveArmsView res={undefined} status={undefined} absent />)).toContain("Live has not run on this machine");
    expect(words(show(paper([])))).toContain("No arm is switched on");
  });
});
