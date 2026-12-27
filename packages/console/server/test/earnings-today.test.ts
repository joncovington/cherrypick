import { afterAll, beforeAll, describe, expect, it } from "vitest";
import fs from "node:fs";
import os from "node:os";
import path from "node:path";
import Database from "better-sqlite3";
import type { ConsoleConfig } from "../src/config.js";
import { closePooledDbs } from "../src/readers/db.js";
import { exitLimits, readEarningsToday, sessionsBetween } from "../src/readers/earningsToday.js";

/**
 * `readEarningsToday`, the today tab's one read, on a made-up ledger in earnings' own schema. "Now" is
 * Thursday 2027-01-21, 10:42 ET; the Monday before it is a holiday.
 */
const SCHEMA = fs.readFileSync(path.join(__dirname, "fixtures", "earnings-ledger-schema.sql"), "utf-8");
const NOW = Date.parse("2027-01-21T15:42:00Z");
const CAL = { available: true, holidays: ["2027-01-18"], earlyCloses: ["2026-12-24"] };
const at = (day: string, utc: string) => Date.parse(`${day}T${utc}:00Z`) / 1000;
const legs = (...strikes: number[]) =>
  JSON.stringify(strikes.map((k) => ({ symbol: `ZZZ   270122C${String(k * 1000).padStart(8, "0")}`, action: "Buy to Open" })));

let tmp: string;
let config: ConsoleConfig;

interface T {
  id: string;
  symbol: string;
  strategy?: string;
  arm?: string | null;
  credit: number;
  pnl?: number;
  opened: [string, string];
  closed?: [string, string];
  reason?: string;
  entryCost?: number;
  exitCost?: number;
  slip?: [number, number];
  settlement?: number | null;
  risk?: number | null;
  legs?: string;
  context?: object;
  qty?: number;
}

beforeAll(() => {
  tmp = fs.mkdtempSync(path.join(os.tmpdir(), "console-earnings-today-"));
  const dir = path.join(tmp, "earnings");
  fs.mkdirSync(dir);
  fs.mkdirSync(path.join(tmp, "config"));
  fs.writeFileSync(path.join(tmp, "config.json"), JSON.stringify({ data_epoch: { date: "2026-10-01" } }));
  fs.writeFileSync(
    path.join(tmp, "config", "earnings.json"),
    JSON.stringify({
      entry_scan_at: "15:35",
      strategies: {
        iron_condor: { profit_target_pct: 0.5, stop_loss_credit_multiple: 1.5 },
        iron_fly: { profit_target_pct: 0.5, stop_loss_credit_multiple: 1.5 },
        expected_move_butterfly: { take_profit_width_frac: 0.5 },
      },
    }),
  );
  const db = new Database(path.join(dir, "paper_trades.db"));
  db.exec(SCHEMA);
  const ins = db.prepare(
    `INSERT INTO trades (order_id, strategy, symbol, expiration, entry_credit, pnl, opened_at, closed_at, quantity, entry_cost, exit_cost,
       entry_slippage, exit_slippage, settlement_fees, status, arm, exit_reason, capital_at_risk, legs_json, entry_context)
     VALUES (@id, @strategy, @symbol, '2027-01-22', @credit, @pnl, @opened, @closed, @qty, @entryCost, @exitCost, @s0, @s1, @settlement,
       @status, @arm, @reason, @risk, @legs, @context)`,
  );
  const add = (t: T) => {
    const strategy = t.strategy ?? "iron_condor";
    ins.run({
      id: t.id,
      strategy,
      symbol: t.symbol,
      credit: t.credit,
      pnl: t.pnl ?? null,
      opened: at(...t.opened),
      closed: t.closed ? at(...t.closed) : null,
      qty: t.qty ?? 1,
      entryCost: t.entryCost ?? 5,
      exitCost: t.closed ? (t.exitCost ?? 6) : null,
      s0: t.slip?.[0] ?? 2,
      s1: t.closed ? (t.slip?.[1] ?? 3) : null,
      settlement: t.closed ? (t.settlement === undefined ? 0 : t.settlement) : null,
      status: t.closed ? "closed" : "open",
      arm: t.arm === undefined ? `strat_test:${strategy}` : t.arm,
      reason: t.reason ?? null,
      risk: t.risk === undefined ? 300 : t.risk,
      legs: t.legs ?? null,
      context: JSON.stringify(t.context ?? {}),
    });
  };
  const WED: [string, string] = ["2027-01-20", "20:40"];
  // Closed today. ZZA fell 12% against an expected 8%; ZZB's expected move was never saved.
  add({
    id: "a1",
    symbol: "ZZA",
    credit: 2,
    pnl: -60,
    opened: WED,
    closed: ["2027-01-21", "14:41"],
    reason: "stop_loss",
    context: { expected_move_pct: 0.08 },
  });
  add({
    id: "a2",
    symbol: "ZZA",
    strategy: "iron_fly",
    credit: 4,
    pnl: 200,
    opened: WED,
    closed: ["2027-01-21", "14:40"],
    reason: "profit_target",
  });
  add({
    id: "b1",
    symbol: "ZZB",
    credit: 1,
    pnl: 50,
    opened: WED,
    closed: ["2027-01-21", "14:50"],
    reason: "profit_target",
    exitCost: 7,
    settlement: 1,
  });
  // The set-apart arms' copies, one of each kind.
  add({ id: "f1", symbol: "ZZA", arm: "filtered:iron_condor", credit: 2, pnl: 1000, opened: WED, closed: ["2027-01-21", "14:41"] });
  add({
    id: "x1",
    symbol: "ZZA",
    arm: "exit:protect-breakeven:iron_condor",
    credit: 2,
    pnl: 2000,
    opened: WED,
    closed: ["2027-01-21", "14:41"],
  });
  add({
    id: "v1",
    symbol: "ZZA",
    arm: "advised:trial:iron_condor",
    credit: 2,
    pnl: 4000,
    opened: ["2026-12-01", "20:40"],
    closed: ["2026-12-02", "14:41"],
  });
  // An arm the settings no longer name: history, in no figure.
  add({ id: "g1", symbol: "ZZG", strategy: "gone", credit: 2, pnl: 8000, opened: WED, closed: ["2027-01-21", "14:42"] });
  // Earlier: one close two weeks back with no slippage split, and one from before the era.
  add({ id: "e1", symbol: "ZZE", credit: 1, pnl: 40, opened: ["2027-01-05", "20:40"], closed: ["2027-01-06", "14:41"], risk: null });
  db.prepare("UPDATE trades SET entry_slippage = NULL, exit_slippage = NULL WHERE order_id = 'e1'").run();
  add({ id: "old", symbol: "ZZO", credit: 1, pnl: 900, opened: ["2026-09-01", "19:40"], closed: ["2026-09-02", "13:41"] });
  // Two reports read on Sep 9: ZZU has a price that morning; ZZH closed, and has its first price, a day later.
  add({ id: "rg1", symbol: "ZZU", credit: 1, pnl: 10, opened: ["2026-09-08", "19:40"], closed: ["2026-09-09", "13:41"] });
  add({
    id: "rg2",
    symbol: "ZZU",
    strategy: "iron_fly",
    credit: 1,
    pnl: 10,
    opened: ["2026-09-08", "19:40"],
    closed: ["2026-09-10", "13:41"],
  });
  add({ id: "rh1", symbol: "ZZH", credit: 1, pnl: 10, opened: ["2026-09-08", "19:40"], closed: ["2026-09-10", "13:41"] });
  // Held: a condor priced and at its target, a two-lot butterfly, one with no price, and a set-apart copy.
  add({ id: "o1", symbol: "ZZC", credit: 1.32, opened: ["2027-01-15", "20:40"], entryCost: 6.12, risk: 368 });
  add({
    id: "o2",
    symbol: "ZZD",
    strategy: "expected_move_butterfly",
    credit: -2.3,
    qty: 2,
    opened: WED,
    entryCost: 6.4,
    risk: 230,
    legs: legs(95, 100, 105),
  });
  add({ id: "o3", symbol: "ZZD", strategy: "iron_fly", credit: 4, opened: ["2027-01-21", "15:00"], risk: 100 });
  add({ id: "o4", symbol: "ZZC", arm: "exit:protect-breakeven:iron_condor", credit: 1.32, opened: ["2027-01-15", "20:40"] });
  const mark = db.prepare(
    `INSERT INTO position_marks (order_id, marked_at, session_date, spot, exit_debit, unrealized_pnl, source, usable) VALUES (?, ?, ?, ?, ?, ?, 'stream', 1)`,
  );
  mark.run("a1", at("2027-01-20", "20:41"), "2027-01-20", 100.5, 2, 0);
  mark.run("a1", at("2027-01-21", "14:31"), "2027-01-21", 88, 2.6, -60);
  mark.run("a1", at("2027-01-21", "14:40"), "2027-01-21", 70, 2.6, -60);
  mark.run("rg1", at("2026-09-09", "13:31"), "2026-09-09", 11, 0.5, 5);
  mark.run("rh1", at("2026-09-10", "13:31"), "2026-09-10", 33, 0.5, 5);
  mark.run("b1", at("2027-01-21", "14:31"), "2027-01-21", 50.5, 0.5, 50);
  mark.run("e1", at("2027-01-06", "14:31"), "2027-01-06", 20.2, 0.6, 40);
  mark.run("o1", at("2027-01-21", "15:41"), "2027-01-21", 40, 0.61, 71);
  mark.run("o2", at("2027-01-21", "15:40"), "2027-01-21", 101, -2.96, 66);
  db.prepare(
    `INSERT INTO management_events (order_id, occurred_at, session_date, action, reason, executed, gate) VALUES ('o1', ?, '2027-01-21', 'close_all', 'profit_target', 0, 'spread_too_wide')`,
  ).run(at("2027-01-21", "15:41"));
  const review = db.prepare("INSERT INTO entry_reviews (scan_date, symbol, price, expected_move_pct) VALUES (?, ?, ?, ?)");
  review.run("2027-01-20", "ZZA", 100, 0.08);
  review.run("2027-01-20", "ZZB", 50, null);
  review.run("2026-09-08", "ZZU", 10, 0.05);
  review.run("2026-09-08", "ZZH", 30, 0.05);
  review.run("2027-01-05", "ZZE", 20, 0.05);
  const scan = db.prepare("INSERT INTO scan_log (scan_date, strategy, symbol, outcome, reason, stage) VALUES (?, ?, ?, ?, ?, ?)");
  scan.run("2027-01-20", "iron_condor", "ZZA", "opened", null, "execution");
  scan.run("2027-01-20", "iron_fly", "ZZA", "rejected", "avg_volume_below_minimum", "screen");
  scan.run("2027-01-20", "atm_calendar", "ZZR", "rejected", "strategy_retired", "screen");
  scan.run("2027-01-20", "iron_condor", "ZZR", "dropped", "not_tradable: thin; open interest low", "execution");
  scan.run("2027-01-20", "iron_condor", "ZZQ", "rejected", "not_tradable: thin", "screen");
  scan.run("2027-01-20", "iron_condor", "ZZP", "rejected", "no_listed_options", "screen");
  // The log also holds closes, and a row for a scan that reached no name.
  scan.run("2027-01-20", "iron_condor", "ZZX", "closed", "profit_target", "exit");
  scan.run("2027-01-20", "", "-", "no_candidates", "calendar empty", "session");
  // The next day's scan has begun its log and not finished; the day before that held only a close.
  scan.run("2027-01-21", "_prefilter", "ZZQ", "skipped", "avg_volume_below_minimum", "prefilter");
  scan.run("2027-01-19", "iron_condor", "ZZX", "closed", "profit_target", "exit");
  const tick = db.prepare("INSERT INTO loop_iterations (ran_at, session_date, phase, status) VALUES (?, ?, 'entry', ?)");
  tick.run(at("2027-01-20", "20:35"), "2027-01-20", "ok");
  tick.run(at("2027-01-21", "20:35"), "2027-01-21", "error");
  db.close();
  fs.writeFileSync(
    path.join(dir, "symbol_watch.json"),
    JSON.stringify({
      pass_started_at: at("2027-01-21", "11:30"),
      pass_completed_at: at("2027-01-21", "11:31"),
      total: 9,
      done: 9,
      symbols: Object.fromEntries(
        (
          [
            ["AFT", "2027-01-21", "After market close", "recommended"],
            ["BEF", "2027-01-22", "Before market open", "near_miss"],
            ["THIS", "2027-01-21", "Before market open", "recommended"],
            ["NEXT", "2027-01-22", "After market close", "recommended"],
            ["BLANK", "2027-01-21", null, "fail"],
          ] as const
        ).map(([symbol, date, timing, tier]) => [
          symbol,
          { symbol, earnings_date: date, earnings_timing: timing, expected_move_pct: 0.05, iv_rv_ratio: 1.3, tier, tier_reasons: [] },
        ]),
      ),
    }),
  );
  config = {
    paths: {
      cherrypick: tmp,
      earningsDir: dir,
      orchestratorConfig: path.join(tmp, "config.json"),
      // The arm registry is `earnings.json` in the folder the module configs share.
      fliesConfig: path.join(tmp, "config", "flies.json"),
      meicRiskConfig: "",
    },
  } as unknown as ConsoleConfig;
});

afterAll(() => {
  closePooledDbs();
  fs.rmSync(tmp, { recursive: true, force: true });
});

const read = (q: { range?: string; day?: string; era?: string } = {}, now = NOW, cal = CAL) =>
  readEarningsToday(config, { range: q.range, day: q.day ?? null, era: q.era ?? null }, cal, now);

describe("the money of the window", () => {
  it("adds up line by line, slippage on its own, over the strategy arms alone", () => {
    const m = read().money;
    expect(m).toMatchObject({ trades: 3, wins: 2, entry: 700, exit: -510, gross: 190, settlement: 1, slippage: 15, net: 156, atRisk: 900 });
    // Trading fees: 11 + 11 + 12 of costs, less 15 slippage and 1 settlement.
    expect(m.fees).toBe(18);
    expect(m.gross - m.fees - m.settlement! - m.slippage!).toBeCloseTo(m.net, 6);
    expect([m.best, m.worst]).toEqual([189, -71]);
  });

  it("reads a split missing on one trade n/r, and leaves its amount in fees", () => {
    const m = read({ range: "month" }).money;
    expect(m.trades).toBe(4);
    expect(m.slippage).toBeNull();
    expect(m.atRisk).toBeNull();
    expect(m.gross - m.fees - m.settlement!).toBeCloseTo(m.net, 6);
  });

  it("lists every closed row, a name's together, and counts why they closed over the whole window", () => {
    const c = read().closed;
    expect(c.rows.map((r) => r.orderId)).toEqual(["a2", "a1", "b1"]);
    expect(c.total).toBe(3);
    expect(c.reasons).toEqual([
      { reason: "profit_target", trades: 2 },
      { reason: "stop_loss", trades: 1 },
    ]);
  });

  it("gives a set-apart arm its own row, after the strategies, and no place in a total", () => {
    const t = read();
    expect(t.arms.map((a) => [a.arm, a.group, a.closed, a.open])).toEqual([
      ["strat_test:iron_fly", null, 1, 1],
      ["strat_test:expected_move_butterfly", null, 0, 1],
      ["strat_test:iron_condor", null, 2, 1],
      ["exit:protect-breakeven:iron_condor", "exit", 1, 1],
      ["filtered:iron_condor", "filtered", 1, 0],
    ]);
    const own = t.arms.filter((a) => a.group === null);
    expect(own.reduce((s, a) => s + a.net, 0)).toBeCloseTo(t.money.net, 6);
  });
});

describe("a session with nothing closed", () => {
  it("is not filled in with another day: it says when the last trades closed", () => {
    const t = read({ day: "2027-01-19" });
    expect(t.money.trades).toBe(0);
    expect(t.closed.rows).toEqual([]);
    expect(t.lastClose).toBe("2027-01-06");
    expect([t.prev, t.next]).toEqual(["2027-01-06", "2027-01-21"]);
  });

  it("opens on today, whatever it holds, and says what is open or coming only there", () => {
    const quiet = read({}, Date.parse("2027-01-19T15:42:00Z"));
    expect([quiet.day, quiet.money.trades, quiet.current]).toEqual(["2027-01-19", 0, true]);
    const past = read({ day: "2027-01-06" });
    expect([past.current, past.open, past.clock, past.tonight]).toEqual([false, null, null, null]);
  });
});

describe("expected move against the real one", () => {
  it("measures from the price at entry to the first price of the next session", () => {
    const zza = read().moves.find((m) => m.symbol === "ZZA")!;
    expect(zza.expectedPct).toBeCloseTo(8, 6);
    expect(zza.movedPct).toBeCloseTo(-12, 6);
    expect(zza.net).toBe(118);
  });

  it("says n/r where the expected move was never saved, and still gives the move", () => {
    const zzb = read().moves.find((m) => m.symbol === "ZZB")!;
    expect(zzb.expectedPct).toBeNull();
    expect(zzb.movedPct).toBeCloseTo(1, 6);
  });

  it("belongs to the session the report was read in, not the one it was entered in", () => {
    expect(read({ day: "2027-01-20" }).moves).toEqual([]);
    expect(read({ day: "2027-01-06" }).moves.map((m) => m.symbol)).toEqual(["ZZE"]);
  });

  it("reads the next session's price or none, never a later day's", () => {
    const m = read({ day: "2026-09-09", era: "ALL" }).moves;
    expect(m.find((x) => x.symbol === "ZZU")!.movedPct).toBeCloseTo(10, 6);
    expect(m.find((x) => x.symbol === "ZZH")).toMatchObject({ expectedPct: 5, movedPct: null });
    expect(read({ day: "2026-09-10", era: "ALL" }).moves).toEqual([]);
  });

  it("does not call a trade open that closed on another day", () => {
    const past = read({ day: "2026-09-09", era: "ALL" }).moves;
    expect(past.find((x) => x.symbol === "ZZH")).toMatchObject({ net: null, open: 0 });
    expect(past.find((x) => x.symbol === "ZZU")).toMatchObject({ open: 0 });
    expect(past.find((x) => x.symbol === "ZZU")!.net).not.toBeNull();
  });

  it("leaves a name out until this morning's first price is saved", () => {
    // The same Sep 9 as above, read on the day: ZZH has no price yet, so its report is still ahead.
    expect(read({ era: "ALL" }, Date.parse("2026-09-09T14:00:00Z")).moves.map((m) => m.symbol)).toEqual(["ZZU"]);
  });
});

describe("what is held", () => {
  it("prices each trade at the loop's last mark, less the costs of entering", () => {
    const o1 = read().open!.trades.find((t) => t.orderId === "o1")!;
    expect([o1.entryCash, o1.closeNow, o1.entryCost, o1.net]).toEqual([132, -61, 6.12, 64.88]);
    expect(o1.waiting).toEqual({ reason: "profit_target", gate: "spread_too_wide" });
  });

  it("holds the sums back while one trade has no price, and leaves the set-apart copy out", () => {
    const o = read().open!;
    expect(o.trades.map((t) => t.orderId).sort()).toEqual(["o1", "o2", "o3"]);
    expect([o.names, o.unmarked, o.closeNow, o.net]).toEqual([2, 1, null, null]);
    expect([o.entry, o.atRisk]).toEqual([302, 698]);
    expect(o.oldestMark).toBe("2027-01-21T15:40:00.000Z");
    expect(o.nextExpiry).toEqual({ date: "2027-01-22", trades: 3, closeBy: "15:20" });
  });

  it("counts sessions, not days: over a weekend and a holiday Friday's entry is on its fourth", () => {
    const o = read().open!.trades;
    expect(o.find((t) => t.orderId === "o1")).toMatchObject({ sessionsHeld: 3, sessionCap: 3 });
    expect(o.find((t) => t.orderId === "o3")!.sessionsHeld).toBe(0);
    // The butterfly is held to its expiration, whatever the cap.
    expect(o.find((t) => t.orderId === "o2")).toMatchObject({ sessionsHeld: 1, sessionCap: null });
    expect(sessionsBetween("2027-01-15", "2027-01-19", CAL)).toBe(1);
    // The night is spent once Friday is over: on the Saturday and the holiday it reads 1, not "entered today".
    expect(["2027-01-15", "2027-01-16", "2027-01-18"].map((d) => sessionsBetween("2027-01-15", d, CAL))).toEqual([0, 1, 1]);
  });

  it("keeps entering's fees and its slippage apart", () => {
    const o = read().open!;
    expect([o.entryFees, o.entrySlippage]).toEqual([11.52, 6]);
  });

  it("puts each strategy's own stop and target on it", () => {
    const o = read().open!.trades;
    expect(o.find((t) => t.orderId === "o1")).toMatchObject({ target: 66, stop: -66 });
    // Two lots, five wide: half the width is $500 of value for a $230 debit.
    expect(o.find((t) => t.orderId === "o2")).toMatchObject({ target: 270, stop: null, maxLoss: 230 });
  });

  it("gives no stop or target the settings do not hold", () => {
    expect(exitLimits("iron_condor", 132, 1, [], {})).toEqual({ stop: null, target: null });
    expect(exitLimits("atm_calendar", -100, 1, [], { profit_target_pct: 0.25 })).toEqual({ stop: null, target: null });
    expect(exitLimits("expected_move_butterfly", -230, 2, [95, 100], { take_profit_width_frac: 0.5 })).toEqual({
      stop: null,
      target: null,
    });
  });
});

describe("the open count of each strategy", () => {
  it("is given for a window that holds today, and not for a past one", () => {
    expect(read().arms.find((x) => x.arm === "strat_test:iron_condor")!.open).toBe(1);
    const past = read({ day: "2027-01-06" }).arms;
    expect(past.length).toBeGreaterThan(0);
    expect(past.every((x) => x.open === null)).toBe(true);
  });
});

describe("what is coming", () => {
  it("lists the names reporting after today's close or before the next open", () => {
    const n = read().tonight!;
    expect(n.names.map((x) => [x.symbol, x.when, x.tier])).toEqual([
      ["AFT", "after", "recommended"],
      ["BEF", "before", "near_miss"],
      ["BLANK", "unknown", "fail"],
    ]);
    expect(n.names[0]!.expectedPct).toBeCloseTo(5, 6);
    expect(n.scan).toBeNull();
  });

  it("holds the scan's figures back until the loop has recorded it as finished", () => {
    const n = read({}, Date.parse("2027-01-21T20:36:00Z")).tonight!;
    expect([n.scan, n.scanning]).toEqual([null, true]);
  });

  it("does not take a close for a scan", () => {
    const n = read({}, Date.parse("2027-01-19T15:00:00Z")).tonight!;
    expect([n.scan, n.scanning]).toEqual([null, false]);
  });

  it("counts each name of the afternoon scan once, by the reason it met most", () => {
    const s = read({}, Date.parse("2027-01-20T21:10:00Z")).tonight!.scan!;
    expect(s).toEqual({
      names: 4,
      entered: ["ZZA"],
      reasons: [
        { reason: "not_tradable", names: 2 },
        { reason: "no_listed_options", names: 1 },
      ],
    });
  });

  it("times the day, and on a half day closes expiries early and enters nothing", () => {
    expect(read().clock).toEqual({ now: "10:42", exits: "09:40", expiryClose: "15:20", scan: "15:35", lastEntry: "15:55", close: "16:00" });
    const half = read({}, Date.parse("2026-12-24T18:30:00Z"));
    expect(half.halfDay).toBe(true);
    expect(half.clock).toMatchObject({ now: "13:30", expiryClose: "12:20", scan: null, lastEntry: null, close: "13:00" });
  });

  it("has no clock on a closed day, and looks to the next session's names", () => {
    const t = read({}, Date.parse("2027-01-18T15:00:00Z"));
    expect([t.tradingDay, t.clock, t.nextSession, t.tonight!.entryDay]).toEqual([false, null, "2027-01-19", "2027-01-19"]);
  });

  it("guesses nothing when the calendar could not be read", () => {
    const t = read({}, NOW, { available: false, holidays: [], earlyCloses: [] });
    expect([t.tradingDay, t.clock, t.nextSession]).toEqual([null, null, null]);
    expect(t.open!.trades.every((x) => x.sessionsHeld === null)).toBe(true);
  });
});

describe("the era", () => {
  it("counts trades entered since it began, a week with no close at zero, and the rest apart", () => {
    const e = read().era;
    expect(e).toMatchObject({ from: "2026-10-01", trades: 4, wins: 3, sessions: 2, strategies: 2, retired: 0 });
    expect(e.weeks.map((w) => [w.week, w.trades])).toEqual([
      ["2027-01-04", 1],
      ["2027-01-11", 0],
      ["2027-01-18", 3],
    ]);
    expect(e.perTrade).toBeCloseTo(e.net / 4, 2);
    expect(e.trials).toEqual({ arms: 1, net: e.apart[0]!.net });
    expect(e.weeks.reduce((s, w) => s + w.net, 0)).toBeCloseTo(e.net, 6);
    expect(e.apart.map((a) => [a.arm, a.group])).toEqual([
      ["advised:trial:iron_condor", "advised"],
      ["exit:protect-breakeven:iron_condor", "exit"],
      ["filtered:iron_condor", "filtered"],
    ]);
  });

  it("widens to all history on request", () => {
    expect(read({ era: "ALL" }).era).toMatchObject({ from: null, trades: 8 });
  });
});
