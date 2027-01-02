import { spawnSync } from "node:child_process";
import fs from "node:fs";
import os from "node:os";
import path from "node:path";
import Database from "better-sqlite3";
import { afterAll, afterEach, beforeAll, describe, expect, it } from "vitest";
import type { AutomationsClosed } from "@console/shared";
import type { ConsoleConfig } from "../src/config.js";
import { closePooledDbs } from "../src/readers/db.js";
import {
  automationTradeId,
  closedOnOf,
  readAutomationsClosed,
  readAutomationTrade,
  setAutomationTradeCaller,
  type AutomationsClosedQuery,
} from "../src/readers/automationsClosed.js";

/** The automations' history tab over a ledger with the module's own schema. Every name and figure is invented. */

const SCHEMA = fs.readFileSync(path.join(__dirname, "fixtures", "automations-ledger-schema.sql"), "utf-8");
const CAL = { available: true, holidays: ["2026-11-26"], earlyCloses: [] };
const NOW = Date.parse("2026-12-01T18:00:00Z");

interface Trade {
  id: string;
  arm: string;
  symbol?: string;
  exit: string;
  booked: string;
  reason: string | null;
  entry: number;
  out: number;
  fees: number | null;
  settlement?: number;
  slip?: number;
  /** Left out: the gross less the costs. */
  net?: number | null;
  floor?: 1;
  minute?: number;
}
const TRADES: Trade[] = [
  {
    id: "a1",
    arm: "alpha",
    exit: "2026-11-23",
    booked: "2026-11-23T10:30:00-05:00",
    reason: "profit_target",
    entry: 150,
    out: -40,
    fees: 2.6,
    slip: 5,
    minute: 630,
  },
  {
    id: "a2",
    arm: "alpha",
    exit: "2026-11-23",
    booked: "2026-11-23T15:30:00-05:00",
    reason: "time",
    entry: 140,
    out: -260,
    fees: 2.6,
    slip: 5,
    minute: 930,
  },
  // Settled on the 24th, booked on the 25th.
  {
    id: "a3",
    arm: "alpha",
    exit: "2026-11-24",
    booked: "2026-11-25T00:00:30-05:00",
    reason: "settlement",
    entry: 160,
    out: 0,
    fees: 1.3,
    settlement: 5,
    slip: 2.5,
  },
  // Ended on the 27th with its close written just past midnight: it still counts on the 27th.
  {
    id: "b1",
    arm: "beta",
    symbol: "BRDX",
    exit: "2026-11-27",
    booked: "2026-11-28T00:00:10-05:00",
    reason: "time",
    entry: -400,
    out: 455.5,
    fees: 1.24,
    slip: 0.75,
    minute: 720,
  },
  {
    id: "b2",
    arm: "beta",
    symbol: "BRDX",
    exit: "2026-11-30",
    booked: "2026-11-30T09:45:00-05:00",
    reason: "roll",
    entry: -410,
    out: 200,
    fees: 1.24,
    slip: 0.75,
    minute: 585,
    floor: 1,
  },
  {
    id: "b3",
    arm: "beta",
    symbol: "BRDX",
    exit: "2026-11-30",
    booked: "2026-11-30T09:45:00-05:00",
    reason: null,
    entry: -10,
    out: 10,
    fees: 0,
    minute: 585,
  },
];

let tmp: string;
function config(name: string, trades: Trade[] | null): ConsoleConfig {
  const dir = path.join(tmp, name);
  fs.mkdirSync(dir, { recursive: true });
  if (trades !== null) {
    const db = new Database(path.join(dir, "paper_trades.db"));
    db.exec(SCHEMA);
    const put = db.prepare(
      `INSERT INTO automations_positions (position_id, arm, symbol, entry_session, expiration, quantity, entry_value, entry_json, status,
         exit_reason, exit_session, exit_minute, exit_time, exit_value, gross_pnl, fees, settlement, slippage, net_pnl, floor_settled)
       VALUES (?,?,?,?,?,1,?,?,'closed',?,?,?,?,?,?,?,?,?,?,?)`,
    );
    for (const t of trades) {
      const gross = t.entry + t.out;
      const [settlement, slip] = [t.settlement ?? 0, t.slip ?? 0];
      const net = t.net === undefined ? Math.round((gross - (t.fees ?? 0) - settlement - slip) * 100) / 100 : t.net;
      const legs = '{"legs":[{"name":"short_put","right":"P","side":-1,"strike":2400}]}';
      put.run(
        t.id,
        t.arm,
        t.symbol ?? "INDX",
        "2026-11-20",
        t.exit,
        t.entry,
        legs,
        t.reason,
        t.exit,
        t.minute ?? null,
        t.booked,
        t.out,
        gross,
        t.fees,
        settlement,
        slip,
        net,
        t.floor ?? null,
      );
    }
    db.close();
  }
  return { paths: { automationsDir: dir } } as unknown as ConsoleConfig;
}

let book: ConsoleConfig;
beforeAll(() => {
  tmp = fs.mkdtempSync(path.join(os.tmpdir(), "automations-closed-"));
  book = config("book", TRADES);
});
afterAll(() => {
  closePooledDbs();
  fs.rmSync(tmp, { recursive: true, force: true });
});

const read = (q: Partial<AutomationsClosedQuery> = {}, c: ConsoleConfig = book, cal = CAL): AutomationsClosed =>
  readAutomationsClosed(c, { range: { from: null, to: null }, automation: null, symbol: null, ending: null, at: null, ...q }, cal, NOW);
const cents = (v: number) => Math.round(v * 100);
const ids = (t: AutomationsClosed) => t.list.days.map((d) => d.rows.map((r) => r.positionId));

describe("the automations' closed trades", () => {
  it("adds up the same on every card, whatever narrows it", () => {
    const narrowed: Array<Partial<AutomationsClosedQuery>> = [
      {},
      { automation: "alpha" },
      { symbol: "BRDX" },
      { ending: "time" },
      { ending: "" },
      { range: { from: "2026-11-25", to: "2026-11-27" } },
    ];
    for (const q of narrowed) {
      const t = read({ ...q, show: 1000 });
      const m = t.money;
      const said = JSON.stringify(q);
      expect(m.trades, said).toBeGreaterThan(0);
      expect(cents(m.entry! + m.exit!), said).toBe(cents(m.gross!));
      expect(cents(m.gross! - m.fees! - m.settlement! - m.slippage!), said).toBe(cents(m.net));
      const parts = {
        sides: [t.won, t.lost],
        endings: [...t.endings, ...(t.otherEndings === null ? [] : [t.otherEndings])],
        days: t.days,
        list: t.list.days,
        rows: t.list.days.flatMap((d) => d.rows.map((r) => ({ trades: 1, net: r.net }))),
      };
      for (const [name, list] of Object.entries(parts)) {
        expect(
          list.reduce((n, x) => n + x.trades, 0),
          `${said} ${name}`,
        ).toBe(m.trades);
        expect(cents(list.reduce((n, x) => n + x.net, 0)), `${said} ${name}`).toBe(cents(m.net));
      }
      expect(t.list.trades).toBe(m.trades);
    }
  });

  it("counts a settled trade on the day it was booked and any other on the session it ended", () => {
    expect(ids(read({ show: 1000 }))).toEqual([["b2", "b3"], ["b1"], ["a3"], ["a2", "a1"]]);
    expect(read({ range: { from: "2026-11-24", to: "2026-11-24" } }).money.trades).toBe(0);
    expect(read({ range: { from: "2026-11-25", to: "2026-11-25" } }).money.trades).toBe(1);
    expect(closedOnOf({ exitReason: "settlement", exitSession: "2026-11-24", bookedOn: null })).toBe("2026-11-24");
    expect(closedOnOf({ exitReason: "time", exitSession: null, bookedOn: "2026-11-24" })).toBe("2026-11-24");
  });

  it("says when each closed, and nothing for a settled one", () => {
    const at = Object.fromEntries(read({ show: 1000 }).list.days.flatMap((d) => d.rows.map((r) => [r.positionId, r.closedAt])));
    expect(at).toMatchObject({ a1: "10:30", a2: "15:30", a3: null, b2: "09:45" });
  });

  it("lists whole days until there are enough, and reaches a trade asked for", () => {
    const one = read({ show: 1 });
    expect(ids(one)).toEqual([["b2", "b3"]]);
    expect([one.list.trades, one.money.trades]).toEqual([2, 6]);
    expect(ids(read({ show: 3 })).length).toBe(2);
    expect(ids(read({ show: 1, at: "a3" }))).toEqual([["b2", "b3"], ["b1"], ["a3"]]);
    expect(ids(read({ show: 1, at: "nobody" })).length).toBe(1);
  });

  it("offers every choice the dates hold, whatever is picked", () => {
    const t = read({ automation: "alpha", symbol: "INDX", ending: "time" });
    expect(t.options).toEqual({
      automations: ["alpha", "beta"],
      symbols: ["BRDX", "INDX"],
      endings: ["", "profit_target", "roll", "settlement", "time"],
    });
    expect(read({ range: { from: "2026-11-30", to: null } }).options.automations).toEqual(["beta"]);
  });

  it("names the best and the worst trade and day, and the net per trade", () => {
    const t = read();
    expect([t.best!.positionId, t.worst!.positionId]).toEqual(["a3", "b2"]);
    expect([t.bestDay!.day, t.worstDay!.day]).toEqual(["2026-11-25", "2026-11-30"]);
    expect(cents(t.perTrade!)).toBe(Math.round(cents(t.money.net) / 6));
  });

  it("gives the net without the trades at a floor, and none when there is no other", () => {
    const t = read();
    expect(t.modelled).toEqual({ floor_settled: 1 });
    expect(cents(t.netWithoutFloor!)).toBe(cents(t.money.net + 211.99));
    expect(read({ ending: "roll" }).netWithoutFloor).toBeNull();
  });

  it("holds a place for a trading day on which nothing closed, and none for a holiday or a weekend", () => {
    const t = read();
    expect(t.days.map((d) => [d.day.slice(8), d.trades])).toEqual([
      ["23", 2],
      ["24", 0],
      ["25", 1],
      ["27", 1],
      ["30", 2],
    ]);
    expect(t.tradingDays).toBe(5);
    const blind = read({}, book, { ...CAL, available: false });
    expect([blind.days.length, blind.tradingDays]).toEqual([4, null]);
  });

  it("keeps a settlement booked on a weekend, and then does not count trading days", () => {
    const c = config("weekend", [{ ...TRADES[2]!, exit: "2026-11-27", booked: "2026-11-28T10:00:00-05:00" }, TRADES[4]!]);
    const t = read({}, c);
    expect(t.days.map((d) => d.day)).toEqual(["2026-11-28", "2026-11-30"]);
    expect(t.tradingDays).toBeNull();
  });

  it("never adds a cost nobody recorded as a zero, and counts a trade with no net in nothing", () => {
    const c = config("gaps", [TRADES[0]!, { ...TRADES[1]!, fees: null, net: -125 }, { ...TRADES[3]!, net: null }]);
    const t = read({}, c);
    expect([t.money.trades, t.noNet, t.money.fees]).toEqual([2, 1, null]);
    expect(t.money.slippage).toBe(10);
  });

  it("folds the endings past six into one line, unless only one is left over", () => {
    const many = (n: number) => Array.from({ length: n }, (_, i): Trade => ({ ...TRADES[0]!, id: `m${i}`, reason: `r${i}` }));
    expect(read({}, config("seven", many(7)))).toMatchObject({ otherEndings: null, endings: { length: 7 } });
    const eight = read({}, config("eight", many(8)));
    expect([eight.endings.length, eight.otherEndings!.endings, eight.otherEndings!.trades]).toEqual([6, 2, 2]);
  });

  it("reads a machine with no ledger as one, and an empty one as nothing closed", () => {
    expect(read({}, config("none", null)).dbPresent).toBe(false);
    const t = read({}, config("empty", []));
    expect([t.dbPresent, t.money.trades, t.perTrade, t.best, t.bestDay]).toEqual([true, 0, null, null, null]);
  });
});

describe("one closed trade", () => {
  afterEach(() => setAutomationTradeCaller());

  it("takes only an id the ledger could hold", () => {
    expect(automationTradeId("calendar-7-30:2027-01-13")).toBe("calendar-7-30:2027-01-13");
    for (const bad of ["", "--db", "a b", "a;b", "x".repeat(121), null, 7]) expect(automationTradeId(bad), String(bad)).toBeNull();
  });

  it("says why when the module could not answer, and that a trade is not there", async () => {
    setAutomationTradeCaller(() => ({ ok: false, json: null, error: "not installed" }));
    expect(await readAutomationTrade("x")).toMatchObject({ ok: false, found: false, error: "not installed" });
    setAutomationTradeCaller(() => ({ ok: true, json: { ok: false, error: "arms: bad" }, error: null }));
    expect(await readAutomationTrade("x")).toMatchObject({ ok: false, error: "arms: bad" });
    setAutomationTradeCaller(() => ({ ok: true, json: { ok: true, found: false }, error: null }));
    expect(await readAutomationTrade("x")).toMatchObject({ ok: true, found: false, error: null });
  });

  it("does not keep a failure: the next press asks again", async () => {
    let asked = 0;
    const answers = [
      { ok: false, json: null, error: "timed out" },
      { ok: true, json: { ok: true, found: true, position_id: "x" }, error: null },
    ];
    setAutomationTradeCaller(() => answers[asked++]!);
    expect((await readAutomationTrade("x", 1)).ok).toBe(false);
    expect((await readAutomationTrade("x", 2)).found).toBe(true);
  });

  it("asks for each trade once, by its own id", async () => {
    const asked: string[] = [];
    setAutomationTradeCaller((id) => {
      asked.push(id);
      return { ok: true, json: { ok: true, found: true, position_id: id }, error: null };
    });
    expect((await readAutomationTrade("x", 1)).positionId).toBe("x");
    expect((await readAutomationTrade("y", 2)).positionId).toBe("y");
    await readAutomationTrade("x", 3);
    expect(asked).toEqual(["x", "y"]);
  });
});

/** The module's own read of trades it closed, and the ledger it wrote them in: a renamed key, or a day the two sides
 *  count differently, fails here. */
const REPO = path.resolve(__dirname, "..", "..", "..", "..");
const made = fs.mkdtempSync(path.join(os.tmpdir(), "automations-trade-"));
function moduleTrades(): Record<string, Record<string, unknown>> | null {
  const script = [
    "import json, os, sys, pathlib",
    "root, tmp = sys.argv[1], pathlib.Path(sys.argv[2])",
    "os.environ['CHERRYPICK_HOME'] = str(tmp / 'home')",
    "for p in ('core', 'automations/src', 'automations/tests'): sys.path.insert(0, os.path.join(root, 'packages', *p.split('/')))",
    "from test_closedread import PID, NEXT, close, copy, held",
    "from cherrypick.automations import closedread",
    "w = held(tmp)",
    "money = {'exit_value': 0.0, 'gross_pnl': 50.0, 'fees': 1.0, 'settlement': 0.0, 'slippage': 7.75}",
    "close(w, exit_reason='roll', **money)",
    "copy(w, 'b', rolled_from=PID, exit_reason='settlement', exit_minute=None, exit_time='2026-11-04T00:00:30-05:00')",
    "print(json.dumps({'db': w.conn.execute('PRAGMA database_list').fetchone()[2], 't': {i: closedread.read(w.conn, i) for i in (PID, 'b')}}))",
  ].join("\n");
  const out = spawnSync("python", ["-c", script, REPO, made], { encoding: "utf-8", timeout: 90_000 });
  if (out.status !== 0) return null;
  const { db, t } = JSON.parse(out.stdout.trim().split("\n").pop() ?? "{}") as { db: string; t: Record<string, Record<string, unknown>> };
  fs.copyFileSync(db, path.join(made, "paper_trades.db"));
  return t;
}
const theirs = moduleTrades();

describe.skipIf(theirs === null)("the reader reads what the module itself prints", () => {
  afterAll(() => {
    setAutomationTradeCaller();
    closePooledDbs();
    fs.rmSync(made, { recursive: true, force: true });
  });

  it("finds every field the page reads, and counts each trade on the same day", async () => {
    setAutomationTradeCaller((id) => ({ ok: true, json: theirs![id]!, error: null }));
    const t = read({ show: 1000 }, { paths: { automationsDir: made } } as unknown as ConsoleConfig);
    const rows = t.list.days.flatMap((d) => d.rows);
    expect(rows.length).toBe(2);
    for (const r of rows) {
      const d = await readAutomationTrade(r.positionId);
      const { error: _, ...got } = d;
      for (const [k, v] of Object.entries(got)) expect(v, k).not.toBeUndefined();
      expect(Object.keys(theirs![r.positionId]!).length).toBe(Object.keys(got).length);
      expect(d.path.points.at(-1)![3]).toBe(r.net);
      expect(d.chain.find((c) => c.positionId === r.positionId)!.closedOn).toBe(r.closedOn);
      expect(Object.keys(d.chain[0]!).sort()).toEqual(["closedOn", "from", "net", "positionId"]);
      expect(d.together).toBe(t.money.net);
    }
  });
});
