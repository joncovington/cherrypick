import { describe, it, expect } from "vitest";
import fs from "node:fs";
import os from "node:os";
import path from "node:path";
import type { SuiteFeatures } from "@console/shared";
import type { ConsoleConfig } from "../src/config.js";
import { buildSuiteReport } from "../src/services/report.js";

/**
 * The desk readers drop every row for a module the suite has turned off, so each fixture here says
 * which modules are on rather than leaning on the fail-open default: every trading module, and the
 * GEX recorder.
 */
const ALL_ENABLED: SuiteFeatures = {
  ok: true,
  capabilities: { claude: true, dolt: true },
  modules: Object.fromEntries(
    ["meic", "flies", "calendars", "pmcc", "curve", "bwb", "earnings"].map((m) => [m, { configured: true, enabled: true, missing: [] }]),
  ),
  services: { "gex-recorder": true },
  features: { advisor: true, review_narrative: true, morning_narrative: true, technicals: true },
};

/**
 * The suite report is memoised, and the case that memoisation must not break is the one the review
 * exists to make: a session is PROVISIONAL before it is FINAL, and `review-final` rewrites the same
 * `eod-<session>.json` the next morning rather than adding a file.
 *
 * A cache keyed on the review directory would miss that rewrite entirely — a directory's timestamp
 * moves when an entry is added or removed, not when one is edited — and the page would keep serving
 * provisional numbers as settled ones.
 */

function configFor(tmp: string): ConsoleConfig {
  return {
    port: 0,
    paths: {
      cherrypick: tmp,
      streamCacheDb: path.join(tmp, "stream_cache.db"),
      watchdogLast: path.join(tmp, "watchdog.last.json"),
      orchestratorConfig: path.join(tmp, "config.json"),
      consoleData: path.join(tmp, "console"),
      meicDir: path.join(tmp, "meic"),
      fliesDir: path.join(tmp, "flies"),
      earningsDir: path.join(tmp, "earnings"),
      gexDir: path.join(tmp, "gex"),
      reviewDir: path.join(tmp, "review"),
      manageDir: path.join(tmp, "manage"),
      overviewDir: path.join(tmp, "overview"),
      technicalsDir: path.join(tmp, "technicals"),
      meicRiskConfig: path.join(tmp, "config.risk.json"),
      fliesConfig: path.join(tmp, "config", "flies.json"),
    },
  };
}

function writeFactSet(dir: string, session: string, net: number): void {
  fs.mkdirSync(dir, { recursive: true });
  fs.writeFileSync(
    path.join(dir, `eod-${session}.json`),
    JSON.stringify({
      modules: { meic: { ok: true, results: { net, closed: 1, wins: 1, losses: 0 } } },
    }),
  );
}

describe("the suite report's cache", () => {
  it("picks up a provisional session being restated as final", async () => {
    const tmp = fs.mkdtempSync(path.join(os.tmpdir(), "console-report-cache-"));
    const config = configFor(tmp);
    const reviewDir = config.paths.reviewDir;

    writeFactSet(reviewDir, "2026-08-19", 100);
    expect(buildSuiteReport(config).suite.net).toBe(100);

    // Same path, new contents — exactly what review-final does to review-provisional's artifact.
    // The restatement lands the NEXT MORNING, so the timestamp is advanced to model that gap
    // rather than rewriting inside the same millisecond, which no scheduled pair of jobs does.
    writeFactSet(reviewDir, "2026-08-19", 250);
    const restated = path.join(reviewDir, "eod-2026-08-19.json");
    const nextMorning = new Date(Date.now() + 18 * 3600 * 1000);
    fs.utimesSync(restated, nextMorning, nextMorning);

    expect(buildSuiteReport(config).suite.net).toBe(250);
  });

  it("picks up a newly added session", async () => {
    const tmp = fs.mkdtempSync(path.join(os.tmpdir(), "console-report-cache-"));
    const config = configFor(tmp);

    writeFactSet(config.paths.reviewDir, "2026-08-19", 100);
    expect(buildSuiteReport(config).suite.net).toBe(100);

    writeFactSet(config.paths.reviewDir, "2026-08-20", 40);

    const after = buildSuiteReport(config);
    expect(after.suite.net).toBe(140);
    expect(after.daily.map((d) => d.session)).toEqual(["2026-08-19", "2026-08-20"]);
  });

  it("serves a repeated call without the fact sets changing", async () => {
    const tmp = fs.mkdtempSync(path.join(os.tmpdir(), "console-report-cache-"));
    const config = configFor(tmp);
    writeFactSet(config.paths.reviewDir, "2026-08-19", 100);

    expect(buildSuiteReport(config)).toEqual(buildSuiteReport(config));
  });
});

describe("a fact set with no net", () => {
  it("reads null, stays out of the suite's sums, and is listed on the desk without a net", async () => {
    const { readFactSet } = await import("../src/services/report.js");
    const { readDesk } = await import("../src/readers/desk.js");
    const tmp = fs.mkdtempSync(path.join(os.tmpdir(), "console-report-nonet-"));
    const base = configFor(tmp);
    const config = {
      ...base,
      paths: {
        ...base.paths,
        calendarsDir: path.join(tmp, "calendars"),
        pmccDir: path.join(tmp, "pmcc"),
        curveDir: path.join(tmp, "curve"),
        bwbDir: path.join(tmp, "bwb"),
        pmccConfigCandidates: [],
        calendarsConfigCandidates: [],
        curveConfigCandidates: [],
      },
    } as ConsoleConfig;
    fs.mkdirSync(config.paths.reviewDir, { recursive: true });
    fs.writeFileSync(
      path.join(config.paths.reviewDir, "eod-2026-08-19.json"),
      JSON.stringify({
        modules: {
          meic: { ok: true, results: { net: 100, closed: 2, wins: 1, losses: 1 } },
          flies: { ok: true, results: { closed: 3, wins: 2, losses: 1 } },
        },
      }),
    );

    expect(readFactSet(config, "2026-08-19")?.["flies"]?.net).toBeNull();
    const report = buildSuiteReport(config);
    expect(report.suite.net).toBe(100);
    expect(report.suite.trades).toBe(2);
    expect(report.daily[0]?.byModule).toEqual({ meic: 100 });
    const flies = (await readDesk(config, ALL_ENABLED)).eod.rows.find((r) => r.module === "flies");
    expect(flies).toEqual({ module: "flies", net: null, closed: 3, netPerTrade: null });
  });
});

describe("the suite report's measurement breaks", () => {
  it("carries each drawn module's breaks inside the curve's range, read past the cache", async () => {
    const Database = (await import("better-sqlite3")).default;
    const tmp = fs.mkdtempSync(path.join(os.tmpdir(), "console-report-breaks-"));
    const config = configFor(tmp);
    writeFactSet(config.paths.reviewDir, "2026-08-19", 100);
    writeFactSet(config.paths.reviewDir, "2026-08-20", 40);

    fs.mkdirSync(config.paths.meicDir, { recursive: true });
    const db = new Database(path.join(config.paths.meicDir, "paper_trades.db"));
    db.exec(`CREATE TABLE measurement_breaks (id INTEGER PRIMARY KEY, break_date TEXT, scope TEXT, kind TEXT,
             reason TEXT, detail TEXT, created_at TEXT)`);
    const add = db.prepare("INSERT INTO measurement_breaks (break_date, scope, kind, reason) VALUES (?, ?, ?, ?)");
    add.run("2026-08-01", "*", "entry_rules", "before the curve starts"); // outside the range drawn
    add.run("2026-08-20", "control", "cadence", "tick cadence 30s -> 60s");
    add.run("2999-01-01", "*", "entry_rules", "scheduled, not yet happened"); // after today: not drawn

    const first = buildSuiteReport(config);
    expect(first.breaks["meic"]?.map((b) => [b.date, b.key, b.scope])).toEqual([["2026-08-20", "cadence", "control"]]);

    // A break journaled after the report was cached still shows: the fact sets did not move.
    add.run("2026-08-19", "*", "gate", "a new gate");
    db.close();
    expect(buildSuiteReport(config).breaks["meic"]?.map((b) => b.date)).toEqual(["2026-08-20", "2026-08-19"]);
  });
});

describe("the evidence clock", () => {
  it("knows every module's breaks, restarts only on whole-book ones, and never says 'no break' falsely", async () => {
    const Database = (await import("better-sqlite3")).default;
    const { readDesk } = await import("../src/readers/desk.js");
    const tmp = fs.mkdtempSync(path.join(os.tmpdir(), "console-evidence-"));
    // readDesk reads every module, so it needs every module's home; all but meic's stay empty.
    const base = configFor(tmp);
    const config = {
      ...base,
      paths: {
        ...base.paths,
        calendarsDir: path.join(tmp, "calendars"),
        pmccDir: path.join(tmp, "pmcc"),
        curveDir: path.join(tmp, "curve"),
        bwbDir: path.join(tmp, "bwb"),
        pmccConfigCandidates: [],
        calendarsConfigCandidates: [],
        curveConfigCandidates: [],
      },
    } as ConsoleConfig;
    for (const s of ["2026-08-19", "2026-08-20", "2026-08-21"]) writeFactSet(config.paths.reviewDir, s, 10);

    fs.mkdirSync(config.paths.meicDir, { recursive: true });
    const db = new Database(path.join(config.paths.meicDir, "paper_trades.db"));
    db.exec(`CREATE TABLE measurement_breaks (id INTEGER PRIMARY KEY, break_date TEXT, scope TEXT, kind TEXT,
             reason TEXT, detail TEXT, created_at TEXT)`);
    const add = db.prepare("INSERT INTO measurement_breaks (break_date, scope, kind, reason) VALUES (?, ?, ?, ?)");
    add.run("2026-08-01", "*", "era", "before the curve starts"); // predates every session drawn
    add.run("2026-08-20", "bp-5k", "arm_added", "an arm added"); // arm-scoped: not the module's clock
    db.close();

    const meic = (await readDesk(config, ALL_ENABLED)).evidence.find((r) => r.module === "meic");
    // The whole-book break predates the curve, and is still the clock's anchor -- not "no break".
    expect(meic?.lastBreakDate).toBe("2026-08-01");
    expect(meic?.sessionsSince).toBe(3);
    expect(meic?.lastBreakReason).toContain("1 arm-scoped break");
  });
});

describe("MEIC in the suite report (#1779)", () => {
  const arm = (net: number, closed: number, wins: number) => ({ net, closed, wins, losses: closed - wins, gross: net, cost: 0 });

  it("counts the arms alone, from a v11 set's pooled block or a pre-v11 set's arm rows", async () => {
    const { readFactSet } = await import("../src/services/report.js");
    const tmp = fs.mkdtempSync(path.join(os.tmpdir(), "console-report-meic-"));
    const config = configFor(tmp);
    fs.mkdirSync(config.paths.reviewDir, { recursive: true });
    const whole = { net: 1000, closed: 10, wins: 9, losses: 1 };
    const write = (session: string, meic: Record<string, unknown>) =>
      fs.writeFileSync(
        path.join(config.paths.reviewDir, `eod-${session}.json`),
        JSON.stringify({ modules: { meic: { ok: true, results: whole, ...meic } } }),
      );
    // v11: the writer's own pooled block.
    write("2026-12-03", { pooled: { net: 40, closed: 3, wins: 2, losses: 1 }, set_apart: {} });
    // Before v11: control and an advised arm set apart from the arm rows by name.
    write("2026-12-04", {
      by_arm: { control: arm(700, 5, 5), "advised:late": arm(200, 2, 2), "bp-25k": arm(60, 2, 1), unassigned: arm(40, 1, 1) },
    });

    expect(readFactSet(config, "2026-12-03")?.["meic"]).toEqual({ net: 40, closed: 3, wins: 2, losses: 1 });
    expect(readFactSet(config, "2026-12-04")?.["meic"]).toEqual({ net: 100, closed: 3, wins: 2, losses: 1 });
    const report = buildSuiteReport(config);
    expect(report.modules["meic"]).toEqual({ net: 140, trades: 6, wins: 4, losses: 2 });
    expect(report.daily.map((d) => d.byModule["meic"])).toEqual([40, 100]);
  });
});
