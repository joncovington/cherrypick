import { describe, it, expect, beforeEach, afterEach } from "vitest";
import fs from "node:fs";
import os from "node:os";
import path from "node:path";
import type { ConsoleConfig } from "../src/config.js";
import { EARNINGS_REPORT, readTradeReport } from "../src/readers/tradeReport.js";

/** The earnings trade-report reader: earnings' own paper file as written, picked by arm, never MEIC's
 *  file, and no pooled scope to fall back on. */

let tmp: string;
let config: ConsoleConfig;

beforeEach(() => {
  tmp = fs.mkdtempSync(path.join(os.tmpdir(), "earnings-trade-report-"));
  for (const d of ["meic", "earnings"]) fs.mkdirSync(path.join(tmp, d), { recursive: true });
  config = {
    port: 0,
    paths: { cherrypick: tmp, meicDir: path.join(tmp, "meic"), earningsDir: path.join(tmp, "earnings") },
  } as unknown as ConsoleConfig;
});

afterEach(() => fs.rmSync(tmp, { recursive: true, force: true }));

function write(dir: string, doc: unknown) {
  fs.writeFileSync(path.join(tmp, dir, "trade_report-paper.json"), JSON.stringify(doc));
}

const scope = (name: string, trades = 3) => ({
  scope: { mode: "paper", name, arm: name },
  headline: { trades },
  footnote: { trades },
});

const read = (arm: string | null = null) => readTradeReport(config, "paper", arm, null, EARNINGS_REPORT);

describe("readTradeReport for earnings", () => {
  it("serves the asked arm, else the first, with the list of scopes", () => {
    write("earnings", {
      mode: "paper",
      as_of: "2026-12-18",
      scopes: [scope("strat_test:iron_condor", 26), scope("strat_test:iron_fly", 29)],
    });
    expect(read("strat_test:iron_fly").report?.scope.name).toBe("strat_test:iron_fly");
    expect(read().report?.scope.name).toBe("strat_test:iron_condor");
    expect(read("unknown").report?.scope.name).toBe("strat_test:iron_condor");
    expect(read().scopes.map((s) => [s.name, s.trades])).toEqual([
      ["strat_test:iron_condor", 26],
      ["strat_test:iron_fly", 29],
    ]);
  });

  it("never reads MEIC's file", () => {
    write("meic", { mode: "paper", as_of: "2026-12-18", scopes: [scope("arms")] });
    const got = read();
    expect(got.report).toBeNull();
    expect(got.reason).toMatch(/earnings-trade-report/);
  });

  it("refuses a file that is not paper", () => {
    write("earnings", { mode: "live", as_of: null, scopes: [{ ...scope("x"), scope: { mode: "live", name: "x" } }] });
    expect(read().report).toBeNull();
    expect(read().reason).toMatch(/not paper/);
  });
});
