import { describe, it, expect } from "vitest";
import type { LibraryResult, LibraryRow } from "@console/shared";
import {
  NO_FILTERS,
  daysOf,
  filterCountOf,
  hasStopOrTarget,
  places,
  firstSentence,
  saveName,
  shapeWords,
  randomOf,
  shownIdeas,
  signalKindOf,
  structureOf,
  tabCounts,
} from "../src/pages/Backtest/libraryView";

/** The library tab's reading (#1733), on invented candidates only. */

const put = (name: string, action: string, extra = {}) => ({
  name,
  action,
  qty: 1,
  side: "put",
  strike: { rule: "delta", target: 0.2 },
  ...extra,
});
const call = (name: string, action: string, extra = {}) => ({
  name,
  action,
  qty: 1,
  side: "call",
  strike: { rule: "delta", target: 0.2 },
  ...extra,
});

const SPREAD = {
  symbol: "QQQ",
  expiry: { kind: "between", min: 5, max: 9 },
  entry: {
    kind: "trigger",
    trigger: { signal: { kind: "range", only_when: [{ kind: "cross" }, { kind: "gap" }] }, window: { open: "10:30", close: "10:45" } },
  },
  legs: [put("short_put", "STO"), put("long_put", "BTO")],
  exit: { profit_target_pct: 50 },
};
const CONDOR = {
  symbol: "SPX",
  expiry: { kind: "dte", days: 0 },
  entry: { kind: "time", at: "13:00", window: 5 },
  legs: [put("a", "BTO"), put("b", "STO"), call("c", "STO"), call("d", "BTO")],
  exit: {},
};

function row(id: string, over: Partial<LibraryRow> = {}): LibraryRow {
  return {
    id,
    words: id,
    trades: 64,
    sessions: 60,
    net: 100,
    net_stressed: 50,
    passes: true,
    rank: { read: "ranked", sharpe: 0.2, dsr: 0.5 },
    placebo: null,
    automation: SPREAD,
    why_not: null,
    ...over,
  };
}

function result(name: string, rows: LibraryRow[], over: Partial<LibraryResult> = {}): LibraryResult {
  return {
    name,
    symbol: "QQQ",
    licensed: false,
    generated_at: "2026-11-02T09:00:00-05:00",
    candidate: { id: "c1", name: "n", title: name, mechanism: null, sources: null },
    signal: true,
    automations_refused: null,
    rows,
    declared: [],
    ...over,
  };
}

describe("a setting's facts, from its automation", () => {
  it("names the structure from the legs, in either spelling", () => {
    expect(structureOf(SPREAD)).toBe("put spread");
    expect(structureOf(CONDOR)).toBe("iron condor");
    expect(structureOf({ legs: [{ name: "x", right: "C", side: -1 }] })).toBe("short call");
    expect(structureOf({ legs: [put("n", "STO"), put("f", "BTO", { expiry: "far" })] })).toBe("calendar");
    expect(
      structureOf({ legs: [put("a", "STO"), put("b", "BTO", { expiry: "far" }), call("c", "STO"), call("d", "BTO", { expiry: "far" })] }),
    ).toBe("double calendar");
    expect(structureOf(null)).toBe("—");
  });

  it("reads the entry's kind, its filters, its exits and its days", () => {
    expect(signalKindOf(SPREAD)).toBe("range");
    expect(signalKindOf(CONDOR)).toBe("enters at a time");
    expect(signalKindOf({ entry: { kind: "orb" } })).toBe("opening range");
    expect(filterCountOf(SPREAD)).toBe(2);
    expect(filterCountOf(CONDOR)).toBe(0);
    expect(hasStopOrTarget(SPREAD)).toBe(true);
    expect(hasStopOrTarget(CONDOR)).toBe(false);
    expect(daysOf(SPREAD)).toEqual([5, 9]);
    expect(daysOf(CONDOR)).toEqual([0, 0]);
  });
});

describe("the tabs, the filters and the sort", () => {
  const worth = result("library-2611010900-c1", [
    row("base", { passes: false, rank: { read: "ranked", sharpe: 0, dsr: 0.1 } }),
    row("width=x2", { net: 900, rank: { read: "ranked", sharpe: 0.3, dsr: 0.8 } }),
  ]);
  const condor = result("library-2611010900-c2", [row("base", { automation: CONDOR, rank: { read: "ranked", sharpe: 0.3, dsr: 0.9 } })], {
    symbol: "SPX",
  });
  const declared = result("library-2611010900-c3", [row("base")], { declared: ["base"] });
  const out = result("library-2611010900-c4", [row("base", { passes: false })]);
  const all = [worth, condor, declared, out];

  it("counts each idea on its tabs, one with a declared setting and another to look at on both", () => {
    expect(tabCounts(all)).toEqual({ worth: 2, declared: 1, out: 1 });
    const both = result("library-2611010900-c8", [row("base"), row("width=x2")], { declared: ["base"] });
    expect(tabCounts([both])).toEqual({ worth: 1, declared: 1, out: 0 });
  });

  it("shows an idea when any of its settings matches, with only the settings that match", () => {
    const shown = shownIdeas(all, "worth", { ...NO_FILTERS, tradesMin: 10 }, "rank");
    expect(shown.map((i) => i.result.name)).toEqual([condor.name, worth.name]);
    const spreads = shownIdeas(all, "worth", { ...NO_FILTERS, structure: "put spread" }, "rank");
    expect(spreads.map((i) => i.result.name)).toEqual([worth.name]);
    const thin = shownIdeas(
      [result("library-2611010900-c5", [row("base", { trades: 5 }), row("width=x2", { trades: 40 })])],
      "worth",
      { ...NO_FILTERS, tradesMin: 30 },
      "rank",
    );
    expect(thin[0]!.rows.map((r) => r.id)).toEqual(["width=x2"]);
    expect(shownIdeas(all, "worth", { ...NO_FILTERS, filters: "2 or more", daysMax: 4 }, "rank")).toEqual([]);
  });

  it("keeps the candidate as published first, then its settings best ranked first", () => {
    const three = result("library-2611010900-c6", [
      row("stop_credit_multiple=2", { rank: { read: "ranked", sharpe: 0, dsr: 0.2 } }),
      row("width=x2", { rank: { read: "ranked", sharpe: 0, dsr: 0.7 } }),
      row("base", { rank: { read: "too few", sharpe: null, dsr: null } }),
    ]);
    expect(shownIdeas([three], "worth", NO_FILTERS, "rank")[0]!.rows.map((r) => r.id)).toEqual([
      "base",
      "width=x2",
      "stop_credit_multiple=2",
    ]);
  });

  it("a setting whose automation could not be read meets no filter that reads one", () => {
    const blind = result("library-2611010900-c7", [row("base", { automation: null })]);
    expect(shownIdeas([blind], "worth", { ...NO_FILTERS, structure: "put spread" }, "rank")).toEqual([]);
    expect(shownIdeas([blind], "worth", { ...NO_FILTERS, tradesMin: 1 }, "rank")).toHaveLength(1);
  });

  it("reads a setting the placebo did not replay as not run on a signal entry, a fixed time otherwise", () => {
    const signal = result("library-2611010900-c9", [row("base", { placebo: null })]);
    expect(randomOf(signal, signal.rows[0]!)).toBe("not run");
    const fixed = { ...signal, signal: false };
    expect(randomOf(fixed, fixed.rows[0]!)).toBe("fixed time");
    expect(randomOf(signal, row("x", { placebo: { answer: "yes" } }))).toBe("yes");
  });

  it("sorts ideas by their best setting", () => {
    expect(shownIdeas(all, "worth", NO_FILTERS, "net").map((i) => i.result.name)).toEqual([worth.name, condor.name]);
  });

  it("says a ranked point's place", () => {
    const ranking = [
      { result: "a", point: "base" },
      { result: "b", point: "base" },
    ];
    expect(places(ranking).get("b base")).toBe("2nd of 2 ranked");
    expect(places(ranking).get("c base")).toBeUndefined();
  });

  it("names a save after the candidate and its setting, in letters the module accepts", () => {
    const r = result("library-2611010900-c1", [row("base")], {
      candidate: { id: "c1", name: "friday put/spread", title: "t", mechanism: null, sources: null },
    });
    expect(saveName(r, row("base"))).toBe("friday-put-spread");
    expect(saveName(r, row("width=x1.5"))).toBe("friday-put-spread-width-x1.5");
    expect(firstSentence("A wide first hour. Then more.")).toBe("A wide first hour.");
    expect(shapeWords(SPREAD)).toBe("put spread · 5–9 days");
  });
});
