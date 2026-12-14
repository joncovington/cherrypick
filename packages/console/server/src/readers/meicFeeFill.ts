/**
 * The fee a settled MEIC condor would have paid, where its own fee was never recorded (#1858).
 *
 * The fees are known before a trade is placed, so a row with a gross and no fee takes the fee
 * schedule's figure until the broker's is written over it (`docs/conventions/money-layout.md`).
 * Core computes it (`python -m cherrypick.core.feefill`), which runs only when a ledger holds such a
 * row. Each new read-only handle on a ledger with `ic_trades` gets a temporary view of the same name:
 * SQLite resolves `temp` before `main`, so every reader's `ic_trades` reads `fees` as the recorded
 * fee or the fill, and a `fee_estimated` column (1 on a filled live row, the only one marked). A row
 * core cannot price keeps `fees` NULL and stays n/r (`meicNet.FEES_MISSING`). The handle is reopened
 * when the ledger changes (`db.ts`), so a recorded fee replaces the fill on the next read.
 */

import type Database from "better-sqlite3";
import { addOpenHook, evictPooledDb } from "./db.js";
import { spawnModuleCliAsync } from "../services/moduleCli.js";

export type FeeFill = { fee: number; estimated: boolean };

/** Where the fills come from: core's command by default; a test sets its own. */
type FillSource = (dbPath: string) => Promise<Record<string, FeeFill>>;

async function coreFills(dbPath: string): Promise<Record<string, FeeFill>> {
  const out = await spawnModuleCliAsync(["-m", "cherrypick.core.feefill", "--db", dbPath], "fee fill unavailable: install cherrypick.core");
  if (!out.ok || out.json === null || typeof out.json !== "object") return {};
  return out.json as Record<string, FeeFill>;
}

let source: FillSource = coreFills;

/**
 * The last fills per ledger, keyed by the fee-less rows they were asked for. Core is never waited
 * on during a read: a handle opened before its fills arrive reads those rows n/r (as before this
 * fill existed), and the answer drops the handle so the next read installs them.
 */
const fillCache = new Map<string, { key: string; fills: Record<string, FeeFill> }>();
const pending = new Map<string, Promise<void>>();

/** Replace the fill source (tests), or restore core's with no argument; either clears the cache. */
export function setFeeFillSource(next?: FillSource): void {
  source = next ?? coreFills;
  fillCache.clear();
  pending.clear();
}

/** Settles when every fill asked for so far has arrived (tests). */
export async function feeFillsSettled(): Promise<void> {
  await Promise.all([...pending.values()]);
}

function askCore(dbPath: string, key: string): void {
  if (pending.has(dbPath)) return;
  const run = source(dbPath)
    .catch(() => ({}))
    .then((fills) => {
      fillCache.set(dbPath, { key, fills });
      pending.delete(dbPath);
      evictPooledDb(dbPath);
    });
  pending.set(dbPath, run);
}

function columnsOf(db: Database.Database): string[] {
  return (db.prepare("PRAGMA main.table_info(ic_trades)").all() as Array<{ name: string }>).map((c) => c.name);
}

const quote = (name: string): string => `"${name.replace(/"/g, '""')}"`;

/**
 * Install the view on `db` whenever its ledger has `ic_trades` with `pnl` and `fees`, so `fees` and
 * `fee_estimated` read the same way on every MEIC handle; core is asked for fills (in the background)
 * only when a settled row lacks its fee. A ledger without `ic_order_id` has nothing to key a fill on: its view reads the
 * recorded fee alone.
 */
export function installFeeFill(db: Database.Database, dbPath: string): void {
  const cols = columnsOf(db);
  if (!cols.includes("pnl") || !cols.includes("fees")) return;
  db.exec("CREATE TEMP TABLE IF NOT EXISTS meic_fee_fill (ic_order_id TEXT PRIMARY KEY, fee REAL NOT NULL, estimated INTEGER NOT NULL)");
  db.exec("DELETE FROM temp.meic_fee_fill");
  const keyed = cols.includes("ic_order_id");
  if (keyed) {
    const ids = (
      db.prepare("SELECT ic_order_id FROM main.ic_trades WHERE pnl IS NOT NULL AND fees IS NULL ORDER BY ic_order_id").all() as Array<{
        ic_order_id: string | null;
      }>
    ).map((r) => String(r.ic_order_id));
    if (ids.length > 0) {
      const key = ids.join("\n");
      const cached = fillCache.get(dbPath);
      if (cached?.key !== key) askCore(dbPath, key);
      const put = db.prepare("INSERT OR REPLACE INTO temp.meic_fee_fill VALUES (?, ?, ?)");
      for (const [id, f] of Object.entries(cached?.fills ?? {})) put.run(id, f.fee, f.estimated ? 1 : 0);
    }
  }
  const fill = (col: string) => (keyed ? `(SELECT f.${col} FROM temp.meic_fee_fill f WHERE f.ic_order_id = t.ic_order_id)` : "NULL");
  const select = cols.map((c) => (c === "fees" ? `COALESCE(t.fees, ${fill("fee")}) AS fees` : `t.${quote(c)}`));
  db.exec("DROP VIEW IF EXISTS temp.ic_trades");
  db.exec(
    `CREATE TEMP VIEW ic_trades AS SELECT ${select.join(", ")},` +
      ` CASE WHEN t.fees IS NULL THEN COALESCE(${fill("estimated")}, 0) ELSE 0 END AS fee_estimated` +
      " FROM main.ic_trades t",
  );
}

addOpenHook(installFeeFill);

/** True when a row read through the view stands on an estimated (live) fee. */
export function feeEstimated(r: Record<string, unknown>): boolean {
  return Number(r["fee_estimated"] ?? 0) === 1;
}
