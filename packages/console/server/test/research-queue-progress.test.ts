import { describe, expect, it } from "vitest";
import {
  readResearchQueue,
  resetResearchQueueCache,
  setResearchQueueCaller,
  shapeQueue,
  toProgress,
  TTL_MS,
} from "../src/services/researchQueueBridge.js";
import type { SpawnedJson } from "../src/services/moduleCli.js";

describe("the queue read", () => {
  it("shares a read still running past its TTL, and starts another once it has answered", async () => {
    let spawns = 0;
    let release!: (v: SpawnedJson) => void;
    setResearchQueueCaller(() => {
      spawns += 1;
      return new Promise((res) => (release = res));
    });
    try {
      const reads = [readResearchQueue(0), readResearchQueue(TTL_MS * 5)];
      expect(spawns).toBe(1);
      release({ ok: true, json: { ok: true, tasks: [], by_hand: [] }, error: null });
      expect((await Promise.all(reads)).every((r) => r.ok)).toBe(true);
      void readResearchQueue(TTL_MS * 5);
      expect(spawns).toBe(2);
    } finally {
      setResearchQueueCaller();
      resetResearchQueueCache();
    }
  });
});

const view = {
  file: "q3",
  job: "backtest-validate-meic",
  state: "running",
  phases: [
    { name: "decisions", done: 1, total: 3, unit: "replays", current: "vendor" },
    { name: "sessions", done: 2, total: 4, unit: "days", current: "2026-10-15" },
  ],
  fraction: 0.5,
  eta_s: 1800,
  rate: { phase: "sessions", seconds_each: 57.25 },
  age_s: 4,
  line: "decisions 1/3 replays (vendor) · sessions 2/4 days (2026-10-15) · ~00:30 remaining",
  note: null,
  started_at: 1000,
  updated_at: 1600,
};

describe("a job's progress (core.progress)", () => {
  it("renames the orchestrator's view and keeps every nested phase", () => {
    const p = toProgress(view);
    expect(p).toMatchObject({ file: "q3", state: "running", fraction: 0.5, etaSeconds: 1800, ageSeconds: 4 });
    expect(p?.rate).toEqual({ phase: "sessions", secondsEach: 57.25 });
    expect(p?.stepsAfter).toBeNull();
    expect(toProgress({ ...view, steps_after: 1 })?.stepsAfter).toBe(1);
    const nightly = toProgress({ ...view, origin: "scheduled", scheduled_job: "backtest-fetch" });
    expect([nightly?.origin, nightly?.scheduledJob]).toEqual(["scheduled", "backtest-fetch"]);
    expect(toProgress({ ...view, origin: "hand" })?.origin).toBe("hand");
    expect(toProgress({ ...view, origin: "elsewhere" })?.origin).toBeNull();
    expect(toProgress(view)?.origin).toBeNull();
    expect(toProgress({ ...view, rate: null })?.rate).toBeNull();
    expect(toProgress({ ...view, rate: { phase: "sessions", seconds_each: 0 } })?.rate).toBeNull();
    expect(p?.phases.map((ph) => `${ph.name} ${ph.done}/${ph.total} ${ph.current}`)).toEqual([
      "decisions 1/3 vendor",
      "sessions 2/4 2026-10-15",
    ]);
  });

  it("refuses a shapeless one and an unknown state", () => {
    expect(toProgress(null)).toBeNull();
    expect(toProgress({ job: "x" })).toBeNull();
    expect(toProgress({ ...view, state: "sleeping" })).toBeNull();
  });

  it("keeps each symbol's count in the job's order, and none without a split", () => {
    const by = { SPX: { done: 2, total: 4, share: 0.5 }, IWM: { done: 1, total: null, share: null } };
    expect(toProgress({ ...view, by_symbol: by })?.bySymbol).toEqual([
      { symbol: "SPX", done: 2, total: 4, share: 0.5 },
      { symbol: "IWM", done: 1, total: null, share: null },
    ]);
    expect(toProgress(view)?.bySymbol).toEqual([]);
  });

  it("carries where a failure stands and what the owner is asked, and neither from an older orchestrator", () => {
    const row = { id: 7, kind: "script", study: "reproduce", step: "item72", status: "failed" };
    const asked = { item72: { said: "a1 fail to pass", digest: "d" } };
    const shaped = (more: object) => shapeQueue({ ok: true, error: null, json: { ok: true, tasks: [{ ...row, ...more }] } }).data?.tasks[0];
    const now = shaped({ failure: { state: "open", by: null }, result: { log: "x", decision: asked } });
    expect([now?.failure, now?.result?.decision]).toEqual([{ state: "open", by: null }, "a1 fail to pass"]);
    const old = shaped({ result: { log: "x" } });
    expect([old?.failure, old?.result?.decision]).toEqual([null, null]);
    expect(shaped({ failure: { state: "odd" } })?.failure).toBeNull();
  });

  it("carries runs started by hand beside the queue's tasks", () => {
    const res = shapeQueue({
      ok: true,
      error: null,
      json: { ok: true, session_held: false, blackout: null, tasks: [], by_hand: [{ ...view, file: "backtest-run-meic-77" }] },
    });
    expect(res.ok && res.data?.byHand.map((p) => p.file)).toEqual(["backtest-run-meic-77"]);
  });
});
