import { describe, expect, it } from "vitest";
import { renderToString } from "react-dom/server";
import { MemoryRouter } from "react-router-dom";
import type { MeicOpenBook, MeicOpenCondor, MeicOpenSide, MeicOpenSpan } from "@console/shared";
import { isShown, laneOf, nearestShort, nearestStop, openStretches, priceLine, sortCondors } from "../src/lib/meicPositions";
import { CondorsCard, PositionsBody, roomRows, sessionClock, type Clock } from "../src/pages/Meic/MeicPositions";

/** MEIC's positions tab: what is held and marked, the room under each arm's limit, and the list. */

const DAY = "2026-12-22";
const side = (strike: number, cost: number | null, o: Partial<MeicOpenSide> = {}): MeicOpenSide => ({
  strike,
  wing: 10,
  credit: 0.9,
  held: true,
  cost,
  cash: cost === null ? null : -cost * 100,
  stoppedAt: null,
  maxCost: 1.2,
  touchedAt: null,
  ...o,
});
const condor = (id: string, o: Partial<MeicOpenCondor> = {}): MeicOpenCondor => ({
  id,
  arm: "bp-5k",
  symbol: "SPX",
  enteredAt: `${DAY}T10:00:00`,
  partFilled: false,
  put: side(7400, 0.4),
  call: side(7440, 1.6),
  quantity: 1,
  credit: 1.8,
  buyingPower: 820,
  stopAt: null,
  ivRank: 0.2,
  entry: 180,
  close: -200,
  fees: 4,
  net: -24,
  ...o,
});
const HALF = condor("half", {
  arm: "pm",
  stopAt: 3.2,
  enteredAt: `${DAY}T14:02:00`,
  put: side(7410, 0.8),
  call: side(7430, 3.25, { held: false, stoppedAt: `${DAY}T14:34:00` }),
  close: -405,
  net: -229,
});
const span = (from: string, to: string | null, buyingPower: number, o: Partial<MeicOpenSpan> = {}): MeicOpenSpan => ({
  arm: "bp-5k",
  symbol: "SPX",
  from: `${DAY}T${from}:00`,
  to: to === null ? null : `${DAY}T${to}:00`,
  buyingPower,
  working: false,
  ...o,
});
const book = (condors: MeicOpenCondor[], o: Partial<MeicOpenBook> = {}): MeicOpenBook => ({
  mode: "paper",
  tradeDate: DAY,
  today: true,
  condors,
  total: { entry: 360, close: -605, fees: 8, net: -253, unmarked: 0, at: `${DAY}T19:52:00Z` },
  spans: [span("10:00", null, 820), span("14:02", null, 840, { arm: "pm" })],
  arms: [
    { arm: "bp-5k", symbol: "SPX", limit: 5000 },
    { arm: "pm", symbol: "SPX", limit: null },
    { arm: "quiet", symbol: "SPX", limit: 900 },
  ],
  spots: { SPX: 7425 },
  apart: 0,
  ...o,
});
const OPEN_AT: Clock = { open: true, end: 892, close: 960 };
const text = (el: React.ReactElement) =>
  renderToString(<MemoryRouter>{el}</MemoryRouter>)
    .replace(/<!-- -->/g, "")
    .replace(/<[^>]+>/g, " ")
    .replace(/&#x27;/g, "'")
    .replace(/\s+/g, " ");

describe("how near a condor is", () => {
  it("reads the closer short of the sides still held, and past it at or under zero", () => {
    expect(nearestShort(condor("a"), 7425)).toEqual({ side: "call", points: 15 });
    expect(nearestShort(condor("a"), 7441)).toEqual({ side: "call", points: -1 });
    // Its call is off, however near.
    expect(nearestShort(HALF, 7425)).toEqual({ side: "put", points: 15 });
    expect(nearestShort(condor("a"), null)).toBeNull();
  });
  it("reads the held side nearest its stop, and nothing for an arm that holds", () => {
    expect(nearestStop(condor("a"))).toBeNull();
    expect(nearestStop(condor("a", { stopAt: 3.2 }))).toEqual({ side: "call", share: 0.5 });
    expect(nearestStop(HALF)).toEqual({ side: "put", share: 0.25 });
    expect(nearestStop(condor("a", { stopAt: 3.2, call: side(7440, null) }))!.share).toBeNull();
  });
  it("lists nearest first over the index, and what has no figure last either way", () => {
    const xsp = condor("xsp", { symbol: "XSP", put: side(735, 0.1), call: side(744.5, 0.1) });
    const all = [condor("far", { call: side(7480, 0.2) }), xsp, condor("near"), condor("none", { symbol: "NDX" })];
    const spots = { SPX: 7425, XSP: 742.5, NDX: null };
    const ids = (dir: "asc" | "desc") => sortCondors(all, spots, "near", dir).map((c) => c.id);
    expect(ids("asc")).toEqual(["near", "xsp", "far", "none"]);
    expect(ids("desc")).toEqual(["far", "xsp", "near", "none"]);
  });
  it("filters by a stop and by a side stopped", () => {
    expect([condor("a"), HALF].filter((c) => isShown(c, "With a stop")).map((c) => c.id)).toEqual(["half"]);
    expect([condor("a"), HALF].filter((c) => isShown(c, "A side stopped")).map((c) => c.id)).toEqual(["half"]);
  });
  it("draws every short strike and the index inside the line", () => {
    const l = priceLine([condor("a")], 7500)!;
    expect(l.lo).toBeLessThan(7400);
    expect(l.hi).toBeGreaterThan(7500);
    expect(priceLine([], null)).toBeNull();
  });
});

describe("an arm's day", () => {
  it("adds a condor at its entry, frees it when it leaves, and keeps the most open at once", () => {
    const lane = laneOf([span("10:00", "12:00", 800), span("11:00", null, 700), span("12:00", null, 900)], 960);
    expect(lane.steps).toEqual([
      { minute: 570, used: 0 },
      { minute: 600, used: 800 },
      { minute: 660, used: 1500 },
      { minute: 720, used: 1600 },
    ]);
    // What left at noon freed its room before the next came in.
    expect(lane).toMatchObject({ used: 1600, most: 1600, mostHeld: 2 });
  });
  it("holds the level to the bell, and counts an order not filled as room taken and no condor", () => {
    expect(laneOf([span("10:00", "16:00", 800)], 960)).toMatchObject({ used: 800, mostHeld: 1 });
    expect(laneOf([span("10:00", null, 800, { working: true })], 960)).toMatchObject({ used: 800, mostHeld: 0 });
    expect(laneOf([span("15:00", null, 800)], 700).most).toBe(0);
  });
  it("finds the stretches with anything open", () => {
    expect(openStretches(laneOf([span("10:00", "11:00", 800), span("10:30", "12:00", 800), span("14:00", null, 800)], 960), 960)).toEqual([
      { from: 600, to: 720 },
      { from: 840, to: 960 },
    ]);
  });
  it("reads a limit an arm and symbol at a time", () => {
    const b = book([], {
      arms: [
        { arm: "bp-5k", symbol: "SPX", limit: 5000 },
        { arm: "bp-5k", symbol: "XSP", limit: 5000 },
      ],
      spans: [span("10:00", null, 4000), span("10:00", null, 3000, { symbol: "XSP" })],
    });
    expect(roomRows(b, 960).map((r) => [r.name, r.lane.used])).toEqual([
      ["bp-5k, SPX", 4000],
      ["bp-5k, XSP", 3000],
    ]);
  });
  it("knows a half day's close and a session that is over", () => {
    const at = (t: string) => Date.parse(`${DAY}T${t}:00-05:00`);
    expect(sessionClock(true, false, at("14:52"))).toEqual({ open: true, end: 892, close: 960 });
    expect(sessionClock(true, true, at("14:52"))).toEqual({ open: false, end: 780, close: 780 });
    expect(sessionClock(false, false, at("11:00")).open).toBe(false);
  });
});

describe("the page", () => {
  it("says what everything is worth now, and the room each arm has", () => {
    const out = text(<PositionsBody b={book([condor("a"), HALF], { apart: 3 })} at={OPEN_AT} page={null} />);
    expect(out).toContain("-$253.00 net 2 condors open, bought back at the mid, after fees to date");
    expect(out).toContain("Sides stopped 1");
    expect(out).toContain("To the close 1h 08m");
    expect(out).toContain("Entry +$360.00 Buy back now -$605.00 Fees to date -$8.00 Net -$253.00");
    expect(out).toContain("bp-5k 1 $820 $5,000 $4,180");
    expect(out).toContain("pm 1 $840 no limit –");
    expect(out).toContain("quiet 0 – $900 $900");
    expect(out).toContain("control set apart");
  });
  it("lists each condor with its stop, or none, and which side stopped", () => {
    const out = text(<PositionsBody b={book([condor("a"), HALF])} at={OPEN_AT} page={null} />);
    expect(out).toMatch(/7,400 \/ 7,440 bp-5k, 10 wide call, 15 pts none \+\$180\.00 -\$200\.00 -\$4\.00 -\$24\.00/);
    expect(out).toMatch(/7,410 \/ 7,430 pm, call side stopped 14:34 put, 15 pts put 25%/);
  });
  it("opens on the arm the page was opened for", () => {
    const out = text(<PositionsBody b={book([condor("a"), HALF])} at={OPEN_AT} page="pm" />);
    expect(out).toContain("7,410 / 7,430");
    expect(out).not.toContain("7,400 / 7,440");
  });
  it("pages by the size its pager names", () => {
    const many = Array.from({ length: 33 }, (_, i) => condor(`c${String(i)}`));
    const out = renderToString(
      <MemoryRouter>
        <CondorsCard b={book(many)} colours={new Map()} arm={null} onArm={() => undefined} />
      </MemoryRouter>,
    ).replace(/<!-- -->/g, "");
    expect(out).toContain("1–25 of 33");
    expect(out).toMatch(/<option[^>]*selected=""[^>]*>25 \/ page/);
  });
  it("opens a row to its two sides, its money and how it got in", () => {
    const out = text(<CondorsCard b={book([HALF])} colours={new Map()} arm={null} onArm={() => undefined} initiallyOpen="half" />);
    expect(out).toContain("From SPX 15 pts stopped 14:34");
    expect(out).toContain("Cost now 0.80 paid 3.25");
    expect(out).toContain("Buy back the put side -$80.00 Call side, stopped -$325.00 Fees to date -$4.00 Net -$229.00");
    expect(out).toContain("Stop a side at 3.20");
  });
  it("shows n/r for a total with a condor it could not mark, and counts it", () => {
    const b = book([condor("a")], { total: { entry: 180, close: null, fees: 4, net: null, unmarked: 1, at: null } });
    const out = text(<PositionsBody b={b} at={OPEN_AT} page={null} />);
    expect(out).toContain("n/r net 1 condor open");
    expect(out).toContain("1 not marked");
  });
  it("says nothing is open once every condor has ended, and keeps the day's buying power", () => {
    const b = book([], { today: false, spans: [span("10:00", "14:00", 820), span("11:00", "16:00", 800)] });
    const out = text(<PositionsBody b={b} at={{ open: false, end: 960, close: 960 }} page={null} />);
    expect(out).toContain("Nothing is open");
    expect(out).toContain("All 2 condors this session held have ended. What they made is in Closed trades.");
    expect(out).toContain("How much was open at once?");
    expect(out).toContain("bp-5k 2 $1,620 $5,000 $3,380");
    expect(out).not.toContain("Every open condor");
  });
});
