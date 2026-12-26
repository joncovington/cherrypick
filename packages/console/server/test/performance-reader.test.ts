import { describe, it, expect, afterEach } from "vitest";
import path from "node:path";
import fs from "node:fs";
import os from "node:os";
import Database from "better-sqlite3";
import {
  MODULE_ERA,
  MODULE_SCHEMA,
  performanceDbPath,
  readArmStandings,
  readModuleExcursions,
  readModulePerformance,
} from "../src/readers/performance.js";
import { setMetricsCaller, resetMetricsCache } from "../src/services/metricsBridge.js";
import { setExcursionsCaller, resetExcursionsCache } from "../src/services/excursionsBridge.js";
import type { ConsoleConfig } from "../src/config.js";
import { setVerdictCaller } from "../src/services/verdictBridge.js";

// Earnings' retired dates come from its strategy report; never the real one against the home ledger.
setVerdictCaller(() => ({ ok: false, verdict: null, error: "stubbed" }));

/**
 * `readModulePerformance` ties a module id to its schema and paper-ledger path, then reads
 * through `metricsBridge`. What's worth pinning here: the module->schema->dbPath mapping (a wrong
 * entry would silently read the wrong module's ledger), that era="current" bounds to the suite
 * epoch while era="ALL" pools everything, and that a refused read reports the error rather than
 * an empty groups array (which would read as "no profiles traded").
 */

function fakeConfig(dataEpochDate: string | null): ConsoleConfig {
  const home = fs.mkdtempSync(path.join(os.tmpdir(), "console-perf-test-"));
  const orchestratorConfig = path.join(home, "config.json");
  fs.writeFileSync(orchestratorConfig, JSON.stringify(dataEpochDate ? { data_epoch: { date: dataEpochDate, note: "advisor era" } } : {}));
  const data = path.join(home, "data");
  return {
    port: 0,
    paths: {
      cherrypick: home,
      streamCacheDb: "",
      watchdogLast: "",
      orchestratorConfig,
      consoleData: "",
      meicDir: path.join(data, "meic"),
      fliesDir: path.join(data, "flies"),
      earningsDir: path.join(data, "earnings"),
      calendarsDir: path.join(data, "calendars"),
      pmccDir: path.join(data, "pmcc"),
      curveDir: path.join(data, "curve"),
      bwbDir: path.join(data, "bwb"),
      contangoDir: path.join(data, "contango"),
      automationsDir: path.join(data, "automations"),
      weeklyputDir: path.join(data, "weeklyput"),
      ladderDir: path.join(data, "ladder"),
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
  };
}

afterEach(() => {
  setMetricsCaller();
  resetMetricsCache();
  setExcursionsCaller();
  resetExcursionsCache();
});

const READING = {
  ok: true,
  error: null,
  metrics: {
    schema: "curve_vx",
    n_records: 3,
    groups: {
      control: {
        reading: { sample: 3, net_pnl: 12.5 },
        session_nets: [["2026-08-20", 12.5]] as Array<[string, number]>,
        trade_nets: [4.0, 4.0, 4.5],
      },
    },
  },
};

describe("performance db path resolution", () => {
  it("maps every module to its own dir and paper_trades.db", async () => {
    const config = fakeConfig(null);
    for (const module of Object.keys(MODULE_SCHEMA) as Array<keyof typeof MODULE_SCHEMA>) {
      const p = performanceDbPath(config, module);
      expect(p.endsWith(path.join(module === "meic" ? "meic" : module, "paper_trades.db"))).toBe(true);
    }
  });

  it("uses the schema each module's ledger actually declares", async () => {
    expect(MODULE_SCHEMA.meic).toBe("meic_ic");
    expect(MODULE_SCHEMA.flies).toBe("fly_book");
    expect(MODULE_SCHEMA.earnings).toBe("earnings");
    expect(MODULE_SCHEMA.calendars).toBe("dc_week");
    expect(MODULE_SCHEMA.pmcc).toBe("pmcc");
    expect(MODULE_SCHEMA.curve).toBe("curve_vx");
    expect(MODULE_SCHEMA.bwb).toBe("bwb_132");
    expect(MODULE_SCHEMA.contango).toBe("contango_etf");
    expect(MODULE_SCHEMA.automations).toBe("automations_trade");
    expect(MODULE_SCHEMA.weeklyput).toBe("weeklyput_put");
    expect(MODULE_SCHEMA.ladder).toBe("ladder_lot");
  });
});

describe("readModulePerformance", () => {
  it("passes each group's money and the module's through, for a costs tab that sums nothing", async () => {
    const money = { trades: 3, unrecorded: 0, gross: 20, fees: 6, settlement: 0, slippage: 1.5, net: 12.5, slippage_inside_fill: false };
    setMetricsCaller(() => ({
      ...READING,
      metrics: { ...READING.metrics, groups: { control: { ...READING.metrics.groups.control, money } }, money },
    }));
    const out = await readModulePerformance(fakeConfig(null), "curve", "ALL");
    expect(out.groups[0]?.money).toEqual(money);
    expect(out.money).toEqual(money);
  });

  it("marks an advisor arm set apart, once, so no page needs a rule of its own", async () => {
    const control = READING.metrics.groups.control;
    setMetricsCaller(() => ({
      ...READING,
      metrics: { ...READING.metrics, groups: { "strat_test:iron_fly": control, "advised:x:iron_fly": control } },
    }));
    const out = await readModulePerformance(fakeConfig(null), "earnings", "ALL");
    expect(out.groups.map((g) => [g.tag, g.setApart])).toEqual([
      ["strat_test:iron_fly", undefined],
      ["advised:x:iron_fly", "advised"],
    ]);
  });

  it("passes the reading through, tagged by profile", async () => {
    setMetricsCaller(() => READING);
    const out = await readModulePerformance(fakeConfig(null), "curve", "ALL");
    expect(out.ok).toBe(true);
    expect(out.nRecords).toBe(3);
    expect(out.groups).toEqual([
      {
        tag: "control",
        reading: { sample: 3, net_pnl: 12.5 },
        sessionNets: [["2026-08-20", 12.5]],
        tradeNets: [4.0, 4.0, 4.5],
        // No readable registry or retired list: trading, never hidden.
        standing: { kind: "trading", since: null },
      },
    ]);
  });

  it("passes core's underwater reading through as it came", async () => {
    const underwater = { series: [["2026-08-20", 0]], current: 0, max: 0, typical: 0, recovery_days: null, episodes: 0, closed: 0 };
    setMetricsCaller(() => ({
      ...READING,
      metrics: { ...READING.metrics, groups: { control: { ...READING.metrics.groups.control, underwater } } },
    }));
    const out = await readModulePerformance(fakeConfig(null), "curve", "ALL");
    expect(out.groups[0]?.underwater).toEqual(underwater);
  });

  it("passes core's first unscored session through, for the cumulative line to stop at (#1848)", async () => {
    const first_unscored = { session: "2026-08-20", records: 2 };
    setMetricsCaller(() => ({
      ...READING,
      metrics: { ...READING.metrics, groups: { control: { ...READING.metrics.groups.control, first_unscored } } },
    }));
    const out = await readModulePerformance(fakeConfig(null), "curve", "ALL");
    expect(out.groups[0]?.firstUnscored).toEqual({ session: "2026-08-20", records: 2 });
    // The series it stops is passed through whole.
    expect(out.groups[0]?.sessionNets).toEqual([["2026-08-20", 12.5]]);
  });

  it("passes core's modelled-close counts through as `modelled`, and none where core sends none (#1742)", async () => {
    setMetricsCaller(() => ({
      ...READING,
      metrics: { ...READING.metrics, groups: { control: { ...READING.metrics.groups.control, modeled: { floor_settled: 1 } } } },
    }));
    const out = await readModulePerformance(fakeConfig(null), "curve", "ALL");
    expect(out.groups[0]?.modelled).toEqual({ floor_settled: 1 });
    resetMetricsCache();
    setMetricsCaller(() => READING);
    expect((await readModulePerformance(fakeConfig(null), "curve", "ALL")).groups[0]).not.toHaveProperty("modelled");
  });

  it("passes core's held arms through apart from the groups, and none where core has none (#1737)", async () => {
    const held = {
      "demo-arm-a": {
        basis: "gross_at_mid",
        at: "mid",
        closed: 0,
        open: -500,
        open_n: 2,
        marked: -500,
        as_of: "2026-10-14T15:30:00-04:00",
        ticks: 10,
        deepest: { depth: -800, at: "2026-10-14T15:00:00-04:00", high: 0, high_at: null },
        unmarked: 0,
      },
    };
    setMetricsCaller(() => ({ ...READING, metrics: { ...READING.metrics, held } }));
    const out = await readModulePerformance(fakeConfig(null), "curve", "ALL");
    expect(out.held).toEqual(held);
    expect(out.groups.map((g) => g.tag)).toEqual(["control"]);
    resetMetricsCache();
    setMetricsCaller(() => READING);
    expect((await readModulePerformance(fakeConfig(null), "curve", "ALL")).held).toBeUndefined();
  });

  it("era='current' bounds start to the suite's own data_epoch date", async () => {
    const seen: Array<[string | null, string | null]> = [];
    setMetricsCaller((_db, _schema, start, end) => {
      seen.push([start, end]);
      return READING;
    });
    await readModulePerformance(fakeConfig("2026-08-21"), "curve", "current");
    expect(seen).toEqual([["2026-08-21", null]]);
  });

  it("scopes pmcc to its own stamped era as well as the suite epoch, and only pmcc", async () => {
    // pmcc's eras are roster changes stamped at entry; the suite epoch alone pooled the redesign and
    // pre-redesign books into the shield era's slide (2026-10-05).
    const seen: Array<[string, string | null]> = [];
    setMetricsCaller((_db, schema, _start, _end, era) => {
      seen.push([schema, era ?? null]);
      return READING;
    });
    const excursionEras: Array<string | null> = [];
    setExcursionsCaller((_module, _db, _start, era) => {
      excursionEras.push(era ?? null);
      return { ok: false, data: null, error: "n/a" };
    });
    const pmcc = await readModulePerformance(fakeConfig("2026-08-21"), "pmcc", "current");
    await readModulePerformance(fakeConfig("2026-08-21"), "curve", "current");
    await readModuleExcursions(fakeConfig("2026-08-21"), "pmcc", "current");
    expect(seen).toEqual([
      ["pmcc", "shield"],
      ["curve_vx", null],
    ]);
    expect(pmcc.era).toMatchObject({ key: "current", from: "2026-08-21", moduleEra: "shield" });
    expect(excursionEras).toEqual(["shield"]);
    // The arm list's standings are the era-scoped groups' own: one per arm the era's read returned.
    expect(pmcc.groups.map((g) => [g.tag, g.standing?.kind])).toEqual([["control", "trading"]]);
  });

  it("era='ALL' on pmcc widens its own era too, the excursions read included", async () => {
    const seen: Array<string | null> = [];
    setMetricsCaller((_db, _schema, _start, _end, era) => {
      seen.push(era ?? null);
      return READING;
    });
    const excursionEras: Array<string | null> = [];
    setExcursionsCaller((_module, _db, _start, era) => {
      excursionEras.push(era ?? null);
      return { ok: false, data: null, error: "n/a" };
    });
    const out = await readModulePerformance(fakeConfig("2026-08-21"), "pmcc", "ALL");
    await readModuleExcursions(fakeConfig("2026-08-21"), "pmcc", "ALL");
    expect(seen).toEqual([null]);
    expect(out.era.moduleEra).toBeNull();
    expect(excursionEras).toEqual([null]);
  });

  it("era='ALL' passes no date bound at all", async () => {
    const seen: Array<[string | null, string | null]> = [];
    setMetricsCaller((_db, _schema, start, end) => {
      seen.push([start, end]);
      return READING;
    });
    await readModulePerformance(fakeConfig("2026-08-21"), "curve", "ALL");
    expect(seen).toEqual([[null, null]]);
  });

  it("era='current' with no declared data_epoch reads everything, not nothing", async () => {
    const seen: Array<[string | null, string | null]> = [];
    setMetricsCaller((_db, _schema, start, end) => {
      seen.push([start, end]);
      return READING;
    });
    await readModulePerformance(fakeConfig(null), "curve", "current");
    expect(seen).toEqual([[null, null]]);
  });

  it("mode='live' reads each toggled module's own live ledger, and paper by default", async () => {
    // Shown to fail before 2026-09-30: the slide ignored the page's paper/live toggle and always
    // read paper_trades.db, so a live-badged flies page showed the paper book's numbers.
    const seen: string[] = [];
    setMetricsCaller((db) => {
      seen.push(path.basename(db));
      return READING;
    });
    const config = fakeConfig(null);
    await readModulePerformance(config, "flies", "ALL");
    await readModulePerformance(config, "flies", "ALL", "live");
    await readModulePerformance(config, "meic", "ALL", "live");
    await readModulePerformance(config, "earnings", "ALL", "live");
    expect(seen).toEqual(["paper_trades.db", "live_trades.db", "meic_trades.db", "earnings_trades.db"]);
    const live = await readModulePerformance(config, "flies", "ALL", "live");
    expect(live.mode).toBe("live");
  });

  it("mode='live' on the ladder reads its live ledger with the ladder_lot schema, never paper's", async () => {
    const seen: Array<[string, string]> = [];
    const config = fakeConfig(null);
    setMetricsCaller((db, schema) => {
      seen.push([path.relative(config.paths.ladderDir, db), schema]);
      return READING;
    });
    const out = await readModulePerformance(config, "ladder", "ALL", "live");
    expect(out.ok).toBe(true);
    expect(out.mode).toBe("live");
    expect(seen).toEqual([["live_trades.db", "ladder_lot"]]);
  });

  it("mode='live' on a module with no live book refuses, rather than reading paper", async () => {
    const seen: string[] = [];
    setMetricsCaller((db) => {
      seen.push(db);
      return READING;
    });
    const out = await readModulePerformance(fakeConfig(null), "curve", "ALL", "live");
    expect(out.ok).toBe(false);
    expect(out.error).toMatch(/no live ledger/);
    expect(seen).toEqual([]);
  });

  it("reports a refused read as an error, never an empty groups array", async () => {
    setMetricsCaller(() => ({ ok: false, metrics: null, error: "unknown schema" }));
    const out = await readModulePerformance(fakeConfig(null), "curve", "ALL");
    expect(out.ok).toBe(false);
    expect(out.groups).toEqual([]);
    expect(out.error).toBe("unknown schema");
  });

  it("carries exitReasons/heldBack from the ledger even when the metrics reading fails", async () => {
    // exitReasons reads straight off the ledger (readExitReasons), independent of metricsBridge --
    // a module whose schema core.metrics doesn't yet recognise should still show its exit reasons.
    const config = fakeConfig(null);
    fs.mkdirSync(config.paths.curveDir, { recursive: true });
    const db = new Database(path.join(config.paths.curveDir, "paper_trades.db"));
    db.exec("CREATE TABLE curve_positions (position_id TEXT, arm TEXT, status TEXT, exit_reason TEXT, gross_pnl REAL, fees REAL)");
    db.prepare("INSERT INTO curve_positions VALUES ('p1','control','closed','profit_take',40.0,2.0)").run();
    db.exec("CREATE TABLE measurement_breaks (id INTEGER PRIMARY KEY, break_date TEXT, key TEXT, note TEXT)");
    db.prepare("INSERT INTO measurement_breaks (break_date, key, note) VALUES (?,?,?)").run(
      "2026-08-27",
      "spread_width",
      "5.0 -> 1.0, re-scaled to VXX",
    );
    db.close();

    setMetricsCaller(() => ({ ok: false, metrics: null, error: "unavailable" }));
    const out = await readModulePerformance(config, "curve", "ALL");
    expect(out.ok).toBe(false); // the metrics half still failed
    expect(out.exitReasons).toEqual([{ tag: "control", reason: "profit_take", n: 1, wins: 1, net: 38.0, avgNet: 38.0 }]);
    expect(out.heldBack).toEqual([]);
    // breaks also comes through even though the metrics half failed -- same independence as
    // exitReasons, a fresh read against the module's own ledger.
    expect(out.breaks).toEqual([{ date: "2026-08-27", key: "spread_width", note: "5.0 -> 1.0, re-scaled to VXX", scope: null }]);
  });

  it("carries no excursions and never asks for them: they are a read of their own", async () => {
    let asked = 0;
    setExcursionsCaller(() => {
      asked += 1;
      return { ok: false, data: null, error: "x" };
    });
    setMetricsCaller(() => ({ ok: true, metrics: { schema: "curve_vx", n_records: 0, groups: {} }, error: null }));
    const out = await readModulePerformance(fakeConfig(null), "curve", "ALL");
    expect(out.ok).toBe(true);
    expect(out).not.toHaveProperty("excursions");
    expect(out).not.toHaveProperty("maeNet");
    expect(asked).toBe(0);
  });

  it("tallies the exit reasons again once the ledger is written, and not before", async () => {
    const config = fakeConfig(null);
    fs.mkdirSync(config.paths.curveDir, { recursive: true });
    const file = path.join(config.paths.curveDir, "paper_trades.db");
    const db = new Database(file);
    db.exec("CREATE TABLE curve_positions (position_id TEXT, arm TEXT, status TEXT, exit_reason TEXT, gross_pnl REAL, fees REAL)");
    db.prepare("INSERT INTO curve_positions VALUES ('p1','control','closed','profit_take',40.0,2.0)").run();
    db.close();
    setMetricsCaller(() => ({ ok: false, metrics: null, error: "unavailable" }));
    const first = await readModulePerformance(config, "curve", "ALL");
    expect((await readModulePerformance(config, "curve", "ALL")).exitReasons).toBe(first.exitReasons); // the kept tally itself
    const again = new Database(file);
    again.prepare("INSERT INTO curve_positions VALUES ('p2','control','closed','profit_take',10.0,2.0)").run();
    again.close();
    fs.utimesSync(file, new Date(), new Date(Date.now() + 5_000));
    expect((await readModulePerformance(config, "curve", "ALL")).exitReasons).toEqual([
      { tag: "control", reason: "profit_take", n: 2, wins: 2, net: 46.0, avgNet: 23.0 },
    ]);
  });
});

describe("readModuleExcursions", () => {
  const position = (id: string, tag: string, mae: number, mfe: number) => ({
    id,
    tag,
    symbol: "VXX",
    mae,
    mfe,
    n: 4,
    basis: "gross_at_mid",
  });
  const POSITIONS = [position("p1", "noflip", -20, 40), position("p2", "control", -5, 10), position("p3", "wide", -90, 120)];
  const answer = () => ({
    ok: true,
    error: null,
    data: {
      positions: POSITIONS,
      maeDistribution: { median: -20.0, n: 3 },
      mfeDistribution: { median: 40.0, n: 3 },
      notPriced: { "no usable mark": 2 },
      notPricedByTag: {},
    },
  });

  it("gives every position with no arm named", async () => {
    setExcursionsCaller(answer);
    const out = await readModuleExcursions(fakeConfig(null), "curve", "ALL");
    expect(out.excursions.data?.positions).toEqual(POSITIONS);
    expect(out.excursions.data).not.toHaveProperty("backdrop");
  });

  it("narrows to one arm, the rest as bare points in their order, and leaves every count and median as read", async () => {
    setExcursionsCaller(answer);
    const { data } = (await readModuleExcursions(fakeConfig(null), "curve", "ALL", "paper", "control")).excursions;
    expect(data).toEqual({
      ...answer().data,
      positions: [POSITIONS[1]],
      backdrop: {
        tags: ["control", "noflip", "wide"],
        points: [
          [-20, 40],
          [-90, 120],
        ],
      },
    });
  });

  it("keeps the whole answer for an arm with no priced position, which the card draws in full", async () => {
    setExcursionsCaller(answer);
    const out = await readModuleExcursions(fakeConfig(null), "curve", "ALL", "paper", "new-arm");
    expect(out.excursions).toEqual(answer());
  });

  it("reads the same window as the performance reading", async () => {
    const seen: unknown[] = [];
    setExcursionsCaller((_m, _db, start, era) => {
      seen.push([start, era]);
      return { ok: false, data: null, error: "x" };
    });
    await readModuleExcursions(fakeConfig("2026-08-21"), "curve");
    await readModuleExcursions(fakeConfig("2026-08-21"), "pmcc");
    await readModuleExcursions(fakeConfig("2026-08-21"), "bwb", "ALL");
    expect(seen).toEqual([
      ["2026-08-21", null],
      ["2026-08-21", MODULE_ERA.pmcc],
      [null, null],
    ]);
  });

  it("reports them unavailable when core cannot answer, or where the module has no live ledger", async () => {
    let spawned = 0;
    setExcursionsCaller(() => {
      spawned += 1;
      return { ok: false, data: null, error: "excursions unavailable — cannot read the store" };
    });
    const out = await readModuleExcursions(fakeConfig(null), "meic", "ALL");
    expect(out).toEqual({ excursions: { ok: false, data: null, error: "excursions unavailable — cannot read the store" } });
    const live = await readModuleExcursions(fakeConfig(null), "curve", "ALL", "live");
    expect(live.excursions.error).toBe("curve has no live ledger");
    expect(spawned).toBe(1);
  });
});

describe("readArmStandings", () => {
  it("gives each arm of the all-time reading the standing that reading gives it, from the same kept metrics", async () => {
    let calls = 0;
    setMetricsCaller(() => {
      calls += 1;
      const g = { reading: {}, session_nets: [], trade_nets: [] };
      return { ok: true, error: null, metrics: { schema: "curve_vx", n_records: 2, groups: { control: g, gone: g } } };
    });
    const config = fakeConfig(null);
    const perf = await readModulePerformance(config, "curve", "ALL");
    const { standings, error } = await readArmStandings(config, "curve");
    expect(error).toBeNull();
    expect(standings).toEqual(Object.fromEntries(perf.groups.map((g) => [g.tag, g.standing])));
    expect(Object.keys(standings)).toEqual(["control", "gone"]);
    expect(calls).toBe(1);
  });

  it("names no arm, and says why, when the reading fails", async () => {
    setMetricsCaller(() => ({ ok: false, metrics: null, error: "unavailable" }));
    expect(await readArmStandings(fakeConfig(null), "curve")).toEqual({ standings: {}, error: "unavailable" });
  });
});
