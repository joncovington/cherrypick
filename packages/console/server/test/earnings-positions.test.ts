import { afterEach, beforeEach, describe, expect, it } from "vitest";
import path from "node:path";
import fs from "node:fs";
import Database from "better-sqlite3";
import type { ConsoleConfig } from "../src/config.js";
import { closePooledDbs } from "../src/readers/db.js";
import { breakevenArmed, readEarningsPosition, readEarningsPositions } from "../src/readers/earningsPositions.js";
import { readEarningsToday } from "../src/readers/earningsToday.js";
import { CAL, NOW, at, madeUpEarnings } from "./fixtures/earningsLedger.js";

/** Earnings' positions tab over a made-up book: what is held at 10:42 on Thursday 2027-01-21. */
let config: ConsoleConfig;
let done: () => void;
let db: Database.Database;
beforeEach(() => {
  ({ config, done } = madeUpEarnings());
  db = new Database(path.join(config.paths.earningsDir, "paper_trades.db"));
  db.exec("UPDATE trades SET closed_at = opened_at + 3600, status = 'closed' WHERE closed_at IS NULL");
});
afterEach(() => {
  if (db.open) db.close();
  done();
});

type Leg = [side: 1 | -1, count: number, strike: number, kind: "P" | "C", mid: number];
const CONDOR: Leg[] = [
  [1, 1, 47, "P", 0.15],
  [-1, 1, 52, "P", 0.82],
  [-1, 1, 61, "C", 0.78],
  [1, 1, 66, "C", 0.13],
];
const FLY: Leg[] = [
  [1, 1, 85, "C", 4],
  [-1, 2, 90, "C", 1.9],
  [1, 1, 95, "C", 0.95],
];

function hold(o: {
  id: string;
  symbol: string;
  legs?: Leg[];
  strategy?: string;
  arm?: string;
  day?: string;
  expires?: string;
  risk?: number | null;
}) {
  const strategy = o.strategy ?? "iron_condor";
  const legs = o.legs ?? CONDOR;
  const x = o.expires ?? "2027-01-22";
  db.prepare(
    `INSERT INTO trades (order_id, strategy, symbol, expiration, entry_credit, opened_at, quantity, entry_cost, entry_slippage, status, arm,
       capital_at_risk, legs_json, entry_context) VALUES (?, ?, ?, ?, ?, ?, 1, 6.12, 1, 'open', ?, ?, ?, '{}')`,
  ).run(
    o.id,
    strategy,
    o.symbol,
    x,
    Math.round(legs.reduce((n, [s, c, , , m]) => n - s * c * m, 0) * 100) / 100,
    at(o.day ?? "2027-01-20", "20:41"),
    o.arm ?? `strat_test:${strategy}`,
    o.risk === undefined ? 368 : o.risk,
    JSON.stringify(
      legs.map(([s, c, k, kind, m]) => ({
        symbol: `${o.symbol.padEnd(6)}${x.slice(2).replace(/-/g, "")}${kind}${String(k * 1000).padStart(8, "0")}`,
        action: s < 0 ? "Sell to Open" : "Buy to Open",
        quantity: c,
        entry_bid: m - 0.01,
        entry_ask: m + 0.01,
      })),
    ),
  );
}
/** A saved price: `utc` is the clock in UTC, five hours on. */
const mark = (id: string, day: string, utc: string, gross: number, spot = 57.2, credit = 1.32) =>
  db
    .prepare(
      "INSERT INTO position_marks (order_id, marked_at, session_date, exit_debit, unrealized_pnl, spot, usable) VALUES (?, ?, ?, ?, ?, ?, 1)",
    )
    .run(id, at(day, utc), day, credit - gross / 100, gross, spot);
const pass = (
  id: string,
  day: string,
  utc: string,
  reason: string,
  gate: string | null = null,
  action = gate === null ? "hold" : "close_all",
) =>
  db
    .prepare(
      "INSERT INTO management_events (order_id, occurred_at, session_date, phase, action, reason, executed, gate) VALUES (?, ?, ?, 'intraday', ?, ?, 0, ?)",
    )
    .run(id, at(day, utc), day, action, reason, gate);
const D = "2027-01-21";
const read = (q: { symbol?: string; strategy?: string } = {}, cal = CAL, now = NOW) => {
  closePooledDbs();
  return readEarningsPositions(config, { symbol: q.symbol ?? null, strategy: q.strategy ?? null }, cal, now);
};
const detail = (id: string, cal = CAL, now = NOW) => {
  closePooledDbs();
  return readEarningsPosition(config, id, cal, now)!;
};
const one = (id: string, x = read()) => x.events.flatMap((e) => e.trades).find((t) => t.orderId === id)!;
const settings = (over: object) => {
  const file = path.join(config.paths.cherrypick, "config", "earnings.json");
  fs.writeFileSync(file, JSON.stringify({ ...JSON.parse(fs.readFileSync(file, "utf-8")), ...over }));
};

/** The mockup's shape: a held condor, one on a later date, a butterfly, and a copy of the first. */
function book() {
  hold({ id: "Z", symbol: "ZEPH" });
  hold({ id: "B", symbol: "BRYN", day: "2027-01-19", expires: "2027-01-29", risk: 850 });
  hold({ id: "H", symbol: "HALX", strategy: "expected_move_butterfly", legs: FLY, risk: 115 });
  hold({ id: "xZ", symbol: "ZEPH", arm: "exit:protect-breakeven:iron_condor" });
  mark("Z", D, "15:42", 71);
  mark("B", D, "15:42", -30, 57.2);
  mark("H", D, "15:42", 33, 85.9, -1.15);
  mark("xZ", D, "15:42", 71);
  for (const id of ["B", "H", "xZ"]) pass(id, D, "15:42", "working");
  pass("Z", D, "15:30", "profit_target", "spread_too_wide");
  pass("Z", D, "15:42", "profit_target", "spread_too_wide");
}

describe("what is held", () => {
  it("adds up from entries to net, each trade as the today tab has it, with no copy in any sum", () => {
    book();
    const x = read();
    const h = x.held;
    expect([h.entry, h.closeNow, h.gross, h.entryFees, h.entrySlippage, h.net]).toEqual([149, -75, 74, 15.36, 3, 55.64]);
    expect(Math.round((h.gross! - h.entryFees! - h.entrySlippage!) * 100) / 100).toBe(h.net);
    expect([h.atRisk, h.names, h.trades.length, h.blocked]).toEqual([1333, 3, 3, 1]);
    closePooledDbs();
    const today = readEarningsToday(config, { day: null, era: null }, CAL, NOW).open!;
    expect(today.trades.map((t) => [t.orderId, t.net])).toEqual(h.trades.map((t) => [t.orderId, t.net]));
    expect(x.copies.map((c) => c.orderId)).toEqual(["xZ"]);
  });

  it("splits the same risk by name and by date", () => {
    book();
    const x = read();
    expect(x.byName.map((r) => [r.key, r.atRisk])).toEqual([
      ["BRYN", 850],
      ["ZEPH", 368],
      ["HALX", 115],
    ]);
    expect(x.byExpiry.map((r) => [r.key, r.trades, r.atRisk, r.capped])).toEqual([
      ["2027-01-22", 2, 483, false],
      ["2027-01-29", 1, 850, true],
    ]);
  });

  it("gives no total where a trade has no price or no recorded risk", () => {
    book();
    hold({ id: "N", symbol: "NORV", risk: null });
    const x = read();
    expect([x.held.net, x.held.closeNow, x.held.gross, x.held.atRisk, x.held.unmarked]).toEqual([null, null, null, null, 1]);
    expect(one("N", x).loop.state).toBe("unchecked");
  });

  it("narrows every card to a name and a strategy, and still offers the rest", () => {
    book();
    const x = read({ symbol: "ZEPH" });
    expect([x.held.trades.length, x.byName.length, x.byExpiry.length, x.events.length, x.copies.length]).toEqual([1, 1, 1, 1, 1]);
    expect(x.calendar.flatMap((e) => e.trades).every((t) => t.symbol === "ZEPH")).toBe(true);
    expect(x.options).toEqual({ names: ["BRYN", "HALX", "ZEPH"], strategies: ["expected_move_butterfly", "iron_condor"] });
    expect(read({ strategy: "expected_move_butterfly" }).events.map((e) => e.symbol)).toEqual(["HALX"]);
  });
});

describe("each trade", () => {
  it("lists a report with an exit waiting first, then the most at risk", () => {
    book();
    expect(read().events.map((e) => e.symbol)).toEqual(["ZEPH", "BRYN", "HALX"]);
  });

  it("measures the nearest sold strike from the price, negative once past it", () => {
    book();
    expect(one("Z").nearest).toMatchObject({ kind: "call" });
    expect(one("Z").nearest!.awayPct).toBeCloseTo(((61 - 57.2) / 57.2) * 100, 6);
    expect(one("H").nearest).toMatchObject({ kind: "middle", above: true });
    mark("Z", D, "15:43", 10, 50);
    expect(one("Z").nearest).toMatchObject({ kind: "put" });
    expect(one("Z").nearest!.awayPct).toBeCloseTo(-4, 6);
  });

  it("says how long wide quotes have held an exit, in the session of the last pass only", () => {
    book();
    pass("Z", "2027-01-20", "20:50", "profit_target", "spread_too_wide");
    expect(one("Z").loop).toMatchObject({ state: "held", gate: "spread_too_wide", waited: { minutes: 12, of: 30 } });
    settings({ management: { spread_gate_patience_minutes: 45, iron_condor: { spread_gate_patience_minutes: 20 } } });
    expect(one("Z").loop.waited).toEqual({ minutes: 12, of: 20 });
    pass("Z", D, "15:43", "profit_target", "tick_execution_cap");
    expect(one("Z").loop).toMatchObject({ state: "held", waited: null });
  });

  it("tells a missing price and an entry day from an exit held back", () => {
    book();
    pass("Z", D, "15:43", "missing_leg_quotes", "unusable_mark", "hold");
    pass("B", D, "15:43", "entry_session");
    const x = read();
    expect([one("Z", x).loop.state, one("B", x).loop.state, x.held.blocked]).toEqual(["unpriced", "entry", 0]);
  });
});

describe("the calendar", () => {
  it("dates each close the clock makes, and leaves out expiry where the session limit comes first", () => {
    book();
    expect(read().calendar.map((e) => [e.day, e.time, e.kind, e.trades.map((t) => t.orderId).sort()])).toEqual([
      ["2027-01-21", "11:00", "patience", ["Z"]],
      ["2027-01-22", "09:40", "sessions", ["B"]],
      ["2027-01-22", "15:00", "pin", ["H", "Z"]],
      ["2027-01-22", "15:20", "expiry", ["H", "Z"]],
    ]);
    expect(read().held.firstEnd).toEqual({ day: "2027-01-22", time: "09:40" });
  });

  it("moves with a half day and a holiday", () => {
    book();
    const half = { ...CAL, earlyCloses: ["2027-01-22"] };
    expect(
      read({}, half)
        .calendar.filter((e) => e.kind !== "patience" && e.kind !== "sessions")
        .map((e) => e.time),
    ).toEqual(["12:00", "12:20"]);
    const off = { ...CAL, holidays: [...CAL.holidays, "2027-01-22"] };
    expect(read({}, off).calendar.find((e) => e.kind === "sessions")!.day).toBe("2027-01-25");
  });

  it("leaves out expiry where the session limit falls on the same day", () => {
    hold({ id: "S", symbol: "SAME", day: "2027-01-19" });
    mark("S", D, "15:42", 5);
    expect(read().calendar.map((e) => [e.day, e.kind])).toEqual([["2027-01-22", "sessions"]]);
    expect(read().byExpiry[0]!.capped).toBe(true);
  });

  it("dates the end of a wait only while the loop will still be checking", () => {
    book();
    const waits = (now: string) => read({}, CAL, Date.parse(now)).calendar.filter((e) => e.kind === "patience").length;
    expect([waits(`${D}T15:42:00Z`), waits("2027-01-22T14:45:00Z")]).toEqual([1, 0]);
    pass("H", D, "20:15", "profit_target", "spread_too_wide");
    expect(waits(`${D}T20:16:00Z`)).toBe(0);
  });

  it("reads the times that are set", () => {
    book();
    settings({ management: { exec_window_start: "09:50" }, entry_window_end: "15:50" });
    expect(read().clock).toMatchObject({ exits: "09:50", lastEntry: "15:50" });
  });

  it("gives no session limit it cannot count", () => {
    book();
    expect(read({}, { ...CAL, available: false }).calendar.some((e) => e.kind === "sessions")).toBe(false);
  });
});

describe("the copies", () => {
  it("stand beside the original on the same report, open or closed", () => {
    book();
    expect(read().copies[0]).toMatchObject({ net: 64.88, original: { net: 64.88, closedAt: null }, armed: true });
    db.exec("UPDATE trades SET closed_at = opened_at + 50000, status = 'closed', pnl = 40, exit_cost = 6 WHERE order_id = 'Z'");
    expect(read().copies[0]!.original).toMatchObject({ net: 27.88 });
    expect(read().copies[0]!.original!.closedAt).not.toBeNull();
    db.exec("DELETE FROM trades WHERE order_id = 'Z'");
    expect(read().copies[0]!.original).toBeNull();
    // Another strategy's trade on the same report is not its original.
    hold({ id: "F", symbol: "ZEPH", strategy: "iron_fly" });
    expect(read().copies[0]!.original).toBeNull();
  });

  it("are armed only by a price they could act on, at half the target", () => {
    const m = (session: string, time: string, gross: number) => ({ session, time, gross });
    const armed = (...marks: ReturnType<typeof m>[]) => breakevenArmed(marks, "2027-01-20", 66, "09:40");
    expect(armed(m(D, "09:40", 33))).toBe(true);
    expect(armed(m(D, "09:40", 32.9))).toBe(false);
    expect(armed(m(D, "09:39", 60), m("2027-01-20", "15:50", 60))).toBe(false);
    expect(breakevenArmed([], "2027-01-20", null, "09:40")).toBeNull();
  });
});

describe("a trade opened up", () => {
  it("gives its path, best, worst, target and stop after entry costs, the shaded minutes included", () => {
    book();
    mark("Z", D, "14:34", 82);
    mark("Z", D, "14:50", -11);
    const d = detail("Z");
    expect(d.path.map((p) => [p.time, p.net])).toEqual([
      ["09:34", 75.88],
      ["09:50", -17.12],
      ["10:42", 64.88],
    ]);
    expect([d.best, d.worst]).toEqual([
      { day: D, time: "09:34", net: 75.88 },
      { day: D, time: "09:50", net: -17.12 },
    ]);
    expect([d.target, d.stop, d.start]).toEqual([59.88, -72.12, -6.12]);
    expect(d.sessions).toEqual([
      { day: "2027-01-20", close: "16:00" },
      { day: D, close: "16:00" },
    ]);
  });

  it("adds its legs up to the entry, with what the order was off them", () => {
    book();
    expect(detail("Z").legs.map((l) => l.cash)).toEqual([-15, 82, 78, -13]);
    expect(detail("H").legs.map((l) => l.cash)).toEqual([-400, 380, -95]);
    expect(detail("Z").difference).toBe(0);
    db.exec("UPDATE trades SET entry_credit = 1.325 WHERE order_id = 'Z'");
    expect(detail("Z").difference).toBe(0.5);
    // Three of them: the legs and the entry are both the whole position's.
    hold({ id: "T", symbol: "TRIO", legs: CONDOR.map(([s, , k, kind, m]) => [s, 3, k, kind, m] as Leg) });
    db.exec("UPDATE trades SET quantity = 3 WHERE order_id = 'T'");
    expect(detail("T").legs.map((l) => l.cash)).toEqual([-45, 246, 234, -39]);
    expect(detail("T").difference).toBe(0);
  });

  it("says when each rule would close it, and leaves out one it does not have", () => {
    book();
    const z = detail("Z");
    expect(z.ends).toEqual({
      sessions: { cap: 3, day: null },
      pin: { day: "2027-01-22", time: "15:00", dollars: 1 },
      expiry: { day: "2027-01-22", time: "15:20" },
    });
    // Every pass since 9:40 was held back, so the check is still to be made.
    expect(z.firstCheck).toEqual({ day: D, time: "09:40", state: "owed" });
    pass("Z", D, "14:39", "working");
    expect(detail("Z").firstCheck!.state).toBe("owed");
    pass("Z", D, "14:40", "working");
    expect(detail("Z").firstCheck!.state).toBe("done");
    expect(detail("Z", CAL, Date.parse(`${D}T14:35:00Z`)).firstCheck!.state).toBe("ahead");
    const h = detail("H");
    expect([h.ends.sessions, h.firstCheck, h.stop]).toEqual([null, null, null]);
    expect(detail("B").ends).toEqual({ sessions: { cap: 3, day: "2027-01-22" }, pin: null, expiry: null });
    settings({ management: { assignment_guard: false } });
    expect([z.assignment, detail("Z").assignment]).toEqual([true, false]);
  });

  it("folds the loop's passes into stretches, newest first", () => {
    book();
    pass("Z", "2027-01-20", "20:44", "entry_session");
    pass("Z", D, "14:34", "profit_target", "before_exec_window");
    pass("Z", D, "14:40", "working");
    pass("Z", D, "14:41", "working");
    expect(detail("Z").log.map((l) => [l.day, l.time, l.loop.state, l.loop.waited])).toEqual([
      [D, "10:30", "held", { minutes: 12, of: 30 }],
      [D, "09:40", "holding", null],
      [D, "09:34", "held", null],
      ["2027-01-20", "15:44", "entry", null],
    ]);
  });

  it("is not found once closed", () => {
    expect(readEarningsPosition(config, "a1", CAL, NOW)).toBeNull();
  });
});

describe("with nothing held", () => {
  it("lists the last session's closes, and the next session names can be entered on", () => {
    db.exec("UPDATE trades SET closed_at = opened_at + 3600 WHERE order_id = 'none'");
    const x = read();
    expect(x.held.trades).toEqual([]);
    expect(x.idle!.day).toBe(D);
    expect(x.idle!.rows.every((t) => t.arm === null || t.arm.startsWith("strat_test:"))).toBe(true);
    expect(x.idle!.rows.length).toBeGreaterThan(0);
    expect(x.idle!.nextEntry).toBe(D);
    expect(read({}, CAL, Date.parse(`${D}T20:40:00Z`)).idle!.nextEntry).toBe("2027-01-22");
    expect(read({}, { ...CAL, earlyCloses: [D] }).idle!.nextEntry).toBe("2027-01-22");
    expect(read({}, { ...CAL, available: false }).idle!.nextEntry).toBeNull();
  });
  it("is null while anything is", () => {
    book();
    expect(read().idle).toBeNull();
  });
});
