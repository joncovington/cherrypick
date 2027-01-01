import { describe, it, expect, vi } from "vitest";
import { renderToString } from "react-dom/server";
import { MemoryRouter } from "react-router-dom";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import type { LadderDay, LadderDayFill, LadderDaySkip, LadderLiveDay, LadderLiveStatus, ModulePerformanceResult } from "@console/shared";

vi.mock("../src/lib/prefs", () => ({
  useBoolPref: () => false,
  usePrefsSync: () => undefined,
  usePrefsVersion: () => 0,
  writePref: async () => undefined,
  getPref: () => undefined,
}));

const popover = vi.hoisted(() => vi.fn());
vi.mock("../src/lib/useModalDialog", async (orig) => {
  const real = await orig<typeof import("../src/lib/useModalDialog")>();
  return {
    ...real,
    usePopover: (...args: Parameters<typeof real.usePopover>) => {
      popover(...args);
      return real.usePopover(...args);
    },
  };
});

const words = await import("../src/pages/Ladder/ladderDayWords");

const html = (el: React.ReactElement) =>
  renderToString(
    <QueryClientProvider client={new QueryClient()}>
      <MemoryRouter>{el}</MemoryRouter>
    </QueryClientProvider>,
  ).replace(/<!--\s*-->/g, "");

const fund = (over: Partial<LadderDay["funds"][string]> = {}): LadderDay["funds"][string] => ({
  ref_close: 50.37,
  ticks: 699,
  first_at: "08:15",
  last_at: "19:59",
  low_ask: 50.85,
  low_at: "09:36",
  high_bid: 53.35,
  high_at: "15:36",
  last_bid: 52.96,
  path: [
    ["08:15", 51],
    ["12:00", 52.5],
    ["19:55", 52.9],
  ],
  gaps: [],
  ...over,
});

const quiet = (over: Partial<LadderDay> = {}): LadderDay => ({
  ok: true,
  mode: "paper",
  date: "2026-12-01",
  sessions: { all: ["2026-11-30", "2026-12-01"], prev: "2026-11-30", next: null, latest: "2026-12-01" },
  hours: { start: "08:15", end: "20:00" },
  live_arm: "session",
  loop: { ticks: 699, first_at: "08:15", last_at: "19:59" },
  funds: { TQQQ: fund() },
  fills: [],
  skipped: [],
  drops: { session: 0.07, once: 0.05, chain: 0.07 },
  arms: [
    {
      arm: "session",
      live: true,
      enabled: true,
      bought: 0,
      sold: 0,
      gross_pnl: 0,
      fees: 0,
      net_pnl: 0,
      open_at_close: 0,
      marked_change: 0,
      unmarked: 0,
      open_lots: [],
    },
    {
      arm: "chain",
      live: false,
      enabled: true,
      bought: 0,
      sold: 0,
      gross_pnl: 0,
      fees: 0,
      net_pnl: 0,
      open_at_close: 1,
      marked_change: 96.6,
      unmarked: 0,
      open_lots: [],
    },
  ],
  next_buys: {
    TQQQ: [
      { price: 46.84, basis: "prev_close", arms: ["session", "once"], held: 0 },
      { price: 24.17, basis: "last_lot", arms: ["chain"], held: 1, anchor: 25.99, oldest_open: 45.81, oldest_open_session: "2026-11-19" },
    ],
  },
  ...over,
});

const sell = (over: Partial<LadderDayFill> = {}): LadderDayFill => ({
  side: "sell",
  at: "2026-11-30T12:17:14-05:00",
  time: "12:17",
  symbol: "TQQQ",
  price: 50.72,
  how: "crossed",
  lots: ["session", "once"].map((arm) => ({
    arm,
    position_id: `${arm}:TQQQ:2026-11-19:1`,
    shares: 20,
    target: 50.72,
    bought_price: 48.76,
    bought_session: "2026-11-19",
    hold_days: 11,
    gross_pnl: 39.2,
    fees: 0.07,
    net_pnl: 39.13,
  })),
  ...over,
});

describe("the ladder day's words", () => {
  it("words a gap fill and a resting cross apart, and folds the arms on one fill", () => {
    const gapBuy: LadderDayFill = {
      side: "buy",
      at: "x",
      time: "08:15",
      symbol: "SOXL",
      price: 27.95,
      how: "gap",
      lots: [
        { arm: "once", position_id: "a", shares: 32, level: 30.31, basis: "prev_close" },
        { arm: "chain", position_id: "b", shares: 33, level: 30.24, basis: "prev_close" },
      ],
    };
    expect(words.fillWhy(gapBuy)).toBe("Level 30.31 (chain 30.24). The fund was already under it, so the buy filled at the ask.");
    expect(words.sharesText(gapBuy)).toBe("32–33 sh");
    const buy: LadderDayFill = { ...gapBuy, how: "crossed", lots: [{ ...gapBuy.lots[0]! }] };
    const levels = { once: { SOXL: { drop: 0.04, gain: 0.02 } } };
    expect(words.fillWhy(buy, { drops: { once: 0.05 }, levels })).toContain(": 4% under the previous close");
    expect(words.fillWhy(buy, { drops: { once: 0.05 } })).toContain(": 5% under the previous close");
    expect(words.fillWhy(buy)).toMatch(/: under the previous close/);
    expect(words.fillWhy(sell())).toBe("Target 50.72, reached. Bought 2026-11-19 at 48.76, held 11 days.");
    expect(words.fillNet(sell())).toBe("+$39.13 per lot");
    const two = sell({ lots: [...sell().lots, { ...sell().lots[0]!, arm: "session", position_id: "s2", net_pnl: 41 }] });
    expect(words.fillArms(two)).toEqual(["session ×2", "once"]);
    expect(words.fillNet(two)).toBe("+$39.13 / +$41.00");
  });
});

const liveDay = (over: Partial<LadderLiveDay> = {}): LadderLiveDay => ({
  ok: true,
  mode: "live",
  date: "2026-12-01",
  sessions: { all: ["2026-12-01"], prev: null, next: null, latest: "2026-12-01" },
  arm: "session",
  funds: ["TQQQ"],
  dry_run: true,
  hours: { start: "08:15", end: "20:00" },
  armed: {
    armed_at: "02:11",
    armed_on: "2026-12-01",
    armed_by: "live-ladder-start",
    disarmed_at: "20:00",
    disarmed_on: "2026-12-01",
    disarmed_by: "ladder-tick",
    disarm_reason: "past_disarm_at",
  },
  intents: [
    {
      kind: "place",
      side: "buy",
      symbol: "TQQQ",
      client_id: "ldr.b.TQQQ.20261201.1.10x4684",
      from: "08:15",
      to: "08:15",
      occurrences: 1,
      shares: 10,
      limit: 46.84,
      tif: "Ext",
      why: "level 1 at 46.84",
      validated: true,
    },
  ],
  blocked: [
    { symbol: "TQQQ", reason: "name_cap_full", from: "08:15", to: "19:59", occurrences: 699 },
    { symbol: "-", reason: "after_disarm_at", from: "20:00", to: "20:00", occurrences: 1 },
  ],
  alerts: [],
  orders: [],
  fills: [],
  net: { bought: 0, sold: 0, gross_pnl: 0, fees: 0, net_pnl: 0, open_at_close: 0 },
  paper_lows: { TQQQ: { low_ask: 50.85, low_at: "09:36" } },
  paper_twin: { arm: "session", bought: 0, sold: 0, net_pnl: 0 },
  checks: { positions: { readable: true, funds: { TQQQ: { ledger: 0, broker: 0, status: "match" } } } },
  ...over,
});

// The arm state unknown (`armedToday` null): a failing arm record is a failure, never a wait.
const gates = (armOk: boolean) =>
  ({
    ok: true,
    armedToday: null,
    unmetGates: armOk ? [] : ["arm.record"],
    gates: [
      { name: "live.enabled", ok: true, blocks: "all", reason: "on" },
      { name: "arm.record", ok: armOk, blocks: "all", reason: "arm stamp is None" },
    ],
  }) as unknown as LadderLiveStatus;

describe("the ladder's live day", () => {
  it("lists the session's rows in plain words, with no raw block code", () => {
    const rows = words.liveRows(liveDay());
    expect(rows.map((r) => r.kind)).toEqual(["ARMED", "WOULD REST", "SKIP", "DISARMED"]);
    expect(rows[1]!.what).toBe("Buy 10 TQQQ at 46.84 · extended hours, day");
    expect(rows[1]!.end).toBe("not reached · low ask 50.85 at 09:36");
    expect(rows.map((r) => r.why).join(" ")).not.toContain("name_cap_full");
    expect(rows.some((r) => r.why.includes("after_disarm_at"))).toBe(false);
  });
});

// --------------------------------------------------------------------------- #1741: the today page's design
const { DayStepper } = await import("../src/pages/Ladder/LadderDay");
const { SessionCalendar } = await import("../src/components/performance/SessionCalendar");
const { DayCalendar } = await import("../src/pages/Ladder/LadderDay");

/** Rendered with a query cache already holding the reads the component asks for. */
const htmlWith = (seed: [readonly unknown[], unknown][], el: React.ReactElement, path = "/") => {
  const client = new QueryClient();
  for (const [key, data] of seed) client.setQueryData(key, data);
  return renderToString(
    <QueryClientProvider client={client}>
      <MemoryRouter initialEntries={[path]}>{el}</MemoryRouter>
    </QueryClientProvider>,
  ).replace(/<!--\s*-->/g, "");
};

/** The one element marked as the current session: it is the given date's cell, ringed. */
const expectRinged = (out: string, date: string) => {
  const marked = out.match(/<[^>]*aria-current="date"[^>]*>/g) ?? [];
  expect(marked).toHaveLength(1);
  expect(marked[0]).toContain("sc-current");
  expect(marked[0]).toContain(`title="${date}:`);
  expect(out.match(/sc-current/g)).toHaveLength(1);
};

/** The 4 Dec session as the module read it: the live arm sold one lot and holds three. */
const dec4 = (): LadderDay =>
  quiet({
    date: "2026-12-04",
    arms: [
      {
        ...quiet().arms[0]!,
        bought: 4,
        sold: 1,
        gross_pnl: 40.04,
        fees: 0.08,
        net_pnl: 39.96,
        open_at_close: 3,
        marked_change: -263.16,
        open_lots: [
          { position_id: "s1", symbol: "SOXL", shares: 22, cost: 40.86, bought_session: "2026-12-04", bid: 36.1 },
          { position_id: "s2", symbol: "SOXL", shares: 24, cost: 40.86, bought_session: "2026-12-04", bid: 36.1 },
          { position_id: "t1", symbol: "TQQQ", shares: 20, cost: 49.91, bought_session: "2026-12-04", bid: 47.7 },
        ],
      },
      { ...quiet().arms[1]!, open_at_close: 2, marked_change: -148.92, net_pnl: 39.44, sold: 1 },
    ],
    next_buys: {
      TQQQ: [
        { price: 46.41, basis: "last_lot", arms: ["chain"], held: 1, anchor: 49.91, oldest_open: 49.91, oldest_open_session: "2026-12-04" },
        { price: 46.41, basis: "session_step", arms: ["session"], held: 1, step: 2 },
        { price: null, basis: "once_done", arms: ["once", "decay"], held: 1 },
      ],
      SOXL: [
        { price: 35.62, basis: "session_step", arms: ["session"], held: 2, step: 4 },
        { price: null, basis: "once_done", arms: ["once", "decay"], held: 1 },
      ],
    },
    next_session: {
      date: "2026-12-07",
      half_day: false,
      ref_closes: { TQQQ: 49.39, SOXL: 38.2 },
      buys: {
        TQQQ: [{ price: 45.93, basis: "prev_close", arms: ["session", "once"], held: 1 }],
        SOXL: [{ price: 35.52, basis: "prev_close", arms: ["session", "once"], held: 1 }],
      },
    },
  });

describe("the ladder today strip (#1741)", () => {
  it("opens the date as a calendar where one is offered, and rings the session the page shows", () => {
    const withCal = html(<DayStepper sessions={dec4().sessions} date="2026-12-04" calendar={() => <span>cal</span>} />);
    expect(withCal).toContain('aria-label="Pick a session"');
    expect(withCal).toContain("‹");
    expect(withCal).toContain("›");
    expect(html(<DayStepper sessions={dec4().sessions} date="2026-12-04" />)).not.toContain("Pick a session");
    const cal = html(
      <SessionCalendar
        days={[
          { date: "2026-12-03", net: 0, quiet: true },
          { date: "2026-12-04", net: 39.96 },
        ]}
        current="2026-12-04"
        onPick={() => undefined}
      />,
    );
    expectRinged(cal, "2026-12-04");
  });

  it("dates a standing arm's end when it came days after the session", () => {
    const late = { ...liveDay().armed, armed_at: "20:40", disarmed_at: "13:20", disarmed_on: "2026-12-08", disarm_reason: null };
    expect(words.armedWords(liveDay({ armed: late }))).toBe(
      "Armed at 8:40 PM, after the loop's hours end at 8:00 PM; disarmed by ladder-tick on Tue, Dec 8 at 1:20 PM.",
    );
    expect(words.liveRows(liveDay({ armed: late })).some((r) => r.kind === "DISARMED")).toBe(false);
  });

  it("explains an arm written before the loop's window, and says nothing extra for one inside it", () => {
    expect(words.armedWords(liveDay({ armed: { ...liveDay().armed, armed_at: "01:26" } }))).toBe(
      "Armed at 1:26 AM, before the loop's hours start at 8:15 AM; it disarmed itself at 8:00 PM.",
    );
    expect(words.armedWords(liveDay({ armed: { ...liveDay().armed, armed_at: "09:00" } }))).toBe(
      "Armed at 9:00 AM; it disarmed itself at 8:00 PM.",
    );
  });
});

const status = (over: Partial<LadderLiveStatus> = {}): LadderLiveStatus => ({
  ok: true,
  error: null,
  mode: "dry-run",
  dryRunStated: true,
  note: null,
  today: "2026-12-06",
  ready: false,
  newBuysAllowed: false,
  armedToday: false,
  armedFor: null,
  account: "****2375",
  haltFlag: false,
  unmetGates: ["arm.record"],
  gates: [
    { name: "live.enabled", ok: true, blocks: "all", reason: "on" },
    { name: "arm.record", ok: false, blocks: "all", reason: "arm stamp is None, today is 2026-12-06 -- arming is per-day" },
  ],
  held: { unresolved: [], unrecorded: 0 },
  checks: null,
  ...over,
});

// --------------------------------------------------------------------------- #1741: edges the strip, chart and live line meet
const buyFill = (time: string, price: number, level: number): LadderDayFill => ({
  side: "buy",
  at: "x",
  time,
  symbol: "TQQQ",
  price,
  how: "crossed",
  lots: [{ arm: "session", position_id: `b-${time}`, shares: 20, level, basis: "session_step" }],
});

describe("the today page's edges (#1741)", () => {
  it("opens the focal arm's own calendar with the page's session ringed", () => {
    const perf = {
      ok: true,
      groups: [
        {
          tag: "session",
          calendar: [
            { date: "2026-12-03", net: 12.5 },
            { date: "2026-12-04", net: 39.96 },
          ],
        },
        {
          tag: "chain",
          calendar: [
            { date: "2026-12-02", net: -3 },
            { date: "2026-12-04", net: 39.44 },
          ],
        },
      ],
    } as unknown as ModulePerformanceResult;
    const seed: [readonly unknown[], unknown][] = [[["performance", "ladder", "current", "paper"], perf]];
    const out = htmlWith(seed, <DayCalendar arm="chain" date="2026-12-04" latest="2026-12-04" close={() => undefined} />);
    expect(out).toContain("Sessions · From the last lot");
    expect(out).toContain('title="2026-12-02:');
    expect(out).not.toContain('title="2026-12-03:');
    expectRinged(out, "2026-12-04");
    const none = htmlWith(seed, <DayCalendar arm="gone" date="2026-12-04" latest={null} close={() => undefined} />);
    expect(none).toContain("No calendar for this arm");
  });

  it("explains an arm only when it came before the window, on the shipped window when the module sends none", () => {
    const d = liveDay();
    expect(words.armedWords(liveDay({ armed: { ...d.armed, armed_at: "08:15" } }))).toBe(
      "Armed at 8:15 AM; it disarmed itself at 8:00 PM.",
    );
    const { hours: _h, ...old } = liveDay({ armed: { ...d.armed, armed_at: "08:00" } });
    expect(words.armedWords(old as LadderLiveDay)).toContain("before the loop's hours start at 8:15 AM");
    expect(words.armedWords(liveDay({ armed: { ...d.armed, armed_at: null } }))).toBe("Not armed this session.");
  });

  it("a standing arm reads armed on a later session with no arm of its own", () => {
    const standing = { ...liveDay().armed, armed_on: "2026-11-24", armed_at: "12:30" };
    const none = { disarmed_at: null, disarmed_on: null, disarmed_by: null, disarm_reason: null };
    expect(words.armedWords(liveDay({ armed: { ...standing, ...none } }))).toBe(
      "Armed by the standing arm given Tue, Nov 24; still armed.",
    );
    const ended = { ...standing, disarmed_at: "13:20", disarmed_by: "a person", disarm_reason: null };
    expect(words.armedWords(liveDay({ armed: ended }))).toBe(
      "Armed by the standing arm given Tue, Nov 24; disarmed by a person at 1:20 PM.",
    );
    expect(words.liveRows(liveDay({ armed: ended })).some((r) => r.kind === "ARMED")).toBe(false);
  });
});

// --------------------------------------------------------------------------- #1741: review fixes
describe("the session stepper (#1741 review)", () => {
  it("puts the calendar popover on the layer stack, with the date button as its return point", () => {
    popover.mockClear();
    html(<DayStepper sessions={dec4().sessions} date="2026-12-04" calendar={() => <span>cal</span>} />);
    expect(popover).toHaveBeenCalledTimes(1);
    const [box, open, close, opts] = popover.mock.calls[0]!;
    expect(box).toHaveProperty("current");
    expect(open).toBe(false);
    expect(typeof close).toBe("function");
    expect(opts).toEqual({ returnTo: expect.objectContaining({ current: null }) });
    expect(opts.returnTo).not.toBe(box); // the button, not the wrapper
  });
});

describe("the follower's live caps as skips", () => {
  const skip = (over: Partial<LadderDaySkip>): LadderDaySkip => ({
    symbol: "SOXL",
    reason: "group_cap_full",
    from: "10:00",
    to: "10:04",
    level: 33.03,
    held: 2,
    cap: 2,
    group: null,
    open_cost: null,
    arms: ["live-shadow"],
    occurrences: 5,
    ...over,
  });
  it("words the group cap with its group and cap", () => {
    expect(words.skipWhy(skip({ group: "nasdaq-semis" }))).toBe("2 lots already held across nasdaq-semis, the cap for one group (2).");
    expect(words.skipWhy(skip({ held: null, cap: null }))).toBe(
      "The arm already held its lots across a correlated group, the cap for one group.",
    );
    expect(words.skipWhat(skip({}))).toBe("SOXL 33.03 reached");
  });
  it("words the dollar ceiling with what was open", () => {
    expect(words.skipWhy(skip({ reason: "dollar_ceiling", cap: 600, open_cost: 470.47, held: null }))).toBe(
      "Another lot would take the open lots past the dollar ceiling ($600.00): $470.47 already open.",
    );
    expect(words.skipWhy(skip({ reason: "dollar_ceiling", cap: null, open_cost: null, held: null }))).toBe(
      "Another lot would take the open lots past the dollar ceiling.",
    );
  });
});

describe("a standing arm after disarm_at", () => {
  const past = (over: Partial<LadderLiveStatus> = {}) =>
    status({
      armedToday: true,
      standing: true,
      unmetGates: ["arm.record"],
      gates: [
        { name: "live.enabled", ok: true, blocks: "all", reason: "on" },
        { name: "arm.record", ok: false, blocks: "all", reason: "past disarm time (20:00)" },
      ],
      ...over,
    });

  it("reads the arm record as standing with the session over, never as a failure", () => {
    const st = past();
    expect(words.gateState(st.gates[1]!, st, false)).toBe("rest");
  });

  it("still fails a per-day arm past disarm, and a standing arm with any other gate unmet", () => {
    const perDay = past({ standing: false });
    expect(words.gateState(perDay.gates[1]!, perDay, false)).toBe("bad");
    const other = past({ unmetGates: ["arm.record", "live.limits"] });
    expect(words.gateState({ name: "live.limits", ok: false, blocks: "all", reason: "no limit" }, other, false)).toBe("bad");
  });
});
