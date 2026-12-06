import { afterEach, describe, expect, it } from "vitest";
import Database from "better-sqlite3";
import fs from "node:fs";
import os from "node:os";
import path from "node:path";
import { loadConfig } from "../src/config.js";
import { closePooledDbs } from "../src/readers/db.js";
import { readMeicDeepAnalytics } from "../src/readers/meic.js";

const SCHEMA = fs.readFileSync(path.join(__dirname, "fixtures", "meic-ledger-schema.sql"), "utf-8");

afterEach(() => closePooledDbs());

describe("MEIC's weekday breakdown (#1739)", () => {
  it("runs as the week does, not by name", () => {
    const dir = fs.mkdtempSync(path.join(os.tmpdir(), "console-meic-weekday-"));
    const db = new Database(path.join(dir, "paper_trades.db"));
    db.exec(SCHEMA);
    const base = loadConfig();
    const config = { ...base, paths: { ...base.paths, meicDir: dir } };
    // Fri 12-04, Mon 11-30, Wed 12-02, Tue 12-01, Thu 12-03: by name they would read Fri, Mon, Thu, Tue, Wed.
    ["2026-12-04", "2026-11-30", "2026-12-02", "2026-12-01", "2026-12-03"].forEach((day, i) => {
      db.prepare(
        `INSERT INTO ic_trades (ic_order_id, trade_date, arm, symbol, status, pnl, fees, net_credit, quantity,
           wing_width, entry_time, call_delta_at_entry, created_at, updated_at)
         VALUES (?, ?, 'bp-25k', 'SPX', 'expired', 10, 1, 1.0, 1, 5, ?, 0.1, ?, ?)`,
      ).run(`w${String(i)}`, day, `${day}T12:00:00`, `${day}T12:00:00`, `${day}T16:00:00`);
    });
    const deep = readMeicDeepAnalytics(config, "paper", { day: null, symbol: null, profile: null, era: "ALL" });
    expect(deep.byWeekday.map((r) => r.bucket)).toEqual(["Mon", "Tue", "Wed", "Thu", "Fri"]);
    db.close();
  });
});
