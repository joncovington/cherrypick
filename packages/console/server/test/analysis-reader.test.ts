import { describe, it, expect, afterEach } from "vitest";
import path from "node:path";
import fs from "node:fs";
import os from "node:os";
import { ANALYSIS_VERSION, type ArmAnalysis } from "@console/shared";
import { readArmsRisk, readModuleAnalysis, riskRow } from "../src/readers/analysis.js";
import { setAnalysisCaller, resetAnalysisCache, readAnalysis, readAnalysisAsync } from "../src/services/analysisBridge.js";
import type { ConsoleConfig } from "../src/config.js";
import { setVerdictCaller } from "../src/services/verdictBridge.js";

// Earnings' retired dates come from its strategy report; never the real one against the home ledger.
setVerdictCaller(() => ({ ok: false, verdict: null, error: "stubbed" }));

/**
 * `readModuleAnalysis` must read exactly what the performance slide reads (the same ledger file for
 * the mode, the same suite epoch, the same stamped era), and a refused read must say why rather
 * than return an empty arm list, which would read as "nothing traded".
 */

function fakeConfig(dataEpochDate: string | null): ConsoleConfig {
  const home = fs.mkdtempSync(path.join(os.tmpdir(), "console-analysis-test-"));
  const orchestratorConfig = path.join(home, "config.json");
  fs.writeFileSync(orchestratorConfig, JSON.stringify(dataEpochDate ? { data_epoch: { date: dataEpochDate, note: "advisor era" } } : {}));
  const data = path.join(home, "data");
  const dir = (m: string) => path.join(data, m);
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
  };
}

const ARM = { version: ANALYSIS_VERSION, reading: { sample: 2 } } as unknown as ArmAnalysis;
const OK = {
  ok: true,
  error: null,
  analysis: { schema: "fly_book", n_records: 2, allocations: { path: "arm_capital.json", error: null }, groups: { control: ARM } },
};

afterEach(() => {
  setAnalysisCaller();
  resetAnalysisCache();
});

describe("readModuleAnalysis", () => {
  it("reads flies' paper ledger by default and its live ledger in live mode", async () => {
    const seen: string[] = [];
    setAnalysisCaller((db) => {
      seen.push(db);
      return OK;
    });
    const config = fakeConfig(null);
    await readModuleAnalysis(config, "flies", "current", "paper");
    await readModuleAnalysis(config, "flies", "current", "live");
    expect(seen).toEqual([path.join(config.paths.fliesDir, "paper_trades.db"), path.join(config.paths.fliesDir, "live_trades.db")]);
  });

  it("reads the automations ledger as automations_trade, each automation its own arm", async () => {
    const seen: Array<[string, string, string | null]> = [];
    setAnalysisCaller((db, schema, _start, _end, _era, module) => {
      seen.push([db, schema, module ?? null]);
      return OK;
    });
    const config = fakeConfig(null);
    await readModuleAnalysis(config, "automations");
    expect(seen).toEqual([[path.join(config.paths.automationsDir, "paper_trades.db"), "automations_trade", "automations"]]);
    // Paper only: it has no live ledger, so a live read is refused.
    expect((await readModuleAnalysis(config, "automations", "current", "live")).ok).toBe(false);
  });

  it("says whether the module holds a fund's shares, false where core does not say", async () => {
    setAnalysisCaller(() => ({ ...OK, analysis: { ...OK.analysis!, holds_shares: true } }));
    expect((await readModuleAnalysis(fakeConfig(null), "ladder")).holdsShares).toBe(true);
    resetAnalysisCache();
    setAnalysisCaller(() => OK);
    expect((await readModuleAnalysis(fakeConfig(null), "flies")).holdsShares).toBe(false);
  });

  it("passes on the sessions a withheld figure waits for, none where core does not say", async () => {
    const thresholds = { stress_sessions: 20, sharpe_sessions: 14, rolling_sessions: 20 };
    setAnalysisCaller(() => ({ ...OK, analysis: { ...OK.analysis!, thresholds } }));
    expect((await readModuleAnalysis(fakeConfig(null), "ladder")).thresholds).toEqual({
      stressSessions: 20,
      sharpeSessions: 14,
      rollingSessions: 20,
    });
    resetAnalysisCache();
    setAnalysisCaller(() => OK);
    expect((await readModuleAnalysis(fakeConfig(null), "flies")).thresholds).toBeUndefined();
  });

  it("passes the arms through by tag", async () => {
    setAnalysisCaller(() => OK);
    const out = await readModuleAnalysis(fakeConfig(null), "flies", "ALL");
    expect(out.ok).toBe(true);
    expect(out.nRecords).toBe(2);
    expect(out.groups).toEqual([{ tag: "control", analysis: ARM, standing: { kind: "trading", since: null } }]);
  });

  it("bounds era='current' to the suite epoch and pmcc to its stamped era, as performance does", async () => {
    const seen: Array<[string, string | null, string | null]> = [];
    setAnalysisCaller((_db, schema, start, _end, era) => {
      seen.push([schema, start, era ?? null]);
      return OK;
    });
    const config = fakeConfig("2026-08-21");
    await readModuleAnalysis(config, "flies", "current");
    await readModuleAnalysis(config, "flies", "ALL");
    await readModuleAnalysis(config, "pmcc", "current");
    expect(seen[0]).toEqual(["fly_book", "2026-08-21", null]);
    expect(seen[1]).toEqual(["fly_book", null, null]);
    expect(seen[2]?.[0]).toBe("pmcc");
    expect(seen[2]?.[2]).not.toBeNull();
  });

  it("names the module to the bridge, so its declared allocations apply, and passes their status on", async () => {
    const modules: Array<string | null> = [];
    setAnalysisCaller((_db, _schema, _start, _end, _era, module) => {
      modules.push(module ?? null);
      return { ...OK, analysis: { ...OK.analysis, allocations: { path: "arm_capital.json", error: "bad date" } } };
    });
    const out = await readModuleAnalysis(fakeConfig(null), "bwb");
    expect(modules).toEqual(["bwb"]);
    expect(out.allocations).toEqual({ path: "arm_capital.json", error: "bad date" });
  });

  it("refuses a live read for a module with no live ledger, without spawning", async () => {
    let spawned = false;
    setAnalysisCaller(() => {
      spawned = true;
      return OK;
    });
    const out = await readModuleAnalysis(fakeConfig(null), "curve", "current", "live");
    expect(out.ok).toBe(false);
    expect(out.error).toContain("no live ledger");
    expect(spawned).toBe(false);
  });

  it("reports a refused read as an error, not as no arms", async () => {
    setAnalysisCaller(() => ({ ok: false, analysis: null, error: "cannot read" }));
    const out = await readModuleAnalysis(fakeConfig(null), "flies");
    expect(out.ok).toBe(false);
    expect(out.error).toBe("cannot read");
    expect(out.groups).toEqual([]);
  });
});

describe("analysisBridge", () => {
  it("memoises a reading for the same ledger and window", async () => {
    let calls = 0;
    setAnalysisCaller(() => {
      calls += 1;
      return OK;
    });
    readAnalysis("a.db", "fly_book", null, null, null, "flies", 1_000);
    readAnalysis("a.db", "fly_book", null, null, null, "flies", 2_000);
    readAnalysis("a.db", "fly_book", "2026-08-21", null, null, "flies", 2_000);
    // A different module is a different set of declared allocations: never served from cache.
    readAnalysis("a.db", "fly_book", null, null, null, "bwb", 2_000);
    expect(calls).toBe(3);
  });
});

const FULL = {
  version: ANALYSIS_VERSION,
  reading: { net_pnl: -2890.62 },
  coverage: { trades: 83 },
  stress: { sessions: 9, historical: 3379.47, grouped: null, withheld: "9 sessions, fewer than 20" },
  durability: {
    without_top: [
      { fraction: 0.05, net: -4000, sign_flips: false },
      { fraction: 0.1, net: -6000, sign_flips: false },
    ],
  },
  session_streaks: { current: { kind: "loss", length: 3 } },
  capital: { peak_risk: { peak: 2162.85, span: "one_session" }, return_on_peak_risk: -1.3365, max_drawdown_over_peak_risk: 1.5625 },
  execution: { breakeven_multiple: null },
  window: { scope: "arm_era", start: "2026-10-05", break: null, reason: "the module's latest book-wide break" },
} as unknown as ArmAnalysis;

describe("analysisBridge async", () => {
  it("serves two simultaneous reads of one ledger from one subprocess", async () => {
    let calls = 0;
    setAnalysisCaller(() => {
      calls += 1;
      return OK;
    });
    const [a, b] = await Promise.all([
      readAnalysisAsync("a.db", "fly_book", null, null, null, "flies"),
      readAnalysisAsync("a.db", "fly_book", null, null, null, "flies"),
    ]);
    expect(calls).toBe(1);
    expect(a).toBe(b);
    // And the answer is then cached for the next read.
    await readAnalysisAsync("a.db", "fly_book", null, null, null, "flies");
    expect(calls).toBe(1);
  });
});

describe("the Compare risk tab's rows", () => {
  it("picks each field from the arm's reading and computes nothing", async () => {
    const row = riskRow("flies", "control", FULL);
    expect(row).toMatchObject({
      module: "flies",
      tag: "control",
      trades: 83,
      sessions: 9,
      net: -2890.62,
      peakRisk: 2162.85,
      peakSpan: "one_session",
      netOverLargestPeak: -1.3365,
      maxDrawdown: 3379.47,
      drawdownOverPeak: 1.5625,
      stressBlocks: null,
      stressWithheld: "9 sessions, fewer than 20",
      withoutTop10: -6000,
      breakevenMultiple: null,
    });
    expect(row.window?.start).toBe("2026-10-05");
    expect(row.currentRun).toEqual({ kind: "loss", length: 3 });
  });

  it("names a module whose read failed, and skips one with no live ledger in live mode", async () => {
    const full = { ...OK, analysis: { ...OK.analysis, groups: { control: FULL } } };
    setAnalysisCaller((db) => (db.includes("meic") ? { ok: false, analysis: null, error: "cannot read" } : full));
    const paper = await readArmsRisk(fakeConfig(null), "paper");
    expect(paper.failures).toEqual([{ module: "meic", error: "cannot read" }]);
    expect(paper.rows.filter((r) => r.module === "flies")).toHaveLength(1);
    const live = await readArmsRisk(fakeConfig(null), "live");
    expect(new Set(live.rows.map((r) => r.module))).toEqual(new Set(["flies", "earnings", "bwb"]));
  });
});
