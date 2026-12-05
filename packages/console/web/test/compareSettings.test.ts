import { describe, it, expect } from "vitest";
import type { BuilderSchema } from "@console/shared";
import FIXTURE from "./fixtures/builderSchema.json";
import { sameCount, settingRows, weekdayWords } from "../src/pages/Compare/compareSettings";
import { MAX_RUNS, parseRuns, runParam, runWhen, type RunRef } from "../src/lib/runRef";

/** Compare › settings (#1733): which runs the address names, and their settings row by row. Invented specs only. */

const SCHEMA = FIXTURE as unknown as BuilderSchema;
const W = SCHEMA.words!;

const SPREAD = {
  symbol: "QQQ",
  expiry: { kind: "between", min: 5, max: 9 },
  entry: { kind: "trigger", trigger: { at: "10:30" } },
  weekdays: [4],
  legs: [
    { name: "L1", action: "STO", qty: 1, side: "put", strike: { rule: "delta", target: 0.2 } },
    { name: "L2", action: "BTO", qty: 1, side: "put", strike: { rule: "from_leg", leg: "L1", points: -5 } },
  ],
  gates: [{ gate: "rsi", max: 30 }],
  exit: {},
  size: { contracts: 1 },
};

const row = (rows: ReturnType<typeof settingRows>, key: string) => rows.find((r) => r.key === key)!;

describe("the runs the address names", () => {
  it("reads each kind, checked by shape, and drops the rest and any repeat", () => {
    const refs = parseRuns([
      "library:library-2611010900-c1:base",
      "library:library-2611010900-c1:width=x1.5",
      "automation:iron-condor-1345",
      "run:builder-iron-condor-1345-2611151730",
      "library:library-x:base",
      "library:library-2611010900-c1:--id",
      "automation:../etc",
      "run:builder-mine-26111517",
      "run:builder-../etc-2611151730",
      "other:x",
      "automation:iron-condor-1345",
    ]);
    expect(refs).toEqual<RunRef[]>([
      { kind: "library", result: "library-2611010900-c1", point: "base" },
      { kind: "library", result: "library-2611010900-c1", point: "width=x1.5" },
      { kind: "automation", name: "iron-condor-1345" },
      { kind: "run", name: "iron-condor-1345", run: "builder-iron-condor-1345-2611151730" },
    ]);
    expect(refs.map(runParam)).toEqual([
      "library:library-2611010900-c1:base",
      "library:library-2611010900-c1:width=x1.5",
      "automation:iron-condor-1345",
      "run:builder-iron-condor-1345-2611151730",
    ]);
  });

  it("reads a Builder run's time from its name", () => {
    expect(runWhen("builder-iron-condor-1345-2611151730")).toBe("26-11-15 17:30");
  });

  it("keeps no more runs than the page sets side by side, A to F", () => {
    expect(MAX_RUNS).toBe(6);
    const many = Array.from({ length: MAX_RUNS + 3 }, (_, i) => `automation:a${i}`);
    expect(parseRuns(many)).toHaveLength(MAX_RUNS);
  });
});

describe("the settings, row by row", () => {
  it("words each section in the Builder's own words, a missing setting as none", () => {
    const rows = settingRows(W, SCHEMA, [SPREAD]);
    expect(rows.map((r) => r.section)).toEqual(["TRADE", "TRADE", "TRADE", "ENTRY", "ENTRY", "ENTRY", "FILTERS", "SIZE"]);
    expect(row(rows, "symbol").values).toEqual(["QQQ"]);
    expect(row(rows, "days").values).toEqual(["Fridays"]);
    expect(row(rows, "skips").values).toEqual(["none"]);
    expect(row(rows, "gate:rsi:0").label).toBe("RSI");
    expect(row(rows, "gate:rsi:0").values[0]).toMatch(/^RSI\(14\) .*30/);
    expect(row(rows, "legs").values[0]).toMatch(/^sell /);
    expect(row(rows, "legs").values[0]).not.toContain("QQQ");
    expect(row(rows, "expiry").values[0]).toMatch(/5/);
  });

  it("marks a value that differs from the first run, the first never", () => {
    const stopped = { ...SPREAD, symbol: "SPX", exit: { stop_credit_multiple: 2 } };
    const rows = settingRows(W, SCHEMA, [SPREAD, SPREAD, stopped]);
    expect(row(rows, "symbol").differs).toEqual([false, false, true]);
    const stop = row(rows, "exit:stop_credit_multiple");
    expect(stop.label).toBe("Stop loss, credit trades");
    expect(stop.values[0]).toBe("none");
    expect(stop.differs).toEqual([false, false, true]);
    expect(sameCount(rows)).toBe(rows.filter((r) => !r.differs.some(Boolean)).length);
    const back = settingRows(W, SCHEMA, [SPREAD, stopped, SPREAD]);
    expect(row(back, "symbol").differs).toEqual([false, true, false]);
  });

  it("lines filters up by kind, so the same filters in another order read the same", () => {
    const two = {
      ...SPREAD,
      gates: [
        { gate: "rsi", max: 30 },
        { gate: "gap_pct", min: 1 },
      ],
    };
    const swapped = {
      ...SPREAD,
      gates: [
        { gate: "gap_pct", min: 1 },
        { gate: "rsi", max: 30 },
      ],
    };
    const rows = settingRows(W, SCHEMA, [two, swapped]);
    expect(rows.filter((r) => r.section === "FILTERS").every((r) => !r.differs[1])).toBe(true);
    const third = settingRows(W, SCHEMA, [
      SPREAD,
      {
        ...SPREAD,
        gates: [
          { gate: "rsi", max: 30 },
          { gate: "rsi", min: 5 },
        ],
      },
    ]);
    expect(row(third, "gate:rsi:1").values[0]).toBe("none");
    expect(row(third, "gate:rsi:1").differs).toEqual([false, true]);
  });

  it("compares what the page shows: the same rule spelled in another key order reads the same", () => {
    const reordered = { ...SPREAD, expiry: { max: 9, min: 5, kind: "between" } };
    expect(settingRows(W, SCHEMA, [SPREAD, reordered]).every((r) => !r.differs[1])).toBe(true);
  });

  it("gives size, limits and skipped events rows of their own, so none hides among the same", () => {
    const limited = { ...SPREAD, size: { contracts: 2 }, limits: { max_open: 3 }, skip_events: { labels: ["FOMC"] } };
    const rows = settingRows(W, SCHEMA, [SPREAD, limited]);
    expect(row(rows, "size").differs).toEqual([false, true]);
    expect(row(rows, "limit:max_open").differs).toEqual([false, true]);
    expect(row(rows, "skips").differs).toEqual([false, true]);
  });

  it("reads a run whose settings could not be read as a dash, never as a difference", () => {
    const rows = settingRows(W, SCHEMA, [SPREAD, null]);
    expect(row(rows, "symbol").values).toEqual(["QQQ", "—"]);
    expect(rows.every((r) => !r.differs[1])).toBe(true);
    const unreadFirst = settingRows(W, SCHEMA, [null, SPREAD]);
    expect(row(unreadFirst, "symbol").values).toEqual(["—", "QQQ"]);
    expect(unreadFirst.every((r) => !r.differs.some(Boolean))).toBe(true);
    const againstB = settingRows(W, SCHEMA, [null, SPREAD, { ...SPREAD, symbol: "SPX" }]);
    expect(row(againstB, "symbol").differs).toEqual([false, false, true]);
  });
});

describe("the days it enters", () => {
  it("says every weekday, or the days by name", () => {
    expect(weekdayWords([0, 1, 2, 3, 4])).toBe("every weekday");
    expect(weekdayWords(undefined)).toBe("every weekday");
    expect(weekdayWords([4])).toBe("Fridays");
    expect(weekdayWords([0, 2, 4])).toBe("Mondays, Wednesdays and Fridays");
    expect(weekdayWords([4, 4])).toBe("Fridays");
    expect(weekdayWords([4, 7])).toBe("Fridays");
    expect(weekdayWords([4, 0])).toBe("Mondays and Fridays");
    expect(weekdayWords([])).toBe("no day");
    expect(weekdayWords([7])).toBe("no day");
  });
});
