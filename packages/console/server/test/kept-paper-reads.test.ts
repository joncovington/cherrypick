import { describe, it, expect, beforeEach, afterEach, vi } from "vitest";
import fs from "node:fs";
import os from "node:os";
import path from "node:path";
import type { ConsoleConfig } from "../src/config.js";
import { readModuleAnalysis } from "../src/readers/analysis.js";
import { readModulePerformance } from "../src/readers/performance.js";
import { readPnlCalendar } from "../src/readers/pnlCalendar.js";
import { resetAnalysisCache, setAnalysisCaller } from "../src/services/analysisBridge.js";
import { loadsSettled } from "../src/services/asyncMemo.js";
import { resetExcursionsCache, setExcursionsCaller } from "../src/services/excursionsBridge.js";
import { resetMetricsCache, setMetricsCaller } from "../src/services/metricsBridge.js";
import { readStudyCompare, resetStudyCompareCache, setStudyCompareCaller } from "../src/services/studyCompareBridge.js";
import { setVerdictCaller } from "../src/services/verdictBridge.js";

/**
 * The slow reads behind the arm, performance, calendar and Compare tabs answer from memory once warm: a
 * paper ledger's last good reading is served while a new one is read. A live ledger's never is, and a
 * failed read is never what a page keeps getting. Only the clock is faked, so loads still settle.
 */

const PAST_TTL = 130_000;
const MODULES = ["meic", "flies", "earnings", "calendars", "pmcc", "curve", "bwb", "contango", "automations", "weeklyput", "ladder"];
let home: string;
let config: ConsoleConfig;

beforeEach(() => {
  vi.useFakeTimers({ toFake: ["Date"], now: new Date("2026-12-26T15:00:00Z") });
  home = fs.mkdtempSync(path.join(os.tmpdir(), "console-kept-"));
  config = {
    port: 0,
    paths: {
      ...Object.fromEntries(MODULES.map((m) => [`${m}Dir`, path.join(home, m)])),
      orchestratorConfig: path.join(home, "config.json"),
      pmccConfigCandidates: [],
      calendarsConfigCandidates: [],
      curveConfigCandidates: [],
    },
  } as unknown as ConsoleConfig;
  setVerdictCaller(() => ({ ok: false, verdict: null, error: "stubbed" }));
  setExcursionsCaller(() => ({ ok: false, data: null, error: "stubbed" }));
});

afterEach(() => {
  vi.useRealTimers();
  setMetricsCaller();
  setAnalysisCaller();
  setStudyCompareCaller();
  setExcursionsCaller();
  setVerdictCaller();
  resetMetricsCache();
  resetAnalysisCache();
  resetStudyCompareCache();
  resetExcursionsCache();
  fs.rmSync(home, { recursive: true, force: true });
});

/** Each read, and a stub that answers `n` on its nth call or fails when told to. */
const metrics = (n: number, failed: boolean) =>
  failed
    ? { ok: false, metrics: null, error: "timed out" }
    : {
        ok: true,
        error: null,
        metrics: {
          schema: "x",
          n_records: n,
          groups: { control: { reading: {}, session_nets: [["2026-12-24", n] as [string, number]], trade_nets: [] } },
        },
      };

let calls = 0;
let failing = false;
beforeEach(() => {
  calls = 0;
  failing = false;
  // Counted on the ladder alone, so the calendar's read of every module counts once.
  setMetricsCaller((db) => (db.includes("ladder") ? metrics(++calls, failing) : { ok: false, metrics: null, error: "not read here" }));
  setAnalysisCaller((_db, schema) => {
    calls += 1;
    return failing
      ? { ok: false, analysis: null, error: "timed out" }
      : { ok: true, error: null, analysis: { schema, n_records: calls, allocations: { path: null, error: null }, groups: {} } };
  });
});

type Mode = "paper" | "live";
const READS: Array<[string, (mode: Mode) => Promise<number | null>]> = [
  [
    "the performance read",
    async (mode) => {
      const r = await readModulePerformance(config, "ladder", "ALL", mode);
      return r.ok ? r.nRecords : null;
    },
  ],
  ["the calendar", async (mode) => (await readPnlCalendar(config, mode)).days[0]?.net ?? null],
  [
    "the analysis read",
    async (mode) => {
      const r = await readModuleAnalysis(config, "ladder", "ALL", mode);
      return r.ok ? r.nRecords : null;
    },
  ],
];

describe.each(READS)("%s", (_name, read) => {
  it("on a paper ledger answers the kept reading past its two minutes, and reads a new one once", async () => {
    expect(await read("paper")).toBe(1);
    vi.setSystemTime(Date.now() + PAST_TTL);
    expect(await read("paper")).toBe(1);
    await loadsSettled();
    expect(calls).toBe(2);
    expect(await read("paper")).toBe(2);
    expect(calls).toBe(2);
  });

  it("on a live ledger waits for the new reading past its two minutes", async () => {
    expect(await read("live")).toBe(1);
    vi.setSystemTime(Date.now() + PAST_TTL);
    expect(await read("live")).toBe(2);
  });

  it("never keeps a failed paper read, first or in place of a good one", async () => {
    failing = true;
    expect(await read("paper")).toBeNull();
    failing = false;
    expect(await read("paper")).toBe(2);
    vi.setSystemTime(Date.now() + PAST_TTL);
    failing = true;
    expect(await read("paper")).toBe(2);
    await loadsSettled();
    expect(await read("paper")).toBe(2);
  });

  it("on a failing live ledger asks once per two minutes, not once per poll", async () => {
    failing = true;
    await read("live");
    await read("live");
    expect(calls).toBe(1);
  });
});

describe("Compare › studies", () => {
  const answer = (n: number) => ({ ok: true, error: null, json: { ok: true, studies: [{ study: `item${n}`, comparable: true }] } });
  const first = async (studies: string[]) => (await readStudyCompare({ studies, fill: "model" })).data?.studies[0]?.study ?? null;

  it("serves the list while it is read again, and reads a comparison again before showing it", async () => {
    let n = 0;
    setStudyCompareCaller(async () => answer(++n));
    expect(await first([])).toBe("item1");
    expect(await first(["item7"])).toBe("item2");
    vi.setSystemTime(Date.now() + PAST_TTL);
    expect(await first([])).toBe("item1");
    await loadsSettled();
    expect(await first([])).toBe("item3");
    expect(await first(["item7"])).toBe("item4");
  });

  it("never keeps a read that timed out", async () => {
    setStudyCompareCaller(async () => ({ ok: false, json: null, error: "timed out" }));
    expect(await first([])).toBeNull();
    setStudyCompareCaller(async () => answer(5));
    expect(await first([])).toBe("item5");
  });
});
