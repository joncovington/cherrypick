import { describe, it, expect, afterEach } from "vitest";
import fs from "node:fs";
import os from "node:os";
import path from "node:path";
import Database from "better-sqlite3";
import { loadConfig } from "../src/config.js";
import { closePooledDbs } from "../src/readers/db.js";
import { readMeicSummary } from "../src/readers/meic.js";
import { readMeicLive } from "../src/readers/meicLive.js";
import { meicOpenMark } from "../src/readers/meicMark.js";

/**
 * #1800: the today tab marks what it holds as the Live page marks MEIC's live book: each held condor's
 * entry credit plus its cost to close at the stream cache's mids, less its fees to date. Only while the
 * window reaches today's session; a condor it cannot mark makes the sum n/r and is counted.
 */

const SCHEMA = fs.readFileSync(path.join(__dirname, "fixtures", "meic-ledger-schema.sql"), "utf-8");
const ALL = { symbol: null, profile: null, era: "ALL" };
const DAY = "2026-10-15";
// 12:00 ET on DAY.
const NOON = new Date("2026-10-15T16:00:00Z");
const AT = NOON.getTime() / 1000;

/** One SPX condor held on `day`: short 6600/6700, long 6590/6710, 1.00 credit, $3 of entry fees. */
function condor(db: Database.Database, id: number, over: Record<string, unknown> = {}): void {
  const row: Record<string, unknown> = {
    id,
    ic_order_id: `c${id}`,
    trade_date: DAY,
    arm: "bp-25k",
    symbol: "SPX",
    status: "open",
    pnl: null,
    fees: 3,
    net_credit: 1.0,
    put_credit: 0.5,
    call_credit: 0.5,
    quantity: 1,
    dollar_multiplier: 100,
    wing_width: 10,
    entry_time: `${DAY}T11:00:00`,
    put_symbol: ".SPXW261015P6600",
    long_put_symbol: ".SPXW261015P6590",
    call_symbol: ".SPXW261015C6700",
    long_call_symbol: ".SPXW261015C6710",
    created_at: `${DAY}T11:00:00`,
    updated_at: `${DAY}T11:00:00`,
    ...over,
  };
  const names = Object.keys(row);
  db.prepare(`INSERT INTO ic_trades (${names.join(", ")}) VALUES (${names.map(() => "?").join(", ")})`).run(...names.map((n) => row[n]));
}

function home(file: "paper_trades.db" | "meic_trades.db" = "paper_trades.db") {
  const dir = fs.mkdtempSync(path.join(os.tmpdir(), "console-meic-mark-"));
  const db = new Database(path.join(dir, file));
  db.exec(SCHEMA);
  const cache = path.join(dir, "stream_cache.db");
  const c = new Database(cache);
  c.exec("CREATE TABLE stream_quotes (symbol TEXT, bid REAL, ask REAL, mid REAL, updated_at REAL)");
  const q = c.prepare("INSERT INTO stream_quotes VALUES (?, ?, ?, NULL, ?)");
  // Close cost 0.40 + 0.30 - 0.10 - 0.05 = 0.55: exit cash -$55 a condor.
  q.run(".SPXW261015P6600", 0.38, 0.42, AT - 20);
  q.run(".SPXW261015P6590", 0.09, 0.11, AT - 10);
  q.run(".SPXW261015C6700", 0.29, 0.31, AT - 5);
  q.run(".SPXW261015C6710", 0.04, 0.06, AT - 5);
  c.close();
  const base = loadConfig();
  const config = { ...base, paths: { ...base.paths, meicDir: dir, streamCacheDb: cache, cherrypick: dir } };
  return { db, config };
}

afterEach(() => closePooledDbs());

describe("the today tab's open mark", () => {
  it("marks each held condor at the cache's mids, less its fees to date, as of the oldest quote", () => {
    const { db, config } = home();
    condor(db, 1);
    condor(db, 2);
    const s = readMeicSummary(config, "paper", ALL, "day", DAY, NOON);
    expect(s.hero.openTrades).toBe(2);
    // Each: +$100 credit − $55 to close − $3 fees = +$42.
    expect(s.hero.openMark).toMatchObject({ value: 84, unmarked: 0, at: new Date((AT - 20) * 1000).toISOString() });
    db.close();
  });

  it("is n/r while one held condor cannot be marked, and counts it", () => {
    const { db, config } = home();
    condor(db, 1);
    condor(db, 2, { status: "partial", put_stop_cost: 0.9, call_symbol: ".SPXW261015C6750" }); // the side still held has no quote
    condor(db, 3, { long_call_symbol: ".SPXW261015C6720" }); // a leg the cache has no quote for
    condor(db, 4, { fees: null }); // no fees recorded
    const s = readMeicSummary(config, "paper", ALL, "day", DAY, NOON);
    expect(s.hero.openMark).toMatchObject({ value: null, unmarked: 3 });
    db.close();
  });

  it("marks a condor with one side stopped at what the stop paid and the held side's mids, and says what the net has of it", () => {
    const { db, config } = home();
    condor(db, 1);
    // The put side paid 0.90 against its 0.50 credit: -$40 gross, booked with the $5 of fees to date. Its legs need no quote.
    condor(db, 2, {
      status: "partial",
      put_stop_cost: 0.9,
      pnl: -40,
      fees: 5,
      put_symbol: ".SPXW261015P6000",
      long_put_symbol: ".SPXW261015P5990",
    });
    const s = readMeicSummary(config, "paper", ALL, "day", DAY, NOON);
    // +$42, and +$100 credit − $90 paid − $25 for the call side − $5 fees = −$20.
    expect(s.hero.openMark).toMatchObject({ value: 22, unmarked: 0, booked: -45 });
    // The closed net has that same −$45, so the two add to it once: −45 + 22 − (−45) = 22.
    expect(s.hero.net).toBe(-45);
    db.close();
  });

  it("no longer counts a condor whose sides stopped at different times as held", () => {
    const { db, config } = home();
    condor(db, 1);
    condor(db, 2, { status: "partial", put_stop_cost: 0.9, call_stop_cost: 0.8, pnl: -70, fees: 7 });
    const s = readMeicSummary(config, "paper", ALL, "day", DAY, NOON);
    expect(s.hero.openTrades).toBe(1);
    expect(s.hero.openMark).toMatchObject({ value: 42, unmarked: 0, booked: 0 });
    db.close();
  });

  it("leaves a condor unmarked when one of its quotes is older than two minutes", () => {
    const { db, config } = home();
    condor(db, 1);
    condor(db, 2, { long_call_symbol: ".SPXW261015C6720" });
    const c = new Database(config.paths.streamCacheDb);
    c.prepare("INSERT INTO stream_quotes VALUES ('.SPXW261015C6720', 0.02, 0.04, NULL, ?)").run(AT - 200);
    c.close();
    const s = readMeicSummary(config, "paper", ALL, "day", DAY, NOON);
    expect(s.hero.openMark).toMatchObject({ value: null, unmarked: 1 });
    db.close();
  });

  it("is not marked on a window that ends before today, and a past session's row left open is unmarked", () => {
    const { db, config } = home();
    condor(db, 1, { trade_date: "2026-10-14" });
    const past = readMeicSummary(config, "paper", ALL, "day", "2026-10-14", NOON);
    expect(past.hero.openTrades).toBe(1);
    expect(past.hero.openMark).toBeNull();
    condor(db, 2);
    const week = readMeicSummary(config, "paper", ALL, "week", DAY, NOON);
    expect(week.hero.openMark).toMatchObject({ value: null, unmarked: 1 });
    db.close();
  });

  it("marks on the all-time window, and counts a partly filled condor as held but unmarked", () => {
    const { db, config } = home();
    condor(db, 1);
    expect(readMeicSummary(config, "paper", ALL, "all", null, NOON).hero.openMark).toMatchObject({ value: 42, unmarked: 0 });
    condor(db, 2, { status: "partial_entry" });
    const s = readMeicSummary(config, "paper", ALL, "all", null, NOON);
    expect(s.hero.openTrades).toBe(2);
    expect(s.hero.openMark).toMatchObject({ value: null, unmarked: 1 });
    db.close();
  });

  it("is nothing with nothing held", () => {
    const { db, config } = home();
    const s = readMeicSummary(config, "paper", ALL, "day", DAY, NOON);
    expect(s.hero.openMark).toBeNull();
    db.close();
  });

  it("moves with the quotes, not with the ledger: a later read is marked afresh", () => {
    const { db, config } = home();
    condor(db, 1);
    expect(readMeicSummary(config, "paper", ALL, "day", DAY, NOON).hero.openMark?.value).toBe(42);
    const c = new Database(config.paths.streamCacheDb);
    c.prepare("UPDATE stream_quotes SET bid = 0.48, ask = 0.52 WHERE symbol = '.SPXW261015P6600'").run();
    c.close();
    // Short put 0.50 now: 0.65 to close, +$100 − $65 − $3.
    expect(readMeicSummary(config, "paper", ALL, "day", DAY, NOON).hero.openMark?.value).toBe(32);
    db.close();
  });

  it("reads live the same as the Live page's MEIC mark, on the ledger's own streamer symbols", () => {
    const { db, config } = home("meic_trades.db");
    condor(db, 1, { arm: "live" });
    condor(db, 2, { arm: "live" });
    condor(db, 3, { arm: "live", status: "partial", call_stop_cost: 1.1, pnl: -60, fees: 5 });
    db.close();
    const s = readMeicSummary(config, "live", ALL, "day", DAY, NOON);
    const live = readMeicLive(config, NOON);
    expect(live.open.every((r) => r.mark !== null)).toBe(true);
    expect(s.hero.openMark?.value).toBe(meicOpenMark(live.open).value);
    // Two at +$42, and +$100 − $110 paid − $30 for the put side − $5 = −$45.
    expect(s.hero.openMark?.value).toBe(39);
  });
});
