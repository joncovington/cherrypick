import { afterEach, beforeEach, describe, expect, it } from "vitest";
import fs from "node:fs";
import path from "node:path";
import Database from "better-sqlite3";
import Fastify from "fastify";
import type { EarningsSwing, VerdictArm } from "@console/shared";
import type { ConsoleConfig } from "../src/config.js";
import { closePooledDbs } from "../src/readers/db.js";
import { countSwings, readEarningsArm, readingsOf } from "../src/readers/earningsArm.js";
import { readEarningsRecord } from "../src/readers/earningsRecord.js";
import { registerModuleRoutes } from "../src/routes/modules.js";
import { resetVerdictCache, setVerdictCaller } from "../src/services/verdictBridge.js";
import { CAL, NOW, madeUpEarnings } from "./fixtures/earningsLedger.js";

/** One arm's page over the made-up ledger; the module's verdict is stubbed, since its own tests cover it. */
const CON = "strat_test:iron_condor";
let config: ConsoleConfig;
let done: () => void;
let flagged: string[];
let calls: Array<[string | null, boolean]>;
const file = () => path.join(config.paths.earningsDir, "paper_trades.db");
const sql = (text: string) => {
  const db = new Database(file());
  db.exec(text);
  db.close();
};
const VERDICT = {
  arm: CON,
  strategy: "iron_condor",
  retired: null,
  net: 12,
  capital_at_risk: 400,
  ror_pct: 3,
  ci: { events: 2, ror_pct: [-1, 7] },
  covariates: {
    term_structure: {
      n: 6,
      buckets: [
        { lo: -2, hi: -1.5, n: 2, net: 1, ror_pct: 10 },
        { lo: -1.4, hi: -1, n: 2, net: 2, ror_pct: 20 },
        { lo: -0.9, hi: -0.1, n: 2, net: 3, ror_pct: 30 },
      ],
    },
    winrate: { n: 3, buckets: [] },
  },
} as unknown as VerdictArm;

beforeEach(() => {
  ({ config, done } = madeUpEarnings());
  flagged = [];
  calls = [];
  resetVerdictCache();
  setVerdictCaller((since, all) => {
    calls.push([since, all]);
    return {
      ok: true,
      error: null,
      verdict: { arms: [VERDICT], flagged: flagged.map((order_id) => ({ order_id })), flag_rules: [{ key: "stranded_expiry" }] },
    } as never;
  });
});
afterEach(() => {
  setVerdictCaller();
  resetVerdictCache();
  done();
});
const read = (arm = CON, q: { era?: string; flagged?: boolean } = {}) => {
  closePooledDbs();
  return readEarningsArm(config, arm, { era: q.era ?? null, flagged: q.flagged ?? false }, CAL, NOW);
};

describe("an arm's page", () => {
  it("holds the arm's own row of the performance tab", async () => {
    const x = await read();
    const tab = await readEarningsRecord(config, { era: null, flagged: false });
    expect(x.record).toEqual(tab.arms.find((a) => a.arm === CON));
    expect(x.swings.trades.map((t) => t.orderId).sort()).toEqual(["a1", "b1", "e1"]);
    const cents = x.swings.trades.reduce((s, t) => s + Math.round(t.net * 100), 0);
    expect(cents).toBe(Math.round(x.record!.money.net * 100));
    expect(x).toMatchObject({ strategy: "iron_condor", group: null, known: true, retired: false, original: null });
    expect(x.share).toMatchObject({ arm: CON, share: 3, range: [-1, 7] });
  });

  it("widens to all history only when asked", async () => {
    const all = await read(CON, { era: "ALL" });
    expect(all.since).toBeNull();
    expect(all.swings.trades.map((t) => t.orderId)).toContain("old");
    expect((await read()).swings.trades.map((t) => t.orderId)).not.toContain("old");
  });

  it("reads the best and worst after the entry's cost, and never a price that was not saved", async () => {
    sql("UPDATE trades SET max_unrealized_pnl = 30, min_unrealized_pnl = -80 WHERE order_id = 'a1'");
    const by = new Map((await read()).swings.trades.map((t) => [t.orderId, t]));
    const cost = by.get("a1")!;
    expect([cost.best, cost.worst]).toEqual([25, -85]);
    expect([by.get("b1")!.best, by.get("b1")!.worst]).toEqual([null, null]);
  });

  it("lists the losing trades worst first, a flagged one only when counted", async () => {
    sql("UPDATE trades SET pnl = -500 WHERE order_id = 'b1'");
    const w = (await read()).worst;
    expect(w.trades.map((t) => t.orderId)).toEqual(["b1", "a1"]);
    expect(w.lost).toBe(2);
    flagged = ["b1"];
    resetVerdictCache();
    expect((await read()).worst).toMatchObject({ lost: 1, trades: [{ orderId: "a1" }] });
    expect((await read(CON, { flagged: true })).worst.lost).toBe(2);
    // The record and the swings count it either way.
    expect((await read()).swings.trades).toHaveLength(3);
    expect(calls.at(-1)).toEqual(["2026-10-01", true]);
  });

  it("holds what the strategy holds, or the copies of a set-apart arm alone", async () => {
    const own = await read();
    expect(own.held.trades.map((t) => t.orderId)).toEqual(["o1"]);
    expect(own.held.net).toBe(own.held.trades[0]!.net);
    expect(own.held.oldestMark).toBe("2027-01-21T15:41:00.000Z");
    const copy = await read("exit:protect-breakeven:iron_condor");
    expect(copy.held.trades.map((t) => [t.orderId, t.entered, t.sessionCap])).toEqual([["o4", "2027-01-15", 3]]);
    // It was never priced: no net, not zero.
    expect(copy.held).toMatchObject({ net: null, oldestMark: null });
  });

  it("says when a copy it holds was last priced", async () => {
    sql(
      `INSERT INTO position_marks (order_id, marked_at, session_date, spot, exit_debit, unrealized_pnl, source, usable)
       SELECT 'o4', marked_at, session_date, spot, exit_debit, unrealized_pnl, source, usable FROM position_marks WHERE order_id = 'o1'`,
    );
    const { held } = await read("exit:protect-breakeven:iron_condor");
    expect(held.oldestMark).toBe("2027-01-21T15:41:00.000Z");
    expect(held.net).toBe(held.trades[0]!.net);
    expect(held.net).not.toBeNull();
  });

  it("leaves another set-apart arm's copy out of what this one holds", async () => {
    sql("UPDATE trades SET arm = 'exit:hold-3:iron_condor' WHERE order_id = 'o1'");
    expect((await read("exit:protect-breakeven:iron_condor")).held.trades.map((t) => t.orderId)).toEqual(["o4"]);
  });

  it("counts both kinds of stop, and no other close", async () => {
    sql("UPDATE trades SET exit_reason = 'stop_loss' WHERE order_id = 'a1'");
    sql("UPDATE trades SET exit_reason = 'leg_stop_delta' WHERE order_id = 'b1'");
    expect((await read()).stops).toBe(2);
  });

  it("reads a hold rule's own limit", async () => {
    sql("UPDATE trades SET arm = 'exit:hold-2:iron_condor' WHERE order_id = 'o4'");
    expect((await read("exit:hold-2:iron_condor")).held.trades[0]!.sessionCap).toBe(2);
  });

  it("gives a set-apart arm the net of the one it copies, and no share of its own", async () => {
    const x = await read("exit:protect-breakeven:iron_condor");
    expect(x).toMatchObject({ group: "exit", strategy: "iron_condor", known: true, share: null, readings: [] });
    expect(x.original).toEqual({ trades: 3, net: (await read()).record!.money.net });
  });

  it("knows a strategy with nothing closed, and no arm the ledger and settings never held", async () => {
    expect(await read("strat_test:expected_move_butterfly")).toMatchObject({ known: true, record: null, share: null, original: null });
    expect((await read("strat_test:atm_nothing")).known).toBe(false);
    expect((await read("filtered:iron_fly")).known).toBe(false);
    // The strategy holds a trade, but this is not how its arm is written.
    expect((await read("iron_condor")).known).toBe(false);
  });

  it("says why the verdict could not be read, and still gives the record", async () => {
    setVerdictCaller(() => ({ ok: false, verdict: null, error: "not installed" }));
    resetVerdictCache();
    const x = await read();
    expect(x).toMatchObject({ error: "not installed", share: null, readings: [] });
    expect(x.record!.money.trades).toBe(3);
  });
});

const swing = (net: number, best: number | null, worst: number | null): EarningsSwing => ({
  orderId: `${net}|${String(best)}`,
  symbol: "ZZA",
  entered: null,
  reason: null,
  net,
  best,
  worst,
});

describe("how far the trades went", () => {
  it("counts the priced ones alone", () => {
    const s = countSwings([swing(-5, null, null), swing(-5, 1, -9), swing(-5, 0, -9), swing(-5, -2, -9), swing(8, 9, -4)]);
    expect(s).toMatchObject({ unpriced: 1, lost: 3, lostUpFirst: 1, won: 1, wonMiddleFall: -4 });
  });

  it("reads the middle winner, one never down as zero, and a $0 trade as neither", () => {
    const s = countSwings([swing(1, 2, -10), swing(1, 3, -2), swing(1, 4, 5), swing(1, 5, -6), swing(0, 5, -900)]);
    expect(s).toMatchObject({ won: 4, lost: 0, wonMiddleFall: -4 });
    // Two of these three were never down, so the middle one fell nothing.
    expect(countSwings([swing(1, 9, 5), swing(1, 9, 3), swing(1, 9, -6)]).wonMiddleFall).toBe(0);
    expect(countSwings([swing(-1, 0, -1)]).wonMiddleFall).toBeNull();
  });
});

describe("the entry readings", () => {
  it("asks all five in one order, the short ones with no thirds", () => {
    const r = readingsOf(VERDICT);
    expect(r.map((x) => x.key)).toEqual(["expected_move_pct", "implied_vs_avg_actual", "iv_rv_ratio", "term_structure", "winrate"]);
    expect(r[4]).toEqual({ key: "winrate", trades: 3, thirds: [] });
    expect(r[0]).toEqual({ key: "expected_move_pct", trades: 0, thirds: [] });
  });

  it("puts the least dear near options first, which the module sorts last", () => {
    const t = readingsOf(VERDICT)[3]!.thirds;
    expect(t.map((x) => x.share)).toEqual([30, 20, 10]);
    expect(t[0]).toEqual({ lo: -0.9, hi: -0.1, trades: 2, net: 3, share: 30 });
    // Asked again, it is the same way round: the module's answer is not turned in place.
    expect(readingsOf(VERDICT)[3]!.thirds.map((x) => x.share)).toEqual([30, 20, 10]);
  });
});

describe("GET /api/earnings/arm/:name", () => {
  it("answers one arm, and 404s a name of no arm's shape", async () => {
    const app = Fastify();
    registerModuleRoutes(app, config);
    closePooledDbs();
    const ok = await app.inject({ method: "GET", url: `/api/earnings/arm/${encodeURIComponent(CON)}?era=ALL&flagged=1` });
    expect(ok.statusCode).toBe(200);
    expect(ok.json()).toMatchObject({ arm: CON, since: null, flagged: { counted: true, rules: ["stranded_expiry"] } });
    expect((await app.inject({ method: "GET", url: "/api/earnings/arm/a%20b" })).statusCode).toBe(404);
    await app.close();
  });
});

it("mirrors the module's stop exits", () => {
  const py = fs.readFileSync(path.join(__dirname, "..", "..", "..", "earnings", "src", "cherrypick", "earnings", "verdict.py"), "utf-8");
  expect(/^STOP_REASONS = \((.+)\)$/m.exec(py)?.[1]).toBe('"stop_loss", "leg_stop_delta"');
});
