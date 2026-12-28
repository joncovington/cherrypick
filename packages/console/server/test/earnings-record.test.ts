import { afterEach, beforeEach, describe, expect, it } from "vitest";
import fs from "node:fs";
import path from "node:path";
import { spawnSync } from "node:child_process";
import Database from "better-sqlite3";
import type { Verdict } from "@console/shared";
import type { ConsoleConfig } from "../src/config.js";
import { closePooledDbs } from "../src/readers/db.js";
import { readEarningsRecord } from "../src/readers/earningsRecord.js";
import { resetVerdictCache, setVerdictCaller } from "../src/services/verdictBridge.js";
import { madeUpEarnings } from "./fixtures/earningsLedger.js";

/** Earnings' performance tab over a made-up ledger, with the verdict the module itself makes of it. */
let config: ConsoleConfig;
let done: () => void;
let db: Database.Database;
const file = () => path.join(config.paths.earningsDir, "paper_trades.db");
const module = path.join(__dirname, "..", "..", "..");
const pyEnv = {
  ...process.env,
  PYTHONPATH: [path.join(module, "earnings", "src"), path.join(module, "core"), process.env["PYTHONPATH"] ?? ""].join(path.delimiter),
};
const strategyReport = (since: string | null, flagged: boolean) => {
  const out = spawnSync(
    "python",
    [
      "-m",
      "cherrypick.earnings.strategy_report",
      "--json",
      "--mode",
      "paper",
      "--db",
      file(),
      ...(since === null ? [] : ["--since", since]),
      ...(flagged ? ["--include-flagged"] : []),
    ],
    {
      encoding: "utf8",
      env: pyEnv,
    },
  );
  if (out.status !== 0) throw new Error(out.stderr);
  return { ok: true, verdict: JSON.parse(out.stdout) as Verdict, error: null };
};
beforeEach(() => {
  ({ config, done } = madeUpEarnings());
  const settings = path.join(config.paths.cherrypick, "config", "earnings.json");
  const json = JSON.parse(fs.readFileSync(settings, "utf8"));
  fs.writeFileSync(settings, JSON.stringify({ ...json, strategies: { ...json.strategies, atm_calendar: {} } }));
  db = new Database(file());
  for (const t of ["trades", "measurement_breaks"]) db.exec(`DELETE FROM ${t}`);
  resetVerdictCache();
  setVerdictCaller(strategyReport);
});
afterEach(() => {
  if (db.open) db.close();
  setVerdictCaller();
  resetVerdictCache();
  done();
});

const sec = (day: string, time: string) => {
  const [h, m] = time.split(":").map(Number) as [number, number];
  // New York is four hours behind UTC until Nov 1 and five after.
  return Date.parse(`${day}T${day < "2026-11-01" ? "04" : "05"}:00:00Z`) / 1000 + (h * 60 + m) * 60;
};
interface T {
  arm?: string | null;
  strategy?: string;
  symbol?: string;
  opened?: string;
  at?: string;
  closed?: string | null;
  net: number | null;
  risk?: number;
  hold?: number;
  settlement?: number | null;
}
const canRun = spawnSync("python", ["-c", "import cherrypick.earnings.strategy_report"], { env: pyEnv }).status === 0;
let n = 0;
/** One trade; its costs are $5 in and $6 out, so its gross is its net and $11. */
function trade(t: T) {
  const strategy = t.strategy ?? "iron_condor";
  const closed = t.closed === undefined ? "2027-01-20" : t.closed;
  const id = `t${(n += 1)}`;
  db.prepare(
    `INSERT INTO trades (order_id, strategy, symbol, expiration, entry_credit, pnl, opened_at, closed_at, hold_days, quantity, entry_cost, exit_cost,
       entry_slippage, exit_slippage, settlement_fees, status, arm, exit_reason, capital_at_risk)
     VALUES (?, ?, ?, '2027-01-22', 1.3, ?, ?, ?, ?, 1, 5, 6, 2, 3, ?, ?, ?, 'x', ?)`,
  ).run(
    id,
    strategy,
    t.symbol ?? "ZZA",
    t.net === null ? null : t.net + 11,
    sec(t.opened ?? "2027-01-19", t.at ?? "15:35"),
    closed === null ? null : sec(closed, "9:45"),
    t.hold ?? 1,
    t.settlement === undefined ? 1 : t.settlement,
    closed === null ? "open" : "closed",
    t.arm === undefined ? `strat_test:${strategy}` : t.arm,
    t.risk ?? 400,
  );
  return id;
}
const read = (q: { era?: string; flagged?: boolean } = {}) => {
  closePooledDbs();
  return readEarningsRecord(config, { era: q.era ?? null, flagged: q.flagged ?? false });
};
const arm = async (name: string, q = {}) => (await read(q)).arms.find((a) => a.arm === name)!;
const CON = "strat_test:iron_condor";

describe.skipIf(!canRun)("one strategy's record", () => {
  it("adds up session by session, and says how far it fell from its high", async () => {
    trade({ net: 100, closed: "2027-01-05" });
    trade({ net: -30, closed: "2027-01-06", symbol: "ZZB" });
    trade({ net: -50, closed: "2027-01-06", symbol: "ZZC" });
    trade({ net: 60, closed: "2027-01-07", symbol: "ZZD" });
    const a = await arm(CON);
    expect(a.days).toEqual([
      { date: "2027-01-05", net: 100, soFar: 100, below: 0 },
      { date: "2027-01-06", net: -80, soFar: 20, below: -80 },
      { date: "2027-01-07", net: 60, soFar: 80, below: -20 },
    ]);
    expect(a).toMatchObject({ furthest: -80, belowNow: -20, worstDay: { date: "2027-01-06", net: -80 }, perTrade: 20 });
    expect(a.money).toMatchObject({ trades: 4, wins: 2, gross: 124, fees: 20, settlement: 4, slippage: 20, net: 80 });
    const m = a.money;
    expect(m.gross - m.fees - m.settlement! - m.slippage!).toBe(m.net);
  });

  it("counts a first loss as a fall, from zero", async () => {
    trade({ net: -40 });
    expect(await arm(CON)).toMatchObject({ furthest: -40, belowNow: -40 });
  });

  it("keeps a settlement never recorded out of its own line", async () => {
    trade({ net: 10 });
    trade({ net: 10, settlement: null, symbol: "ZZB" });
    expect((await arm(CON)).money.settlement).toBeNull();
  });

  it("reads closed trades with a net alone", async () => {
    trade({ net: 10 });
    trade({ net: null, closed: null, symbol: "ZZB" });
    trade({ net: null, symbol: "ZZC" });
    trade({ net: 4, closed: null, symbol: "ZZD" });
    expect((await arm(CON)).money.trades).toBe(1);
  });
});

describe.skipIf(!canRun)("report by report", () => {
  it("joins the trades of one name and night, in the order they opened", async () => {
    trade({ net: 40, symbol: "ZZB", opened: "2027-01-06" });
    trade({ net: 5, symbol: "ZZA", opened: "2027-01-05" });
    trade({ net: 7, symbol: "ZZA", opened: "2027-01-05", at: "15:40", closed: "2027-01-08" });
    trade({ net: 9, symbol: "ZZA", opened: "2027-01-07" });
    const r = (await arm(CON)).byReport!;
    expect(r.rows).toEqual([
      { symbol: "ZZA", entered: "2027-01-05", net: 12 },
      { symbol: "ZZB", entered: "2027-01-06", net: 40 },
      { symbol: "ZZA", entered: "2027-01-07", net: 9 },
    ]);
    expect(r).toMatchObject({ won: 3, net: 61, middle: 12, best: { net: 40 }, worst: [{ net: 9 }, { net: 12 }, { net: 40 }] });
  });

  it("takes out the worst three, as the module does", async () => {
    for (const [i, net] of [50, -20, 0, -90, 30, -40].entries()) trade({ net, symbol: `Z${i}`, opened: `2027-01-0${i + 4}` });
    const x = await read();
    const r = x.arms[0]!.byReport!;
    expect(r.worst.map((e) => e.net)).toEqual([-90, -40, -20]);
    expect(r).toMatchObject({ net: -70, without: 80, won: 2, middle: -10 });
    expect(strategyReport(null, false).verdict.arms[0]!.concentration.net_ex_worst3).toBe(r.without);
  });
});

describe.skipIf(!canRun)("the flagged trades", () => {
  // Closed on the tick that opened it: one of the module's own rules.
  const flagged = (over: Partial<T> = {}) =>
    trade({ net: -200, symbol: "ZZF", opened: "2026-10-05", closed: "2026-10-05", hold: 0, ...over });

  it("leaves them out of the share and the reports, and counts them in the list and its line", async () => {
    trade({ net: 60 });
    trade({ net: 20, symbol: "ZZB" });
    flagged();
    flagged({ arm: "exit:hold-3:iron_condor" });
    const x = await read();
    expect(x.flagged).toMatchObject({ trades: 2, apart: 1, counted: false });
    expect(x.flagged!.rules).toContain("entry_tick_close");
    expect(x.shares[0]).toMatchObject({ reports: 2, net: 80, atRisk: 800, share: 10 });
    expect(x.arms[0]).toMatchObject({ flagged: 1, money: { trades: 3, net: -120 }, byReport: { net: 80 } });
    expect(x.arms[0]!.days.at(-1)!.soFar).toBe(-120);
    expect(x.all).toEqual({ strategies: 1, trades: 3, net: -120 });
  });

  it("counts them everywhere once asked", async () => {
    trade({ net: 60 });
    trade({ net: 20, symbol: "ZZB" });
    flagged();
    const x = await read({ flagged: true });
    expect(x.flagged).toMatchObject({ trades: 1, counted: true });
    expect(x.shares[0]).toMatchObject({ reports: 3, net: -120 });
    expect(x.arms[0]!.byReport).toMatchObject({ net: -120 });
    expect(x.shares[0]!.net).toBe(x.arms[0]!.money.net);
  });

  it("says when the module could not be read, and still shows the ledger", async () => {
    trade({ net: 60 });
    setVerdictCaller(() => ({ ok: false, verdict: null, error: "no module" }));
    const x = await read();
    expect(x).toMatchObject({ error: "no module", shares: [], flagged: null, all: { trades: 1, net: 60 } });
    expect(x.arms[0]).toMatchObject({ byReport: null, flagged: null, money: { net: 60 } });
  });
});

describe.skipIf(!canRun)("the list", () => {
  it("keeps one order whatever they made, retired ones after, set-apart ones last and in no total", async () => {
    trade({ net: 900, strategy: "atm_calendar" });
    trade({ net: 500, strategy: "expected_move_butterfly" });
    trade({ net: 70, strategy: "iron_fly" });
    trade({ net: -10 });
    trade({ net: 1000, arm: "advised:trial:iron_condor" });
    trade({ net: 2000, arm: "exit:hold-3:expected_move_butterfly", strategy: "expected_move_butterfly" });
    trade({ net: 4000, arm: "filtered:iron_fly", strategy: "iron_fly" });
    trade({ net: 3, arm: "gone:iron_fly", strategy: "iron_fly" });
    const x = await read();
    expect(x.arms.map((a) => [a.arm.split(":")[0], a.strategy, a.retired])).toEqual([
      ["strat_test", "iron_condor", false],
      ["strat_test", "iron_fly", false],
      ["strat_test", "expected_move_butterfly", false],
      ["strat_test", "atm_calendar", true],
      ["filtered", "iron_fly", false],
      ["exit", "expected_move_butterfly", false],
      ["advised", "iron_condor", false],
    ]);
    expect(x.arms.map((a) => a.group)).toEqual([null, null, null, null, "filtered", "exit", "advised"]);
    expect(x.arms[3]!.retiredOn).toMatch(/^2026-10-/);
    expect(x.all).toEqual({ strategies: 4, trades: 4, net: 1460 });
    expect(x.shares.map((s) => s.strategy)).toEqual(["iron_condor", "iron_fly", "expected_move_butterfly", "atm_calendar"]);
  });

  it("moves a strategy the module has since retired below the ones still trading", async () => {
    trade({ net: 1 });
    trade({ net: 2, strategy: "iron_fly" });
    setVerdictCaller((since, flagged) => {
      const res = strategyReport(since, flagged);
      return {
        ...res,
        verdict: { ...res.verdict, arms: res.verdict.arms.map((a) => (a.arm === CON ? { ...a, retired: "2027-01-21" } : a)) },
      };
    });
    expect((await read()).arms.map((a) => [a.strategy, a.retiredOn])).toEqual([
      ["iron_fly", null],
      ["iron_condor", "2027-01-21"],
    ]);
  });

  it("still knows a retired strategy when the module is silent", async () => {
    trade({ net: 1, strategy: "atm_calendar" });
    setVerdictCaller(() => ({ ok: false, verdict: null, error: "x" }));
    expect((await read()).arms[0]).toMatchObject({ retired: true, retiredOn: null });
  });

  it("gives a row from before arms were named to its strategy", async () => {
    trade({ net: 5 });
    trade({ net: 6, arm: "", symbol: "ZZB" });
    const x = await read();
    expect(x.arms.map((a) => [a.arm, a.money.net])).toEqual([[CON, 11]]);
  });

  it("reads the era, or everything", async () => {
    trade({ net: 5 });
    trade({ net: 7, symbol: "ZZO", opened: "2026-09-08", closed: "2026-09-09" });
    const [era, all] = [await read(), await read({ era: "ALL" })];
    expect([era.since, era.all.net, era.shares[0]!.net]).toEqual(["2026-10-01", 5, 5]);
    expect([all.since, all.all.net, all.shares[0]!.net]).toEqual([null, 12, 12]);
  });

  it("marks changes to the rules, oldest first, and not an outage or a new arm", async () => {
    const add = db.prepare("INSERT INTO measurement_breaks (break_date, key, note) VALUES (?, ?, 'why')");
    for (const [day, key] of [
      ["2026-11-06", "review_2026_11"],
      ["2026-10-08", "partial_session"],
      ["2026-09-25", "expiry_close"],
      ["2026-12-21", "arms"],
      ["2026-10-14", "strat_test_strategies"],
      ["2026-11-03", "process_throttling"],
    ])
      add.run(day, key);
    expect((await read()).changes).toEqual([
      { date: "2026-09-25", key: "expiry_close", note: "why" },
      { date: "2026-11-06", key: "review_2026_11", note: "why" },
    ]);
  });

  it("has nothing to show before the first close", async () => {
    expect(await read()).toMatchObject({ error: null, shares: [], arms: [], all: { strategies: 0, trades: 0, net: 0 } });
  });
});
