import { describe, it, expect, beforeAll } from "vitest";
import fs from "node:fs";
import os from "node:os";
import path from "node:path";
import type { ConsoleConfig } from "../src/config.js";
import { armStandings, readRetiredArms, retiredArmsOf } from "../src/readers/armStatus.js";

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

  it("matches earnings' retired dates on the strategy, the tag's last part", () => {
    const r = retiredArmsOf(config, "earnings", ["strat_test:double_calendar", "strat_test:iron_fly"], new Map([["double_calendar", "2026-10-15"]]));
    expect([...r]).toEqual([["strat_test:double_calendar", "2026-10-15"]]);
  });

  it("retires nothing on earnings when its report is unavailable", () => {
    expect(retiredArmsOf(config, "earnings", ["strat_test:double_calendar"], null).size).toBe(0);
  });

  it("reads every other module's enabled: false, with no date", () => {
    expect([...retiredArmsOf(config, "flies", ["control", "callwall"], null)]).toEqual([["callwall", null]]);
    expect(retiredArmsOf(config, "ladder", ["control"], null).size).toBe(0);
  });
});
