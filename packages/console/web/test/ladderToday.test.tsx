import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { renderToString } from "react-dom/server";
import { MemoryRouter } from "react-router-dom";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import type {
  LadderDay,
  LadderDayArm,
  LadderDayBook,
  LadderDayFill,
  LadderDayFund,
  LadderDayOpenLot,
  LadderLiveDay,
  LadderLivePayload,
  LadderLiveStatus,
} from "@console/shared";

vi.mock("../src/lib/prefs", () => ({
  useBoolPref: () => false,
  usePrefsSync: () => undefined,
  usePrefsVersion: () => 0,
  writePref: async () => undefined,
  getPref: () => undefined,
}));

const page = await import("../src/pages/Ladder/LadderToday");
const head = await import("../src/pages/Ladder/LadderHead");
const parts = await import("../src/pages/Ladder/LadderParts");
const words = await import("../src/lib/ladderWords");
const { blockWords } = await import("../src/pages/Ladder/ladderDayWords");

/**
 * The ladder's today tab, paper and live. What is pinned: "real money" shows only on the module's own word;
 * a read that failed is never ready, armed or zero; the arms are never added together; a lot with no bid is
 * n/r; and nothing on the page arms or places anything. Every number is invented.
 */

beforeEach(() => {
  vi.useFakeTimers();
  vi.setSystemTime(new Date("2026-12-01T15:00:00-05:00"));
});
afterEach(() => vi.useRealTimers());

const html = (el: React.ReactElement, seed: [readonly unknown[], unknown][] = [], path = "/") => {
  const client = new QueryClient();
  for (const [key, data] of seed) client.setQueryData(key, data);
  return renderToString(
    <QueryClientProvider client={client}>
      <MemoryRouter initialEntries={[path]}>{el}</MemoryRouter>
    </QueryClientProvider>,
  )
    .replace(/<!--\s*-->/g, "")
    .replace(/&#x27;/g, "'");
};
/** What a reader sees: the text with no markup, spaces folded. */
const text = (out: string) =>
  out
    .replace(/<[^>]+>/g, " ")
    .replace(/\s+/g, " ")
    .trim();

const fund = (over: Partial<LadderDayFund> = {}): LadderDayFund => ({
  ref_close: 40,
  ticks: 300,
  first_at: "08:15",
  last_at: "14:40",
  low_ask: 36.95,
  low_at: "10:31",
  high_bid: 39.4,
  high_at: "08:20",
  last_bid: 37.65,
  path: [
    ["08:15", 39.3],
    ["10:30", 37],
    ["14:40", 37.66],
  ],
  gaps: [],
  ...over,
});

const lot = (over: Partial<LadderDayOpenLot> = {}): LadderDayOpenLot => ({
  position_id: "s:SEMX:1",
  symbol: "SEMX",
  shares: 6,
  cost: 37.2,
  bought_session: "2026-12-01",
  bought_time: "10:12",
  days: 0,
  target: 38.69,
  bid: 37.65,
  mark: 2.7,
  ...over,
});
const older = lot({ position_id: "s:SEMX:0", cost: 38.5, bought_session: "2026-11-24", days: 7, target: 40.04, mark: -5.1 });

const book = (over: Partial<LadderDayBook> = {}): LadderDayBook => ({
  sold: 7,
  sold_net: 61.38,
  open: 2,
  open_value: -454.2,
  mark: -2.4,
  open_fees: -0.06,
  total: 58.92,
  unmarked: 0,
  ...over,
});
const empty = book({ open: 0, open_value: 0, mark: 0, open_fees: 0, total: 61.38 });

const fill = (over: Partial<LadderDayFill> = {}): LadderDayFill => ({
  side: "buy",
  at: "2026-12-01T10:12:00-05:00",
  time: "10:12",
  symbol: "SEMX",
  price: 37.2,
  how: "crossed",
  lots: [{ arm: "live-shadow", position_id: "s:SEMX:1", shares: 6 }],
  ...over,
});

const STEPS = {
  SEMX: [
    { price: 34.59, shares: 7, waits: "name_cap_full" },
    { price: 32.17, shares: 7, waits: "name_cap_full" },
  ],
};

const arm = (name: string, over: Partial<LadderDayArm> = {}): LadderDayArm => ({
  arm: name,
  live: false,
  enabled: true,
  bought: 1,
  sold: 0,
  gross_pnl: 0,
  fees: 0,
  net_pnl: 0,
  open_at_close: 2,
  marked_change: -2.4,
  unmarked: 0,
  bought_value: -223.2,
  open_lots: [older, lot()],
  book: book(),
  once_done: false,
  steps: STEPS,
  limits: { lots: 5, dollars: 900 },
  ...over,
});

const paper = (over: Partial<LadderDay> = {}): LadderDay => ({
  today: { date: "2026-12-01", session: true },
  ok: true,
  mode: "paper",
  date: "2026-12-01",
  sessions: { all: ["2026-11-30", "2026-12-01"], prev: "2026-11-30", next: null, latest: "2026-12-01" },
  hours: { start: "08:15", end: "20:00" },
  live_arm: "session",
  loop: { ticks: 300, first_at: "08:15", last_at: "14:40" },
  funds: { SEMX: fund() },
  fills: [fill()],
  skipped: [],
  arms: [
    arm("once", { bought: 0, sold: 1, net_pnl: 31.41, open_lots: [], book: empty }),
    arm("session", { live: true }),
    arm("live-shadow", { twin: true }),
  ],
  next_buys: {},
  next_session: null,
  ...over,
});

const live = (over: Partial<LadderLiveDay> = {}): LadderLiveDay => ({
  ok: true,
  mode: "live",
  date: "2026-12-01",
  sessions: { all: ["2026-11-30", "2026-12-01"], prev: "2026-11-30", next: null, latest: "2026-12-01" },
  arm: "session",
  funds: ["SEMX"],
  dry_run: false,
  hours: { start: "08:15", end: "20:00" },
  armed: {
    armed_at: "07:50",
    armed_on: "2026-12-01",
    armed_by: "x",
    disarmed_at: null,
    disarmed_on: null,
    disarmed_by: null,
    disarm_reason: null,
  },
  intents: [],
  blocked: [],
  alerts: [],
  orders: [],
  fills: [fill()],
  net: { bought: 1, sold: 0, gross_pnl: 0, fees: 0, net_pnl: 0, open_at_close: 2, marked_change: -11.4, unmarked: 0, bought_value: -223.2 },
  open_lots: [older, lot()],
  book: book(),
  steps: STEPS,
  limits: { lots: 5, dollars: 900 },
  next_session: null,
  fund_days: { SEMX: fund() },
  paper_lows: {},
  paper_twin: {
    arm: "live-shadow",
    bought: 1,
    sold: 0,
    net_pnl: 0,
    marked_change: -11.4,
    book: book(),
    same: { lots: true, prices: true },
  },
  checks: null,
  ...over,
});

const GATES = [
  "live.enabled",
  "live.gate0_confirmed",
  "modules.ladder.enabled",
  "arm.record",
  "account.designated",
  "halt.flag",
  "session.half_day",
  "live.arm",
  "live.symbols",
  "live.limits",
];

const status = (over: Partial<LadderLiveStatus> = {}): LadderLiveStatus => {
  const unmet = over.unmetGates ?? [];
  return {
    ok: true,
    error: null,
    mode: "live",
    note: null,
    today: "2026-12-01",
    ready: true,
    newBuysAllowed: true,
    armedToday: true,
    armedFor: "2026-12-01",
    armedSince: "2026-11-20",
    standing: true,
    account: "****1234",
    haltFlag: false,
    unmetGates: unmet,
    gates: GATES.map((name) => ({
      name,
      ok: !unmet.includes(name),
      reason: unmet.includes(name) ? "module's reason" : "holds",
      blocks: "all",
    })),
    held: { unresolved: [], unrecorded: 0 },
    checks: {
      at: null,
      date: "2026-12-01",
      positionsReadable: true,
      funds: [{ fund: "SEMX", ledger: 12, broker: 12, status: "match", suspectedSplit: null }],
      blocked: [],
      splitsDeclared: [],
      splitProblems: [],
      intents: [],
    },
    ...over,
  };
};
const dead = status({
  ok: false,
  error: "no answer",
  mode: null,
  armedToday: null,
  newBuysAllowed: null,
  account: null,
  gates: [],
  checks: null,
  standing: undefined,
});

const payload = (over: Partial<LadderLivePayload> = {}) =>
  ({ ledger: "ok", ledgerError: null, orphans: { at: null, count: 0 }, lastIteration: { ageSeconds: 24 }, ...over }) as LadderLivePayload;

const paperText = (day: LadderDay, picked: string | null = null) =>
  text(html(<page.LadderPaperToday res={{ ok: true, data: day, error: null }} arm={picked} onArm={() => undefined} />));
const liveHtml = (day: LadderLiveDay | null, st: LadderLiveStatus | undefined = status(), pay = payload(), error: string | null = null) =>
  html(<page.LadderLiveToday res={{ ok: day !== null, data: day, error }} live={pay} status={st} />);
const liveText = (...a: Parameters<typeof liveHtml>) => text(liveHtml(...a));

describe("paper's session", () => {
  it("says the module has not run, or that the read failed, and draws no figure for either", () => {
    const none = text(html(<page.LadderPaperToday res={undefined} arm={null} onArm={() => undefined} absent />));
    expect(none).toContain("has not run on this machine");
    const failed = text(
      html(<page.LadderPaperToday res={{ ok: false, data: null, error: "ledger is locked" }} arm={null} onArm={() => undefined} />),
    );
    expect(failed).toContain("the session could not be read");
    expect(failed).toContain("ledger is locked");
    expect(none + failed).not.toContain("$");
  });

  it("lists every arm in plain words, live's twin first, and adds none together", () => {
    const out = html(<page.LadderPaperToday res={{ ok: true, data: paper(), error: null }} arm={null} onArm={() => undefined} />);
    const names = [...out.matchAll(/aria-pressed="(true|false)">([^<]*)</g)].map((m) => [m[2], m[1]]);
    expect(names).toEqual([
      ["Live's paper twin", "true"],
      ["Every session", "false"],
      ["One lot a session", "false"],
    ]);
    expect(text(out)).toContain("6 SEMX at 37.20");
    expect(text(out)).toContain("+$31.41");
    expect(text(out)).toContain("never added together");
    expect(out).not.toContain("live-shadow");
  });

  it("reads the arm picked below, and falls back to the twin for one the session does not have", () => {
    expect(paperText(paper(), "once")).toContain("Open lots, One lot a session");
    expect(paperText(paper(), "once")).toContain("No lot is open");
    expect(paperText(paper(), "gone")).toContain("Open lots, Live's paper twin");
  });

  it("names why an arm bought nothing on its row", () => {
    const skip = {
      symbol: "SEMX",
      reason: "name_cap_full",
      from: null,
      to: null,
      level: 34.59,
      held: 2,
      cap: 2,
      arms: ["session"],
      occurrences: 4,
    };
    expect(paperText(paper({ skipped: [skip] }))).toContain("SEMX full");
    expect(paperText(paper())).not.toContain("SEMX full");
  });

  it("says why an arm has no buy step", () => {
    const off = paper({ arms: [arm("once", { enabled: false, steps: { SEMX: [] } })] });
    expect(paperText(off)).toContain("This arm is switched off, so it buys nothing.");
    const done = paper({ arms: [arm("once", { bought: 1, once_done: true, steps: { SEMX: [] } })] });
    expect(paperText(done)).toContain("It has bought its one lot for the session.");
    // Another arm that bought and has no step is short of a close, not done for the session.
    const unpriced = paper({ arms: [arm("chain", { bought: 1, steps: { SEMX: [] } })] });
    expect(paperText(unpriced)).toContain("No buy step: no close to price one from.");
  });

  it("says a fund it only holds a lot of is not one it buys, and names its own percentages", () => {
    const held = paper().arms.find((x) => x.open_lots.length > 0)!;
    const symbol = held.open_lots[0]!.symbol;
    const out = paperText(paper({ arms: [{ ...held, steps: {} }], levels: { [held.arm]: { [symbol]: { drop: 0.04, gain: 0.02 } } } }));
    expect(out).toContain("The arm does not buy this fund.");
    expect(out).not.toContain("no close to price one from");
    expect(out).toContain("own percentages");
    expect(paperText(paper())).not.toMatch(/does not buy this fund|own percentages/);
  });
});

describe("the open lots", () => {
  it("adds up, with the count and the money held against today's limits", () => {
    const out = paperText(paper());
    expect(out).toContain("2 of 5 lots, $454.20 of $900 held. Bid at 2:40 PM, before fees.");
    expect(out).toContain(
      "Net of all 7 lots sold +$61.38 Open lots at the bid -$2.40 Fees on the open lots, estimated -$0.06 Total, sold and open +$58.92",
    );
    expect(out).toContain("at its cap");
  });

  it("shows no limit and no cap on a past session, whose limits may have been others", () => {
    const past = paper({ date: "2026-11-30", sessions: { all: [], prev: null, next: "2026-12-01", latest: "2026-12-01" } });
    const out = paperText(past);
    expect(out).toContain("2 lots, $454.20 held.");
    expect(out).not.toContain("of 2 lots");
    expect(out).not.toContain("at its cap");
    expect(out).toContain("Next buy 34.59");
    expect(out).not.toContain("waits for a sale");
    expect(out).toContain("What did each arm do that day?");
    expect(out).toContain("What was open, and what was it worth?");
  });

  it("is at its cap only when no fund can take another lot", () => {
    const step = (waits: string | null) => [{ price: 30, shares: 6, waits }];
    expect(page.atCap({ A: step("name_cap_full"), B: step("arm_cap_full") })).toBe(true);
    expect(page.atCap({ A: step("name_cap_full"), B: step(null) })).toBe(false);
    expect(page.atCap({ A: step(null), B: step("dollar_ceiling") })).toBe(false);
    expect(page.atCap({ A: step("half_day_no_entries") })).toBe(false);
    expect(page.atCap({ A: [] })).toBe(false);
    expect(page.atCap({ A: step("name_cap_full"), B: [] })).toBe(false);
  });

  it("still speaks of now when the newest session is not today, as over a weekend", () => {
    vi.setSystemTime(new Date("2026-12-05T12:00:00-05:00"));
    const none = paper({ arms: [arm("live-shadow", { twin: true, open_lots: [], book: empty })] });
    expect(paperText(none)).toContain("What is open, and what is it worth?");
    expect(paperText(none)).toContain("No lot is open There is room for 5 lots.");
  });

  it("reads n/r where a lot has no bid, never zero", () => {
    const b = book({ mark: null, open_fees: null, total: null, unmarked: 1 });
    const out = paperText(
      paper({ arms: [arm("live-shadow", { twin: true, book: b, open_lots: [{ ...older, bid: null, mark: null }, lot()] })] }),
    );
    expect(out).toContain("Total, sold and open n/r");
    expect(out).toContain("1 lot n/r");
    expect(out).not.toContain("$0.00 open lots");
  });

  it("says Today only for a lot bought in today's session", () => {
    expect(text(html(<parts.LotRows lots={[lot()]} day="2026-12-01" />))).toContain("Today, 10:12 AM");
    vi.setSystemTime(new Date("2026-12-02T12:00:00-05:00"));
    expect(text(html(<parts.LotRows lots={[lot()]} day="2026-12-01" />))).toContain("Dec 1, 10:12 AM");
  });

  it("marks the lot nearest its sell price as the next sale, and a lot held past 18 days as old", () => {
    expect(parts.nextSale([older, lot()])).toBe("s:SEMX:1");
    expect(parts.nextSale([lot({ bid: null })])).toBeNull();
    const out = text(html(<parts.LotRows lots={[{ ...older, days: 19 }, lot({ days: 18 })]} day="2026-12-01" />));
    expect(out.match(/next sale/g)).toHaveLength(1);
    expect(out.match(/\bold\b/g)).toHaveLength(1);
    expect(out).toContain("2.8% to go");
  });
});

describe("the price and the next buys", () => {
  const model = (over: Partial<Parameters<typeof parts.priceModel>[0]> = {}) =>
    parts.priceModel({
      hours: { start: "08:15", end: "20:00" },
      fund: fund(),
      fills: [fill()],
      targets: [40.04, 38.69],
      next: 34.59,
      ...over,
    });

  it("draws each price on one scale, highest at the top, and never the same buy twice", () => {
    const m = model();
    expect(m.lines.map((l) => [l.kind, l.price])).toEqual([
      ["target", 40.04],
      ["close", 40],
      ["target", 38.69],
      ["bought", 37.2],
    ]);
    expect(m.lines.every((l, i) => i === 0 || l.y > m.lines[i - 1]!.y)).toBe(true);
    expect(model({ next: 37.2 }).lines.filter((l) => l.price === 37.2)).toHaveLength(1);
    expect(model({ next: 36.8 }).lines.at(-1)).toMatchObject({ kind: "next", price: 36.8 });
  });

  it("names a sell price far above the session instead of flattening the day for it", () => {
    const m = model({ targets: [55, 38.69] });
    expect(m.above).toEqual([55]);
    expect(m.lines.map((l) => l.price)).not.toContain(55);
  });

  it("keeps labels a line apart and inside the plot", () => {
    const at = parts.spreadLabels([10, 11, 12, 206], 208);
    for (let i = 1; i < at.length; i++) expect(at[i]! - at[i - 1]!).toBeGreaterThanOrEqual(17);
    expect(at.at(-1)).toBeLessThanOrEqual(201);
  });

  it("says a full step waits for a sale and a buy at the broker is resting, in place of each other", () => {
    expect(paperText(paper())).toContain("Next buy 34.59 8.1% under the bid waits for a sale");
    const steps = { SEMX: [{ price: 34.59, shares: 7, waits: null, resting: true }] };
    const out = liveText(live({ steps }));
    expect(out).toContain("Next buy 34.59 8.1% under the bid resting");
    expect(out).not.toContain("waits for a sale");
  });

  it("turns to the next session's steps only once this one is over", () => {
    const next = { date: "2026-12-02", half_day: true, steps: {} };
    const day = { date: "2026-12-01", hours: { end: "20:00" } };
    const at = (t: string) => Date.parse(`2026-12-01T${t}-05:00`);
    expect(page.stepsAhead(day, next, at("19:59:00"))).toBeNull();
    expect(page.stepsAhead(day, next, at("20:00:00"))).toBe(next);
    expect(page.stepsAhead({ ...day, date: "2026-11-30" }, next, at("09:00:00"))).toBe(next);
    expect(page.stepsAhead(day, null, at("21:00:00"))).toBeNull();
    vi.setSystemTime(new Date("2026-12-01T21:00:00-05:00"));
    const steps = { SEMX: [{ price: 35.01, shares: 6, waits: "half_day_no_entries" }] };
    const out = liveText(live({ next_session: { ...next, ref_closes: {}, steps } }));
    expect(out).toContain("Next buys, Wed, Dec 2, a half day");
    expect(out).toContain("half day, no buys");
  });

  it("names what else held buys back, never a full cap or the clock", () => {
    const row = (reason: string, symbol = "SEMX") => ({ symbol, reason, from: null, to: null, occurrences: 1 });
    const day = live({
      blocked: [row("name_cap_full"), row("dollar_ceiling"), row("after_disarm_at", "-"), row("settled_cash_short"), row("halted", "-")],
    });
    expect(blockWords(day)).toEqual(["SEMX: Not enough settled cash for the buy.", "The halt flag is up: no new buys."]);
    expect(liveText(day)).toContain("buys held back");
    expect(liveText(live())).not.toContain("buys held back");
  });

  it("says which stretch had no quotes", () => {
    const gaps = [{ start: "11:00", end: "12:10", kind: "gap" }] as unknown as LadderDayFund["gaps"];
    expect(paperText(paper({ funds: { SEMX: fund({ gaps }) } }))).toContain("quotes missing");
    expect(paperText(paper())).not.toContain("quotes missing");
  });
});

describe("live's header", () => {
  const head = (st: LadderLiveStatus) =>
    text(
      html(<page.LadderTodayHead mode="live" onMode={() => undefined} arm={null} />, [
        [["ladder-live-status"], st],
        [["ladder-live-day", null], { ok: true, data: live(), error: null }],
      ]),
    );

  it("says real money only on the module's own word", () => {
    expect(head(status())).toContain("live, real money");
    expect(head(status())).toContain("****1234");
    expect(head(status({ mode: "dry-run" }))).toContain("live, practice run");
    expect(head(status({ mode: "dry-run" }))).not.toContain("real money");
    expect(head(dead)).toContain("live, state unknown");
    expect(head(dead)).not.toContain("real money");
  });

  it("always says the rule failed its own test, on paper too", () => {
    expect(head(status())).toContain("history test failed");
    expect(text(html(<page.LadderTodayHead mode="paper" onMode={() => undefined} arm={null} />))).toContain("history test failed");
  });
});

describe("whether live is ready", () => {
  it("reads each state in words, and a failed read as not known", () => {
    const w = (over: Partial<LadderLiveStatus>, ended = false) => page.readyWords(status(over), ended);
    expect(w({})).toEqual({ head: "Armed", unit: "until you switch it off", sub: "All 10 checks pass. Orders are real.", tone: "ok" });
    expect(w({ standing: false }).unit).toBe("for today");
    expect(w({ mode: "dry-run" }).sub).toContain("it sends no order");
    expect(w({ mode: "dry-run" }).sub).not.toContain("Orders are real");
    expect(w({ mode: null }).sub).toContain("not known");
    expect(w({ armedToday: false, standing: false, unmetGates: ["arm.record"] })).toMatchObject({ head: "Not armed", tone: "wait" });
    expect(w({ armedToday: false, standing: false, unmetGates: ["arm.record"] }, true).sub).toContain("has ended");
    // The standing arm after hours: still armed, its buys over for the session.
    expect(w({ unmetGates: ["arm.record"] })).toMatchObject({
      head: "Armed",
      tone: "wait",
      sub: "This session's buys are over. It buys again next session.",
    });
    expect(w({ unmetGates: ["live.limits"], newBuysAllowed: false })).toMatchObject({
      head: "Armed",
      tone: "bad",
      sub: "1 of 10 checks does not pass.",
    });
    expect(w({ armedToday: null })).toMatchObject({ head: "Not known", tone: "bad" });
    expect(page.readyWords(dead, false)).toMatchObject({ head: "Not known", sub: "no answer", tone: "bad" });
  });

  it("has plain words for every check the module sends", () => {
    for (const g of GATES) expect(page.gateWords(g), g).not.toBe(g);
    expect(page.gateWords("new.check")).toBe("new.check");
  });

  it("shows the shares, the loop, held orders, orphans and what stops buys", () => {
    const ok = liveText(live());
    expect(ok).toContain("Shares at the broker / in the ledger 12 / 12");
    expect(ok).toContain("Loop last ran 24 seconds ago");
    expect(ok).toContain("Orders sent but not confirmed none");
    expect(ok).not.toContain("buys stopped");
    const bad = status({ haltFlag: true, held: { unresolved: ["a"], unrecorded: 1 } });
    const out = liveText(live(), bad, payload({ orphans: { at: null, count: 3 } }));
    expect(out).toContain("Orders sent but not confirmed 2");
    expect(out).toContain("Orders at the broker it did not record 3");
    expect(out).toContain("buys stopped");
    const unread = status({ checks: { ...status().checks!, positionsReadable: false } });
    expect(liveText(live(), unread)).toContain("in the ledger not read");
  });

  it("carries no control that arms, disarms or places, and links to where arming is done", () => {
    const out = liveHtml(live());
    expect(out).toContain('href="/live"');
    expect(out).not.toMatch(/<(input|form|select)/);
    const names = [...out.matchAll(/<button[^>]*?(?:aria-label="([^"]*)")?[^>]*>(.*?)<\/button>/g)].map((m) => text(m[2]!));
    expect(names.length).toBeGreaterThan(3);
    for (const n of names) expect(n).not.toMatch(/^(arm|disarm|buy|sell|halt|place|cancel)/i);
  });

  it("says it is about now when a past session is shown", () => {
    const past = live({ date: "2026-11-30", sessions: { all: [], prev: null, next: "2026-12-01", latest: "2026-12-01" } });
    expect(liveText(past)).toContain("now, not Nov 30");
    expect(liveText(past)).toContain("What happened that day, and is live ready now?");
    expect(liveText(live())).not.toContain("now, not");
  });

  it("counts time in the largest unit that reads well", () => {
    expect([1, 24, 180, 7200, 200_000].map(head.agoWords)).toEqual([
      "1 second ago",
      "24 seconds ago",
      "3 minutes ago",
      "2 hours ago",
      "2 days ago",
    ]);
  });
});

describe("live's session", () => {
  it("says what was bought and sold, lots that filled together as one", () => {
    expect(page.fillWords(live())).toBe("Bought 6 SEMX at 37.20, 10:12 AM.");
    const two = fill({
      side: "sell",
      price: 38.69,
      time: "16:29",
      lots: [6, 7].map((shares, i) => ({ arm: "live", position_id: `${i}`, shares })),
    });
    expect(page.fillWords(live({ fills: [two] }))).toBe("Sold 13 SEMX in 2 lots at 38.69, 4:29 PM.");
    expect(page.fillWords(live({ fills: [] }))).toBe("Nothing bought or sold.");
    expect(page.fillWords(live({ fills: [], dry_run: true, book: empty }))).toContain("sends no order");
  });

  it("reads the open lots' move as n/r with no bid, and none open with nothing held", () => {
    const at = (net: Partial<LadderLiveDay["net"]>) => liveText(live({ net: { ...live().net, ...net } }));
    expect(at({})).toContain("Open lots moved today -$11.40");
    expect(at({ marked_change: null })).toContain("Open lots moved today n/r");
    expect(at({ open_at_close: 0, marked_change: 0 })).toContain("Open lots moved today none open");
  });

  it("reads a practice run from the session's own record, not from what live does now", () => {
    const intent = { kind: "place", side: "buy", symbol: "SEMX", shares: 6, limit: 37.2, client_id: "c1", from: "10:12", validated: true };
    const intents = [intent] as unknown as LadderLiveDay["intents"];
    const none = { orders: [], fills: [], book: empty, open_lots: [] };
    expect(page.wasPractice(live({ ...none, intents, dry_run: false }))).toBe(true);
    expect(page.wasPractice(live({ ...none, dry_run: true }))).toBe(true);
    const old = { all: ["2026-12-01", "2026-12-02"], prev: null, next: "2026-12-02", latest: "2026-12-02" };
    expect(page.wasPractice(live({ ...none, dry_run: true, sessions: old }))).toBe(false);
    // Lots still held, or a real fill, are live's own whatever the setting says now.
    expect(page.wasPractice(live({ dry_run: true, fills: [] }))).toBe(false);
    expect(page.twinWords(live({ dry_run: true })).head).toBe("Same lots");
  });

  it("says when and by whom today's arm was ended, a standing one too", () => {
    const off = status({ armedToday: false, standing: false, unmetGates: ["arm.record"] });
    const ended = { ...live().armed, disarmed_at: "11:05", disarmed_on: "2026-12-01", disarmed_by: "watchdog", disarm_reason: "gate_off" };
    const out = liveText(live({ armed: ended }), off);
    expect(out).toContain("disarmed by watchdog (gate off) at 11:05 AM");
    expect(liveText(live(), off)).not.toContain("disarmed by");
    const sessions = { all: [], prev: null, next: null, latest: "2026-12-01" };
    const past = live({ date: "2026-11-30", sessions, armed: { ...live().armed, armed_at: null } });
    // The journal answers for a past session, whatever the status says or fails to.
    expect(liveText(past, status({ ok: false, error: "down" }))).toContain("not armed");
    const standing = { ...ended, armed_on: "2026-11-20" };
    expect(liveText(live({ armed: standing }), off)).toContain(
      "standing arm given Fri, Nov 20; disarmed by watchdog (gate off) at 11:05 AM",
    );
  });

  it("never says the loop has not run when its record could not be read", () => {
    const out = liveText(live(), status(), payload({ ledger: "failed", lastIteration: null }));
    expect(out).toContain("Loop last ran not read");
  });

  it("does not call a half day a failed check", () => {
    const s = status({ unmetGates: ["session.half_day"], newBuysAllowed: false });
    s.gates = s.gates.map((g) =>
      g.name === "session.half_day" ? { ...g, reason: "an early-close session, so no new buy", blocks: "new_buys" } : g,
    );
    expect(page.readyWords(s, false)).toMatchObject({
      head: "Armed",
      tone: "wait",
      sub: "No new buys: a half day. Open lots can still sell.",
    });
  });

  it("warns that the paper loop is quiet only while it should be running", () => {
    const hours = { hours: { start: "08:15", end: "20:00" }, today: { date: "2026-12-01", session: true } };
    const closed = { ...hours, today: { date: "2026-12-25", session: false } };
    const at = (t: string) => new Date(`${t}-05:00`).getTime();
    expect(head.loopQuiet(4000, hours, at("2026-12-01T11:00:00"))).toBe(true);
    expect(head.loopQuiet(null, hours, at("2026-12-01T11:00:00"))).toBe(true);
    expect(head.loopQuiet(40, hours, at("2026-12-01T11:00:00"))).toBe(false);
    expect(head.loopQuiet(40_000, hours, at("2026-12-01T08:17:00"))).toBe(false);
    expect(head.loopQuiet(4000, hours, at("2026-12-01T21:00:00"))).toBe(false);
    expect(head.loopQuiet(4000, closed, at("2026-12-25T11:00:00"))).toBe(false);
  });

  it("keeps an arm's own reason, and never puts this session's steps under the next one's heading", () => {
    vi.setSystemTime(new Date("2026-12-01T21:00:00-05:00"));
    const next = { date: "2026-12-02", half_day: false, steps: {} };
    const off = paper({ arms: [arm("chain", { enabled: false, steps: {} })], next_session: next as unknown as LadderDay["next_session"] });
    expect(paperText(off)).toContain("This arm is switched off, so it buys nothing.");
    const out = liveText(live({ next_session: next as unknown as LadderLiveDay["next_session"] }));
    expect(out).toContain("No buy step yet: that close has not posted.");
    expect(out).not.toContain("Next buy 34.59");
  });

  it("is an honest empty state where live never ran, and an error where its read failed", () => {
    const none = liveText(null, status(), payload({ ledger: "absent", lastIteration: null }), "no live ledger");
    expect(none).toContain("Live has not run on this machine");
    expect(none).toContain("Loop last ran never");
    expect(liveText(null, status(), payload(), "file is not a database")).toContain("file is not a database");
  });

  it("compares live with its twin by the module's own verdict, and never as more money", () => {
    const twin = (over: object, day: Partial<LadderLiveDay> = {}) =>
      page.twinWords(live({ ...day, paper_twin: { ...live().paper_twin, ...over } }));
    expect(twin({})).toEqual({
      head: "Same lots",
      sub: "Both bought 1 lot and sold nothing, and they hold the same 2 lots. Every price matches.",
    });
    expect(twin({ same: { lots: true, prices: false } }).sub).toContain("Some prices differ.");
    expect(twin({ same: { lots: false, prices: false } }).head).toBe("Not the same lots");
    expect(twin({ same: { lots: false, prices: false } }, { dry_run: true, fills: [], book: empty }).head).toBe("Practice run");
    expect(liveText(live())).toContain("never added together");
  });
});

describe("the ladder's words", () => {
  it("keeps a new arm's config name, after the ones it has words for", () => {
    expect(words.armWords("brand-new")).toBe("brand-new");
    expect(words.byArmOrder([{ arm: "brand-new" }, { arm: "decay" }, { arm: "live-shadow" }]).map((a) => a.arm)).toEqual([
      "live-shadow",
      "decay",
      "brand-new",
    ]);
  });

  it("gives a reason it has no words for as the module wrote it", () => {
    expect(words.skipChip("SEMX", "some_new_rule")).toBe("SEMX some new rule");
    expect(words.waitWords("some_new_rule")[0]).toBe("some new rule");
  });

  it("scales prices to round ends that hold every price", () => {
    expect(words.priceTicks([36.8, 38.69, 40.04])).toEqual([36, 38, 40, 42]);
    for (const xs of [[37.2], [0.004, 0.02], [120, 480]]) {
      const t = words.priceTicks(xs);
      expect(t[0]!).toBeLessThanOrEqual(Math.min(...xs));
      expect(t.at(-1)!).toBeGreaterThanOrEqual(Math.max(...xs));
      expect(t.length).toBeLessThanOrEqual(5);
    }
    expect(words.priceTicks([])).toEqual([]);
  });
});
