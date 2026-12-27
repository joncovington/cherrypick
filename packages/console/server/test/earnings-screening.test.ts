import { afterEach, beforeEach, describe, expect, it } from "vitest";
import { spawnSync } from "node:child_process";
import fs from "node:fs";
import path from "node:path";
import Database from "better-sqlite3";
import type { ConsoleConfig } from "../src/config.js";
import { closePooledDbs } from "../src/readers/db.js";
import { isFirstCheck, readEarningsScreening } from "../src/readers/earningsScreening.js";
import { CAL, NOW, at, madeUpEarnings } from "./fixtures/earningsLedger.js";

/** Earnings' screening tab over a made-up morning scan and log: 10:42 on Thursday 2027-01-21. */
let config: ConsoleConfig;
let done: () => void;
let db: Database.Database;
const D = "2027-01-21";
const W = "2027-01-20";
beforeEach(() => {
  ({ config, done } = madeUpEarnings());
  db = new Database(path.join(config.paths.earningsDir, "paper_trades.db"));
  db.exec("DELETE FROM scan_log; DELETE FROM entry_reviews");
});
afterEach(() => {
  if (db.open) db.close();
  done();
});
const read = (q: { day?: string; era?: string } = {}, now = NOW, cal = CAL) => {
  closePooledDbs();
  return readEarningsScreening(config, { day: q.day ?? null, era: q.era ?? null }, cal, now);
};
const settings = (over: object) => {
  const file = path.join(config.paths.cherrypick, "config", "earnings.json");
  fs.writeFileSync(file, JSON.stringify({ ...JSON.parse(fs.readFileSync(file, "utf-8")), ...over }));
};

type Miss = [criterion: string, kind: string, measured: number | null, needs: number];
type Name = [symbol: string, date: string, tier: string | null, misses?: Miss[] | null, timing?: string];
const watch = (names: Name[], pass: { from?: number; to?: number | null; done?: number } = {}) =>
  fs.writeFileSync(
    path.join(config.paths.earningsDir, "symbol_watch.json"),
    JSON.stringify({
      pass_started_at: pass.from ?? at(D, "11:30"),
      pass_completed_at: pass.to === undefined ? at(D, "11:41") : pass.to,
      total: names.length,
      done: pass.done ?? names.length,
      symbols: Object.fromEntries(
        names.map(([symbol, date, tier, misses, timing]) => [
          symbol,
          {
            symbol,
            earnings_date: date,
            earnings_timing: timing ?? "After market close",
            expected_move_pct: 0.073,
            iv_rv_ratio: 1.42,
            winrate: 0.67,
            tier,
            tier_reasons: ["the module's words"],
            ...(misses === null
              ? {}
              : { tier_misses: (misses ?? []).map(([criterion, kind, measured, needs]) => ({ criterion, kind, measured, needs })) }),
          },
        ]),
      ),
    }),
  );
const IV: Miss = ["iv_rv_ratio", "may_clear", 0.91, 1.25];

describe("the names reporting soon", () => {
  it("keeps what may still clear apart from a near miss and from a missing reading", () => {
    watch([
      ["PASS", D, "recommended"],
      ["NEAR", D, "near_miss", [["winrate", "near", 0.46, 0.5]]],
      ["MAYB", D, "near_miss", [["combined_open_interest", "may_clear", 90, 100], IV]],
      ["MIXD", D, "near_miss", [["winrate", "near", 0.46, 0.5], IV]],
      ["PART", D, "near_miss", [["avg_volume", "missing", null, 1_500_000], IV]],
      ["GONE", D, "near_miss", [["avg_volume", "missing", null, 1_500_000]]],
      ["FAIL", D, "fail", [IV, ["avg_volume", "fail", 6e5, 1.5e6]]],
      ["NOCH", D, null],
    ]);
    const x = read();
    expect(x.names.map((n) => [n.symbol, n.state])).toEqual([
      ["PASS", "passes"],
      ["MIXD", "near"],
      ["NEAR", "near"],
      ["MAYB", "clears"],
      ["FAIL", "fails"],
      ["GONE", "unchecked"],
      ["NOCH", "unchecked"],
      ["PART", "unchecked"],
    ]);
    expect(x.counts).toEqual({ passes: 1, near: 2, clears: 1, fails: 1, unchecked: 3 });
    // What matters most comes first: a fail before what may clear, that before a near miss.
    expect(x.names.map((n) => n.misses[0]?.criterion ?? null)).toEqual([
      null,
      "iv_rv_ratio",
      "winrate",
      "iv_rv_ratio",
      "avg_volume",
      "avg_volume",
      null,
      "iv_rv_ratio",
    ]);
    expect(x.names[0]).toMatchObject({ expectedPct: 7.3, ivRv: 1.42, insidePct: 67, when: "after" });
  });

  it("puts the furthest from its limit first among equals, and keeps the module's words for an old reading", () => {
    watch([
      [
        "TWO",
        D,
        "near_miss",
        [
          ["winrate", "near", 0.49, 0.5],
          ["price", "near", 6, 10],
        ],
      ],
      ["OLD", D, "near_miss", null],
    ]);
    const by = new Map(read().names.map((n) => [n.symbol, n]));
    expect(by.get("TWO")!.misses[0]!.criterion).toBe("price");
    expect(by.get("OLD")).toMatchObject({ state: "near", misses: [], note: "the module's words" });
  });

  it("puts what may still clear before a near miss that is further off", () => {
    watch([
      [
        "MIX",
        D,
        "near_miss",
        [
          ["price", "near", 5, 10],
          ["iv_rv_ratio", "may_clear", 1.2, 1.25],
        ],
      ],
    ]);
    expect(read().names[0]!.misses.map((m) => m.criterion)).toEqual(["iv_rv_ratio", "price"]);
  });

  it("drops a name that reported before today's open", () => {
    watch([
      ["GONE", D, "recommended", [], "Before market open"],
      ["LATE", D, "recommended"],
      ["NEXT", "2027-01-22", "recommended", [], "Before market open"],
    ]);
    expect(read().names.map((n) => n.symbol)).toEqual(["LATE", "NEXT"]);
  });

  it("starts the days at today when the last scan was yesterday's", () => {
    watch([], { from: at(W, "11:30"), to: at(W, "11:41") });
    const days = read({}, Date.parse(`${D}T11:00:00Z`)).days.map((d) => d.day);
    expect([days.length, days[0]]).toEqual([10, D]);
  });

  it("counts each on a session of the scan's window, and drops one that has reported", () => {
    watch([
      ["PAST", W, "recommended"],
      ["SOON", "2027-01-22", "fail"],
      ["SAT", "2027-01-23", "recommended"],
      ["FAR", "2027-02-09", "recommended"],
    ]);
    const x = read();
    expect(x.names.map((n) => n.symbol)).toEqual(["SOON", "SAT", "FAR"]);
    expect([x.days.length, x.days[0]!.day, x.days.at(-1)!.day]).toEqual([11, D, "2027-02-04"]);
    expect(x.days.filter((d) => d.names > 0).map((d) => [d.day, d.names])).toEqual([
      ["2027-01-22", 1],
      ["2027-01-25", 1],
      ["2027-02-04", 1],
    ]);
    expect(x.days.reduce((n, d) => n + d.names, 0)).toBe(x.names.length);
    settings({ symbol_watch: { days: 3 } });
    expect(read().days.map((d) => d.day)).toEqual([D, "2027-01-22", "2027-01-25", "2027-01-26"]);
    expect(read({}, NOW, { ...CAL, available: false }).days).toEqual([]);
  });

  it("says whether this morning's scan ran", () => {
    const state = (pass: Parameters<typeof watch>[1], now = NOW) => {
      watch([], pass);
      return read({}, now).scan.state;
    };
    expect(state({})).toBe("done");
    expect(state({ to: null })).toBe("running");
    // Yesterday's pass: fine before 6:30, late once it is past, and late whenever it never finished.
    const old = { from: at(W, "11:30"), to: at(W, "11:41") };
    expect(state(old, Date.parse(`${D}T11:00:00Z`))).toBe("done");
    expect(state(old)).toBe("late");
    expect(state({ ...old, to: null }, Date.parse(`${D}T11:00:00Z`))).toBe("late");
    expect(state(old, Date.parse("2027-01-23T15:00:00Z"))).toBe("done");
    settings({ symbol_watch: { at: "11:00" } });
    expect(state(old)).toBe("done");
    fs.rmSync(path.join(config.paths.earningsDir, "symbol_watch.json"));
    expect(read().scan).toMatchObject({ state: "none", at: null });
  });

  it("names the morning limits the entry scan is set to skip", () => {
    expect([read().notAtEntry, read().entryAt]).toEqual([[], "15:35"]);
    settings({ symbol_screen: { avg_volume: "pass", winrate: "off", iv_rv_ratio: "off" }, entry_scan_at: "15:40" });
    expect([read().notAtEntry, read().entryAt]).toEqual([["iv_rv_ratio", "winrate"], "15:40"]);
    settings({ entry_scan_at: undefined, entry_window_start: "15:30" });
    expect(read().entryAt).toBe("15:30");
  });
});

const log = (
  day: string,
  symbol: string,
  strategy: string,
  stage: string,
  outcome: string,
  reason: string | null = null,
  arm = `strat_test:${strategy}`,
) =>
  db
    .prepare("INSERT INTO scan_log (scan_date, symbol, strategy, stage, outcome, reason, arm) VALUES (?, ?, ?, ?, ?, ?, ?)")
    .run(day, symbol, strategy, stage, outcome, reason, arm);
const review = (
  day: string,
  symbol: string,
  timing: string | null = "After market close",
  assumed = 0,
  reason = "x (2 strategies evaluated)",
) =>
  db
    .prepare(
      "INSERT INTO entry_reviews (scan_date, symbol, timing, timing_assumed, expected_move_pct, iv_rv_ratio, winrate, reason, arm) VALUES (?, ?, ?, ?, 0.062, 1.38, 0.67, ?, 'strat_test')",
    )
    .run(day, symbol, timing, assumed, reason);

function night() {
  review(W, "HALX");
  log(W, "HALX", "iron_fly", "screen", "accepted");
  log(W, "HALX", "iron_fly", "execution", "opened");
  log(W, "HALX", "iron_condor", "screen", "accepted");
  log(W, "HALX", "iron_condor", "execution", "dropped", "risk_cap_exceeded");
  log(W, "HALX", "iron_condor", "execution", "opened", null, "filtered:iron_condor");
  review(W, "THIN", "Before market open");
  log(W, "THIN", "iron_fly", "screen", "accepted");
  log(W, "THIN", "iron_fly", "execution", "dropped", "not_tradable: thin; spread 9%");
  log(W, "THIN", "iron_condor", "screen", "rejected", "price_below_minimum");
  for (const s of ["VOLA", "VOLB"]) {
    review(W, s, "After market close", 1);
    for (const st of ["iron_fly", "iron_condor"]) log(W, s, st, "screen", "rejected", "avg_volume_below_minimum");
  }
  review(W, "WIDE", null);
  log(W, "WIDE", "iron_fly", "screen", "rejected", "price_below_minimum; bid_ask_spread_too_wide");
  log(W, "WIDE", "iron_condor", "screen", "rejected", "bid_ask_spread_too_wide");
}

describe("one session's reviews", () => {
  it("lists what opened, with why the rest of that name did not", () => {
    night();
    const r = read().review!;
    expect([r.day, r.names, r.assumed]).toEqual([W, 5, 2]);
    expect(r.opened).toEqual([
      expect.objectContaining({
        symbol: "HALX",
        date: W,
        when: "after",
        opened: ["iron_fly"],
        others: "risk_cap_exceeded",
        expectedPct: 6.2,
        insidePct: 67,
      }),
    ]);
  });

  it("puts every other name under one reason", () => {
    night();
    const r = read().review!;
    expect(r.groups.map((g) => [g.kind, g.reason, g.names.map((n) => [n.symbol, n.date])])).toEqual([
      [
        "first",
        "avg_volume_below_minimum",
        [
          ["VOLA", W],
          ["VOLB", W],
        ],
      ],
      ["screen", "bid_ask_spread_too_wide", [["WIDE", null]]],
      ["passed", "not_tradable", [["THIN", D]]],
    ]);
    expect(r.opened.length + r.groups.reduce((n, g) => n + g.names.length, 0)).toBe(r.names);
  });

  it("takes a repeated scan's last row, and a review's own words where the log has none", () => {
    review(W, "TWCE");
    log(W, "TWCE", "iron_fly", "screen", "rejected", "price_below_minimum");
    log(W, "TWCE", "iron_fly", "screen", "accepted");
    log(W, "TWCE", "iron_fly", "execution", "opened");
    review(W, "BARE", "After market close", 0, "no_listed_options (4 strategies evaluated)");
    const r = read().review!;
    expect(r.opened.map((o) => [o.symbol, o.others])).toEqual([["TWCE", null]]);
    expect(r.groups).toMatchObject([{ kind: "first", reason: "no_listed_options" }]);
  });

  it("reads the one shared arm too, where the strategies are kept together", () => {
    review(W, "ONE");
    log(W, "ONE", "iron_fly", "execution", "opened", null, "strat_test");
    expect(read().review!.opened.map((o) => o.opened)).toEqual([["iron_fly"]]);
  });

  it("reads the later of two scans, and calls a mix of checks a screen failure", () => {
    review(W, "AGIN");
    log(W, "AGIN", "iron_fly", "screen", "rejected", "price_below_minimum");
    log(W, "AGIN", "iron_fly", "screen", "rejected", "avg_volume_below_minimum");
    review(W, "BOTH");
    log(W, "BOTH", "iron_fly", "screen", "rejected", "winrate_below_minimum; price_below_minimum");
    expect(read().review!.groups.map((g) => [g.kind, g.reason, g.names[0]!.symbol])).toEqual([
      ["first", "avg_volume_below_minimum", "AGIN"],
      ["screen", "winrate_below_minimum", "BOTH"],
    ]);
  });

  it("looks past an empty night for the last day with names", () => {
    review("2027-01-14", "EARL");
    for (const d of ["2027-01-15", "2027-01-19"]) log(d, "-", "-", "session", "no_candidates", "no earnings candidates");
    expect(read().review).toMatchObject({ day: "2027-01-19", prev: "2027-01-15", lastWithNames: "2027-01-14" });
  });

  it("steps through the era's scanned sessions, an empty one included", () => {
    night();
    review("2027-01-15", "EARL");
    log("2027-01-19", "-", "-", "session", "no_candidates", "no earnings candidates on the calendar for this session");
    review("2026-09-08", "OLDE");
    const r = read({ day: "2027-01-19" }).review!;
    expect(r).toMatchObject({ day: "2027-01-19", prev: "2027-01-15", next: W, names: 0, lastWithNames: "2027-01-15" });
    expect(r.empty).toMatch(/^no earnings/);
    expect(read().review).toMatchObject({ next: null, empty: null, lastWithNames: null });
    // A day never scanned gives way to the one before it.
    expect(read({ day: "2027-01-18" }).review!.day).toBe("2027-01-15");
    expect(read({ day: "2026-09-08" }).review).toMatchObject({ day: "2027-01-15", prev: null });
    expect(read({ day: "2026-09-08", era: "ALL" }).review!.day).toBe("2026-09-08");
  });

  it("is null where nothing was scanned", () => {
    expect(read().review).toBeNull();
  });
});

describe("the console's copy of what is checked first", () => {
  const PACKAGES = path.resolve(__dirname, "..", "..", "..");
  const out = spawnSync(
    "python",
    [
      "-c",
      "import json; from cherrypick.earnings import scanner as s, screen_metrics as m, paper_loop as p; print(json.dumps({'first': {r: m.is_first_check(r) for r in [*s._REJECT_REASON_MAP, *s.UNMEASURABLE_REJECT_REASONS]}, 'scan': p._forward_scan_settings({}), 'entry': p.ENTRY_SCAN_AT}))",
    ],
    {
      encoding: "utf-8",
      timeout: 60_000,
      env: { ...process.env, PYTHONPATH: [path.join(PACKAGES, "core"), path.join(PACKAGES, "earnings", "src")].join(path.delimiter) },
    },
  );
  const module =
    out.status === 0
      ? (JSON.parse(out.stdout) as { first: Record<string, boolean>; scan: [boolean, number, number]; entry: string })
      : null;
  it.skipIf(module === null)("matches the module for every reason it can give, and its scan's defaults", () => {
    expect(Object.fromEntries(Object.keys(module!.first).map((r) => [r, isFirstCheck(r)]))).toEqual(module!.first);
    expect(module!.scan).toEqual([true, 6 * 60 + 30, read().scan.reach]);
    expect(module!.entry).toBe(read().entryAt);
  });
});
