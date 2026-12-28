import { beforeAll, describe, expect, it } from "vitest";
import fs from "node:fs";
import os from "node:os";
import path from "node:path";
import Database from "better-sqlite3";
import type { ConsoleConfig } from "../src/config.js";
import { isSettledClose, readEarningsAnalytics, readTrades } from "../src/readers/earnings.js";
import { readEarningsSummary } from "../src/readers/summary/earnings.js";
import { setVerdictCaller } from "../src/services/verdictBridge.js";

setVerdictCaller(() => ({ ok: false, verdict: null, error: "stubbed" }));

/**
 * A close counts only with a gross and a net, from the era's start on, in the ledger asked for; the held
 * count and the arms' count follow the registry, as the figures do.
 */
const SCHEMA = fs.readFileSync(path.join(__dirname, "fixtures", "earnings-ledger-schema.sql"), "utf-8");
const at = (day: string, hourUtc = 18) => Date.parse(`${day}T${String(hourUtc).padStart(2, "0")}:00:00Z`) / 1000;
const DAY = "2026-10-14";

let config: ConsoleConfig;

function seed(file: string, tag: string): void {
  const db = new Database(file);
  db.exec(SCHEMA);
  const ins = db.prepare(
    `INSERT INTO trades (order_id, strategy, symbol, expiration, entry_credit, pnl, opened_at, closed_at, quantity,
       entry_cost, exit_cost, status, arm)
     VALUES (?, 'iron_fly', 'ZM', '2026-10-17', 1, ?, ?, ?, 1, ?, ?, ?, ?)`,
  );
  const arm = "strat_test:iron_fly";
  ins.run(`${tag}-in`, 10, at("2026-10-13"), at(DAY), 1, 1, "closed", arm);
  // Opened before the era.
  ins.run(`${tag}-old`, 10, at("2026-09-01"), at(DAY), 1, 1, "closed", arm);
  // Closed with no net (no cost recorded) or no gross: not a close any tab counts.
  ins.run(`${tag}-nonet`, 10, at("2026-10-13"), at(DAY), null, null, "closed", arm);
  ins.run(`${tag}-nogross`, null, at("2026-10-13"), at(DAY), 1, 1, "closed", arm);
  // Open: one in a book the registry holds, one in a history book it does not.
  ins.run(`${tag}-open`, null, at(DAY), null, null, null, "open", arm);
  ins.run(`${tag}-hist`, null, at(DAY), null, null, null, "open", "strat_test:old_book");
  db.close();
}

beforeAll(() => {
  const tmp = fs.mkdtempSync(path.join(os.tmpdir(), "console-earnings-scope-"));
  const dir = path.join(tmp, "earnings");
  fs.mkdirSync(dir);
  seed(path.join(dir, "paper_trades.db"), "p");
  seed(path.join(dir, "earnings_trades.db"), "l");
  fs.writeFileSync(path.join(tmp, "orchestrator.json"), JSON.stringify({ data_epoch: { date: "2026-10-10", note: "era" } }));
  const configDir = path.join(tmp, "config");
  fs.mkdirSync(configDir);
  fs.writeFileSync(path.join(configDir, "earnings.json"), JSON.stringify({ strategies: { iron_fly: {}, iron_condor: {}, calendar: {} } }));
  config = {
    paths: {
      earningsDir: dir,
      orchestratorConfig: path.join(tmp, "orchestrator.json"),
      fliesConfig: path.join(configDir, "flies.json"),
      meicConfig: path.join(configDir, "meic.json"),
    },
  } as unknown as ConsoleConfig;
});

describe("which closes count", () => {
  const closes = (file: string, mode: "paper" | "live", since: string | null) =>
    readTrades(path.join(config.paths.earningsDir, file), mode, since)
      .filter(isSettledClose)
      .map((t) => t.orderId)
      .sort();

  it("leaves out an open trade and a close with no gross or no net", () => {
    expect(closes("paper_trades.db", "paper", null)).toEqual(["p-in", "p-old"]);
  });

  it("bounds them by the session they were entered, in the ledger asked for", () => {
    expect(closes("paper_trades.db", "paper", "2026-10-10")).toEqual(["p-in"]);
    expect(closes("earnings_trades.db", "live", "2026-10-10")).toEqual(["l-in"]);
  });
});

describe("earnings' registry books", () => {
  it("counts held positions only in the books the registry holds", () => {
    const a = readEarningsAnalytics(config, "paper", "ALL");
    expect(a.openPositions).toHaveLength(2);
    expect(a.kpis.held).toBe(1);
  });

  it("carries the registry's arm count, not the arms that happened to close", () => {
    const a = readEarningsAnalytics(config, "paper", "ALL");
    expect(a.kpis.strategiesActive).toBe(1);
    expect(a.kpis.arms).toBe(3);
  });

  it("says the registry's arm count in the summary note", async () => {
    const s = await readEarningsSummary(config, { mode: "paper", range: "day", day: DAY });
    expect(s.notes.some((n) => n.startsWith("The arms are the 3 strategy books"))).toBe(true);
  });
});
