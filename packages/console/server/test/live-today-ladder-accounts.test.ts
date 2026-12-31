import { afterEach, beforeEach, describe, expect, it } from "vitest";
import fs from "node:fs";
import os from "node:os";
import path from "node:path";
import Database from "better-sqlite3";
import Fastify, { type FastifyInstance } from "fastify";
import type { LiveTodayPayload } from "@console/shared";
import type { ConsoleConfig } from "../src/config.js";
import { readLiveToday } from "../src/readers/liveToday.js";
import { closePooledDbs } from "../src/readers/db.js";
import { readSystemHealth } from "../src/readers/system.js";
import { registerLiveRoutes } from "../src/routes/live.js";
import { resetLadderLiveMarksCache, setLadderCaller } from "../src/services/ladderBridge.js";
import { resetLadderLiveStatusCache, setLadderLiveCaller } from "../src/services/ladderLiveBridge.js";
import { resetMeicStatusCache, setMeicStatusCaller } from "../src/services/meicStatusBridge.js";
import { emptyLiveLedger, openLot, populatedLiveLedger, soldLot } from "./ladderLiveFixture.js";

/**
 * The Live page with the ladder in two real accounts: a card each, with its own account, arm, posture, folder
 * and mark. One account alone draws the card it always drew. Every number is invented.
 */

let root: string;
let ladderDir: string;
let config: ConsoleConfig;
let app: FastifyInstance;
let marked: string[][];

const writeJson = (rel: string, doc: unknown) => {
  fs.mkdirSync(path.dirname(path.join(root, rel)), { recursive: true });
  fs.writeFileSync(path.join(root, rel), JSON.stringify(doc));
};
const LIVE = { enabled: true, symbols: ["SOXL"], disarm_at: "20:00", dry_run: false, arm_persists: true };
const twoAccounts = (over: Record<string, unknown> = {}) =>
  writeJson("config/ladder.json", {
    live: LIVE,
    live_accounts: { margin: { enabled: true, symbols: ["TQQQ"], dry_run: true, arm_persists: true, ...over } },
  });

beforeEach(async () => {
  root = fs.mkdtempSync(path.join(os.tmpdir(), "console-live-ladders-"));
  ladderDir = path.join(root, "data", "ladder");
  const at = (d: string) => path.join(root, "data", d);
  config = {
    paths: {
      cherrypick: root,
      orchestratorConfig: path.join(root, "config.json"),
      streamCacheDb: path.join(root, "none.db"),
      ladderDir,
      meicDir: at("meic"),
      fliesDir: at("flies"),
      bwbDir: at("bwb"),
      earningsDir: at("earnings"),
      gexDir: at("gex"),
      manageDir: at("manage"),
      reviewDir: at("review"),
      watchdogLast: path.join(root, "watchdog.json"),
      fliesConfig: path.join(root, "config", "flies.json"),
      meicRiskConfig: path.join(root, "config", "risk.json"),
    },
  } as unknown as ConsoleConfig;
  writeJson("config.json", { modules: { ladder: { enabled: true } }, broker: { logins: [{ name: "margin" }] } });
  populatedLiveLedger(ladderDir).close();
  const other = emptyLiveLedger(path.join(ladderDir, "margin"));
  openLot(other, "session:TQQQ:2026-10-15:9", { quantity: 3, entry_value: -150 });
  other.close();
  marked = [];
  setLadderCaller(async (_db, _verb, extra) => {
    marked.push(extra ?? []);
    return { ok: false, json: null, error: "no marks here" };
  });
  setLadderLiveCaller((login) => ({
    ok: true,
    json: {
      ok: true,
      ready: false,
      gates: [{ name: "live.enabled", ok: true, reason: "on", blocks: "all" }],
      dry_run: login !== null,
      account: login === null ? "****1111" : "****2222",
    },
    error: null,
  }));
  setMeicStatusCaller(() => ({ ok: false, json: null, error: "not asked" }));
  app = Fastify();
  registerLiveRoutes(app, config);
  await app.ready();
});

afterEach(async () => {
  await app.close();
  closePooledDbs();
  setLadderCaller();
  setLadderLiveCaller();
  setMeicStatusCaller();
  resetLadderLiveMarksCache();
  resetLadderLiveStatusCache();
  resetMeicStatusCache();
});

const today = async () => (await app.inject({ method: "GET", url: "/api/live/today" })).json() as LiveTodayPayload;
const ladders = async () => (await today()).loops.filter((l) => l.loop.startsWith("ladder"));

describe("the ladder's cards on the Live page", () => {
  it("draws one per account, each with its own account, posture, switch, lots and link", async () => {
    twoAccounts({ enabled: false });
    const [main, margin] = await ladders();
    expect([main!.loop, margin!.loop]).toEqual(["ladder", "ladder.margin"]);
    expect([main!.account, margin!.account]).toEqual(["****1111", "****2222"]);
    expect([main!.arm.liveEnabled, margin!.arm.liveEnabled]).toEqual([true, false]);
    expect([main!.arm.symbol, margin!.arm.symbol]).toEqual(["SOXL", "TQQQ"]);
    expect([main!.open, margin!.open]).toEqual([2, 1]);
    expect(margin!.holding).toEqual({ lots: 1, shares: 3, cost: 150 });
    expect([main!.to, margin!.to]).toEqual(["/ladder/live", "/ladder/live?login=margin"]);
    expect(margin!.moduleEnabled).toBe(true);
  });

  it("each account's posture is its own: a dry run on one never softens the other", async () => {
    twoAccounts();
    expect((await ladders()).map((l) => l.dryRun)).toEqual(["live", "dry-run"]);
  });

  it("arming one leaves the other unarmed, and a standing arm needs that account's own setting", async () => {
    twoAccounts();
    writeJson("state/ladder.margin-live-arm.json", { date: "2026-01-05", persists: true, dry_run: true });
    const armed = async () => (await ladders()).map((l) => [l.arm.armed, l.arm.standing]);
    expect(await armed()).toEqual([
      [false, false],
      [true, true],
    ]);
    const system = () => Object.fromEntries(readSystemHealth(config).live.modules.map((m) => [m.id, m]));
    expect(system()["ladder.margin"]).toMatchObject({ liveEnabled: true, armedToday: true });
    expect(system()["ladder"]).toMatchObject({ liveEnabled: true, armedToday: false });
    twoAccounts({ arm_persists: false });
    expect((await armed())[1]).toEqual([false, false]);
    expect(system()["ladder.margin"]).toMatchObject({ armedToday: false });
  });

  it("marks each account from its own ledger, asking the module for that login", async () => {
    twoAccounts();
    await today();
    const asked = marked.map((a) => a.join(" ")).sort();
    expect(asked).toHaveLength(2);
    expect(asked.filter((a) => a.includes("--login margin"))).toHaveLength(1);
    expect(asked.find((a) => a.includes("--login margin"))).toContain(path.join("margin", "live_trades.db"));
  });

  it("counts every real account in the net of all loops, and never a paper one", () => {
    const paper = { enabled: true, symbols: ["TQQQ"], symbol: "XSP" };
    const at = new Date("2026-10-15T16:00:00Z");
    const suite = () => readLiveToday(config, at).suite;
    writeJson("config/ladder.json", { live: LIVE });
    const main = suite();
    expect(main.net).not.toBeNull();

    const other = emptyLiveLedger(path.join(ladderDir, "alpaca.paper"));
    soldLot(other, "session:TQQQ:2026-10-14:7");
    other.close();
    const second = new Database(path.join(ladderDir, "margin", "live_trades.db"));
    soldLot(second, "session:TQQQ:2026-10-14:8");
    second.close();
    writeJson("config/ladder.json", { live: LIVE, live_accounts: { margin: { enabled: true, symbols: ["TQQQ"] }, "alpaca.paper": paper } });
    writeJson("config/meic.json", { live_accounts: { "alpaca.paper": paper } });
    // Listed as a login too, which it never should be: a paper account stays out all the same.
    writeJson("config.json", {
      modules: { ladder: { enabled: true } },
      broker: { logins: [{ name: "margin" }, { name: "alpaca.paper" }] },
    });

    const both = suite();
    expect(both.net! - main.net!).toBeCloseTo(38.33, 2);
    expect(both.trades! - main.trades!).toBe(1);
    expect(both.summed).toContain("ladder.margin");
    expect(readLiveToday(config, at).loops.filter((l) => l.loop.includes("paper"))).toEqual([]);
  });

  it("is one card with no account named when the config names no other", async () => {
    writeJson("config/ladder.json", { live: LIVE });
    const all = await ladders();
    expect(all.map((l) => l.loop)).toEqual(["ladder"]);
    expect(all[0]).not.toHaveProperty("account");
    expect(all[0]!.to).toBe("/ladder/live");
  });
});
