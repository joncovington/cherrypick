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
const { etToday } = await import("../src/lib/etTime");
const { LadderPaperDay, LadderLiveDayView, chartModel, gateChips } = await import("../src/pages/Ladder/LadderDay");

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

describe("the axis labels", () => {
  it("centres each label on its tick, and pins one at an edge inside the axis", async () => {
    const { axisLabelStyle } = await import("../src/pages/Ladder/LadderDay");
    expect(axisLabelStyle(16.67)).toEqual({ left: "16.67%", transform: "translateX(-50%)" });
    expect(axisLabelStyle(0)).toEqual({ left: "0%", transform: "translateX(0)" });
    expect(axisLabelStyle(100)).toEqual({ left: "100%", transform: "translateX(-100%)" });
  });
});

describe("the ladder day's words", () => {
  it("says a quiet day is quiet and names how close each fund came", () => {
    const s = words.paperStory(quiet());
    expect(s.headline).toContain("no buy level or target was reached");
    expect(s.sub).toBe("TQQQ came closest at 09:36: 50.85 against a buy at 46.84.");
    // the story keeps only the quotes tile: the strip leads with the arm's own figures (#1741)
    expect(`${s.quotes.k}:${s.quotes.v}`).toBe("Quotes:full day");
    expect(s.quotes.s).toBe("08:15–19:59 · 699 ticks, none missing");
  });

  it("opens with the stretch without quotes when the session began without them", () => {
    const day = quiet({ funds: { TQQQ: fund({ gaps: [{ start: "08:15", end: "11:51", kind: "no_quotes" }] }) }, fills: [sell()] });
    const s = words.paperStory(day);
    expect(s.headline).toMatch(/^No quotes until 11:51\. Nothing bought, 2 lots sold on 1 fill\.$/);
    expect(s.quotes).toMatchObject({ v: "from 11:51", tone: "warn" });
  });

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
    expect(words.fillWhy(sell())).toBe("Target 50.72, reached. Bought 2026-11-19 at 48.76, held 11 days.");
    expect(words.fillNet(sell())).toBe("+$39.13 per lot");
    const two = sell({ lots: [...sell().lots, { ...sell().lots[0]!, arm: "session", position_id: "s2", net_pnl: 41 }] });
    expect(words.fillArms(two)).toEqual(["session ×2", "once"]);
    expect(words.fillNet(two)).toBe("+$39.13 / +$41.00");
  });

  it("words each arm's level with its own drop from the config", () => {
    const buy: LadderDayFill = {
      side: "buy",
      at: "x",
      time: "10:00",
      symbol: "TQQQ",
      price: 47.85,
      how: "crossed",
      lots: [{ arm: "once", position_id: "a", shares: 20, level: 47.85, basis: "prev_close", ref_close: 50.37 }],
    };
    expect(words.fillWhy(buy, { once: 0.05 })).toBe("Level 47.85: 5% under the previous close, 50.37.");
    expect(words.nextWhy({ price: 47.85, basis: "prev_close", arms: ["once"], held: 0 }, { once: 0.05 })).toBe(
      "5% under the previous close",
    );
  });

  it("says why chain's next level sits far under the rest", () => {
    expect(words.nextWhy(quiet().next_buys["TQQQ"]![1]!)).toBe(
      "chain buys 7% under its last lot (25.99) while it still holds one; its 45.81 lot from 2026-11-19 is open",
    );
  });
});

describe("the ladder day's page", () => {
  it("puts the live arm first, adds no arms together and words the quiet day", () => {
    const out = html(<LadderPaperDay res={{ ok: true, data: quiet(), error: null }} />);
    expect(out).toContain("How did the live arm do?");
    expect(out).toContain("No fills this session.");
    expect(out).toContain("LIVE ARM");
    expect(out.indexOf(">session<")).toBeLessThan(out.indexOf(">chain<"));
    // The "arms share fills" caveat lives in the card's ?, not as a line on the card.
    expect(out).not.toContain("their nets are not added together");
    expect(out).not.toMatch(/>total</i);
    expect(out).toContain("+$96.60");
  });

  it("shows the next session's levels once the close posts, and says when it has not", () => {
    const waiting = html(<LadderPaperDay res={{ ok: true, data: quiet({ next_session: null }), error: null }} />);
    expect(waiting).toContain("its levels show once this session&#x27;s close posts");
    const next = quiet({
      next_session: {
        date: "2026-12-02",
        half_day: false,
        ref_closes: { TQQQ: 53.13 },
        buys: { TQQQ: [{ price: 49.41, basis: "prev_close", arms: ["session", "once"], held: 0 }] },
      },
    });
    const out = html(<LadderPaperDay res={{ ok: true, data: next, error: null }} />);
    expect(out).toContain("next session, Wed, Dec 2, from the 53.13 close");
    expect(out).toContain("49.41");
    const half = quiet({ next_session: { ...next.next_session!, date: "2026-11-27", half_day: true } });
    expect(html(<LadderPaperDay res={{ ok: true, data: half, error: null }} />)).toContain("a half day: the ladder takes no new lot");
  });

  it("says the read failed rather than drawing an empty day", () => {
    const out = html(<LadderPaperDay res={{ ok: false, data: null, error: "ladder day read unavailable — boom" }} />);
    expect(out).toContain("ladder day read unavailable — boom");
    expect(out).not.toContain("What happened?");
  });

  it("draws the chart on one scale with the previous close, the nearest level and the day's low", () => {
    const day = quiet();
    const m = chartModel(day, "TQQQ", day.funds["TQQQ"]!);
    expect(m.bought).toEqual([]);
    expect(m.next?.price).toBe(46.84); // chain's far 24.17 is not drawn
    expect(m.marks).toEqual([expect.objectContaining({ kind: "low" })]);
    expect(m.ref!.y).toBeLessThan(m.next!.y); // the close is above the level
    expect(m.points.split(" ")[0]!.startsWith("6,")).toBe(true); // 08:15 is the left edge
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
    armed_by: "live-ladder-start",
    disarmed_at: "20:00",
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
  it("tells the dry-run session: armed, a buy it would rest, not reached, no fills", () => {
    const s = words.liveStory(liveDay());
    expect(s.headline).toBe(
      "Armed 02:11–20:00 in dry-run. It would have rested 1 buy, 10 TQQQ at 46.84, and the price never came near it. No orders sent, no fills.",
    );
    // an early disarm by hand reads as its own span, never "all session"
    expect(words.liveStory(liveDay({ armed: { ...liveDay().armed, disarmed_at: "11:00", disarm_reason: null } })).headline).toMatch(
      /^Armed 02:11–11:00 in dry-run\./,
    );
    expect(s.tiles.map((t) => `${t.k}:${t.v}`)).toEqual([
      "Net today:$0.00",
      "Would rest:1 buy",
      "Broker checks:all clear",
      "Against paper:same",
    ]);
  });

  it("draws the session from a module too old to send its hours, on the shipped window", () => {
    const { hours: _drop, ...old } = liveDay();
    const out = html(<LadderLiveDayView res={{ ok: true, data: old as LadderLiveDay, error: null }} status={gates(true)} detail={null} />);
    expect(out).toContain("08:15–20:00");
  });

  it("lists the session's rows in plain words, with no raw block code", () => {
    const rows = words.liveRows(liveDay());
    expect(rows.map((r) => r.kind)).toEqual(["ARMED", "WOULD REST", "SKIP", "DISARMED"]);
    expect(rows[1]!.what).toBe("Buy 10 TQQQ at 46.84 · extended hours, day");
    expect(rows[1]!.end).toBe("not reached · low ask 50.85 at 09:36");
    expect(rows.map((r) => r.why).join(" ")).not.toContain("name_cap_full");
    expect(rows.some((r) => r.why.includes("after_disarm_at"))).toBe(false);
  });

  it("reads the arm record's gate as the day ending after today's self-disarm, and as a failure otherwise", () => {
    const today = "2026-12-01";
    expect(gateChips(gates(false), liveDay(), today).find((c) => c.name.startsWith("today"))).toEqual({
      name: "today's arm: ended 20:00",
      tone: "end",
    });
    const unmet = liveDay({ armed: { ...liveDay().armed, disarm_reason: "past_disarm_at_gates_unmet" } });
    expect(gateChips(gates(false), unmet, today).some((c) => c.tone === "end")).toBe(true); // also a self-disarm
    const odd = liveDay({ armed: { ...liveDay().armed, disarm_reason: "record_not_today" } });
    expect(gateChips(gates(false), odd, today).find((c) => c.name === "arm.record")?.tone).toBe("bad");
    // stepping back to a past session never excuses today's arm record
    expect(gateChips(gates(false), liveDay(), "2026-12-02").find((c) => c.name === "arm.record")?.tone).toBe("bad");
    const out = html(
      <LadderLiveDayView res={{ ok: true, data: liveDay({ date: etToday() }), error: null }} status={gates(false)} detail={null} />,
    );
    expect(out).toContain("Ready for the next session?");
    expect(out).toContain("1 of 2 gates hold. Today&#x27;s arm ended at 20:00");
    expect(out).not.toContain("not ready");
  });
});

// --------------------------------------------------------------------------- #1741: the today page's design
const { DayStepper } = await import("../src/pages/Ladder/LadderDay");
const { SessionCalendar } = await import("../src/components/performance/SessionCalendar");
const { LadderLiveToday, LadderLiveBrief, LiveStatusLine, sessionClosed, liveClosed } = await import("../src/pages/Ladder/LadderLive");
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
  it("leads with the live arm's five figures: net, marked change at the bid gross, open lots, quotes, next buy", () => {
    const day = dec4();
    const tiles = words.paperStrip(day, words.focalArm(day, null));
    expect(tiles.map((t) => `${t.k}:${t.v}`)).toEqual([
      "net, live arm:+$39.96",
      "marked change:-$263.16",
      "open lots:3",
      "quotes:full day",
      "next buy · Mon, Dec 7:TQQQ 45.93",
    ]);
    expect(tiles[1]!.s).toBe("3 lots held, at the bid, gross");
    expect(tiles[2]!.s).toBe("SOXL ×22, ×24 at 40.86 · TQQQ ×20 at 49.91");
    expect(tiles[4]!.s).toBe("SOXL 35.52 · 7% under the Fri, Dec 4 close");
  });

  it("follows the arm picked in the header, and the live arm when the pick is not an arm of the day", () => {
    const day = dec4();
    expect(words.focalArm(day, "chain")?.arm).toBe("chain");
    expect(words.focalArm(day, "gone")?.arm).toBe("session");
    expect(words.paperStrip(day, words.focalArm(day, "chain"))[0]!.k).toBe("net, chain");
    const out = html(<LadderPaperDay res={{ ok: true, data: day, error: null }} arm="chain" />);
    expect(out).toContain("How did chain do?");
    expect(out).toContain("-$148.92");
  });

  it("shows each next-buy level once with its arms, and the arms with no level in one line", () => {
    const day = dec4();
    expect(words.foldLevels(day.next_buys["TQQQ"])).toEqual([{ price: 46.41, arms: ["chain", "session"] }]);
    expect(words.restingWords(day)).toBe("once and decay: bought its one lot this session.");
    const out = html(<LadderPaperDay res={{ ok: true, data: day, error: null }} />);
    expect(out.match(/bought its one lot this session/g)).toHaveLength(1);
    expect(out.match(/>46\.41</g)).toHaveLength(1);
  });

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

  it("explains an arm written before the loop's window, and says nothing extra for one inside it", () => {
    expect(words.armedWords(liveDay({ armed: { ...liveDay().armed, armed_at: "01:26" } }))).toBe(
      "Armed at 01:26, when live-ladder-start wrote the day's record; the loop trades 08:15–20:00 (extended hours) and waits until then · self-disarmed at 20:00.",
    );
    expect(words.armedWords(liveDay({ armed: { ...liveDay().armed, armed_at: "09:00" } }))).toBe(
      "Armed at 09:00 · self-disarmed at 20:00.",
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

describe("the live loop after the close (#1741)", () => {
  it("reads a missing arm record as waiting, not as a failure, and names any other unmet gate", () => {
    const closed = words.liveStatusWords(status(), { arm: "session", funds: ["TQQQ"], closed: true, loop: "idle" });
    expect(closed).toEqual({
      tone: "wait",
      head: "Session closed.",
      facts: ["arms the next session when a record is written", "****2375", "session arm, TQQQ", "no halt", "nothing held", "loop idle"],
    });
    expect(words.liveStatusWords(status(), { closed: false }).head).toBe("Not armed today.");
    const halted = words.liveStatusWords(status({ unmetGates: ["arm.record", "live.limits"] }), { closed: true });
    expect(halted).toMatchObject({ tone: "bad", head: "Not ready: live.limits." });
    expect(words.liveStatusWords(status({ armedToday: true, unmetGates: [] }), { closed: false })).toMatchObject({ tone: "ok" });
  });

  it("reads a missing arm record as waiting on the session's readiness chips, and a second unmet gate as a failure", () => {
    expect(gateChips(status(), liveDay(), "2026-12-06").find((c) => c.name === "arm.record")?.tone).toBe("wait");
    const out = html(<LadderLiveDayView res={{ ok: true, data: liveDay(), error: null }} status={status()} detail={null} />);
    expect(out).toContain("The arm record waits for the session&#x27;s own");
    expect(out).not.toContain("ld-gate-bad");
    const two = status({
      unmetGates: ["arm.record", "live.limits"],
      gates: [...status().gates, { name: "live.limits", ok: false, blocks: "all", reason: "bad caps" }],
    });
    expect(gateChips(two, liveDay(), "2026-12-06").find((c) => c.name === "arm.record")?.tone).toBe("bad");
  });

  it("folds the eight status tiles into one line and shows the arm record's gate as waiting", () => {
    const out = html(<LadderLiveToday live={undefined} status={status()} />);
    expect(out).toContain("ld-livestatus-wait");
    expect(out).not.toContain("not ready");
    expect(out).not.toContain("no arm record");
    expect(out).toContain(">waits<");
    expect(out).not.toContain(">fails<");
    // another gate failing still reads as a failure
    const bad = status({
      unmetGates: ["arm.record", "live.limits"],
      gates: [...status().gates, { name: "live.limits", ok: false, blocks: "all", reason: "bad caps" }],
    });
    expect(html(<LadderLiveToday live={undefined} status={bad} />)).toContain(">fails<");
  });

  it("draws the live brief on the paper page only where the module has a live block", () => {
    expect(html(<LadderLiveBrief live={undefined} status={status({ gates: [] })} />)).toBe("");
    expect(html(<LadderLiveBrief live={undefined} status={status()} />)).toContain("Is the live loop ready?");
  });

  it("counts the session closed past the loop's window, or on a day that is no session", () => {
    const at = (iso: string) => Date.parse(iso);
    expect(sessionClosed(true, "20:00", at("2026-12-04T21:00:00-05:00"))).toBe(true);
    expect(sessionClosed(true, "20:00", at("2026-12-04T11:00:00-05:00"))).toBe(false);
    expect(sessionClosed(false, "20:00", at("2026-12-04T11:00:00-05:00"))).toBe(true);
  });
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
  it("draws each bought-at level once on the chart's scale, and the next level only where none was bought", () => {
    // two buys at 47.85, one at 46.84: the next buy level (46.84) is a bought one, so it is not drawn twice
    const day = quiet({ fills: [buyFill("10:00", 47.8, 47.85), buyFill("11:00", 47.7, 47.85), buyFill("12:00", 46.8, 46.84)] });
    const m = chartModel(day, "TQQQ", day.funds["TQQQ"]!);
    expect(m.bought.map((l) => l.price)).toEqual([47.85, 46.84]);
    expect(m.next).toBeNull();
    // the scale runs from the lowest fill (46.80) to the highest mid (52.90), 6% padded each side
    const lo = 46.8 - 6.1 * 0.06;
    const hi = 52.9 + 6.1 * 0.06;
    const y = (p: number) => Math.round((6 + (138 * (hi - p)) / (hi - lo)) * 10) / 10;
    expect(m.bought.map((l) => l.y)).toEqual([y(47.85), y(46.84)]);
    // a next level far under everything still fits the scale
    const far = quiet({ next_buys: { TQQQ: [{ price: 40, basis: "prev_close", arms: ["session"], held: 0 }] } });
    const n = chartModel(far, "TQQQ", far.funds["TQQQ"]!);
    expect(n.bought).toEqual([]);
    expect(n.next?.price).toBe(40);
    // the scale reaches down to it: 40.00 sits one padding above the bottom (40.00 to 52.90, padded)
    expect(n.next!.y).toBe(Math.round((6 + 138 * (1 - 0.06 / 1.12)) * 10) / 10);
  });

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
    expect(out).toContain("Sessions · chain");
    expect(out).toContain('title="2026-12-02:');
    expect(out).not.toContain('title="2026-12-03:');
    expectRinged(out, "2026-12-04");
    const none = htmlWith(seed, <DayCalendar arm="gone" date="2026-12-04" latest={null} close={() => undefined} />);
    expect(none).toContain("No calendar for this arm");
  });

  it("draws no live brief when the module's status could not be read", () => {
    expect(html(<LadderLiveBrief live={undefined} status={status({ ok: false, error: "boom" })} />)).toBe("");
  });

  it("states the armed time once on the brief: the story's rest leaves its own armed sentence out", () => {
    const d = liveDay();
    expect(words.liveStory(d).rest).toBe(
      "It would have rested 1 buy, 10 TQQQ at 46.84, and the price never came near it. No orders sent, no fills.",
    );
    expect(words.liveStory(liveDay({ armed: { ...d.armed, armed_at: null } })).rest).not.toContain("Not armed");
    const out = htmlWith(
      [[["ladder-live-day", null], { ok: true, data: d, error: null }]],
      <LadderLiveBrief live={undefined} status={status()} />,
    );
    expect(out).toContain(`2026-12-01: ${words.armedWords(d).replace(/'/g, "&#x27;")} It would have rested 1 buy`);
    expect(out).not.toContain("Armed 02:11–20:00");
  });

  it("words the strip's edges: nothing held, a lot with no bid, no arm, no priced level, and the sign of each figure", () => {
    const empty = quiet();
    const flat = words.paperStrip(empty, words.focalArm(empty, null));
    expect(flat[0]).toMatchObject({ k: "net, live arm", v: "$0.00", s: "nothing sold", tone: "dim" });
    expect(flat[1]).toMatchObject({ v: "—", s: "nothing held at the close", tone: "dim" });
    expect(flat[2]).toMatchObject({ v: "0", s: "none held", tone: "dim" });
    expect(flat[4]).toMatchObject({ k: "next buy · at this close", v: "TQQQ 46.84", tone: "warn" });

    const day = dec4();
    const lead = day.arms[0]!;
    const unbid = words.paperStrip(day, { ...lead, marked_change: null, unmarked: 1 });
    expect(unbid[1]).toMatchObject({ v: "n/r", s: "1 lot with no bid", tone: "dim" });
    expect(words.paperStrip(day, lead)[1]!.tone).toBe("neg");
    expect(words.paperStrip(day, { ...lead, marked_change: 12 })[1]).toMatchObject({ v: "+$12.00", tone: "pos" });
    expect(words.paperStrip(day, lead)[0]!.tone).toBe("pos");
    expect(words.paperStrip(day, { ...lead, net_pnl: -5 })[0]).toMatchObject({ v: "-$5.00", tone: "neg" });

    expect(words.paperStrip(day, null)).toEqual([words.paperStory(day).quotes]);

    const spent = dec4();
    delete spent.next_session;
    spent.next_buys = { TQQQ: [{ price: null, basis: "once_done", arms: ["session"], held: 1 }] };
    const tile = words.paperStrip(spent, spent.arms[0]!)[4]!;
    expect(tile).toMatchObject({ k: "next buy", v: "none", tone: "dim" });
    expect(tile.s).toBe(words.nextWhy(spent.next_buys["TQQQ"]![0]!, spent.drops));
    spent.next_buys = {};
    expect(words.paperStrip(spent, spent.arms[0]!)[4]!.s).toBe("no level");
  });

  it("reads the quotes tile across funds by the busiest one, and the session from the earliest to the latest quote", () => {
    const day = quiet({
      funds: {
        TQQQ: fund({ ticks: 650, first_at: "08:16", last_at: "19:59" }),
        SOXL: fund({ ticks: 699, first_at: "08:15", last_at: "19:58" }),
      },
    });
    expect(words.paperStory(day).quotes.s).toBe("08:15–19:59 · 699 ticks, none missing");
  });

  it("finds the live arm wherever it sits, and orders the open lots and levels", () => {
    const day = dec4();
    day.arms = [day.arms[1]!, day.arms[0]!];
    expect(words.focalArm(day, null)?.arm).toBe("session");
    const lot = (symbol: string, cost: number, shares: number) => ({
      position_id: `${symbol}${String(shares)}`,
      symbol,
      shares,
      cost,
      bought_session: "2026-12-04",
      bid: null,
    });
    expect(words.openLotsText([lot("TQQQ", 49.91, 20), lot("SOXL", 40.86, 22), lot("SOXL", 36, 30), lot("SOXL", 40.86, 24)])).toBe(
      "SOXL ×30 at 36.00 · SOXL ×22, ×24 at 40.86 · TQQQ ×20 at 49.91",
    );
    expect(
      words.foldLevels([
        { price: 45, basis: "session_step", arms: ["session"], held: 0 },
        { price: 47, basis: "prev_close", arms: ["once"], held: 0 },
        { price: 46, basis: "prev_close", arms: ["a"], held: 0 },
        { price: 46, basis: "prev_close", arms: ["b", "a"], held: 0 },
      ]),
    ).toEqual([
      { price: 47, arms: ["once"] },
      { price: 46, arms: ["a", "b"] },
      { price: 45, arms: ["session"] },
    ]);
    const resting = quiet({
      next_buys: {
        TQQQ: [{ price: null, basis: "once_done", arms: ["once"], held: 1 }],
        SOXL: [{ price: null, basis: "once_done", arms: ["decay", "x"], held: 1 }],
      },
    });
    expect(words.restingWords(resting)).toBe("once, decay and x: bought its one lot this session.");
    expect(words.restingWords(quiet())).toBe("");
  });

  it("explains an arm only when it came before the window, on the shipped window when the module sends none", () => {
    const d = liveDay();
    expect(words.armedWords(liveDay({ armed: { ...d.armed, armed_at: "08:15" } }))).toBe("Armed at 08:15 · self-disarmed at 20:00.");
    const { hours: _h, ...old } = liveDay({ armed: { ...d.armed, armed_at: "08:00" } });
    expect(words.armedWords(old as LadderLiveDay)).toContain("the loop trades 08:15–20:00 (extended hours)");
    expect(words.armedWords(liveDay({ armed: { ...d.armed, armed_at: null } }))).toBe("Not armed this session.");
  });

  it("a standing arm reads armed on a later session with no arm row of its own", () => {
    const d = liveDay({ armed: { ...liveDay().armed, armed_at: null, disarmed_at: null, disarm_reason: null } });
    expect(words.armedWords(d, d.date)).toBe(`Armed by the standing arm given ${d.date} · still armed.`);
    // A session before the standing arm was given keeps its own reading.
    expect(words.armedWords(d, "2999-01-01")).toBe("Not armed this session.");
    expect(words.armedWords(d, null)).toBe("Not armed this session.");
    // The day's headline reads the same standing arm, and says what an armed loop with nothing to send did.
    expect(words.liveStory(d, d.date).headline).toMatch(
      new RegExp(`^Armed by the standing arm given ${d.date}; the loop is in dry-run\\. It would have`),
    );
    const nothing = { ...d, intents: [], fills: [] };
    expect(words.liveStory(nothing, d.date).rest).toBe("It planned no buy.");
    // A refused placement saves no order, so a live day with none says only what is on record.
    expect(words.liveStory({ ...nothing, dry_run: false }, d.date).rest).toBe("No order on record.");
    expect(words.liveStory(nothing, "2999-01-01").headline).toBe("Not armed this session.");
    expect(words.liveStory(nothing).headline).toBe("Not armed this session.");
    // A live loop journals orders, not intents: resting buys that never filled are not "no order".
    const sent = { ...nothing, dry_run: false, orders: [{}, {}] as unknown as LadderLiveDay["orders"] };
    expect(words.liveStory(sent, d.date).headline).toBe(`Armed by the standing arm given ${d.date}. 2 orders, none filled.`);
    // Shares can fill with no lot bought or sold: a sell that ended part filled leaves its lot open.
    const part = { ...sent, orders: [{ filled_shares: 3 }, {}] as unknown as LadderLiveDay["orders"] };
    expect(words.liveStory(part, d.date).rest).toBe("2 orders, some shares filled but no lot bought or sold in full.");
    expect(words.liveStatusWords(status({ armedToday: true, standing: true, unmetGates: [] }), { closed: false }).head).toBe(
      "Armed until switched off; every gate holds.",
    );
    expect(words.liveStatusWords(status({ armedToday: true, unmetGates: [] }), { closed: false }).head).toBe(
      "Armed for today; every gate holds.",
    );
  });

  it("closes the session at the window's end to the minute", () => {
    const at = (iso: string) => Date.parse(iso);
    expect(sessionClosed(true, "20:00", at("2026-12-04T20:00:00-05:00"))).toBe(true);
    expect(sessionClosed(true, "20:00", at("2026-12-04T19:59:59-05:00"))).toBe(false);
  });

  it("waits only when the loop is known unarmed and the arm record is all that is unmet", () => {
    expect(words.onlyArmRecordUnmet(status())).toBe(true);
    expect(words.onlyArmRecordUnmet(status({ unmetGates: [] }))).toBe(false);
    expect(words.onlyArmRecordUnmet(status({ armedToday: null }))).toBe(false);
    expect(words.onlyArmRecordUnmet(status({ unmetGates: ["arm.record", "live.limits"] }))).toBe(false);
    expect(words.onlyArmRecordUnmet(undefined)).toBe(false);
    expect(words.liveStatusWords(status({ haltFlag: true }), { closed: true }).facts).toContain("halt flag set");
    expect(words.liveStatusWords(status({ armedToday: null }), { closed: true })).toMatchObject({
      tone: "bad",
      head: "Not ready: arm.record.",
    });
  });

  it("marks today's ended arm record and a waiting one quietly in the gate table, and a live loop with the LIVE badge", () => {
    const today = liveDay({ date: etToday() });
    const ended = htmlWith(
      [[["ladder-live-day", null], { ok: true, data: today, error: null }]],
      <LadderLiveToday live={undefined} status={status()} />,
    );
    expect(ended).toContain('<span class="chip">ended 20:00</span>');
    const waiting = html(<LadderLiveToday live={undefined} status={status()} />);
    expect(waiting).toContain('<span class="chip">waits</span>');
    expect(waiting).toMatch(/<td class="muted" style="text-align:left">arm stamp is None/);
    const live = html(<LiveStatusLine live={undefined} status={status({ mode: "live" })} closed={false} />);
    expect(live).toContain('<span class="badge badge-live">LIVE</span>');
    expect(html(<LiveStatusLine live={undefined} status={status()} closed={false} />)).toContain('class="badge badge-dryrun"');
  });
});

// --------------------------------------------------------------------------- #1741: review fixes
describe("the live line's clock, its unknown state and the popover (#1741 review)", () => {
  const at = (iso: string) => Date.parse(iso);

  it("counts the session closed by the clock against today's window, whichever day is being viewed", () => {
    const past = liveDay({
      date: "2026-12-02",
      sessions: { all: ["2026-12-02", "2026-12-04"], prev: null, next: "2026-12-04", latest: "2026-12-04" },
    });
    expect(liveClosed(past, at("2026-12-04T10:00:00-05:00"))).toBe(false); // a past day on a trading morning
    expect(liveClosed(past, at("2026-12-04T20:30:00-05:00"))).toBe(true);
    expect(liveClosed(past, at("2026-12-05T10:00:00-05:00"))).toBe(true); // a Saturday
    expect(liveClosed(null, at("2026-12-04T21:00:00-05:00"))).toBeNull(); // not loaded: unknown, not closed
  });

  it("counts a trading day open before its window and closed after it, however few rows the ledger has for it", () => {
    const today = (date: string, session: boolean) => liveDay({ today: { date, session } });
    // 4 Dec 2026 is a Friday: no row for it yet, the module says it is a session day
    expect(liveClosed(today("2026-12-04", true), at("2026-12-04T07:30:00-05:00"))).toBe(false);
    expect(liveClosed(today("2026-12-04", true), at("2026-12-04T19:59:00-05:00"))).toBe(false);
    expect(liveClosed(today("2026-12-04", true), at("2026-12-04T20:01:00-05:00"))).toBe(true);
    expect(liveClosed(today("2026-12-05", false), at("2026-12-05T10:00:00-05:00"))).toBe(true); // a Saturday
    expect(liveClosed(today("2026-11-26", false), at("2026-11-26T10:00:00-05:00"))).toBe(true); // Thanksgiving
    // a module too old to say: the weekday decides, and the payload's own date must be the clock's
    expect(liveClosed(liveDay(), at("2026-12-04T07:30:00-05:00"))).toBe(false);
    expect(liveClosed(liveDay(), at("2026-12-05T10:00:00-05:00"))).toBe(true);
    expect(liveClosed(today("2026-12-03", false), at("2026-12-04T10:00:00-05:00"))).toBe(false); // stale payload date
  });

  it("says 'Not armed today' before the window opens on a session day, not that the session closed", () => {
    const early = words.liveStatusWords(status(), {
      closed: liveClosed(liveDay({ today: { date: "2026-12-04", session: true } }), at("2026-12-04T07:30:00-05:00")),
    });
    expect(early).toMatchObject({ tone: "wait", head: "Not armed today." });
  });

  it("does not say the session closed before the day has loaded", () => {
    expect(words.liveStatusWords(status(), { closed: null }).head).not.toContain("closed");
    expect(words.liveStatusWords(status(), { closed: null })).toMatchObject({ tone: "wait", head: "Not armed." });
    const out = html(<LadderLiveToday live={undefined} status={status()} />);
    expect(out).not.toContain("Session closed.");
    expect(out).toContain("ld-livestatus-wait");
  });

  it("reads every gate holding with the arm state unknown as ready, not as a red fault", () => {
    const w = words.liveStatusWords(status({ armedToday: null, unmetGates: [] }), { closed: false });
    expect(w).toMatchObject({ tone: "wait", head: "Every gate holds; whether it is armed today is not known." });
    expect(words.liveStatusWords(status({ armedToday: false, unmetGates: [] }), { closed: false })).toMatchObject({
      tone: "wait",
      head: "Not armed today; every gate holds.",
    });
    expect(words.liveStatusWords(status({ armedToday: null, unmetGates: ["live.limits"] }), { closed: false })).toMatchObject({
      tone: "bad",
      head: "Not ready: live.limits.",
    });
  });

  it("starts no live-day read where the module has no live block", () => {
    const client = new QueryClient();
    const draw = (st: LadderLiveStatus) =>
      renderToString(
        <QueryClientProvider client={client}>
          <MemoryRouter>
            <LadderLiveBrief live={undefined} status={st} />
          </MemoryRouter>
        </QueryClientProvider>,
      );
    draw(status({ gates: [] }));
    draw(status({ ok: false, error: "boom" }));
    expect(client.getQueryCache().find({ queryKey: ["ladder-live-day", null] })).toBeUndefined();
    draw(status());
    expect(client.getQueryCache().find({ queryKey: ["ladder-live-day", null] })).toBeDefined();
  });

  it("shows the arm record's gate as ended on the paper tab's brief after today's self-disarm, as the live tab does", () => {
    const today = liveDay({ date: etToday() });
    const out = htmlWith(
      [[["ladder-live-day", null], { ok: true, data: today, error: null }]],
      <LadderLiveBrief live={undefined} status={status()} />,
    );
    expect(out).toContain('<span class="chip">ended 20:00</span>');
    expect(out).not.toContain(">waits<");
    // a day that is not today's explains nothing about today's arm record
    const past = liveDay({ date: "2026-01-05" });
    const old = htmlWith(
      [[["ladder-live-day", null], { ok: true, data: past, error: null }]],
      <LadderLiveBrief live={undefined} status={status()} />,
    );
    expect(old).toContain(">waits<");
    expect(old).not.toContain("ended 20:00");
  });

  it("says why a fund has no next-session level: not posted yet, or none for this fund", () => {
    const base = quiet({ next_session: null });
    expect(html(<LadderPaperDay res={{ ok: true, data: base, error: null }} />)).toContain("its levels show once this session");
    const posted = quiet({ next_session: { date: "2026-12-02", half_day: false, ref_closes: {}, buys: {} } });
    const out = html(<LadderPaperDay res={{ ok: true, data: posted, error: null }} />);
    expect(out).not.toContain("its levels show once this session");
    expect(out).toContain("no level for this fund");
  });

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

describe("the today tab leads with live's paper twin", () => {
  const withTwin = (): LadderDay => {
    const d = dec4();
    const lead = { ...d.arms[0]!, arm: "live-shadow", live: false, twin: true, bought: 2, sold: 0, net_pnl: 0, open_at_close: 2 };
    return { ...d, twin_arm: "live-shadow", arms: [lead, ...d.arms] };
  };

  it("leads with the twin unless an arm is picked, and names it as live's twin", () => {
    const day = withTwin();
    expect(words.focalArm(day, null)?.arm).toBe("live-shadow");
    expect(words.focalArm(day, "chain")?.arm).toBe("chain");
    expect(words.paperStrip(day, words.focalArm(day, null))[0]!.k).toBe("net, live-shadow");
    const out = html(<LadderPaperDay res={{ ok: true, data: day, error: null }} />);
    expect(out).toContain("How did live&#x27;s paper twin do?");
    expect(out).toContain("live-shadow · live&#x27;s paper twin");
    expect(out).toContain("LIVE TWIN");
    // A day with no twin leads with the live arm, as before.
    expect(words.focalArm(dec4(), null)?.arm).toBe("session");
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
    expect(words.liveStatusWords(st, { closed: true })).toMatchObject({
      tone: "wait",
      head: "Armed until switched off; this session's buys are over.",
    });
    expect(words.liveStatusWords(st, { closed: true }).facts[0]).toBe("buys again next session");
    expect(gateChips(st, liveDay(), "2026-12-06").find((c) => c.name.startsWith("standing arm"))).toEqual({
      name: "standing arm: session over",
      tone: "rest",
    });
    const out = html(<LadderLiveDayView res={{ ok: true, data: liveDay({ date: etToday() }), error: null }} status={st} detail={null} />);
    expect(out).toContain("The standing arm holds; this session&#x27;s buys are over");
    expect(out).not.toContain("Unmet:");
  });

  it("still fails a per-day arm past disarm, and a standing arm with any other gate unmet", () => {
    const perDay = past({ standing: false });
    expect(words.gateState(perDay.gates[1]!, perDay, false)).toBe("bad");
    const other = past({ unmetGates: ["arm.record", "live.limits"] });
    expect(words.liveStatusWords(other, { closed: true }).tone).toBe("bad");
  });
});

describe("the live day's session calendar", () => {
  it("offers the stepper's calendar under Live, as on paper", () => {
    const out = html(<LadderLiveDayView res={{ ok: true, data: liveDay(), error: null }} status={gates(true)} detail={null} />);
    expect(out).toContain('aria-label="Pick a session"');
  });
});

describe("the live day, marked at the recorded bids", () => {
  const marked = () =>
    liveDay({
      net: { bought: 2, sold: 0, gross_pnl: 0, fees: 0, net_pnl: 0, open_at_close: 2, marked_change: -5.81, unmarked: 0 },
      open_lots: [
        { position_id: "s:1", symbol: "TQQQ", shares: 7, cost: 34.18, bought_session: "2026-12-01", bid: 33.19 },
        { position_id: "s:2", symbol: "TQQQ", shares: 7, cost: 33.03, bought_session: "2026-12-01", bid: 33.19 },
      ],
      fund_days: { TQQQ: fund() },
      paper_twin: { arm: "live-shadow", bought: 2, sold: 0, net_pnl: 0, marked_change: -5.74 },
    });

  it("adds the marked change and the open lots to the tiles", () => {
    const tiles = words.liveStory(marked()).tiles;
    const mc = tiles.find((t) => t.k === "Marked change")!;
    expect(mc.v).toBe("-$5.81");
    expect(mc.s).toBe("2 lots held, at the recorded bid, gross");
    expect(tiles.find((t) => t.k === "Open lots")).toMatchObject({ v: "2", s: "TQQQ ×7 at 33.03 · TQQQ ×7 at 34.18" });
    const none = words.liveStory(liveDay({ net: { ...marked().net, marked_change: null, unmarked: 1 } })).tiles;
    expect(none.find((t) => t.k === "Marked change")).toMatchObject({ v: "n/r", s: "1 lot with no recorded bid" });
    // An older module with no marks: no tile, rather than a zero.
    expect(words.liveStory(liveDay()).tiles.some((t) => t.k === "Marked change")).toBe(false);
  });

  it("draws each live fund through the session and a marked change on both rows", () => {
    const out = html(<LadderLiveDayView res={{ ok: true, data: marked(), error: null }} status={gates(true)} detail={null} />);
    expect(out).toContain("TQQQ through the session");
    expect(out).toContain("Marked change");
    expect(out).toContain("-$5.81");
    expect(out).toContain("-$5.74");
  });
});
