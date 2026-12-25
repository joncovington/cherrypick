import { describe, expect, it } from "vitest";
import fs from "node:fs";
import os from "node:os";
import path from "node:path";
import Database from "better-sqlite3";
import type { ConsoleConfig } from "../src/config.js";
import { DEFAULT_SPEED, groupSymbols, readTape, requestedSymbols, tapeSpeed, tradeRow } from "../src/readers/tape.js";

/**
 * The footer's tape. The list is what the streamer is asked for now, never what its cache still holds;
 * a change is drawn only for a recent trade, by the trade's own time; and a speed out of bounds is the
 * default, not the nearest bound. Stock symbols here are invented.
 */

const NOW = new Date("2026-12-24T16:00:00Z");
const S = NOW.getTime() / 1000;

function home(files: Record<string, unknown>): string {
  const h = fs.mkdtempSync(path.join(os.tmpdir(), "console-tape-"));
  for (const [name, body] of Object.entries(files)) {
    const p = path.join(h, name);
    fs.mkdirSync(path.dirname(p), { recursive: true });
    fs.writeFileSync(p, typeof body === "string" ? body : JSON.stringify(body));
  }
  return h;
}

type Trade = [symbol: string, last: number, change: number | null, updatedAt: number, eventAt: number | null];

function config(h: string, trades: Trade[] = [], quotes: [string, number, number][] = []): ConsoleConfig {
  const cache = path.join(h, "stream_cache.db");
  const db = new Database(cache);
  db.exec(`CREATE TABLE stream_quotes (symbol TEXT PRIMARY KEY, bid REAL, ask REAL, mid REAL, updated_at REAL);
    CREATE TABLE stream_trades (symbol TEXT PRIMARY KEY, last REAL, change REAL, updated_at REAL, event_at REAL);`);
  for (const t of trades) db.prepare("INSERT INTO stream_trades VALUES (?,?,?,?,?)").run(...t);
  for (const [s, b, a] of quotes) db.prepare("INSERT INTO stream_quotes VALUES (?,?,?,?,?)").run(s, b, a, (a + b) / 2, S);
  db.close();
  return { port: 0, paths: { cherrypick: h, streamCacheDb: cache } } as unknown as ConsoleConfig;
}

const REQ = "state/stream_requests";

describe("the tape's symbols", () => {
  it("are the request files' symbols and legs, options and other folders left out", () => {
    const h = home({
      [`${REQ}/one.json`]: { symbols: ["spx", "SPY "], legs: [".SPY270115C700", "ZZTOP", "/YMH27:XCBT"] },
      [`${REQ}/two.json`]: { symbols: ["SPY"], legs: null },
      [`${REQ}/broken.json`]: "{",
      [`${REQ}/old.json.retired-2026-12-06`]: { symbols: ["OLD"] },
      [`${REQ}/margin/three.json`]: { symbols: ["OTHER"] },
    });
    expect(requestedSymbols(h)).toEqual(["/YMH27:XCBT", "SPX", "SPY", "ZZTOP"]);
  });

  it("are none where nothing asks", () => {
    expect(requestedSymbols(home({}))).toEqual([]);
  });

  it("fall into groups in display order, without the fixed futures", () => {
    const groups = groupSymbols(
      ["/ESH27:XCME", "/ZNH27:XCBT", "/VXG27:XCBF", "/VXF27:XCBF", "/YMH27:XCBT", "ZZTOP", "XLK", "SPY", "VIX", "VIX1D", "SPX"].sort(),
    );
    expect(groups.map((g) => [g.name, g.symbols])).toEqual([
      ["Futures", ["/YMH27:XCBT", "/ZNH27:XCBT", "/VXF27:XCBF", "/VXG27:XCBF"]],
      ["Indexes", ["SPX"]],
      ["Volatility", ["VIX1D", "VIX"]],
      ["ETFs", ["SPY"]],
      ["Sectors", ["XLK"]],
      ["Stocks", ["ZZTOP"]],
    ]);
  });
});

describe("a trade's change", () => {
  it("is against the prior close, for a recent trade", () => {
    expect(tradeRow({ last: 101, change: 1, event_at: S - 60 }, S)).toEqual({ price: 101, change: 1, changePct: 1, fresh: true });
    expect(tradeRow({ last: 100, change: 0, event_at: S - 60 }, S)?.changePct).toBe(0);
  });

  it("is absent once the trade is old, however lately its row was written", () => {
    // What an index's row holds after the overnight reset: a change of 0 that is not an unchanged market.
    const reset = { last: 7430.93, change: 0, updated_at: S - 5, event_at: S - 36_000 };
    expect(tradeRow(reset, S)).toEqual({ price: 7430.93, change: null, changePct: null, fresh: false });
    expect(tradeRow({ last: 50, change: 1, updated_at: S, event_at: null }, S)?.fresh).toBe(false);
  });

  it("is absent without a prior close to measure from", () => {
    expect(tradeRow({ last: 5, change: 5, event_at: S }, S)?.changePct).toBeNull();
    expect(tradeRow({ last: 5, change: null, event_at: S }, S)?.changePct).toBeNull();
  });
});

describe("readTape", () => {
  it("prices the requested symbols, names two months apart and leaves out what has no price", () => {
    const h = home({
      [`${REQ}/a.json`]: { symbols: ["SPX", "SPY", "TLT", "NOROW"], legs: ["/VXF27:XCBF", "/VXG27:XCBF", "/YMH27:XCBT", "/ESH27:XCME"] },
      "state/futures_contracts.json": {
        contracts: { YM: [{ symbol: "/YMH7", streamer_symbol: "/YMH27:XCBT", expiration: "2027-03-19" }] },
      },
    });
    const t = readTape(
      config(
        h,
        [
          ["SPX", 7430, 0, S - 5, S - 36_000],
          ["SPY", 742, 7, S, S - 1],
          ["STALE", 9, 1, S, S],
          ["/VXF27:XCBF", 18.5, -0.5, S, S],
          ["/VXG27:XCBF", 19.5, 0.5, S, S],
          ["/YMH27:XCBT", 50_500, 500, S, S],
          ["/ESH27:XCME", 7490, -4, S, S],
        ],
        [["TLT", 79, 81]],
      ),
      NOW,
    );
    const by = Object.fromEntries(t.groups.flatMap((g) => g.entries.map((e) => [e.label, e])));
    expect(Object.keys(by)).toEqual(["/YM", "/VX Jan", "/VX Feb", "SPX", "SPY", "TLT"]);
    expect(by["/YM"]).toMatchObject({ product: "YM", contract: "/YMH7", expiration: "2027-03-19", changePct: 1 });
    expect(by["SPX"]).toMatchObject({ price: 7430, changePct: null, fresh: false });
    expect(by["TLT"]).toMatchObject({ price: 80, change: null, fresh: false });
    expect(t.groups.map((g) => g.name)).toEqual(["Futures", "Indexes", "ETFs"]);
  });

  it("is empty and not degraded with no cache, and says so when the cache cannot be read", () => {
    const h = home({ [`${REQ}/a.json`]: { symbols: ["SPY"] }, "bad.db": "not a database" });
    const at = (f: string) => ({ port: 0, paths: { cherrypick: h, streamCacheDb: path.join(h, f) } }) as unknown as ConsoleConfig;
    expect(readTape(at("none.db"), NOW)).toEqual({ speedPxPerSecond: DEFAULT_SPEED, groups: [] });
    expect(readTape(at("bad.db"), NOW).degraded?.reason).toBeTruthy();
  });

  it("reads the speed on every call", () => {
    const h = home({ "config/console.json": { tape: { speed_px_per_second: 120 } } });
    const c = config(h);
    expect(readTape(c, NOW).speedPxPerSecond).toBe(120);
    fs.writeFileSync(path.join(h, "config", "console.json"), JSON.stringify({ tape: { speed_px_per_second: 40 } }));
    expect(readTape(c, NOW).speedPxPerSecond).toBe(40);
    fs.writeFileSync(path.join(h, "config", "console.json"), "{");
    expect(readTape(c, NOW).speedPxPerSecond).toBe(DEFAULT_SPEED);
  });
});

describe("tapeSpeed", () => {
  it("takes a number within its bounds and falls back on anything else", () => {
    const speed = (v: unknown) => tapeSpeed({ tape: { speed_px_per_second: v } });
    expect([10, 65, 300].map(speed)).toEqual([10, 65, 300]);
    expect([9, 301, 0, -65, "80", null, undefined, Number.NaN].map(speed)).toEqual(Array(8).fill(DEFAULT_SPEED));
    expect([tapeSpeed({}), tapeSpeed(null), tapeSpeed({ tape: 80 })]).toEqual(Array(3).fill(DEFAULT_SPEED));
  });
});
