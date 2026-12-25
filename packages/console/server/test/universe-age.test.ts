import { describe, it, expect } from "vitest";
import { judgeUniverseAge } from "../src/readers/universeAge.js";

/**
 * The universe age warning shows only when something is wrong. The reference for "a night was missed" is
 * the liquidity verdict's day: it runs at 18:57 ET, after the universe build (18:00) and the watchlist
 * sync (18:30), and only on trading days, so the console needs no trading calendar of its own.
 */

const NOW = new Date("2026-12-11T15:00:00Z"); // Friday 10:00 ET
const SYNC_OK = { at: "2026-12-10T23:30:00Z", action: "none", applied: false, verified: null, reason: null };

const base = {
  universeOn: true,
  watchlistOn: true,
  builtAt: "2026-12-10T23:00:00Z",
  sync: SYNC_OK,
  verdictDay: "2026-12-10",
  now: NOW,
};

describe("judgeUniverseAge", () => {
  it("says nothing when the build and the sync ran the night the verdict did", () => {
    expect(judgeUniverseAge(base).problems).toEqual([]);
  });

  it("flags a build older than the verdict's night", () => {
    const r = judgeUniverseAge({ ...base, builtAt: "2026-12-09T23:00:00Z" });
    expect(r.problems).toEqual(["universe not rebuilt since 2026-12-09"]);
  });

  it("judges the build's day in New York, not UTC", () => {
    // 00:30 UTC on the 11th is 19:30 ET on the 10th: the same night as the verdict.
    expect(judgeUniverseAge({ ...base, builtAt: "2026-12-11T00:30:00Z" }).problems).toEqual([]);
  });

  it("flags a build more than four days old even when the verdict is stale too", () => {
    const r = judgeUniverseAge({ ...base, builtAt: "2026-12-06T23:00:00Z", verdictDay: "2026-12-06" });
    expect(r.problems).toEqual(["universe not rebuilt since 2026-12-06"]);
  });

  it("flags a universe that was never built", () => {
    expect(judgeUniverseAge({ ...base, builtAt: null }).problems).toEqual(["universe never built"]);
  });

  it("flags a refused sync with its reason", () => {
    const sync = { ...SYNC_OK, action: "refuse", reason: "would remove 9 of 12 universe names at once" };
    expect(judgeUniverseAge({ ...base, sync }).problems).toEqual(["watchlist not synced: would remove 9 of 12 universe names at once"]);
  });

  it("flags a write that did not read back as sent", () => {
    const sync = { ...SYNC_OK, action: "replace", applied: true, verified: false };
    expect(judgeUniverseAge({ ...base, sync }).problems).toEqual(["watchlist did not read back as sent"]);
  });

  it("flags a sync older than the verdict's night", () => {
    const sync = { ...SYNC_OK, at: "2026-12-09T23:30:00Z" };
    expect(judgeUniverseAge({ ...base, sync }).problems).toEqual(["watchlist not synced since 2026-12-09"]);
  });

  it("flags a sync that has no record", () => {
    expect(judgeUniverseAge({ ...base, sync: null }).problems).toEqual(["watchlist sync has no record yet"]);
  });

  it("judges nothing a switch has turned off", () => {
    expect(judgeUniverseAge({ ...base, universeOn: false, watchlistOn: false, builtAt: null, sync: null }).problems).toEqual([]);
  });
});

describe("readUniverseAge", () => {
  it("reads the files and the switches, and judges them", async () => {
    const fs = await import("node:fs");
    const os = await import("node:os");
    const path = await import("node:path");
    const { readUniverseAge } = await import("../src/readers/universeAge.js");
    const tmp = fs.mkdtempSync(path.join(os.tmpdir(), "console-universe-age-"));
    const mr = path.join(tmp, "market-report");
    fs.mkdirSync(path.join(mr, "universe"), { recursive: true });
    fs.mkdirSync(path.join(mr, "liquidity"), { recursive: true });
    fs.writeFileSync(path.join(mr, "universe", "universe.json"), JSON.stringify({ built_at: "2026-12-09T23:00:00Z" }));
    fs.writeFileSync(path.join(mr, "universe", "watchlist-sync.json"), JSON.stringify(SYNC_OK));
    fs.writeFileSync(path.join(mr, "liquidity", "verdicts.json"), JSON.stringify({ updated_on: "2026-12-10" }));
    const orch = path.join(tmp, "config.json");
    fs.writeFileSync(orch, JSON.stringify({ market_report: { universe: true, universe_watchlist: true } }));
    const config = { paths: { orchestratorConfig: orch, marketReportDir: mr, technicalsDir: path.join(tmp, "t") } };
    const r = readUniverseAge(config as never, NOW);
    expect(r.problems).toEqual(["universe not rebuilt since 2026-12-09"]);
    expect(r.builtDay).toBe("2026-12-09");
    expect(r.syncDay).toBe("2026-12-10");
  });
});
