import { beforeAll, describe, expect, it, vi } from "vitest";
import fs from "node:fs";
import os from "node:os";
import path from "node:path";
import Database from "better-sqlite3";
import type { ConsoleConfig } from "../src/config.js";
import { readEarningsRecord } from "../src/readers/earningsRecord.js";
import { setVerdictCaller } from "../src/services/verdictBridge.js";

setVerdictCaller(() => ({ ok: false, verdict: null, error: "stubbed" }));

/**
 * The set-apart clause is the reader's own guard, not the registry's: the registry (`earnings.json`
 * `strategies`) books every name as `strat_test:<strategy>` and never lists a twin, but a registry
 * that did hold one must still not pool it. The registry is stubbed to hold a twin here, so the
 * advised clause is the only thing that leaves the twin out of the pooled figures.
 */
vi.mock("../src/readers/armStatus.js", async (importOriginal) => ({
  ...(await importOriginal<typeof import("../src/readers/armStatus.js")>()),
  registryArms: () => new Set(["strat_test:iron_fly", "advised:pead-gate-off:iron_fly"]),
}));

const SCHEMA = fs.readFileSync(path.join(__dirname, "fixtures", "earnings-ledger-schema.sql"), "utf-8");
const at = (day: string) => Date.parse(`${day}T18:00:00Z`) / 1000;
let config: ConsoleConfig;

beforeAll(() => {
  const tmp = fs.mkdtempSync(path.join(os.tmpdir(), "console-earnings-regtwin-"));
  const dir = path.join(tmp, "earnings");
  fs.mkdirSync(dir);
  const db = new Database(path.join(dir, "paper_trades.db"));
  db.exec(SCHEMA);
  const ins = db.prepare(
    `INSERT INTO trades (order_id, strategy, symbol, expiration, entry_credit, pnl, opened_at, closed_at, quantity,
       entry_cost, exit_cost, status, arm)
     VALUES (?, 'iron_fly', 'ZM', '2026-10-17', 1, ?, ?, ?, 1, 1, 1, 'closed', ?)`,
  );
  ins.run("a", 100, at("2026-10-13"), at("2026-10-14"), "strat_test:iron_fly"); // net 98
  ins.run("t", -300, at("2026-10-13"), at("2026-10-14"), "advised:pead-gate-off:iron_fly"); // net -302
  db.close();
  config = { paths: { earningsDir: dir, orchestratorConfig: path.join(tmp, "none.json") } } as unknown as ConsoleConfig;
});

describe("a registry that holds an advised arm", () => {
  it("still leaves the twin out of the pooled figures", async () => {
    const { all } = await readEarningsRecord(config, { era: "ALL", flagged: false });
    expect(all).toEqual({ strategies: 1, trades: 1, net: 98 });
  });
});
