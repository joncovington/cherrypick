/**
 * A made-up earnings ledger, in the module's own schema, for the console's earnings readers. "Now" is
 * Thursday 2027-01-21, 10:42 ET; the Monday before it is a holiday.
 */
import fs from "node:fs";
import os from "node:os";
import path from "node:path";
import Database from "better-sqlite3";
import type { ConsoleConfig } from "../../src/config.js";
import { closePooledDbs } from "../../src/readers/db.js";

const SCHEMA = fs.readFileSync(path.join(__dirname, "earnings-ledger-schema.sql"), "utf-8");
export const NOW = Date.parse("2027-01-21T15:42:00Z");
export const CAL = { available: true, holidays: ["2027-01-18"], earlyCloses: ["2026-12-24"] };
export const at = (day: string, utc: string) => Date.parse(`${day}T${utc}:00Z`) / 1000;
const legs = (...strikes: number[]) =>
  JSON.stringify(strikes.map((k) => ({ symbol: `ZZZ   270122C${String(k * 1000).padStart(8, "0")}`, action: "Buy to Open" })));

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

/** The ledger, with the settings and morning list beside it. `done` closes and removes it. */
export function madeUpEarnings(): { config: ConsoleConfig; done: () => void } {
  const tmp = fs.mkdtempSync(path.join(os.tmpdir(), "console-earnings-today-"));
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
  const config = {
    paths: {
      cherrypick: tmp,
      earningsDir: dir,
      orchestratorConfig: path.join(tmp, "config.json"),
      // The arm registry is `earnings.json` in the folder the module configs share.
      fliesConfig: path.join(tmp, "config", "flies.json"),
      meicRiskConfig: "",
    },
  } as unknown as ConsoleConfig;
  const done = () => {
    closePooledDbs();
    fs.rmSync(tmp, { recursive: true, force: true });
  };
  return { config, done };
}
