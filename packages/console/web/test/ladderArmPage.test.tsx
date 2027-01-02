import { describe, it, expect, vi } from "vitest";
import { renderToString } from "react-dom/server";
import { MemoryRouter } from "react-router-dom";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import type {
  LadderArms,
  LadderArmsRow,
  LadderChange,
  LadderChanges,
  LadderChangeRule,
  LadderCosts,
  LadderDecisions,
  LadderHeldLot,
  LadderLotApart,
  LadderLotSide,
  LadderPerformance,
  LadderPerformanceArm,
  LadderRuleChange,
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

const page = await import("../src/pages/Ladder/LadderArmPage");
const w = await import("../src/pages/Ladder/ladderArmWords");

/** One ladder arm's page: every fund, price, limit and day here is invented. */
const html = (el: React.ReactElement) =>
  renderToString(
    <QueryClientProvider client={new QueryClient()}>
      <MemoryRouter>{el}</MemoryRouter>
    </QueryClientProvider>,
  ).replace(/<!--\s*-->/g, "");
const text = (h: string) =>
  h
    .replace(/<[^>]+>/g, " ")
    .replace(/&#x27;/g, "'")
    .replace(/\s+/g, " ")
    .replace(/ ([.,;)])/g, "$1");

const sold = (over: Partial<LadderSoldSums> = {}): LadderSoldSums => ({
  lots: 5,
  entry: -2000,
  exit: 2078,
  gross: 78,
  fees: -3,
  settlement: 0,
  slippage: 0,
  net: 75,
  per_lot: 15,
  bands: [1, 2, 1, 1],
  longest_days: 21,
  on_schedule_fee: 0,
  ...over,
});
const open = (over: Partial<LadderSoldOpen> = {}): LadderSoldOpen => ({
  open: 2,
  cost: -800,
  worth: 770,
  mark: -30,
  fees: -0.5,
  net: -30.5,
  unmarked: 0,
  unmarked_cost: 0,
  bands: [0, 1, 0, 1],
  oldest_days: 33,
  overnight: null,
  ...over,
});
const lot = (over: Partial<LadderHeldLot> = {}): LadderHeldLot => ({
  position_id: "decay:BBBX:1",
  symbol: "BBBX",
  shares: 11,
  price: 42,
  bought_session: "2026-11-12",
  bought_time: "10:00",
  days: 33,
  old: true,
  target: 42.05,
  stage: "breakeven",
  next_target: null,
  low: null,
  cost: -462,
  bid: 40,
  worth: 440,
  mark: -22,
  fees: -0.2,
  to_go_pct: 5.13,
  ...over,
});
const NEW = lot({
  position_id: "decay:BBBX:2",
  shares: 9,
  price: 39,
  target: 41,
  stage: "gain",
  days: 0,
  old: false,
  mark: 9,
  to_go_pct: 2.5,
});
const levels = (...prices: number[]) => ({
  start: 50,
  from_last_lot: false,
  steps: prices.map((price) => ({ price, reached: false, bought_date: null, bought_time: null, waits: null })),
});
const row = (over: Partial<LadderArmsRow> = {}): LadderArmsRow => ({
  arm: "session-decay",
  enabled: true,
  since: "2026-11-10",
  rule: { entry: "session", drop: 0.06, target: { rule: "decay", gain: 0.05, hold_days: 20, breakeven_days: 90, floor: 0.9 } },
  levels: { AAAX: levels(47), BBBX: levels(39, 36) },
  next_buys: { AAAX: { price: 47, waits: null, below_pct: 6 }, BBBX: { price: 36, waits: null, below_pct: 10 } },
  next_sale: { symbol: "BBBX", price: 41, to_go_pct: 2.5 },
  stages: { gain: 1, breakeven: 1, floor: 0 },
  room: {
    lots: 6,
    dollars: null,
    open: 2,
    taken: 2,
    per_fund: [
      { symbol: "AAAX", open: 0, taken: 0, lots: 3, lot_dollars: 700 },
      { symbol: "BBBX", open: 2, taken: 2, lots: 3, lot_dollars: 700 },
    ],
    used_dollars: 800,
    resting_buys: 0,
    resting_dollars: 0,
    more: 4,
    binds: null,
  },
  held: { BBBX: 2 },
  lots: [NEW, lot()],
  sold: sold(),
  open: open(),
  total: 44.5,
  ...over,
});
const bid = (symbol: string, at: number | null) => ({
  symbol,
  bid: at === null ? null : { bid: at, date: "2026-12-15", time: "14:40", source: "session" as const },
  low: null,
});
const arms = (rows: LadderArmsRow[], over: Partial<LadderArms> = {}): LadderArms => ({
  ok: true,
  mode: "paper",
  date: "2026-12-15",
  session: { date: "2026-12-15", half_day: false },
  hours: { start: "09:00", end: "19:00" },
  live_arm: "session",
  live_funds: ["BBBX"],
  twin_arm: "live-shadow",
  funds: [bid("AAAX", 50), bid("BBBX", 40)],
  arms: rows,
  ...over,
});
const record = (arm: string, over: Partial<LadderPerformanceArm> = {}): LadderPerformanceArm => ({
  arm,
  enabled: true,
  apart: null,
  rank: 2,
  rank_sold: 1,
  since: "2026-11-10",
  sold: sold(),
  open: open(),
  total: 44.5,
  points: [
    { session: "2026-12-14", now: false, sold: 75, open: -90, total: -15, below: -61 },
    { session: "2026-12-15", now: true, sold: 75, open: -30.5, total: 44.5, below: -1.5 },
  ],
  sessions: 25,
  unpriced: 0,
  fall: { deepest: -61, session: "2026-12-14", now: false, below_now: -1.5 },
  tied_up: { now: 800, average: 612, most: 1400, most_session: "2026-12-01" },
  room: { lots: 6, dollars: 2400, open: 2 },
  ...over,
});
const perf = (rows: LadderPerformanceArm[]): LadderPerformance => ({
  ok: true,
  mode: "paper",
  date: "2026-12-15",
  at: { date: "2026-12-15", time: "14:40" },
  since: "2026-11-03",
  sessions: 30,
  starts: [
    { date: "2026-11-03", arms: ["session"], breaks: [] },
    { date: "2026-11-10", arms: ["session-decay"], breaks: [] },
    { date: "2026-11-30", arms: [], breaks: ["half_day_no_entries"] },
  ],
  breaks: [],
  twin_arm: "live-shadow",
  lead: null,
  deepest: null,
  arms: rows,
});
const size = { lot_dollars: 700, min_shares: 1, max_open_lots: 3, max_open_lots_total: 6 };
const fixed = { rule: "fixed", gain: 0.05, hold_days: null, breakeven_days: null, floor: null };
const rule = (over: Partial<LadderChangeRule> = {}): LadderChangeRule => ({ entry: "session", drop: 0.06, target: fixed, size, ...over });
const side = (over: Partial<LadderLotSide> = {}): LadderLotSide => ({
  shares: 10,
  paid: 40,
  open: false,
  sold: "2026-12-10",
  sold_price: 42,
  stage: "gain",
  above: false,
  value: 20,
  fees: null,
  ...over,
});
const apart = (over: Partial<LadderLotApart> = {}): LadderLotApart => ({
  symbol: "BBBX",
  bought: "2026-12-01",
  time: "10:00",
  own: side(),
  against: null,
  diff: 20,
  ...over,
});
const change = (over: Partial<LadderChange> = {}): LadderChange => ({
  arm: "session-decay",
  against: "session",
  since: "2026-11-10",
  restarted: false,
  differs: ["target"],
  rules: { own: rule({ target: row().rule!.target }), against: rule() },
  sessions: 24,
  unpriced: 0,
  to: "2026-12-14",
  total: { own: 30, against: 48 },
  gap: -18,
  mean: -0.75,
  range: [-3, 2],
  direction: "worse",
  to_go: null,
  used: 1,
  reached: null,
  lots: {
    differ: 9,
    first: "2026-12-01",
    alike: { sold: 3, open: 1 },
    sold: -21,
    open: 2,
    fees: 1,
    more: { lots: 7, diff: -3 },
    rows: [
      apart({ diff: -20, own: null, against: side() }),
      apart({ symbol: "AAAX", diff: 4 }),
      ...Array.from({ length: 7 }, () => apart({ symbol: "HIDDEN" })),
    ],
  },
  state: "cant",
  left_out: { own: 0, against: 2 },
  path: [],
  ...over,
});
const log = (over: Partial<LadderRuleChange>): LadderRuleChange => ({
  date: "2026-11-30",
  kind: "rule",
  key: "half_day_no_entries",
  arms: [],
  restarts: false,
  was: null,
  now: null,
  limits: null,
  note: null,
  sessions: 9,
  ...over,
});
const changes = (rows: LadderChange[], rules: LadderRuleChange[] = []): LadderChanges => ({
  ok: true,
  mode: "paper",
  date: "2026-12-15",
  to: "2026-12-14",
  min_sessions: 10,
  changes: rows,
  rules,
});
const decisions = (over: object = {}): LadderDecisions =>
  ({
    ok: true,
    mode: "paper",
    date: "2026-12-15",
    today: { date: "2026-12-15", session: true },
    arms: [
      {
        arm: "session-decay",
        enabled: true,
        since: "2026-11-10",
        sessions: 23,
        steps: { AAAX: { bought: 0 }, BBBX: { bought: 1 } },
        skips: { name_cap_full: 2, lot_too_small: 0 },
        log: [],
      },
    ],
    ...over,
  }) as unknown as LadderDecisions;
const costs = (share_pct: number | null): LadderCosts => ({ arms: [{ arm: "session-decay", share_pct }] }) as unknown as LadderCosts;
const ok = <T,>(data: T) => ({ ok: true, data, error: null });
const lost = (error: string) => ({ ok: false, data: null, error });

const reads = (over: Partial<Parameters<typeof page.LadderArmView>[0]["reads"]> = {}) => ({
  arms: ok(arms([row(), row({ arm: "session" }), row({ arm: "live-shadow" })])),
  performance: ok(perf([record("session-decay"), record("session", { rank: 1 }), record("live-shadow", { rank: null, apart: "twin" })])),
  whole: ok(perf([record("session-decay"), record("session", { rank: 1 }), record("live-shadow", { rank: null, apart: "twin" })])),
  changes: ok(changes([change()], [log({})])),
  decisions: ok(decisions()),
  costs: ok(costs(3.85)),
  ...over,
});
const view = (name: string, r = reads(), since: string | null = null) =>
  html(<page.LadderArmView name={name} reads={r} since={since} onSince={() => undefined} twin={<p>TWIN PAIR</p>} />);
const said = (name: string, r = reads(), since: string | null = null) => text(view(name, r, since));

describe("its rule", () => {
  it("says where it buys, when it sells and its room for each rule", () => {
    expect(w.ruleSaid(row())).toEqual({
      buys: ["6% steps under yesterday's close", "one lot at each step, every session"],
      sells: ["5% over cost to day 20", "then breakeven, then 90% of cost from day 91"],
      room: ["3 per fund, 6 in all", "$700 lots, AAAX and BBBX"],
    });
    const of = (entry: string) => w.ruleSaid(row({ rule: { entry, drop: 0.06, target: fixed } }))!;
    expect(of("chain").buys[0]).toBe("6% under the last lot bought");
    expect(of("once").buys).toEqual(["6% under yesterday's close", "at most one buy a day in each fund"]);
    expect(of("close_reset").buys[0]).toContain("4 PM close");
    expect(of("once").sells).toEqual(["5% over cost", "no stop, no time limit"]);
  });
  it("names each fund it trades by a percentage of its own", () => {
    const own = w.ruleSaid(row({ rule: { entry: "chain", drop: 0.06, target: fixed, levels: { BBBX: { drop: 0.0325, gain: 0.02 } } } }))!;
    expect(own.buys[1]).toBe("under yesterday's close when none is open; BBBX: 3.25% under");
    expect(own.sells).toEqual(["5% over cost", "no stop, no time limit; BBBX: 2% over cost"]);
  });
  it("gives one total where it trades one fund, or where the funds' limits differ", () => {
    const one = row({ levels: { BBBX: levels(39) }, room: { ...row().room!, lots: 2, per_fund: [row().room!.per_fund[1]!] } });
    expect(w.ruleSaid(one)!.room).toEqual(["2 lots in all", "$700 lots, BBBX only"]);
    const [a, b] = row().room!.per_fund;
    expect(w.ruleSaid(row({ room: { ...row().room!, per_fund: [a!, { ...b!, lots: 2 }] } }))!.room[0]).toBe("6 lots in all");
  });
  it("counts from the arm's own first day, never before it", () => {
    const h = view("session-decay");
    expect(h).toContain("since Nov 10");
    expect(h).toContain("since Nov 30, a rule changed");
    expect(h).not.toContain("since Nov 3<");
  });
});

describe("its record", () => {
  it("counts everything, with the module's net per lot and the arm's own sessions", () => {
    const t = said("session-decay");
    expect(t).toContain("+$44.50 total, sold and open");
    expect(t).toContain("5 lots sold, 2 still open");
    expect(t).toContain("Net per lot sold +$15.00");
    expect(t).toContain("Deepest fall, Dec 14 -$61.00");
    expect(t).toContain("Below its best now -$1.50");
    expect(t).toContain("Most, of the $2,400 ceiling $1,400");
    expect(t).toContain("25 sessions");
    expect(t).not.toContain("30 sessions");
  });
  it("reads n/r, never zero, where a price or a net is missing", () => {
    const bare = record("session-decay", { total: null, open: open({ unmarked: 1, unmarked_cost: -400 }), sold: sold({ per_lot: null }) });
    const t = said("session-decay", reads({ performance: ok(perf([bare])) }));
    expect(t).toContain("n/r total, sold and open");
    expect(t).toContain("Open lots at the bid n/r");
    expect(t).toContain("Net per lot sold n/r");
    expect(t).toContain("1 open lot n/r");
  });
  it("tags the record and the days to sell with a later first day, and leaves the links on the whole record", () => {
    const later = { ...perf([record("session-decay", { rank: 1, sold: sold({ lots: 1, bands: [1, 0, 0, 0] }) })]), since: "2026-11-30" };
    const h = view("session-decay", reads({ performance: ok(later) }), "2026-11-30");
    expect(h.match(/<span class="chip">since Nov 30<\/span>/g)).toHaveLength(2);
    expect(text(h)).toContain("What did each sale make? 5 lots");
    expect(text(h)).toContain("2nd of 2 by total");
    expect(text(h)).toContain("1 of 1 sold within 4 days");
    // The last window's figures stay up while the next is read: no chip before they are its own.
    expect(view("session-decay", reads(), "2026-11-30")).not.toContain('<span class="chip">since Nov 30</span>');
  });
  it("says an arm with no lot has no record, and one whose read failed could not be read", () => {
    expect(said("session-decay", reads({ performance: ok(perf([record("session-decay", { since: null })])) }))).toContain("No lot yet");
    const t = said("session-decay", reads({ performance: lost("ledger busy"), whole: lost("ledger busy") }));
    expect(t).toContain("its record could not be read");
    expect(t).toContain("2.5% to go");
  });
});

describe("its ladder", () => {
  it("stands every sale, the bid and the next buy by the module's percent, highest first", () => {
    const rungs = w.rungsOf(row(), arms([]).funds, "BBBX");
    expect(rungs.map((r) => [r.kind, r.at, r.price, r.words, r.more])).toEqual([
      ["sale", 5.13, 42.05, "sells 11", "breakeven"],
      ["sale", 2.5, 41, "sells 9", ""],
      ["bid", 0, 40, "bid now", ""],
      ["buy", -10, 36, "next buy", "step 2"],
    ]);
    expect(w.rungsOf(row(), arms([]).funds, "AAAX").map((r) => r.kind)).toEqual(["bid", "buy"]);
    expect(w.rungsOf(row(), [bid("BBBX", null)], "BBBX")).toEqual([]);
  });
  it("draws no buy while a limit stops it, and says why under the ladder", () => {
    const full = row({
      next_buys: { AAAX: { price: 47, waits: null, below_pct: 6 }, BBBX: { price: 36, waits: "name_cap_full", below_pct: 10 } },
      room: { ...row().room!, per_fund: [row().room!.per_fund[0]!, { ...row().room!.per_fund[1]!, taken: 3 }] },
    });
    expect(w.rungsOf(full, arms([]).funds, "BBBX").some((r) => r.kind === "buy")).toBe(false);
    expect(w.roomSaid(full, "BBBX", [])).toBe("Full, 3 of 3, needs a sale first");
    expect(w.roomSaid(row(), "BBBX", [])).toBe("Room for 1 more");
    expect(w.roomSaid(row({ room: { ...row().room!, more: 2 } }), "AAAX", [])).toBe("Room for 2 more");
    expect(w.roomSaid(row({ room: { ...row().room!, more: 0 } }), "AAAX", [])).toBe("No room for another full-size lot");
  });
  it("puts every fund on one scale that holds the outermost rung", () => {
    expect(w.scaleOf([])).toMatchObject({ marks: [-5, 5] });
    const s = w.scaleOf([5.13, 2.5, 0, -10]);
    expect(s.hi).toBeGreaterThan(5.13);
    expect(s.lo).toBeLessThan(-10);
    expect(s.marks).toEqual([-10, -5, 5]);
    expect(w.scaleOf([60, -40]).marks.length).toBeLessThan(7);
  });
  it("moves labels apart, never the rungs", () => {
    const rungs = [3, 2.9, 2.8].map((at, i) => ({ key: String(i), kind: "sale" as const, at, price: 1, words: "", more: "" }));
    const at = w.placed(rungs, w.scaleOf([3, 2.9, 2.8]));
    expect(at[1]!.y - at[0]!.y).toBeLessThan(5);
    expect(at[1]!.label - at[0]!.label).toBeGreaterThanOrEqual(24);
    expect(at[2]!.label - at[1]!.label).toBeGreaterThanOrEqual(24);
  });
  it("leads with the nearest sale and the nearest buy, and lists lots oldest first", () => {
    const h = view("session-decay");
    const t = text(h);
    expect(t).toContain("2.5% to go to its nearest sale, BBBX at 41.00");
    expect(t).toContain("Nearest buy 6.0% lower, AAAX at 47.00.");
    const list = h.slice(h.indexOf('aria-label="its open lots"'));
    expect(text(list).indexOf("11 BBBX")).toBeGreaterThan(-1);
    expect(text(list).indexOf("11 BBBX")).toBeLessThan(text(list).indexOf("9 BBBX"));
    expect(t).toContain("1 lot past its full gain");
  });
  it("covers none open, no bid, at its price, and an arm that is off", () => {
    const none = row({ lots: [], held: {}, next_sale: null, open: open({ open: 0, mark: 0, fees: 0, net: 0 }) });
    const at = (a: LadderArmsRow, over: Partial<LadderArms> = {}) => text(html(<page.LadderCard a={a} t={arms([a], over)} />));
    expect(at(none)).toContain("No lot is open");
    expect(at(row({ lots: [lot({ target: 41, to_go_pct: -0.2 })] }))).toContain("At its price BBBX sells at 41.00");
    expect(w.buySaid(row({ next_buys: { AAAX: { price: 47, waits: null, below_pct: -0.4 } } }))).toBe(
      "The bid is at or under its next buy, AAAX at 47.00.",
    );
    const dark = row({
      next_sale: null,
      next_buys: { BBBX: { price: 36, waits: null, below_pct: null } },
      levels: { BBBX: levels(39, 36) },
      lots: [lot({ bid: null, mark: null, to_go_pct: null })],
      open: open({ open: 1, unmarked: 1, unmarked_cost: -462 }),
    });
    const t = at(dark, { funds: [bid("BBBX", null)] });
    expect(t).toContain("n/r to its nearest sale");
    expect(t).toContain("1 open lot at the bid n/r");
    expect(t).toContain("Next buy, BBBX at 36.00, with no bid on record.");
    expect(t).toContain("No bid on record, so no distance can be worked out.");
    const off = at(row({ enabled: false, rule: null, levels: {}, next_buys: {}, room: null }));
    expect(off).toContain("It is switched off and buys nothing.");
    expect(off).toContain("2 lots held, and not being sold");
    expect(off).toContain("Switched off, so its lots are not sold");
    expect(off).toContain("2 lots not being sold");
    expect(off).not.toMatch(/sells \d|sells a lot|past its full gain|nearest sale/);
  });
});

describe("a fund the arm no longer buys", () => {
  const gone = lot({ position_id: "decay:CCCX:1", symbol: "CCCX", bid: 20, to_go_pct: 1.1, stage: "gain" });
  const a = row({ lots: [NEW, gone], held: { BBBX: 1, CCCX: 1 }, next_sale: { symbol: "CCCX", price: 42.05, to_go_pct: 1.1 } });
  it("stands at the bid its lot was marked at, and its lot is still sold", () => {
    expect(w.rungsOf(a, arms([]).funds, "CCCX").map((r) => [r.kind, r.price])).toEqual([
      ["sale", 42.05],
      ["bid", 20],
    ]);
    expect(w.nearestSale(a)!.symbol).toBe("CCCX");
    expect(w.roomSaid(a, "CCCX", ["BBBX"])).toBe("It buys no more of this fund, and still sells these lots");
    const t = text(html(<page.LadderCard a={a} t={arms([a])} />));
    expect(t).toContain("1.1% to go to its nearest sale, CCCX at 42.05");
    expect(t).not.toContain("not being sold");
    expect(t).not.toContain("No bid on record");
    expect(t).toContain("CCCX: last bid read");
    expect(w.rungsOf(a, arms([]).funds, "CCCX")[1]!.words).toBe("last bid read");
    const only = text(html(<page.LadderCard a={row({ lots: [gone], held: { CCCX: 1 }, levels: {} })} t={arms([a])} />));
    expect(only).toContain("CCCX: last bid read");
    expect(only).not.toContain("no bid on record");
    expect(only).not.toContain("bid now");
  });
  it("is left out of the limit per fund, so no total is said beside it", () => {
    expect(w.ruleSaid(a)!.room[0]).toBe("3 per fund");
  });
});

describe("its change", () => {
  it("sets it beside the arm it changes, and the lots, the fees and the gap add up", () => {
    const c = change();
    const t = said("session-decay");
    expect(t).toContain("Is its one change helping?");
    expect(t).toContain("can't tell yet against Every session");
    expect(t).toContain("after day 20, sells at breakeven");
    expect(t).toContain("Gap, sold and open -$18.00");
    expect(t).toContain("-$3.00 to +$2.00");
    expect(t).toContain("The other 7 lots that differ -$3.00");
    expect(t).toContain("Gap in the open lots' fees, estimated +$1.00");
    expect(t).not.toContain("HIDDEN");
    const shown = c.lots!.rows.slice(0, 2).reduce((n, r) => n + r.diff, 0);
    expect(shown + c.lots!.more.diff + c.lots!.fees).toBe(c.gap);
    expect(t).not.toContain("Which changes are measured against it?");
  });
  it("says each reading in a word", () => {
    const of = (state: LadderChange["state"], direction: LadderChange["direction"] = "better") =>
      w.gapWord({ state, direction, sessions: 7 }, 10);
    expect([of("ready"), of("ready", "worse"), of("leaning"), of("cant"), of("same"), of("unused"), of("short")]).toEqual([
      "ahead",
      "behind",
      "leaning ahead",
      "can't tell yet",
      "the same",
      "not used yet",
      "7 of 10 sessions",
    ]);
  });
  it("draws no range before there is one", () => {
    const h = html(<page.GapCard c={change({ state: "short", sessions: 4, mean: null, range: null })} least={10} />);
    expect(h).not.toContain("rg-line");
    expect(text(h)).toContain("95% range n/r");
  });
  it("does not say a range holds zero when it does not, though nothing is read from it yet", () => {
    const h = text(html(<page.GapCard c={change({ state: "unused", range: [1, 4], mean: 2 })} least={10} />));
    expect(h).not.toContain("holds zero");
    expect(text(html(<page.GapCard c={change()} least={10} />))).toContain("95% range, holds zero");
  });
  it("words how a lot came out differently", () => {
    const say = (own: LadderLotSide | null, against: LadderLotSide | null) => w.lotSaid(apart({ own, against }));
    expect(say(null, side())).toBe("the other sold it, this arm never bought");
    expect(say(null, side({ open: true }))).toBe("the other holds it, this arm never bought");
    expect(say(side({ open: true }), null)).toBe("it holds one, the other never bought");
    expect(say(side({ open: true }), side())).toBe("still open, the other sold");
    expect(say(side(), side({ open: true }))).toBe("it sold, the other still holds");
    expect(say(side({ stage: "breakeven" }), side())).toBe("sold at breakeven, not at the full gain");
    expect(say(side({ shares: 9 }), side())).toBe("9 shares, not 10");
    expect(say(side({ sold: "2026-12-11" }), side())).toBe("bought or sold at another price or day");
  });
  it("lists on the arm others are measured against, each of them", () => {
    const t = said("session");
    expect(t).toContain("Which changes are measured against it?");
    expect(t).toContain("Every session, target falls after day 20, sells at breakeven");
    expect(t).not.toContain("Is its one change helping?");
  });
  it("puts live beside its twin on that page alone", () => {
    expect(said("live-shadow")).toContain("TWIN PAIR");
    expect(said("session")).not.toContain("TWIN PAIR");
    expect(said("live-shadow")).not.toContain("What is it measured against?");
  });
  it("waits for the changes, and says when they could not be read", () => {
    expect(said("session-decay", reads({ changes: undefined }))).toContain("What is it measured against?");
    expect(said("session-decay", reads({ changes: lost("busy") }))).toContain("changes could not be read");
  });
});

describe("what it missed and the rest", () => {
  it("counts its skipped buys by limit over its own sessions", () => {
    const t = said("session-decay");
    expect(t).toContain("2 buys skipped In 23 full sessions.");
    expect(t).toContain("At its lot cap for the fund 2");
    expect(t).toContain("Lot too small 0");
    expect(said("session-decay", reads({ decisions: lost("busy") }))).toContain("decisions could not be read");
  });
  it("does not call an arm the decisions leave out while it is off one with nothing missed", () => {
    const off = row({ enabled: false, rule: null, levels: {}, next_buys: {}, room: null });
    const t = said("session-decay", reads({ arms: ok(arms([off])), decisions: ok(decisions({ arms: [] })) }));
    expect(t).toContain("Not counted while it is off");
    expect(t).toContain("not listed while it is off");
    expect(t).toContain("opens on this arm");
    const bare = said("session-decay", reads({ arms: ok(arms([{ ...off, lots: [], held: {} }])), decisions: ok(decisions({ arms: [] })) }));
    expect(bare).not.toContain("opens on this arm");
  });
  it("lists only the rule changes that touched it since it began", () => {
    const rules = [
      log({}),
      log({ date: "2026-11-05", key: "early" }),
      log({ key: "other", arms: ["once"] }),
      log({ key: "own", arms: ["session-decay"] }),
    ];
    expect(w.changesOf(rules, "session-decay", "2026-11-10").map((r) => r.key)).toEqual(["half_day_no_entries", "own"]);
    expect(w.changesOf(rules, "once", null).map((r) => r.key)).toEqual(["other"]);
  });
  it("links each tab on its paper side with a figure", () => {
    const h = view("session-decay");
    const t = text(h);
    expect(t).toContain("Where does it stand among the arms? 2nd of 2 by total");
    expect(t).toContain("3.85% of its gross");
    expect(t).toContain("1 buy today");
    for (const id of ["history", "positions", "performance", "costs", "decisions", "arms"])
      expect(h).toContain(`href="/ladder/${id}?mode=paper"`);
    expect(said("live-shadow")).toContain("not ranked its lots are live's size");
  });
  it("tells a read still out from one that failed and from nothing to divide by", () => {
    const rest = (r: Partial<Parameters<typeof page.LadderArmView>[0]["reads"]>) =>
      said("session-decay", reads(r)).split("Where is the rest?")[1]!;
    expect(rest({ costs: undefined })).toContain("What did fees take? – of its gross");
    expect(rest({ costs: lost("busy") })).toContain("n/r could not be read");
    expect(rest({ costs: ok(costs(null)) })).toContain("no gross to take it from");
    expect(rest({ decisions: ok(decisions({ date: "2026-12-14" })) })).toContain("1 buy on Dec 14");
  });
});

describe("the page", () => {
  it("names an arm it does not have, and keeps the picker", () => {
    const h = view("no-such-arm");
    expect(text(h)).toContain("No record of an arm called no-such-arm");
    expect(h).toContain('aria-label="arm"');
    expect(text(h)).not.toContain("Its ladder now");
  });
  it("says when the ladder did not answer", () => {
    expect(said("session", reads({ arms: lost("busy") }))).toContain("this arm could not be read");
  });
  it("has no paper and live switch in its head, and gives the arm's own name", () => {
    const h = html(<page.LadderArmHead name="session-decay" />);
    expect(h).toContain("session-decay");
    expect(h).not.toMatch(/mode-btn|role="group"/);
    expect(text(h)).toContain("history test failed");
  });
});
