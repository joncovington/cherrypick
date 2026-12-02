/**
 * pmcc's arm cells say which arms its config no longer holds (`core.registry`, #1579), so the page
 * lists them on their own by the config's word, never by a name. An unknown registry marks nothing.
 */
import fs from "node:fs";
import os from "node:os";
import path from "node:path";
import Database from "better-sqlite3";
import { describe, expect, it } from "vitest";

import type { ConsoleConfig } from "../src/config.js";
import { CURRENT_ERA, readPmcc } from "../src/readers/pmcc.js";

const SCHEMA = path.join(__dirname, "fixtures", "pmcc-ledger-schema.sql");

function setup(registry: string | null): ConsoleConfig {
  const dir = fs.mkdtempSync(path.join(os.tmpdir(), "pmcc-history-"));
  const db = new Database(path.join(dir, "paper_trades.db"));
  db.exec(fs.readFileSync(SCHEMA, "utf-8"));
  const insert = db.prepare(
    `INSERT INTO pmcc_positions (position_id, symbol, arm, status, entry_session, gross_pnl, fees, roll_count, era,
                                 long_expiration, long_strike, short_expiration, short_strike)
     VALUES (?, 'XSP', ?, 'closed', '2026-10-05', 10, 1, 0, ?, '2026-12-18', 100, '2026-12-11', 110)`,
  );
  for (const arm of ["shield", "keltner", "advised:tv-floor"]) insert.run(`XSP:${arm}:2026-10-05`, arm, CURRENT_ERA);
  db.close();
  if (registry !== null) fs.writeFileSync(path.join(dir, "pmcc.json"), registry);
  return {
    port: 0,
    paths: { pmccDir: dir, fliesConfig: path.join(dir, "flies.json"), pmccConfigCandidates: [path.join(dir, "pmcc.json")] },
  } as unknown as ConsoleConfig;
}

const flags = (config: ConsoleConfig) => Object.fromEntries(readPmcc(config).arms.map((a) => [a.arm, a.history]));

describe("pmcc's history arms", () => {
  it("marks every arm the config does not hold, whatever its name", () => {
    expect(flags(setup(JSON.stringify({ books: { shield: {}, control: { enabled: false } } })))).toEqual({
      shield: false,
      keltner: true,
      "advised:tv-floor": true,
    });
  });

  it("marks nothing where the config cannot say", () => {
    expect(flags(setup(null))).toEqual({ shield: false, keltner: false, "advised:tv-floor": false });
    expect(flags(setup("{not json"))).toEqual({ shield: false, keltner: false, "advised:tv-floor": false });
  });
});
