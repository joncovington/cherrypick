import { afterEach, beforeEach, describe, expect, it } from "vitest";
import fs from "node:fs";
import os from "node:os";
import path from "node:path";
import Fastify, { type FastifyInstance } from "fastify";
import type { ConsoleConfig } from "../src/config.js";
import { closePooledDbs } from "../src/readers/db.js";
import { ladderLiveAccounts, ladderLiveBlock } from "../src/readers/ladderLive.js";
import { registerModuleRoutes } from "../src/routes/modules.js";
import { resetLadderDayCache, setLadderDayCaller } from "../src/services/ladderDayBridge.js";
import { resetLadderLiveStatusCache, setLadderLiveCaller } from "../src/services/ladderLiveBridge.js";
import { openLot, populatedLiveLedger, emptyLiveLedger } from "./ladderLiveFixture.js";

/**
 * The ladder on a second real account. Every live route reads the account `?login=` names, from its own
 * ledger and through the module's own `--login`; a login the ladder's config does not name is refused, so
 * the main account's money is never shown under another account's name. Every number is invented.
 */

let root: string;
let ladderDir: string;
let config: ConsoleConfig;
let app: FastifyInstance;
let argvs: string[][];
let statusFor: Array<string | null>;

const writeJson = (rel: string, doc: unknown) => {
  fs.mkdirSync(path.dirname(path.join(root, rel)), { recursive: true });
  fs.writeFileSync(path.join(root, rel), JSON.stringify(doc));
};

beforeEach(async () => {
  root = fs.mkdtempSync(path.join(os.tmpdir(), "console-ladder-accounts-"));
  ladderDir = path.join(root, "data", "ladder");
  fs.mkdirSync(ladderDir, { recursive: true });
  config = { paths: { ladderDir, cherrypick: root, orchestratorConfig: path.join(root, "config.json") } } as unknown as ConsoleConfig;
  writeJson("config.json", { broker: { logins: [{ name: "margin" }, { name: "spare" }] } });
  writeJson("config/ladder.json", {
    live: { enabled: true, symbols: ["SOXL"], lot_dollars: 300, disarm_at: "20:00", session_start: "09:35" },
    live_accounts: { margin: { enabled: true, symbols: ["TQQQ"] }, spare: { enabled: false }, "alpaca.paper": { enabled: true } },
  });
  populatedLiveLedger(ladderDir).close();
  const other = emptyLiveLedger(path.join(ladderDir, "margin"));
  openLot(other, "session:TQQQ:2026-10-15:9", { quantity: 3 });
  other.close();
  argvs = [];
  statusFor = [];
  setLadderDayCaller((a) => {
    argvs.push(a);
    return { ok: true, json: { ok: true }, error: null };
  });
  setLadderLiveCaller((login) => {
    statusFor.push(login);
    return {
      ok: true,
      json: {
        ok: true,
        dry_run: true,
        ready: false,
        gates: [{ name: "live.enabled", ok: true, reason: "on", blocks: "all" }],
        account: login === null ? "****1111" : "****2222",
      },
      error: null,
    };
  });
  app = Fastify();
  registerModuleRoutes(app, config);
  await app.ready();
});

afterEach(async () => {
  await app.close();
  closePooledDbs();
  setLadderDayCaller();
  setLadderLiveCaller();
  resetLadderDayCache();
  resetLadderLiveStatusCache();
});

const get = (url: string) => app.inject({ method: "GET", url });

const READS = [
  "/api/ladder/live",
  "/api/ladder/live/status",
  "/api/ladder/live/day",
  "/api/ladder/live/held",
  "/api/ladder/live/arms",
  "/api/ladder/live/decisions",
  "/api/ladder/live/performance",
  "/api/ladder/live/costs",
  "/api/ladder/live/changes",
  "/api/ladder/live/sold",
  "/api/ladder/live/sold/lot?id=session:TQQQ:2026-10-14:1",
];
const withLogin = (url: string, login: string) => `${url}${url.includes("?") ? "&" : "?"}login=${encodeURIComponent(login)}`;

describe("which accounts the ladder has", () => {
  it("names a login that is enabled or has a ledger, and never a paper pair or a login the suite does not list", () => {
    expect(ladderLiveAccounts(config)).toEqual(["margin"]);
    emptyLiveLedger(path.join(ladderDir, "spare")).close();
    expect(ladderLiveAccounts(config)).toEqual(["margin", "spare"]);
    writeJson("config.json", {});
    expect(ladderLiveAccounts(config)).toEqual([]);
  });

  it("gives an account its own settings with the four shared ones, and never the main account's limits", () => {
    const doc = JSON.parse(fs.readFileSync(path.join(root, "config", "ladder.json"), "utf-8")) as Record<string, unknown>;
    expect(ladderLiveBlock(doc, "margin")).toEqual({ disarm_at: "20:00", session_start: "09:35", enabled: true, symbols: ["TQQQ"] });
    expect(ladderLiveBlock(doc)["lot_dollars"]).toBe(300);
  });
});

describe("the live routes read one account", () => {
  it("the ledger is the named account's, and the main one's without a name", async () => {
    const main = (await get("/api/ladder/live")).json();
    expect(main).toMatchObject({ login: "main", accounts: ["main", "margin"] });
    expect(main.openLots).toHaveLength(2);
    const other = (await get("/api/ladder/live?login=margin")).json();
    expect(other).toMatchObject({ login: "margin", accounts: ["main", "margin"] });
    expect(other.openLots.map((l: { quantity: number }) => l.quantity)).toEqual([3]);
  });

  it("the module is asked about that login on every read, with that login's ledger", async () => {
    for (const url of READS) expect((await get(withLogin(url, "margin"))).statusCode, url).toBe(200);
    expect(statusFor).toEqual(["margin"]);
    expect(argvs).toHaveLength(READS.length - 2);
    for (const a of argvs) {
      expect(a.join(" ")).toContain("--login margin");
      expect(a[a.indexOf("--live-db") + 1]).toBe(path.join(ladderDir, "margin", "live_trades.db"));
    }
  });

  it("asks as before with no login, and one account's answer is never served for the other", async () => {
    for (const url of READS) await get(withLogin(url, "margin"));
    argvs = [];
    for (const url of READS) expect((await get(url)).statusCode, url).toBe(200);
    expect(statusFor).toEqual(["margin", null]);
    expect(argvs).toHaveLength(READS.length - 2);
    for (const a of argvs) {
      expect(a).not.toContain("--login");
      expect(a[a.indexOf("--live-db") + 1]).toBe(path.join(ladderDir, "live_trades.db"));
    }
    expect((await get("/api/ladder/live/status")).json().account).toBe("****1111");
    expect((await get("/api/ladder/live/status?login=margin")).json().account).toBe("****2222");
  });

  it("refuses a login the ladder's config does not name, and reads nothing", async () => {
    for (const login of ["other", "spare", "alpaca.paper", "../margin", "margin --x"])
      for (const url of READS) {
        const res = await get(withLogin(url, login));
        expect(res.statusCode, `${url} ${login}`).toBe(404);
        expect(Object.keys(res.json())).toEqual(["error"]);
      }
    expect((await get("/api/ladder/live?login=margin&login=other")).statusCode).toBe(404);
    expect([argvs, statusFor]).toEqual([[], []]);
  });
});
