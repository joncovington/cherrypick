import { describe, it, expect, beforeAll } from "vitest";
import fs from "node:fs";
import os from "node:os";
import path from "node:path";
import type { ConsoleConfig } from "../src/config.js";
import type { Verdict } from "@console/shared";
import { armStandings, readRetiredArms, retiredSince, standingsFor } from "../src/readers/armStatus.js";
import { resetVerdictCache, setVerdictCaller } from "../src/services/verdictBridge.js";

/**
 * The arm filters hide what a module's own config retires. Each module spells its registry its own
 * way (`arms`, `books`, `profiles`), and a missing file must hide nothing rather than fail.
 */

let config: ConsoleConfig;

beforeAll(() => {
  const tmp = fs.mkdtempSync(path.join(os.tmpdir(), "console-armstatus-"));
  const cfgDir = path.join(tmp, "config");
  fs.mkdirSync(cfgDir, { recursive: true });
  const write = (name: string, doc: unknown) => fs.writeFileSync(path.join(cfgDir, name), JSON.stringify(doc));
  write("flies.json", { arms: { control: {}, callwall: { enabled: false }, "range-high": { enabled: true } } });
  write("meic.risk.json", {
    profiles: { control: { enabled: true }, "live-minus-otmfloor": { enabled: false }, "gex-open": { enabled: false } },
  });
  write("bwb.json", { books: { control: {}, wall: { enabled: false } } });
  write("curve.json", { books: { control: {}, hook: { enabled: false, _note: "retired" } } });
  fs.writeFileSync(path.join(cfgDir, "pmcc.json"), "{ not json");
  config = {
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
      meicRiskConfig: path.join(cfgDir, "meic.risk.json"),
      fliesConfig: path.join(cfgDir, "flies.json"),
    },
  };
});

describe("retired arms, from each module's own config", () => {
  it("lists exactly the arms declared enabled: false, whatever the registry is called", () => {
    const { retired } = readRetiredArms(config);
    expect(retired.flies).toEqual(["callwall"]);
    expect(retired.meic).toEqual(["gex-open", "live-minus-otmfloor"]);
    expect(retired.bwb).toEqual(["wall"]);
    expect(retired.curve).toEqual(["hook"]);
  });

  it("hides nothing for a module whose config is missing or unreadable", () => {
    const { retired } = readRetiredArms(config);
    expect(retired.pmcc).toEqual([]);
    expect(retired.contango).toEqual([]);
  });
});

describe("each arm's standing: trading, retired or history", () => {
  it("history outranks retired, retired outranks trading", () => {
    const s = armStandings(
      ["strat_test:iron_condor", "strat_test:double_calendar", "advised:x:double_calendar"],
      new Set(["strat_test:iron_condor", "strat_test:double_calendar"]),
      new Map([
        ["strat_test:double_calendar", "2026-10-15"],
        ["advised:x:double_calendar", "2026-10-15"],
      ]),
    );
    expect(s.get("strat_test:iron_condor")).toEqual({ kind: "trading", since: null });
    expect(s.get("strat_test:double_calendar")).toEqual({ kind: "retired", since: "2026-10-15" });
    expect(s.get("advised:x:double_calendar")).toEqual({ kind: "history", since: null });
  });

  it("an unknown registry makes nothing history", () => {
    expect(armStandings(["gone"], null, new Map()).get("gone")).toEqual({ kind: "trading", since: null });
  });

  const verdict = (arms: Array<{ arm: string; retired: string | null }>) => {
    resetVerdictCache();
    setVerdictCaller(() => ({ ok: true, verdict: { arms } as unknown as Verdict, error: null }));
  };

  it("takes earnings' retired dates from its report, by the report's arm tag", async () => {
    verdict([
      { arm: "strat_test:double_calendar", retired: "2026-10-15" },
      { arm: "strat_test:iron_fly", retired: null },
    ]);
    expect([...(await retiredSince(config, "earnings"))]).toEqual([["strat_test:double_calendar", "2026-10-15"]]);
  });

  it("retires nothing on earnings when its report is unavailable", async () => {
    resetVerdictCache();
    setVerdictCaller(() => ({ ok: false, verdict: null, error: "stubbed" }));
    expect((await retiredSince(config, "earnings")).size).toBe(0);
  });

  it("reads every other module's enabled: false, with no date", async () => {
    expect([...(await retiredSince(config, "flies"))]).toEqual([["callwall", null]]);
    expect((await retiredSince(config, "ladder")).size).toBe(0);
  });

  it("reads automations' retired date on each automation, and calendars' friday twins", async () => {
    const dir = path.dirname(config.paths.fliesConfig);
    fs.writeFileSync(
      path.join(dir, "automations.json"),
      JSON.stringify({ automations: { a: { retired: "2026-11-21", enabled: false }, b: { retired: false }, c: {} } }),
    );
    fs.writeFileSync(path.join(dir, "calendars.json"), JSON.stringify({ books: { control: {}, wide: { enabled: false } } }));
    expect([...(await retiredSince(config, "automations"))]).toEqual([["a", "2026-11-21"]]);
    expect([...(await retiredSince(config, "calendars"))]).toEqual([
      ["wide", null],
      ["friday:wide", null],
    ]);
  });

  it("never rejects: a throwing report retires nothing", async () => {
    resetVerdictCache();
    setVerdictCaller(() => {
      throw new Error("boom");
    });
    expect((await retiredSince(config, "earnings")).size).toBe(0);
    resetVerdictCache();
  });

  it("joins the registry and the retired list for each tag asked for", async () => {
    const s = await standingsFor(config, "flies", ["callwall", "control"], retiredSince(config, "flies"));
    expect(s.get("callwall")).toEqual({ kind: "retired", since: null });
    expect(s.get("control")?.kind).not.toBe("retired");
  });
});
