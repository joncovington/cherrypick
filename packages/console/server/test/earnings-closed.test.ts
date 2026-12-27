import { afterAll, beforeAll, describe, expect, it } from "vitest";
import path from "node:path";
import Database from "better-sqlite3";
import Fastify from "fastify";
import type { EarningsClosed, EarningsReportSort, Verdict } from "@console/shared";
import type { ConsoleConfig } from "../src/config.js";
import { readEarningsClosed, readEarningsTrade, thin, type EarningsClosedQuery } from "../src/readers/earningsClosed.js";
import { readEarningsToday } from "../src/readers/earningsToday.js";
import { registerModuleRoutes } from "../src/routes/modules.js";
import { resetVerdictCache, setVerdictCaller } from "../src/services/verdictBridge.js";
import { CAL, NOW, at, madeUpEarnings } from "./fixtures/earningsLedger.js";

/** `readEarningsClosed` and `readEarningsTrade`, the history tab's reads, on the made-up ledger. */
let config: ConsoleConfig;
let done: () => void;
const flagged = (orders: string[]) => ({
  ok: true,
  verdict: { flagged: orders.map((order_id) => ({ order_id, rule: "same_minute" })) } as unknown as Verdict,
  error: null,
});

beforeAll(() => {
  ({ config, done } = madeUpEarnings());
  const db = new Database(path.join(config.paths.earningsDir, "paper_trades.db"));
  // One condor's legs, priced at both ends; the second leg's closing quote was never saved.
  db.prepare("UPDATE trades SET legs_json = ?, exit_legs_json = ?, entry_iv = 1.18, exit_iv = 0.61 WHERE order_id = 'a1'").run(
    JSON.stringify([
      { symbol: "ZZA   270122C00110000", action: "Sell to Open", quantity: 1, entry_bid: 1, entry_ask: 1.2 },
      { symbol: "ZZA   270122P00087500", action: "Buy to Open", quantity: 2, entry_bid: 0.4, entry_ask: 0.5 },
    ]),
    JSON.stringify([{ symbol: "ZZA   270122C00110000", bid: 0.2, ask: 0.3 }]),
  );
  // A price the loop could not use is not part of the path.
  db.prepare(
    "INSERT INTO position_marks (order_id, marked_at, session_date, spot, exit_debit, unrealized_pnl, source, usable) VALUES ('a1', ?, '2027-01-21', 60, 9, -700, 'stream', 0)",
  ).run(at("2027-01-21", "14:35"));
  db.prepare("UPDATE entry_reviews SET timing = 'After market close' WHERE scan_date = '2027-01-20' AND symbol = 'ZZA'").run();
  // The scan guessed this one's time, so nobody recorded it.
  db.prepare("UPDATE entry_reviews SET timing = 'After market close', timing_assumed = 1 WHERE symbol = 'ZZB'").run();
  db.close();
  setVerdictCaller(() => flagged(["b1", "f1"]));
});
afterAll(() => {
  setVerdictCaller();
  resetVerdictCache();
  done();
});

const read = (q: Partial<EarningsClosedQuery> = {}) =>
  readEarningsClosed(
    config,
    {
      era: null,
      range: { from: null, to: null },
      strategy: null,
      symbol: null,
      reason: null,
      sort: "newest",
      offset: 0,
      limit: 50,
      at: null,
      ...q,
    },
    CAL,
    NOW,
  );
const cents = (rows: ReadonlyArray<{ net: number | null }>) => Math.round(rows.reduce((s, r) => s + (r.net ?? 0), 0) * 100) / 100;

describe("the money", () => {
  it("is the today tab's era, to the cent, for the same trades", async () => {
    for (const era of [null, "ALL"]) {
      const h = await read({ era });
      const e = readEarningsToday(config, { day: null, era }, CAL, NOW).era;
      expect([h.money.net, h.money.trades, h.money.wins, h.perTrade, h.days.length]).toEqual([
        e.net,
        e.trades,
        e.wins,
        e.perTrade,
        e.sessions,
      ]);
      expect(h.apart).toEqual(e.apart);
      expect([h.trials.arms, h.trials.net]).toEqual([e.trials.arms, e.trials.net]);
    }
  });

  it("adds up by reason, by day and by report, with the set-apart rows listed and in none of them", async () => {
    const h = await read({ era: "ALL" });
    expect(h.money.trades).toBeGreaterThan(5);
    expect(cents([...h.endings, ...(h.otherEndings === null ? [] : [h.otherEndings])])).toBe(h.money.net);
    expect(cents(h.days)).toBe(h.money.net);
    expect(cents(h.reports.rows)).toBe(h.money.net);
    const listed = h.reports.rows.flatMap((r) => r.rows);
    expect(
      listed
        .filter((t) => t.apart)
        .map((t) => t.orderId)
        .sort(),
    ).toEqual(["f1", "v1", "x1"]);
    expect(cents(listed.filter((t) => !t.apart))).toBe(h.money.net);
  });

  it("names the best and worst trade, and the best and worst day", async () => {
    const h = await read();
    expect([h.best?.orderId, h.best?.net, h.worst?.orderId, h.worst?.net]).toEqual(["a2", 189, "a1", -71]);
    expect([h.bestDay, h.worstDay]).toEqual([Math.max(...h.days.map((d) => d.net)), Math.min(...h.days.map((d) => d.net))]);
  });

  it("counts a flagged trade and says so, the strategies' own only; unread rules are not 'none'", async () => {
    const h = await read();
    expect(h.flagged).toEqual({ trades: 1, net: 38 });
    expect(h.reports.rows.flatMap((r) => r.rows).find((t) => t.orderId === "b1")!.flag).toBe("same_minute");
    resetVerdictCache();
    setVerdictCaller(() => ({ ok: false, verdict: null, error: "not installed" }));
    expect((await read()).flagged).toBeNull();
    resetVerdictCache();
    setVerdictCaller(() => flagged(["b1", "f1"]));
  });
});

describe("what narrows it", () => {
  // Every part of the page reads the narrowed trades, so each filter is checked against each part.
  const parts = async (q: Partial<EarningsClosedQuery>) => {
    const h = await read({ era: "ALL", ...q });
    const listed = h.reports.rows.flatMap((r) => r.rows);
    const own = listed.filter((t) => !t.apart);
    expect(cents(own)).toBe(h.money.net);
    expect(own).toHaveLength(h.money.trades);
    expect(cents([...h.endings, ...(h.otherEndings === null ? [] : [h.otherEndings])])).toBe(h.money.net);
    expect(cents(h.days)).toBe(h.money.net);
    expect(cents(h.apart)).toBe(cents(listed.filter((t) => t.apart)));
    return { h, listed };
  };

  it("by strategy", async () => {
    const { h, listed } = await parts({ strategy: "iron_fly" });
    expect(h.money.trades).toBe(2);
    expect(listed.every((t) => t.strategy === "iron_fly")).toBe(true);
    expect(h.apart).toEqual([]);
  });

  it("by name", async () => {
    const { h, listed } = await parts({ symbol: "ZZA" });
    expect(h.money.trades).toBe(2);
    expect(listed.map((t) => t.symbol)).toEqual(listed.map(() => "ZZA"));
  });

  it("by reason, one never recorded among them", async () => {
    const { h, listed } = await parts({ reason: "stop_loss" });
    expect(listed.map((t) => t.orderId)).toEqual(["a1"]);
    expect(h.endings).toEqual([{ reason: "stop_loss", trades: 1, net: -71 }]);
    const none = await parts({ reason: "" });
    expect(none.h.endings.map((e) => e.reason)).toEqual([null]);
  });

  it("by the day it closed, and still offers every choice of that range", async () => {
    const { h, listed } = await parts({ range: { from: "2027-01-21", to: "2027-01-21" }, symbol: "ZZB" });
    expect(listed.map((t) => t.orderId)).toEqual(["b1"]);
    expect(h.options.symbols).toEqual(["ZZA", "ZZB"]);
    expect(h.options.reasons).toContain("stop_loss");
  });

  it("to nothing", async () => {
    const { h } = await parts({ symbol: "NONE" });
    expect([h.money.trades, h.perTrade, h.best, h.bestDay, h.reports.total]).toEqual([0, null, null, null, 0]);
  });
});

describe("the reports", () => {
  it("group a name's trades by the session they were entered, with the move the today tab shows", async () => {
    const h = await read();
    const zza = h.reports.rows.find((r) => r.symbol === "ZZA" && r.entered === "2027-01-20")!;
    const move = readEarningsToday(config, { day: null, era: null }, CAL, NOW).moves.find((m) => m.symbol === "ZZA")!;
    expect([zza.expectedPct, zza.movedPct]).toEqual([move.expectedPct, move.movedPct]);
    expect([zza.trades, zza.net, zza.when]).toEqual([2, 118, "after"]);
    expect(zza.rows.map((t) => t.orderId)).toEqual(["a2", "a1", "f1", "x1"]);
    expect(h.reports.rows.find((r) => r.symbol === "ZZB")!.when).toBe("unknown");
  });

  it("keep trades that closed on different days together, and split them when the range does", async () => {
    const all = (await read({ era: "ALL", symbol: "ZZU" })).reports.rows;
    expect(all.map((r) => r.trades)).toEqual([2]);
    const one = (await read({ era: "ALL", symbol: "ZZU", range: { from: "2026-09-10", to: null } })).reports.rows;
    expect(one.map((r) => [r.trades, r.rows.map((t) => t.orderId)])).toEqual([[1, ["rg2"]]]);
    // The other trade closed on another day: it is not open.
    expect(one[0]!.open).toBe(0);
  });

  it("with only a set-apart trade has no net of its own", async () => {
    const r = (await read({ reason: "", symbol: "ZZA" })).reports.rows.find((x) => x.entered === "2026-12-01")!;
    expect([r.trades, r.net, r.rows.map((t) => t.orderId)]).toEqual([0, null, ["v1"]]);
  });

  it("order by date or by net, and page by report", async () => {
    const order = async (sort: EarningsReportSort) => (await read({ era: "ALL", sort })).reports.rows;
    const newest = await order("newest");
    expect(newest.map((r) => r.entered)).toEqual([...newest.map((r) => r.entered)].sort().reverse());
    expect((await order("oldest")).map((r) => r.entered)).toEqual(newest.map((r) => r.entered).reverse());
    for (const sort of ["best", "worst"] as const) {
      const nets = (await order(sort)).map((r) => r.net);
      const own = nets.filter((n): n is number => n !== null);
      expect(own).toEqual([...own].sort((a, b) => (sort === "best" ? b - a : a - b)));
      // A report with no net of its own is last, never "the worst".
      expect(nets.at(-1)).toBeNull();
    }
    const page = (await read({ era: "ALL", limit: 2, offset: 2 })).reports;
    expect([page.offset, page.rows.length, page.total]).toEqual([2, 2, newest.length]);
    expect(page.rows.map((r) => r.symbol)).toEqual(newest.slice(2, 4).map((r) => r.symbol));
  });

  it("open on the page that holds an asked-for trade", async () => {
    const page = (await read({ era: "ALL", limit: 2, at: "old" })).reports;
    expect(page.rows.flatMap((r) => r.rows.map((t) => t.orderId))).toContain("old");
    expect(page.offset % 2).toBe(0);
    expect((await read({ era: "ALL", limit: 2, at: "gone", offset: 2 })).reports.offset).toBe(2);
  });
});

describe("one trade opened up", () => {
  const trade = (id: string) => readEarningsTrade(config, id, CAL, NOW)!;

  it("lists its legs at the middle of the quote, n/r where one was not saved", () => {
    expect(trade("a1").legs).toEqual([
      { action: "sell", contracts: 1, kind: "call", strike: 110, expiration: "2027-01-22", entryMid: 1.1, exitMid: 0.25 },
      { action: "buy", contracts: 2, kind: "put", strike: 87.5, expiration: "2027-01-22", entryMid: 0.45, exitMid: null },
    ]);
    expect([trade("a1").entryPrice, trade("a1").exitPrice, trade("a1").ivEntry, trade("a1").ivExit]).toEqual([2, 2.6, 118, 61]);
  });

  it("follows the saved prices it could use, before costs", () => {
    const t = trade("a1");
    expect(t.path.map((p) => [p.session, p.gross])).toEqual([
      ["2027-01-20", 0],
      ["2027-01-21", -60],
      ["2027-01-21", -60],
    ]);
    expect([t.high, t.low, t.sessionsHeld]).toEqual([0, -60, 1]);
    expect([t.stop, t.target, t.maxLoss]).toEqual([-100, 100, 300]);
    expect(t.move).toMatchObject({ before: 100, after: 88, expectedPct: 8 });
  });

  it("says which trades were priced at the middle: those entered since the exits were", () => {
    expect([trade("a1").atMid, trade("old").atMid]).toEqual([true, false]);
  });

  it("gives a trial no stop or target: it ran under settings of its own", () => {
    expect([trade("v1").stop, trade("v1").target]).toEqual([null, null]);
    expect([trade("x1").stop, trade("x1").target]).toEqual([-100, 100]);
  });

  it("reads a held trade with nothing invented for its close, and knows no other order", () => {
    const o = trade("o2");
    expect([o.exitPrice, o.entryPrice, o.contracts, o.sessionsHeld]).toEqual([null, 1.15, 2, 1]);
    expect(readEarningsTrade(config, "nope", CAL, NOW)).toBeNull();
    // A closed trade counts to its close, not to today.
    expect(trade("rg2").sessionsHeld).toBe(2);
  });

  it("thins a long path without losing its ends or its extremes", () => {
    const points = Array.from({ length: 1_400 }, (_, i) => ({
      at: String(i),
      session: "d",
      gross: i === 701 ? 999 : i === 33 ? -999 : i % 7,
    }));
    const out = thin(points, 200);
    expect(out.length).toBeLessThanOrEqual(202);
    expect([out[0], out.at(-1)]).toEqual([points[0], points.at(-1)]);
    expect(out.map((p) => p.gross)).toEqual(expect.arrayContaining([999, -999]));
    expect(out.map((p) => Number(p.at))).toEqual([...out.map((p) => Number(p.at))].sort((a, b) => a - b));
  });
});

describe("the routes", () => {
  it("read every filter from the address, and answer 404 for an order nobody made", async () => {
    const app = Fastify();
    registerModuleRoutes(app, config);
    const get = async (query: string) =>
      (await app.inject({ method: "GET", url: `/api/earnings/closed?${query}` })).json() as EarningsClosed;
    const ids = (h: EarningsClosed) => h.reports.rows.flatMap((r) => r.rows.map((t) => t.orderId));
    expect(ids(await get("strategy=iron_fly&symbol=ZZA"))).toEqual(["a2"]);
    expect(ids(await get("reason=stop_loss"))).toEqual(["a1"]);
    expect((await get("reason=none")).endings.map((e) => e.reason)).toEqual([null]);
    expect(ids(await get("era=ALL&from=2026-09-01&to=2026-09-02"))).toEqual(["old"]);
    expect((await get("sort=worst")).reports.sort).toBe("worst");
    expect((await get("sort=sideways&offset=-4")).reports).toMatchObject({ sort: "newest", offset: 0 });
    expect((await app.inject({ method: "GET", url: "/api/earnings/trade/a1" })).json()).toMatchObject({ orderId: "a1" });
    expect((await app.inject({ method: "GET", url: "/api/earnings/trade/nope" })).statusCode).toBe(404);
    await app.close();
  });
});
