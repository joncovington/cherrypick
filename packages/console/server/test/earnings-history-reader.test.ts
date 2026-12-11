import { describe, it, expect, beforeEach } from "vitest";
import fs from "node:fs";
import os from "node:os";
import path from "node:path";
import type { ConsoleConfig } from "../src/config.js";
import { historyStats, isHistorySymbol, readEarningsHistory } from "../src/readers/earningsHistory.js";
import { fullStraddlePct } from "../src/readers/earningsCalendar.js";

/**
 * The earnings history reader renames `fetch_earnings_history.py`'s file and sums the reports that have
 * both a straddle and a reaction. What it must get right: the fields carried across, a report without a
 * straddle or a reaction left out of the sums, the shares, an absent file read as not present, and a
 * symbol that is not a ticker never reaching a path.
 */

let tmp: string;
let config: ConsoleConfig;

const ROW = (date: string, over: Record<string, unknown> = {}) => ({
  date,
  timing: "amc",
  source: "dolt",
  open_pct: -1,
  high_pct: 2,
  low_pct: -3,
  close_pct: 1,
  straddle_pct: 4,
  expiration: "2026-03-20",
  ...over,
});

beforeEach(() => {
  tmp = fs.mkdtempSync(path.join(os.tmpdir(), "console-earnings-history-"));
  config = { paths: { technicalsDir: path.join(tmp, "technicals") } } as unknown as ConsoleConfig;
  const dir = path.join(tmp, "technicals", "earnings-calendar", "history");
  fs.mkdirSync(dir, { recursive: true });
  fs.writeFileSync(
    path.join(dir, "COST.json"),
    JSON.stringify({
      symbol: "COST",
      built_at: "2026-12-11T00:20:00+00:00",
      yahoo: "read",
      reports: [
        ROW("2025-03-06", { source: "yahoo", close_pct: -6, low_pct: -8, high_pct: -2 }), // outside on both counts
        ROW("2025-05-29"), // inside on both
        ROW("2025-09-25", { close_pct: -2, low_pct: -4.5 }), // closed inside, traded outside
        ROW("2024-05-30", { straddle_pct: null }), // no chain: left out of the sums
        { date: "2026-12-10", timing: "amc", source: "dolt", skipped: "no prices" },
      ],
    }),
  );
});

describe("readEarningsHistory", () => {
  it("carries each report across, the source and the skipped reason included", () => {
    const p = readEarningsHistory(config, "COST");
    expect(p.present).toBe(true);
    expect(p.reports).toHaveLength(5);
    expect(p.reports[0]).toMatchObject({ date: "2025-03-06", source: "yahoo", closePct: -6, straddlePct: 4, expiration: "2026-03-20" });
    expect(p.reports[4]).toMatchObject({ date: "2026-12-10", skipped: "no prices", closePct: null, straddlePct: null });
  });

  it("sums only the reports with a straddle and a reaction", () => {
    const s = readEarningsHistory(config, "COST").stats;
    expect(s.n).toBe(3);
    expect(s.avgStraddlePct).toBe(4);
    expect(s.avgMovePct).toBe(3); // |-6|, 1, |-2|
    expect(s.closedInside).toBeCloseTo(2 / 3);
    expect(s.tradedInside).toBeCloseTo(1 / 3);
    expect(s.medianRatio).toBe(0.5); // 1.5, 0.25, 0.5
  });

  it("reads an absent file as not present", () => {
    const p = readEarningsHistory(config, "NKE");
    expect(p.present).toBe(false);
    expect(p.reports).toEqual([]);
    expect(p.stats.n).toBe(0);
    expect(p.stats.avgStraddlePct).toBeNull();
  });

  it("never turns a symbol that is not a ticker into a path", () => {
    expect(isHistorySymbol("BRK.B")).toBe(true);
    expect(isHistorySymbol("../COST")).toBe(false);
    expect(isHistorySymbol("cost")).toBe(false);
    expect(readEarningsHistory(config, "..\\COST").present).toBe(false);
  });
});

describe("historyStats", () => {
  it("is empty, not zero, with nothing to sum", () => {
    expect(historyStats([])).toEqual({
      n: 0,
      avgStraddlePct: null,
      avgMovePct: null,
      closedInside: null,
      tradedInside: null,
      medianRatio: null,
    });
  });
});

describe("fullStraddlePct", () => {
  it("is the calendar's expected move over 0.85, as the broker shows it", () => {
    expect(fullStraddlePct(14.45)).toBe(17);
    expect(fullStraddlePct(null)).toBeNull();
  });
});
