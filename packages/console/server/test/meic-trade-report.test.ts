import { describe, it, expect, beforeEach, afterEach } from "vitest";
import fs from "node:fs";
import os from "node:os";
import path from "node:path";
import type { ConsoleConfig } from "../src/config.js";
import { readTradeReport } from "../src/readers/tradeReport.js";

/** The MEIC trade-report reader: the mode's own file as written, never the other mode's, and a
 *  missing file said so. */

let tmp: string;
let config: ConsoleConfig;

beforeEach(() => {
  tmp = fs.mkdtempSync(path.join(os.tmpdir(), "trade-report-"));
  fs.mkdirSync(path.join(tmp, "meic"), { recursive: true });
  config = { port: 0, paths: { cherrypick: tmp, meicDir: path.join(tmp, "meic") } } as unknown as ConsoleConfig;
});

afterEach(() => fs.rmSync(tmp, { recursive: true, force: true }));

function write(mode: string, doc: unknown) {
  fs.writeFileSync(path.join(tmp, "meic", `trade_report-${mode}.json`), JSON.stringify(doc));
}

const scope = (mode: string, name: string) => ({ scope: { mode, name }, headline: { trades: 3, net: 12.5 } });

describe("readTradeReport", () => {
  it("paper and live never cross", () => {
    write("paper", { mode: "paper", as_of: "2026-12-15", scopes: [scope("paper", "arms")] });
    write("live", { mode: "live", as_of: "2026-12-14", scopes: [scope("live", "bp-10k · XSP")] });
    const paper = readTradeReport(config, "paper");
    const live = readTradeReport(config, "live");
    expect(paper.mode).toBe("paper");
    expect(paper.scopes.map((s) => s.scope.name)).toEqual(["arms"]);
    expect(live.mode).toBe("live");
    expect(live.scopes.map((s) => s.scope.name)).toEqual(["bp-10k · XSP"]);
    expect(live.scopes[0]?.headline).toEqual({ trades: 3, net: 12.5 });
  });

  it("refuses a file whose scopes are the other mode's", () => {
    write("live", { mode: "live", as_of: null, scopes: [scope("paper", "arms")] });
    const live = readTradeReport(config, "live");
    expect(live.scopes).toEqual([]);
    expect(live.reason).toMatch(/not live/);
  });

  it("absent file says so", () => {
    write("paper", { mode: "paper", as_of: "2026-12-15", scopes: [scope("paper", "arms")] });
    const live = readTradeReport(config, "live");
    expect(live.scopes).toEqual([]);
    expect(live.reason).toMatch(/no live report yet/);
    fs.writeFileSync(path.join(tmp, "meic", "trade_report-paper.json"), "{not json");
    expect(readTradeReport(config, "paper").reason).toMatch(/cannot be read/);
  });
});
