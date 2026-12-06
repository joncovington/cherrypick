import { describe, expect, it } from "vitest";
import { shapeReport } from "../src/services/studyReportBridge.js";

/** A study's long run (#1770) comes through the bridge renamed and shape-checked. Invented figures. */

const year = (extra: Record<string, unknown> = {}) => ({
  year: 2022,
  sessions: "every day from May",
  n: 120,
  net: -310.5,
  drawdown: -900,
  market: "falling, volatile",
  ...extra,
});

const table = (extra: Record<string, unknown> = {}) => ({
  arm: "wide",
  years: [year()],
  all: { years: 1, n: 120, net: -310.5, drawdown: -900 },
  left_out: [{ from: "2023-01-01", before: null }],
  ...extra,
});

describe("study report long run", () => {
  it("carries each file's tables, renamed", () => {
    const r = shapeReport({ ok: true, error: null, json: { ok: true, long_run: [{ file: "results.json", arms: [table()] }] } });
    expect(r.data!.longRun).toEqual([
      {
        file: "results.json",
        arms: [
          {
            arm: "wide",
            years: [
              {
                year: 2022,
                sessions: "every day from May",
                n: 120,
                net: -310.5,
                drawdown: -900,
                market: "falling, volatile",
                against: null,
              },
            ],
            all: { years: 1, n: 120, net: -310.5, drawdown: -900, against: null },
            leftOut: [{ from: "2023-01-01", before: null }],
          },
        ],
        bills: null,
      },
    ]);
  });

  it("carries a yearly study's years against bills, its baseline and its floor", () => {
    const yearly = table({
      years: [
        year({ against: { words: "fell short, a hard year", held: false } }),
        year({ year: 2023, against: { words: "too few trades", held: null } }),
      ],
      all: { years: 2, n: 120, net: -310.5, drawdown: -900, against: { words: "held in 0 of 1; 0 of 1 hard", held: false } },
    });
    const r = shapeReport({
      ok: true,
      error: null,
      json: { ok: true, long_run: [{ file: "r.json", arms: [yearly], bills: { baseline: "control", min_trades: 20 } }] },
    });
    const t = r.data!.longRun[0]!;
    expect(t.bills).toEqual({ baseline: "control", minTrades: 20 });
    expect(t.arms[0]!.years.map((y) => y.against)).toEqual([
      { words: "fell short, a hard year", held: false },
      { words: "too few trades", held: null },
    ]);
    expect(t.arms[0]!.all.against).toEqual({ words: "held in 0 of 1; 0 of 1 hard", held: false });
  });

  it("reads no against or bills it cannot read", () => {
    const odd = table({ years: [year({ against: { words: "held", held: "yes" } }), year({ year: 2023, against: { held: true } })] });
    const r = shapeReport({
      ok: true,
      error: null,
      json: { ok: true, long_run: [{ file: "r.json", arms: [odd], bills: { baseline: "control" } }] },
    });
    const t = r.data!.longRun[0]!;
    expect(t.arms[0]!.years.map((y) => y.against)).toEqual([null, null]);
    expect(t.bills).toBeNull();
  });

  it("drops a year, an arm or a file it cannot read, and reads none from an older orchestrator", () => {
    const r = shapeReport({
      ok: true,
      error: null,
      json: {
        ok: true,
        long_run: [
          { file: "a.json", arms: [table({ years: [year({ net: "lots" }), year({ year: 2023 })] })] },
          { file: "b.json", arms: [table({ years: [] }), table({ all: {} })] },
          "not a table",
        ],
      },
    });
    expect(r.data!.longRun.map((t) => [t.file, t.arms.map((a) => a.years.map((y) => y.year))])).toEqual([["a.json", [[2023]]]]);
    expect(shapeReport({ ok: true, error: null, json: { ok: true } }).data!.longRun).toEqual([]);
  });

  it("counts the years itself when the whole-run row does not, and keeps where a left-out part ends", () => {
    const r = shapeReport({
      ok: true,
      error: null,
      json: {
        ok: true,
        long_run: [{ file: "r.json", arms: [table({ all: { net: 5 }, left_out: [{ from: "2023-01-01", before: "2024-01-01" }] })] }],
      },
    });
    const arm = r.data!.longRun[0]!.arms[0]!;
    expect(arm.all).toEqual({ years: 1, n: null, net: 5, drawdown: null, against: null });
    expect(arm.leftOut).toEqual([{ from: "2023-01-01", before: "2024-01-01" }]);
  });
});
