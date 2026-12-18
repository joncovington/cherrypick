import { describe, it, expect, afterEach } from "vitest";
import path from "node:path";
import fs from "node:fs";
import os from "node:os";
import { readPnlCalendar, readPnlExcursion, readPnlTrace, readPnlTrades } from "../src/readers/pnlCalendar.js";
import { setTraceCaller } from "../src/services/traceBridge.js";
import { setExcursionCaller } from "../src/services/excursionBridge.js";
import { MODULE_ERA } from "../src/readers/performance.js";
import { setMetricsCaller, setTradesCaller, resetMetricsCache } from "../src/services/metricsBridge.js";
import type { ConsoleConfig } from "../src/config.js";

/** Compare's calendar reads every module's per-session nets (core.metrics) over the suite window. */

function fakeConfig(dataEpochDate: string | null): ConsoleConfig {
  const home = fs.mkdtempSync(path.join(os.tmpdir(), "console-calendar-test-"));
  const orchestratorConfig = path.join(home, "config.json");
  fs.writeFileSync(orchestratorConfig, JSON.stringify(dataEpochDate ? { data_epoch: { date: dataEpochDate, note: "n" } } : {}));
  const dir = (m: string) => path.join(home, "data", m);
  return {
    port: 0,
    paths: {
      cherrypick: home,
      streamCacheDb: "",
      watchdogLast: "",
      orchestratorConfig,
      consoleData: "",
      meicDir: dir("meic"),
      fliesDir: dir("flies"),
      earningsDir: dir("earnings"),
      calendarsDir: dir("calendars"),
      pmccDir: dir("pmcc"),
      curveDir: dir("curve"),
      bwbDir: dir("bwb"),
      contangoDir: dir("contango"),
      automationsDir: dir("automations"),
      weeklyputDir: dir("weeklyput"),
      ladderDir: dir("ladder"),
      gexDir: "",
      reviewDir: "",
      manageDir: "",
      overviewDir: "",
      meicRiskConfig: "",
      fliesConfig: "",
      pmccConfigCandidates: [],
      calendarsConfigCandidates: [],
      curveConfigCandidates: [],
    },
  }; // fmt: skip
}

const reading = (nets: Array<[string, number]>) => ({
  ok: true,
  error: null,
  metrics: { schema: "x", n_records: 1, groups: { control: { reading: {}, session_nets: nets, trade_nets: [] } } },
});

afterEach(() => {
  setMetricsCaller();
  setTradesCaller();
  setExcursionCaller();
  setTraceCaller();
  resetMetricsCache();
});

describe("readPnlCalendar", () => {
  it("lists every module's arm-sessions over the suite window, and names a failed module", async () => {
    const starts: Array<string | null> = [];
    setMetricsCaller((db, _schema, start) => {
      starts.push(start);
      if (db.includes(`${path.sep}curve${path.sep}`)) return { ok: false, metrics: null, error: "cannot read" };
      return reading([["2026-10-13", 120]]);
    });
    const out = await readPnlCalendar(fakeConfig("2026-08-21"), "paper");
    expect(out.from).toBe("2026-08-21");
    expect(new Set(starts)).toEqual(new Set(["2026-08-21"]));
    expect(out.failures).toEqual([{ module: "curve", error: "cannot read" }]);
    expect(out.days.filter((d) => d.module === "flies")).toEqual([
      { module: "flies", tag: "control", session: "2026-10-13", net: 120, history: false },
    ]);
  });

  it("marks the days of an arm the module's config no longer holds, and nothing where it cannot say", async () => {
    setMetricsCaller((db) =>
      db.includes(`${path.sep}pmcc${path.sep}`) || db.includes(`${path.sep}flies${path.sep}`)
        ? {
            ok: true,
            error: null,
            metrics: {
              schema: "x",
              n_records: 2,
              groups: {
                shield: { reading: {}, session_nets: [["2026-10-13", 5]], trade_nets: [] },
                keltner: { reading: {}, session_nets: [["2026-10-13", 7]], trade_nets: [] },
              },
            },
          }
        : { ok: false, metrics: null, error: "skip" },
    );
    const config = fakeConfig(null);
    config.paths.fliesConfig = path.join(config.paths.cherrypick, "flies.json");
    fs.writeFileSync(path.join(config.paths.cherrypick, "pmcc.json"), JSON.stringify({ books: { shield: {} } }));
    const out = await readPnlCalendar(config, "paper");
    const flag = (m: string) => Object.fromEntries(out.days.filter((d) => d.module === m).map((d) => [d.tag, d.history]));
    expect(flag("pmcc")).toEqual({ shield: false, keltner: true });
    // flies has no config file here: its registry is unknown, so nothing is history.
    expect(flag("flies")).toEqual({ shield: false, keltner: false });
  });

  it("leaves earnings' set-apart arms out of the totals, as the earnings pages do (#2110)", async () => {
    setMetricsCaller((db) =>
      db.includes(`${path.sep}earnings${path.sep}`)
        ? {
            ok: true,
            error: null,
            metrics: {
              schema: "x",
              n_records: 3,
              groups: {
                "strat_test:iron_fly": { reading: {}, session_nets: [["2026-10-13", 5]], trade_nets: [] },
                "filtered:iron_fly": { reading: {}, session_nets: [["2026-10-13", 7]], trade_nets: [] },
                "exit:protect-breakeven:iron_condor": { reading: {}, session_nets: [["2026-10-13", 3]], trade_nets: [] },
                "advised:iron_fly": { reading: {}, session_nets: [["2026-10-13", 9]], trade_nets: [] },
              },
            },
          }
        : { ok: false, metrics: null, error: "skip" },
    );
    const config = fakeConfig(null);
    config.paths.fliesConfig = path.join(config.paths.cherrypick, "flies.json");
    fs.writeFileSync(path.join(config.paths.cherrypick, "earnings.json"), JSON.stringify({ strategies: { iron_fly: {} } }));
    const out = await readPnlCalendar(config, "paper");
    const flag = Object.fromEntries(out.days.filter((d) => d.module === "earnings").map((d) => [d.tag, d.history]));
    expect(flag).toEqual({
      "strat_test:iron_fly": false,
      "filtered:iron_fly": true,
      "advised:iron_fly": true,
      "exit:protect-breakeven:iron_condor": true,
    });
  });

  it("drills to one arm's trades over the calendar's own ledger, schema and era", async () => {
    const calls: unknown[][] = [];
    setTradesCaller((...args) => {
      calls.push(args);
      return Promise.resolve({ ok: true, trades: [], error: null });
    });
    const config = fakeConfig(null);
    const out = await readPnlTrades(config, "pmcc", "2026-10-13", "shield", "paper");
    expect(out).toMatchObject({ ok: true, module: "pmcc", session: "2026-10-13", tag: "shield", mode: "paper" });
    expect(calls).toHaveLength(1);
    const [db, schema, session, tag, era] = calls[0] as [string, string, string, string, string | null];
    expect(db).toContain(`${path.sep}pmcc${path.sep}`);
    expect([schema, session, tag, era]).toEqual(["pmcc", "2026-10-13", "shield", MODULE_ERA.pmcc]);
  });

  it("refuses a live drill on a module that keeps no live ledger, without spawning", async () => {
    let spawned = false;
    setTradesCaller(() => {
      spawned = true;
      return Promise.resolve({ ok: true, trades: [], error: null });
    });
    const out = await readPnlTrades(fakeConfig(null), "curve", "2026-10-13", "control", "live");
    expect(out.ok).toBe(false);
    expect(spawned).toBe(false);
  });

  it("reads a position's excursion from the same ledger and schema as its trades", async () => {
    const calls: unknown[][] = [];
    setExcursionCaller((...args) => {
      calls.push(args);
      return Promise.resolve({ ok: true, recorded: true, basis: "gross_at_mid" });
    });
    const out = await readPnlExcursion(fakeConfig(null), "bwb", "SPX:control:2026-10-15", "live");
    expect(out).toMatchObject({ ok: true, basis: "gross_at_mid" });
    const [db, schema, position] = calls[0] as [string, string, string];
    expect(db).toContain(`${path.sep}bwb${path.sep}live_trades.db`);
    expect([schema, position]).toEqual(["bwb_132", "SPX:control:2026-10-15"]);
  });

  it("reads a position's trace from the same ledger and schema, and refuses a ledger the module lacks", async () => {
    const calls: unknown[][] = [];
    setTraceCaller((...args) => {
      calls.push(args);
      return Promise.resolve({ ok: true, found: true });
    });
    const out = await readPnlTrace(fakeConfig(null), "flies", "live-control-7705", "live");
    expect(out).toMatchObject({ ok: true, found: true });
    const [db, schema, position] = calls[0] as [string, string, string];
    expect(db).toContain(`${path.sep}flies${path.sep}live_trades.db`);
    expect([schema, position]).toEqual(["fly_book", "live-control-7705"]);
    const curveLive = await readPnlTrace(fakeConfig(null), "curve", "x", "live");
    expect(curveLive.ok).toBe(false);
    expect(calls).toHaveLength(1);
  });

  it("reads only the modules with a live ledger in live mode", async () => {
    setMetricsCaller(() => reading([["2026-10-13", 1]]));
    const out = await readPnlCalendar(fakeConfig(null), "live");
    expect(new Set(out.days.map((d) => d.module))).toEqual(new Set(["meic", "flies", "earnings", "bwb", "ladder"]));
  });
});
