import { describe, it, expect, vi } from "vitest";
import { renderToString } from "react-dom/server";
import { MemoryRouter } from "react-router-dom";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import type { LadderDay, LadderDayFill, LadderLiveDay, LadderLiveStatus } from "@console/shared";

vi.mock("../src/lib/prefs", () => ({
  useBoolPref: () => false,
  usePrefsSync: () => undefined,
  usePrefsVersion: () => 0,
  writePref: async () => undefined,
  getPref: () => undefined,
}));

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
      unrealized: 0,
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
      unrealized: -21.9,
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
  it("says a quiet day is quiet and names how close each fund came", () => {
    const s = words.paperStory(quiet());
    expect(s.headline).toContain("no buy level or target was reached");
    expect(s.sub).toBe("TQQQ came closest at 09:36: 50.85 against a buy at 46.84.");
    // the story keeps only the quotes tile: the strip leads with the arm's own figures (#1741)
    expect(s.tiles.map((t) => `${t.k}:${t.v}`)).toEqual(["Quotes:full day"]);
    expect(s.tiles[0]!.s).toBe("08:15–19:59 · 699 ticks, none missing");
  });

  it("opens with the stretch without quotes when the session began without them", () => {
    const day = quiet({ funds: { TQQQ: fund({ gaps: [{ start: "08:15", end: "11:51", kind: "no_quotes" }] }) }, fills: [sell()] });
    const s = words.paperStory(day);
    expect(s.headline).toMatch(/^No quotes until 11:51\. Nothing bought, 2 lots sold on 1 fill\.$/);
    expect(s.tiles.find((t) => t.k === "Quotes")).toMatchObject({ v: "from 11:51", tone: "warn" });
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
    expect(out).toContain("their nets are not added together");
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
    expect(m.levels.map((l) => l.price)).toEqual([46.84]); // chain's far 24.17 is not drawn
    expect(m.marks).toEqual([expect.objectContaining({ kind: "low" })]);
    expect(m.ref!.y).toBeLessThan(m.levels[0]!.y); // the close is above the level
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

const gates = (armOk: boolean) =>
  ({
    ok: true,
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
const { LadderLiveToday, LadderLiveBrief, sessionClosed } = await import("../src/pages/Ladder/LadderLive");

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
        unrealized: -263.16,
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
    expect(cal.match(/aria-current="date"/g)).toHaveLength(1);
    expect(cal).toMatch(/sc-current[^>]*title="2026-12-04/);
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

  it("counts the session closed past the loop's window or with no session yet today", () => {
    const at = (iso: string) => Date.parse(iso);
    expect(sessionClosed("2026-12-04", "20:00", at("2026-12-04T21:00:00-05:00"))).toBe(true);
    expect(sessionClosed("2026-12-04", "20:00", at("2026-12-04T11:00:00-05:00"))).toBe(false);
    expect(sessionClosed("2026-12-04", "20:00", at("2026-12-06T11:00:00-05:00"))).toBe(true);
  });
});
