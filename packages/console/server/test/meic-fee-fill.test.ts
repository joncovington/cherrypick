import { afterEach, describe, expect, it } from "vitest";
import fs from "node:fs";
import os from "node:os";
import path from "node:path";
import Database from "better-sqlite3";
import { closePooledDbs, withReadOnlyDb } from "../src/readers/db.js";
import { feeFillsSettled, setFeeFillSource } from "../src/readers/meicFeeFill.js";
import { meicTradeCash } from "../src/readers/meic.js";
import { FEES_MISSING, MEIC_NET } from "../src/readers/meicNet.js";

/**
 * A settled MEIC row with no recorded fee reads the fee schedule's fee (#1858): core's fills arrive
 * in the background, the handle is reopened, and every reader's `ic_trades` then carries them.
 */
const dirs: string[] = [];
afterEach(() => {
  closePooledDbs();
  for (const d of dirs.splice(0)) fs.rmSync(d, { recursive: true, force: true });
});

function ledger(): string {
  const dir = fs.mkdtempSync(path.join(os.tmpdir(), "console-fee-fill-"));
  dirs.push(dir);
  const file = path.join(dir, "trades.db");
  const db = new Database(file);
  db.exec("CREATE TABLE ic_trades (id INTEGER PRIMARY KEY, ic_order_id TEXT, pnl REAL, fees REAL, settlement_fees REAL)");
  // A: fee-less, priced by core. B: recorded. C: fee-less, core cannot price it.
  db.exec("INSERT INTO ic_trades VALUES (1, 'A', 100, NULL, NULL), (2, 'B', 50, 4, NULL), (3, 'C', 30, NULL, NULL)");
  db.close();
  return file;
}

type Row = { id: number; fees: number | null; fee_estimated: number; pnl: number };
const rows = (file: string) => withReadOnlyDb(file, [] as Row[], (db) => db.prepare("SELECT * FROM ic_trades ORDER BY id").all() as Row[]);

describe("the fee fill", () => {
  it("fills a fee-less row core can price, marks it only when live, and leaves the rest n/r", async () => {
    const file = ledger();
    const asked: string[] = [];
    setFeeFillSource(async (p) => {
      asked.push(p);
      return { A: { fee: 6.89, estimated: true } };
    });
    // Never waited on: the first read has no fills yet.
    expect(rows(file).map((r) => r.fees)).toEqual([null, 4, null]);
    await feeFillsSettled();
    const after = rows(file);
    expect(after.map((r) => [r.fees, r.fee_estimated])).toEqual([
      [6.89, 1],
      [4, 0],
      [null, 0],
    ]);
    expect(asked).toEqual([file]);
    // The net macro reads the fill; only the row core could not price stays missing.
    const t = withReadOnlyDb(
      file,
      {} as Record<string, unknown>,
      (db) => db.prepare(`SELECT SUM(${MEIC_NET}) AS net, ${FEES_MISSING} FROM ic_trades`).get() as Record<string, unknown>,
    );
    expect(t["net"]).toBeCloseTo(100 - 6.89 + 46);
    expect(t["fees_missing"]).toBe(1);
    // The history row says so on a live fill.
    expect(meicTradeCash(after[0] as unknown as Record<string, unknown>)).toMatchObject({ fees: 6.89, net: 93.11, feeEstimated: true });
    expect(meicTradeCash(after[1] as unknown as Record<string, unknown>).feeEstimated).toBe(false);
  });

  it("fills a paper row silently", async () => {
    const file = ledger();
    setFeeFillSource(async () => ({ A: { fee: 6.89, estimated: false } }));
    rows(file);
    await feeFillsSettled();
    expect(rows(file)[0]).toMatchObject({ fees: 6.89, fee_estimated: 0 });
  });

  it("does not ask core when every settled row has its fee", async () => {
    const file = ledger();
    const db = new Database(file);
    db.exec("UPDATE ic_trades SET fees = 1 WHERE fees IS NULL");
    db.close();
    let asked = 0;
    setFeeFillSource(async () => {
      asked += 1;
      return {};
    });
    rows(file);
    await feeFillsSettled();
    expect(asked).toBe(0);
  });
});
