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

const scope = (mode: string, name: string, arm?: string, symbol?: string) => ({
  scope: { mode, name, arm, symbol },
  headline: { trades: 3, net: 12.5 },
  footnote: { trades: 3 },
});

describe("readTradeReport", () => {
  it("paper and live never cross", () => {
    write("paper", { mode: "paper", as_of: "2026-12-15", scopes: [scope("paper", "arms")] });
    write("live", { mode: "live", as_of: "2026-12-14", scopes: [scope("live", "bp-10k · XSP", "bp-10k", "XSP")] });
    const paper = readTradeReport(config, "paper");
    const live = readTradeReport(config, "live");
    expect(paper.mode).toBe("paper");
    expect(paper.report?.scope.name).toBe("arms");
    expect(live.mode).toBe("live");
    expect(live.report?.scope.name).toBe("bp-10k · XSP");
    expect(live.report?.headline).toEqual({ trades: 3, net: 12.5 });
  });

  it("refuses a file whose scopes are the other mode's", () => {
    write("live", { mode: "live", as_of: null, scopes: [scope("paper", "arms")] });
    const live = readTradeReport(config, "live");
    expect(live.report).toBeNull();
    expect(live.reason).toMatch(/not live/);
  });

  it("never serves a backtest's scopes as paper or live", () => {
    write("paper", { mode: "paper", as_of: null, scopes: [scope("backtest", "hold · judged", "hold")] });
    const paper = readTradeReport(config, "paper");
    expect(paper.report).toBeNull();
    expect(paper.reason).toMatch(/not paper/);
  });

  it("absent file says so", () => {
    write("paper", { mode: "paper", as_of: "2026-12-15", scopes: [scope("paper", "arms")] });
    const live = readTradeReport(config, "live");
    expect(live.report).toBeNull();
    expect(live.reason).toMatch(/no live report yet/);
    fs.writeFileSync(path.join(tmp, "meic", "trade_report-paper.json"), "{not json, and longer");
    expect(readTradeReport(config, "paper").reason).toMatch(/cannot be read/);
  });

  it("returns one scope, picked by the header, and lists every scope", () => {
    write("paper", { mode: "paper", as_of: "2026-12-15", scopes: [scope("paper", "arms"), scope("paper", "bp-10k", "bp-10k")] });
    expect(readTradeReport(config, "paper", "bp-10k").report?.scope.name).toBe("bp-10k");
    expect(readTradeReport(config, "paper", "gone").report?.scope.name).toBe("arms");
    expect(readTradeReport(config, "paper").scopes.map((s) => s.name)).toEqual(["arms", "bp-10k"]);
    write("live", {
      mode: "live",
      as_of: null,
      scopes: [scope("live", "a · SPX", "a", "SPX"), scope("live", "b · SPX", "b", "SPX"), scope("live", "b · XSP", "b", "XSP")],
    });
    expect(readTradeReport(config, "live", "b", "XSP").report?.scope.name).toBe("b · XSP");
    expect(readTradeReport(config, "live", "b", "QQQ").report?.scope.name).toBe("b · SPX");
    expect(readTradeReport(config, "live", null, null).report?.scope.name).toBe("a · SPX");
  });
});
