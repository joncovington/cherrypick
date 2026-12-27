import { afterEach, beforeEach, describe, expect, it } from "vitest";
import path from "node:path";
import Database from "better-sqlite3";
import type { EarningsDecisionSpan } from "@console/shared";
import type { ConsoleConfig } from "../src/config.js";
import { closePooledDbs } from "../src/readers/db.js";
import { readEarningsDecision, readEarningsDecisions } from "../src/readers/earningsDecisions.js";
import { CAL, NOW, madeUpEarnings } from "./fixtures/earningsLedger.js";

/** Earnings' decisions tab over made-up passes: 10:42 on Thursday 2027-01-21. */
let config: ConsoleConfig;
let done: () => void;
let db: Database.Database;
const D = "2027-01-21";
const W = "2027-01-20";
beforeEach(() => {
  ({ config, done } = madeUpEarnings());
  db = new Database(path.join(config.paths.earningsDir, "paper_trades.db"));
  for (const t of ["trades", "management_events", "position_marks", "loop_iterations"]) db.exec(`DELETE FROM ${t}`);
});
afterEach(() => {
  if (db.open) db.close();
  done();
});

const min = (t: string) => Number(t.split(":")[0]) * 60 + Number(t.split(":")[1]);
/** A stamp in seconds; all of these days are in winter time. */
const sec = (day: string, m: number) => Date.parse(`${day}T05:00:00Z`) / 1000 + m * 60;

interface T {
  arm?: string;
  strategy?: string;
  symbol?: string;
  opened?: string;
  closed?: [string, string];
  gross?: number | null;
}
function trade(id: string, t: T = {}) {
  const strategy = t.strategy ?? "iron_condor";
  db.prepare(
    `INSERT INTO trades (order_id, strategy, symbol, expiration, entry_credit, pnl, opened_at, closed_at, quantity, entry_cost, exit_cost,
       status, arm, exit_reason) VALUES (?, ?, ?, '2027-01-22', 1.32, ?, ?, ?, 1, 5, 6, ?, ?, 'x')`,
  ).run(
    id,
    strategy,
    t.symbol ?? "ZZA",
    t.closed ? (t.gross === undefined ? 50 : t.gross) : null,
    sec(t.opened ?? W, min("15:40")),
    t.closed ? sec(t.closed[0], min(t.closed[1])) : null,
    t.closed ? "closed" : "open",
    t.arm ?? `strat_test:${strategy}`,
  );
}
type Gate = "early" | "wide" | "turn" | "failed" | "unpriced" | null;
const GATES = {
  early: "before_exec_window",
  wide: "spread_too_wide",
  turn: "tick_execution_cap",
  failed: "close_failed",
  unpriced: "unusable_mark",
};
/** One pass a minute from `from` to `to`: a hold, an exit held by `gate`, or the close. */
function passes(
  id: string,
  day: string,
  from: string,
  to: string,
  what: "hold" | "close" | Gate,
  gross: number | null = 60,
  reason = "profit_target",
  detail = {},
) {
  for (let m = min(from); m <= min(to); m += 1) {
    const mark = db
      .prepare(
        "INSERT INTO position_marks (order_id, marked_at, session_date, unrealized_pnl, max_leg_spread_pct, usable) VALUES (?, ?, ?, ?, 0.8, ?)",
      )
      .run(id, sec(day, m), day, gross, what === "unpriced" ? 0 : 1).lastInsertRowid;
    const hold = what === "hold" || what === "unpriced";
    db.prepare(
      `INSERT INTO management_events (order_id, occurred_at, session_date, action, reason, executed, gate, detail_json, mark_id)
       VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)`,
    ).run(
      id,
      sec(day, m) + 7,
      day,
      hold ? "hold" : "close_all",
      hold ? (what === "unpriced" ? "missing_leg_quotes" : reason === "entry_session" ? reason : "working") : reason,
      what === "close" ? 1 : 0,
      what === null || what === "hold" || what === "close" ? null : GATES[what],
      JSON.stringify(detail),
      mark,
    );
  }
}
const read = (q: { span?: EarningsDecisionSpan; day?: string; symbol?: string; era?: string } = {}, now = NOW, cal = CAL) => {
  closePooledDbs();
  return readEarningsDecisions(
    config,
    { span: q.span ?? "day", day: q.day ?? null, symbol: q.symbol ?? null, era: q.era ?? null },
    cal,
    now,
  );
};
const step = (id: string, day: string | null = null, now = NOW) => {
  closePooledDbs();
  return readEarningsDecision(config, id, day, CAL, now)!;
};
const lane = (id: string, q = {}) => read(q).lanes.find((l) => l.orderId === id)!;

/** Closed after a wait for the start of exits and then for wide quotes. */
function waited(id = "w", over: T = {}) {
  trade(id, { closed: [D, "9:46"], gross: 87, ...over });
  passes(id, D, "9:30", "9:39", "early", 94);
  passes(id, D, "9:40", "9:45", "wide", 90);
  passes(id, D, "9:46", "9:46", "close", 88);
}

describe("one exit, and what held it", () => {
  it("counts each stretch to the next check, and the change to the price it closed at", () => {
    waited();
    expect(lane("w")).toMatchObject({
      state: "closed",
      day: D,
      runs: [
        { kind: "early", from: min("9:30"), to: min("9:40") },
        { kind: "wide", from: min("9:40"), to: min("9:46") },
      ],
      at: min("9:46"),
      first: { day: D, at: min("9:30") },
      held: 16,
      blocker: "early",
      firstGross: 94,
      closeGross: 87,
      change: -7,
    });
  });

  it("counts no minutes while the reason had gone away, or the loop was not running", () => {
    trade("g", { closed: [D, "10:30"], gross: 70 });
    passes("g", D, "9:50", "9:52", "wide");
    passes("g", D, "9:53", "9:59", "hold");
    passes("g", D, "10:00", "10:01", "wide");
    passes("g", D, "10:30", "10:30", "close");
    expect(lane("g")).toMatchObject({ held: 4, first: { at: min("9:50") } });
    expect(lane("g").runs.map((r) => r.to - r.from)).toEqual([3, 1]);
  });

  it("tells one still waiting from one whose reason went away, through a check with no price", () => {
    trade("wait");
    passes("wait", D, "10:16", "10:40", "wide");
    passes("wait", D, "10:41", "10:41", "unpriced", null);
    trade("gone");
    passes("gone", D, "9:30", "9:39", "early");
    passes("gone", D, "9:40", "10:41", "hold");
    const x = read();
    expect(x.lanes.map((l) => [l.orderId, l.state, l.held, l.at])).toEqual([
      ["wait", "waiting", 25, min("10:40")],
      ["gone", "gone", 10, min("9:40")],
    ]);
    expect(x.seen).toMatchObject({ trades: 2, closed: 0, waiting: 1, gone: 1, none: 0 });
  });

  it("adds a wait up over sessions, and draws the last one", () => {
    trade("two", { opened: "2027-01-19", closed: [D, "9:42"], gross: 40 });
    passes("two", W, "15:30", "15:39", "wide", 10);
    passes("two", D, "9:30", "9:39", "early", 20);
    passes("two", D, "9:40", "9:41", "wide", 30);
    passes("two", D, "9:42", "9:42", "close", 40);
    expect(lane("two")).toMatchObject({ held: 21, first: { day: W, at: min("15:30") }, day: D, change: 30, blocker: "wide" });
    expect(lane("two").runs).toHaveLength(2);
    expect(read().usual.overnight).toBe(1);
    // The day before, it was still waiting when the session ended.
    expect(lane("two", { day: W })).toMatchObject({ state: "waiting", held: 9, closeGross: null, change: null });
  });

  it("names a close that failed, and calls an exit taken on sight taken at once", () => {
    trade("f", { closed: [D, "10:02"] });
    passes("f", D, "10:00", "10:01", "failed");
    passes("f", D, "10:02", "10:02", "close");
    trade("o", { closed: [D, "10:05"], gross: 66 });
    passes("o", D, "9:30", "10:04", "hold");
    passes("o", D, "10:05", "10:05", "close", 67);
    expect(lane("f").blocker).toBe("other");
    expect(lane("o")).toMatchObject({ held: null, blocker: null, runs: [], change: -1 });
    expect(read().seen).toMatchObject({ atOnce: 1, waited: 1 });
  });

  it("does not judge a trade on its entry day", () => {
    trade("new", { opened: D });
    passes("new", D, "10:30", "10:41", "hold", 0, "entry_session");
    expect(read().seen).toMatchObject({ trades: 0, none: 0 });
    expect(read().quiet).not.toBeNull();
  });
});

describe("what is not an exit", () => {
  it("leaves out a settlement that did not happen", () => {
    trade("s");
    passes("s", D, "9:41", "9:41", null);
    db.exec("UPDATE management_events SET action = 'settle'");
    expect(read().lanes).toEqual([]);
  });

  it("calls a day of holds a day with trades to check, and not one whose reason went away", () => {
    trade("h", { closed: [D, "10:05"] });
    passes("h", D, "9:30", "10:04", "hold");
    passes("h", D, "10:05", "10:05", "close");
    expect(read().usual).toMatchObject({ closed: 1, went: 0 });
    trade("only", { symbol: "ZZB" });
    passes("only", D, "9:30", "9:40", "hold");
    expect(read({ symbol: "ZZB" })).toMatchObject({ lanes: [], quiet: null, seen: { none: 1 } });
  });
});

describe("a range of them", () => {
  it("adds up the ones that waited, keeps set-apart arms out, and counts the checks", () => {
    waited("w1");
    waited("w2", { gross: 120, symbol: "ZZB" });
    waited("tw", { arm: "filtered:iron_condor", gross: 5000 });
    trade("quiet");
    passes("quiet", D, "9:30", "10:41", "hold");
    const x = read();
    expect(x.wait).toEqual({ exits: 2, higher: 1, first: 188, change: 19, close: 207, once: 0, atMid: true });
    expect(x.wait.first! + x.wait.change!).toBe(x.wait.close);
    expect(x.apart.map((l) => l.orderId)).toEqual(["tw"]);
    expect(x.seen).toMatchObject({ trades: 2, closed: 2, none: 1, checks: 72, reasons: [{ reason: "profit_target", trades: 2 }] });
    const b = read({ symbol: "ZZB" });
    expect([b.lanes.length, b.apart.length, b.wait.change, b.usual.closed, b.seen.none]).toEqual([1, 0, 26, 1, 0]);
    expect(b.options.names).toEqual(["ZZA", "ZZB"]);
  });

  it("says a sum cannot be made where a price is missing, never zero", () => {
    waited("w1");
    trade("n", { closed: [D, "9:42"], gross: 10 });
    passes("n", D, "9:41", "9:41", "wide", null);
    passes("n", D, "9:42", "9:42", "close", 10);
    expect(read().wait).toMatchObject({ exits: 2, higher: null, first: null, change: null, close: 97 });
    expect(read().usual.all).toBeNull();
  });

  it("names the middle price only where every wait was priced at it", () => {
    waited("w1");
    trade("far", { opened: "2026-10-23", closed: ["2026-10-26", "9:41"] });
    passes("far", "2026-10-26", "9:40", "9:40", "wide");
    passes("far", "2026-10-26", "9:41", "9:41", "close");
    expect(read().wait.atMid).toBe(true);
    expect(read({ span: "all" }).wait.atMid).toBe(false);
  });

  it("puts what still waits first, then the longest held", () => {
    waited("w1");
    trade("o", { closed: [D, "10:05"] });
    passes("o", D, "10:05", "10:05", "close");
    trade("wait");
    passes("wait", D, "10:40", "10:41", "wide");
    trade("gone");
    passes("gone", D, "9:50", "9:59", "wide");
    passes("gone", D, "10:00", "10:41", "hold");
    trade("short", { closed: [D, "9:42"] });
    passes("short", D, "9:41", "9:41", "wide");
    passes("short", D, "9:42", "9:42", "close");
    expect(read().lanes.map((l) => l.orderId)).toEqual(["wait", "gone", "w1", "short", "o"]);
  });

  it("reads the week, the month, the year or everything", () => {
    waited("w1");
    for (const [id, day] of [
      ["mon", "2027-01-19"],
      ["jan", "2027-01-05"],
      ["nov", "2026-11-10"],
    ] as const) {
      trade(id, { opened: "2026-11-01", closed: [day, "9:41"] });
      passes(id, day, "9:41", "9:41", "close");
    }
    const n = (span: EarningsDecisionSpan) => read({ span }).lanes.length;
    expect([n("day"), n("week"), n("month"), n("year"), n("all")]).toEqual([1, 2, 3, 3, 4]);
    expect(read({ span: "week" })).toMatchObject({ from: "2027-01-18", to: D, prev: null, next: null });
    expect(read({ span: "all" })).toMatchObject({ from: null, to: null, running: true });
  });

  it("opens on today once the market has, else on the session before, and steps over closed days", () => {
    expect(read()).toMatchObject({ to: D, prev: W, next: null, running: true });
    expect(read({}, Date.parse(`${D}T14:00:00Z`))).toMatchObject({ to: W, next: D, running: false });
    expect(read({}, Date.parse("2027-01-18T17:00:00Z")).to).toBe("2027-01-15");
    expect(read({ day: "2027-01-19" })).toMatchObject({ prev: "2027-01-15", next: W, running: false });
    expect(read({ day: "2026-12-24" }).halfDay).toBe(true);
    // Past the last check, nothing is running.
    expect(read({}, Date.parse(`${D}T20:41:00Z`)).running).toBe(false);
  });

  it("says when nothing was open, and where the last exit was", () => {
    trade("old", { opened: "2027-01-05", closed: ["2027-01-06", "9:41"] });
    passes("old", "2027-01-06", "9:41", "9:41", "close");
    trade("twin", { arm: "filtered:iron_condor", opened: "2027-01-07", closed: ["2027-01-08", "9:41"] });
    passes("twin", "2027-01-08", "9:41", "9:41", "close");
    trade("held", { opened: "2027-01-07", closed: ["2027-01-12", "9:41"] });
    passes("held", "2027-01-11", "9:41", "9:45", "hold");
    db.prepare("INSERT INTO loop_iterations (ran_at, session_date, phase, status) VALUES (?, ?, 'management', 'ok')").run(
      sec(D, min("10:41")),
      D,
    );
    expect(read().quiet).toEqual({ why: "none", open: 0, lastCheck: "10:41", lastDay: "2027-01-06" });
    waited();
    expect(read().quiet).toBeNull();
  });
});

describe("a day with nothing judged", () => {
  const why = (q = {}) => {
    const { quiet } = read(q);
    return [quiet?.why, quiet?.open];
  };
  it("tells no trade from trades no check could price, or reached", () => {
    expect(why()).toEqual(["none", 0]);
    trade("n");
    expect(why()).toEqual(["unchecked", 1]);
    passes("n", D, "9:30", "9:35", "unpriced", null);
    expect(why()).toEqual(["unpriced", 1]);
    expect(why({ day: W })).toEqual(["entered", 1]);
    expect(why({ day: "2027-01-19" })).toEqual(["none", 0]);
    passes("n", D, "9:36", "9:36", "hold");
    expect(read().quiet).toBeNull();
  });

  it("is not quiet's business that a set-apart arm had an exit, and still lists it", () => {
    waited("f", { arm: "filtered:iron_condor" });
    trade("done", { closed: [W, "9:41"], opened: "2027-01-19" });
    expect(why()).toEqual(["none", 0]);
    expect(read().apart).toHaveLength(1);
  });
});

describe("how it usually goes", () => {
  it("adds up by blocker, by exit and by length to the same trades", () => {
    waited("w1");
    waited("w2", { gross: 120 });
    trade("big", { closed: [D, "10:20"], gross: 10, strategy: "iron_fly" });
    passes("big", D, "9:45", "10:19", "wide", 60);
    passes("big", D, "10:20", "10:20", "close", 10, "stop_loss", { spread_gate_waited_minutes: 35 });
    trade("o", { closed: [D, "10:05"], gross: 66 });
    passes("o", D, "10:05", "10:05", "close", 67);
    const u = read().usual;
    expect(u).toMatchObject({ closed: 4, tookWide: 1, went: 0, overnight: 0, all: -32, lengths: [0, 2, 1] });
    expect(u.waited).toEqual({ exits: 3, usual: 16, longest: 35, higher: 26, lower: -57, change: -31 });
    expect(u.once).toEqual({ exits: 1, usual: null, longest: null, higher: 0, lower: -1, change: -1 });
    expect(u.blockers.map((b) => [b.kind, b.exits, b.change])).toEqual([
      ["early", 2, 19],
      ["wide", 1, -50],
    ]);
    expect(u.reasons).toEqual([
      { reason: "profit_target", closed: 3, waited: 2, change: 18 },
      { reason: "stop_loss", closed: 1, waited: 1, change: -50 },
    ]);
  });

  it("starts at the session the exit rules last changed, or the era's if later, whatever the range", () => {
    for (const [id, day] of [
      ["before", "2026-11-05"],
      ["on", "2026-11-06"],
    ] as const) {
      trade(id, { opened: "2026-11-02", closed: [day, "9:41"] });
      passes(id, day, "9:41", "9:41", "close");
    }
    expect(read().usual).toMatchObject({ since: "2026-11-06", closed: 1 });
    expect(read({ span: "all", era: "ALL" }).usual).toMatchObject({ since: "2026-11-06", closed: 1 });
    expect(read({ span: "all" }).lanes).toHaveLength(2);
  });

  it("keeps the set-apart arms in rows of their own", () => {
    waited("f1", { arm: "filtered:iron_condor" });
    waited("f2", { arm: "filtered:iron_fly" });
    waited("x", { arm: "exit:protect-breakeven:iron_condor" });
    waited("v", { arm: "advised:trial:iron_condor" });
    const u = read().usual;
    expect(u.closed).toBe(0);
    expect(u.apart.map((a) => [a.key, a.arm, a.exits])).toEqual([
      ["filtered", null, 2],
      ["exit:protect-breakeven:iron_condor", "exit:protect-breakeven:iron_condor", 1],
      ["advised", null, 1],
    ]);
  });

  it("puts ten minutes in the first length and thirty in the second", () => {
    for (const [id, from] of [
      ["ten", "10:10"],
      ["thirty", "9:50"],
    ] as const) {
      trade(id, { closed: [D, "10:20"] });
      passes(id, D, from, "10:19", "wide");
      passes(id, D, "10:20", "10:20", "close");
    }
    expect(read().usual.lengths).toEqual([1, 1, 0]);
  });

  it("counts a reason that went away once, and each check with no price", () => {
    trade("g", { closed: [D, "10:30"] });
    passes("g", D, "9:50", "9:52", "wide");
    passes("g", D, "9:53", "9:54", "hold");
    passes("g", D, "9:55", "9:56", "wide");
    passes("g", D, "9:57", "9:59", "unpriced", null);
    passes("g", D, "10:00", "10:01", "hold");
    passes("g", D, "10:30", "10:30", "close");
    passes("g", "2026-11-05", "9:57", "9:59", "unpriced", null);
    expect(read().usual).toMatchObject({ went: 1, unpriced: 3 });
  });
});

describe("one trade, step by step", () => {
  it("joins checks that decided the same, with the gross at each end", () => {
    trade("w");
    passes("w", D, "9:30", "10:15", "hold", 22);
    passes("w", D, "10:16", "10:19", "wide", 68);
    passes("w", D, "10:20", "10:26", "hold", 62);
    passes("w", D, "10:27", "10:41", "wide", 69);
    passes("w", D, "10:42", "10:42", "wide", 71);
    const d = step("w");
    expect(d.steps.map((s) => [s.state, s.kind, s.reason, s.from, s.to, s.grossFrom, s.grossTo])).toEqual([
      ["hold", null, null, 570, 615, 22, 22],
      ["held", "wide", "profit_target", 616, 619, 68, 68],
      ["hold", null, "profit_target", 620, 626, 62, 62],
      ["held", "wide", "profit_target", 627, 642, 69, 71],
    ]);
    // The wait is counted from the session's first wide quote.
    expect(d).toMatchObject({ until: { kind: "wide", at: "10:46" }, wide: 19, limit: 66, firstGross: 68, gross: 71, open: true });
    expect([d.widest, d.widestLimit]).toEqual([80, 35]);
  });

  it("promises no time once the wait is spent or the loop has stopped", () => {
    trade("w");
    passes("w", D, "10:16", "10:41", "wide");
    expect(step("w", null, Date.parse(`${D}T15:50:00Z`)).until).toBeNull();
    expect(step("w", null, Date.parse(`${D}T20:45:00Z`))).toMatchObject({ until: null, running: false });
    trade("e");
    passes("e", D, "9:30", "9:33", "early");
    expect(step("e", null, Date.parse(`${D}T14:33:00Z`)).until).toEqual({ kind: "early", at: "09:40" });
    // The wait would run out once the entry scan has begun, which runs before any check.
    trade("scan");
    passes("scan", D, "15:06", "15:10", "wide");
    expect(step("scan", null, Date.parse(`${D}T20:10:00Z`))).toMatchObject({ until: null, running: true });
    trade("before");
    passes("before", D, "15:04", "15:10", "wide");
    expect(step("before", null, Date.parse(`${D}T20:10:00Z`)).until).toEqual({ kind: "wide", at: "15:34" });
    trade("late");
    passes("late", D, "15:20", "15:25", "wide");
    expect(step("late", null, Date.parse(`${D}T20:25:00Z`))).toMatchObject({ until: null, running: true });
  });

  it("says a hold follows an exit seen the session before", () => {
    trade("n", { opened: "2027-01-19" });
    passes("n", W, "15:30", "15:39", "wide");
    passes("n", D, "9:41", "9:50", "hold");
    passes("n", D, "9:51", "9:52", "wide");
    expect(step("n").steps[0]).toMatchObject({ state: "hold", reason: "profit_target" });
  });

  it("ends at the close, takes the stop for a stop, and reads no later than the day asked for", () => {
    trade("s", { opened: "2027-01-19", closed: [D, "9:40"], gross: -263 });
    passes("s", W, "10:00", "10:03", "wide", -200, "stop_loss");
    passes("s", D, "9:30", "9:39", "early", -236, "stop_loss");
    passes("s", D, "9:40", "9:40", "close", -260, "stop_loss");
    expect(step("s")).toMatchObject({ state: "closed", day: D, limit: -66, gross: -263, firstGross: -200, open: false, wide: 0 });
    // Decided on the check's price, closed at the one confirmed for the order.
    expect(step("s").steps.at(-1)).toMatchObject({ state: "closed", from: min("9:40"), grossFrom: -260, grossTo: -263 });
    expect(step("s", W)).toMatchObject({ state: "waiting", day: W, gross: -200, running: false, wide: 3 });
  });

  it("gives an ended trial no limit, and answers nothing for a trade no exit was seen on", () => {
    waited("v", { arm: "advised:trial:iron_condor" });
    expect(step("v").limit).toBeNull();
    trade("q");
    passes("q", D, "9:30", "9:40", "hold");
    expect(step("q")).toBeNull();
    expect(step("nobody")).toBeNull();
  });
});
