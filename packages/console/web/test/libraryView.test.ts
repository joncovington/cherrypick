import { describe, it, expect } from "vitest";
import type {
  AutomationReadiness,
  BuilderAutomation,
  BuilderRuns,
  LibraryResult,
  LibraryRow,
  ResearchTask,
  VariantBatches,
} from "@console/shared";
import {
  NO_FILTERS,
  daysOf,
  filterCountOf,
  hasStopOrTarget,
  places,
  daysWords,
  firstSentence,
  saveName,
  safeUrl,
  selectionOf,
  settingLabel,
  adaptedWords,
  shapeWords,
  sourcesLabel,
  randomOf,
  insideOf,
  shownIdeas,
  signalKindOf,
  structureOf,
  tabCounts,
  handBuilt,
  ruleOf,
  stateWords,
  lastRunWords,
  failedRuns,
  tabOf,
  withTab,
  withAutomation,
  openOf,
  panelRuns,
  shownResult,
  withPicked,
  type LibraryFilters,
} from "../src/pages/Backtest/libraryView";
import { ordinal } from "../src/lib/format";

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

  it("leaves out an idea that one filter alone rules out, and keeps it at the filter's edge", () => {
    // SPREAD: QQQ, 5–9 days, a range signal with two filters, a target, 64 trades, its placebo not run.
    const one = { ...SPREAD, entry: { kind: "trigger", trigger: { signal: { kind: "range", only_when: [{ kind: "gap" }] } } } };
    const cases: Array<[Partial<LibraryFilters>, Partial<LibraryFilters>, LibraryRow["automation"]?]> = [
      [{ symbol: "SPX" }, { symbol: "QQQ" }],
      [{ daysMin: 10 }, { daysMin: 9 }],
      [{ daysMax: 4 }, { daysMax: 5 }],
      [{ signal: "gap" }, { signal: "range" }],
      [{ exits: "held to expiry" }, { exits: "stop or target" }],
      [{ filters: "none" }, { filters: "2 or more" }],
      [{ filters: "1" }, { filters: "2 or more" }],
      [{ filters: "2 or more" }, { filters: "1" }, one],
      [{ filters: "2 or more" }, { filters: "none" }, CONDOR],
      [{ random: "yes" }, { random: "not run" }],
      [{ tradesMin: 65 }, { tradesMin: 64 }],
      [{ daysMin: 0 }, { structure: "put spread" }, { ...SPREAD, expiry: {} }],
    ];
    for (const [out, kept, automation = SPREAD] of cases) {
      const idea = [result("library-2611010900-c1", [row("base", { automation })])];
      expect(shownIdeas(idea, "worth", { ...NO_FILTERS, ...out }, "rank"), JSON.stringify(out)).toEqual([]);
      expect(shownIdeas(idea, "worth", { ...NO_FILTERS, ...kept }, "rank"), JSON.stringify(kept)).toHaveLength(1);
    }
  });

  it("sorts by the most trades and by the newest result, never by name", () => {
    // Each pair's names sort the other way, so a sort that fell back to the name would show it.
    const many = result("library-2611010900-c9", [row("base", { trades: 90 })]);
    const few = result("library-2611010900-c1", [row("base", { trades: 10 })]);
    expect(shownIdeas([few, many], "worth", NO_FILTERS, "trades").map((i) => i.result.name)).toEqual([many.name, few.name]);
    const newer = result("library-2611030900-c9", [row("base")], { generated_at: "2026-11-03T09:00:00-05:00" });
    const older = result("library-2611010900-c1", [row("base")], { generated_at: "2026-11-01T09:00:00-05:00" });
    expect(shownIdeas([older, newer], "worth", NO_FILTERS, "newest").map((i) => i.result.name)).toEqual([newer.name, older.name]);
  });

  it("treats a setting that was not tested as it does one with too few trades", () => {
    const untested = { read: "not tested", why: "entered 0 of the 40 sessions open to it", sharpe: null, dsr: null } as const;
    const mixed = result("library-2611010900-c6", [
      row("base"),
      row("width=x2", { trades: 0, rank: untested }),
      row("stop_credit_multiple=2", { rank: { read: "ranked", sharpe: 0, dsr: 0.2 } }),
    ]);
    expect(shownIdeas([mixed], "worth", NO_FILTERS, "rank")[0]!.rows.map((r) => r.id)).toEqual([
      "base",
      "stop_credit_multiple=2",
      "width=x2",
    ]);
    expect(shownIdeas([mixed], "worth", { ...NO_FILTERS, tradesMin: 30 }, "rank")[0]!.rows.map((r) => r.id)).toEqual([
      "base",
      "stop_credit_multiple=2",
    ]);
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

  it("reads the control inside a signal's filters only where the setting keeps filters (#1792)", () => {
    expect(insideOf(row("base", { placebo: { answer: "yes" } }))).toBeNull();
    expect(insideOf(row("base", { placebo: { answer: "yes" }, placebo_filtered: null }))).toBeNull();
    expect(insideOf(row("base", { placebo_filtered: { answer: "not run" } }))).toBe("not run");
    expect(insideOf(row("base", { placebo_filtered: { answer: "no" } }))).toBe("no");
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
    const copy = result("library-2611010900-c1a1", [row("base")], {
      candidate: {
        id: "c1a1",
        name: "friday put/spread",
        title: "t",
        mechanism: null,
        sources: null,
        adapted: { from: "c1", change: "daily", words: "adapted: x" },
      },
    });
    expect(saveName(copy, row("base"))).toBe("friday-put-spread-daily");
    expect(saveName(copy, row("width=x1.5"))).toBe("friday-put-spread-daily-width-x1.5");
    expect(firstSentence("A wide first hour. Then more.")).toBe("A wide first hour.");
    expect(shapeWords(SPREAD)).toBe("put spread · 5–9 days");
  });

  it("keeps a save name short, starting on a letter or digit, and never empty", () => {
    const named = (name: string) =>
      result("library-2611010900-c1", [row("base")], { candidate: { id: "c1", name, title: "t", mechanism: null, sources: null } });
    expect(saveName(named("x".repeat(60)), row("base"))).toHaveLength(48);
    expect(saveName(named("--orb fade"), row("base"))).toBe("orb-fade");
    expect(saveName(named("///"), row("base"))).toBe("library");
  });

  it("keeps a long name's setting, so two settings never share a name", () => {
    const long = result("library-2611010900-c1", [row("base")], {
      candidate: { id: "c1", name: "y".repeat(60), title: "t", mechanism: null, sources: null },
    });
    const a = saveName(long, row("width=x1.5"));
    const b = saveName(long, row("width=x2"));
    expect(a).not.toBe(b);
    expect(a.endsWith("-width-x1.5")).toBe(true);
    expect(a.length).toBeLessThanOrEqual(48);
  });

  it("names the ticked settings by idea and links them to Compare › settings", () => {
    const a = result("library-2611010900-c1", [row("base"), row("width=x2", { words: "the width at 2x" })]);
    const b = result("library-2611010900-c2", [row("base")]);
    const untouched = result("library-2611010900-c3", [row("base")]);
    const board = { ok: true, results: [a, untouched, b], library_trials: 3, ranking: [], withheld: 0 };
    const s = selectionOf(board, new Set([`${b.name} base`, `${a.name} width=x2`, `${a.name} base`]));
    expect(s.count).toBe(3);
    expect(s.named).toBe(`${a.name}: as published, the width at 2x; ${b.name}: as published`);
    expect(s.href).toBe(
      "/compare/settings?r=library%3Alibrary-2611010900-c1%3Abase&r=library%3Alibrary-2611010900-c1%3Awidth%3Dx2&r=library%3Alibrary-2611010900-c2%3Abase",
    );
    expect(selectionOf(board, new Set(["library-2611099900-c1 base"])).count).toBe(0);
  });

  it("links a source only at a web address", () => {
    expect(safeUrl("https://example.org/a")).toBe("https://example.org/a");
    expect(safeUrl("http://example.org/a")).toBe("http://example.org/a");
    for (const bad of ["javascript:alert(1)", " JavaScript:alert(1)", "data:text/html,x", "vbscript:x", "/relative", "not a url"]) {
      expect(safeUrl(bad), bad).toBeNull();
    }
  });

  it("words the rest of a setting's line", () => {
    expect(firstSentence("no stop at all")).toBe("no stop at all");
    expect(daysWords({ expiry: { kind: "at_least", days: 30 } })).toBe("30+ days");
    expect(daysWords({ expiry: { kind: "dte", days: 7 } })).toBe("7 days");
    const src = (n: number) =>
      result("r", [], { candidate: { id: "c1", name: "n", title: "t", mechanism: null, sources: Array(n).fill({}) } });
    expect([0, 1, 3].map((n) => sourcesLabel(src(n)))).toEqual(["no sources", "1 source", "3 sources"]);
    expect(settingLabel(row("base"))).toBe("as published");
    expect(settingLabel(row("width=x2", { words: "the width at 2x" }))).toBe("the width at 2x");
    const adapted = { from: "c4", change: "monthly" as const, words: "adapted: monthly expiries only" };
    const copy = { id: "c4a1", name: "n", title: "t", mechanism: null, sources: [], adapted };
    expect(settingLabel(row("base"), copy)).toBe("adapted: monthly expiries only");
    expect(settingLabel(row("width=x2", { words: "the width at 2x" }), copy)).toBe("the width at 2x");
    expect(adaptedWords(copy)).toBe("adapted from c4: monthly expiries only");
    expect(adaptedWords({ ...copy, adapted: undefined })).toBe("");
    expect(settingLabel(row("base"), { ...copy, adapted: null })).toBe("as published");
    expect([1, 2, 3, 4, 10, 11, 12, 13, 20, 21, 22, 23, 101, 111].map(ordinal)).toEqual([
      "1st",
      "2nd",
      "3rd",
      "4th",
      "10th",
      "11th",
      "12th",
      "13th",
      "20th",
      "21st",
      "22nd",
      "23rd",
      "101st",
      "111th",
    ]);
  });
});

/** The Hand-built tab (#1774): every saved automation not retired, on invented names only. */
describe("the hand-built tab", () => {
  const saved = (name: string, extra: Partial<BuilderAutomation> = {}): BuilderAutomation => ({
    name,
    group: null,
    symbol: "XYZ",
    enabled: false,
    note: null,
    start: null,
    register: null,
    summary: "",
    blocks: [
      {
        block: "structure",
        state: "not_backtested",
        keys: { symbol: "XYZ", expiry: { kind: "dte", days: 0 }, legs: [put("L1", "STO"), put("L2", "BTO")] },
      },
      { block: "entry", state: "not_backtested", keys: { entry: { kind: "time", at: "10:15" } } },
    ],
    forward: null,
    suggestion: null,
    reference: null,
    ...extra,
  });
  const task = (study: string, step: string, status: ResearchTask["status"], failure: ResearchTask["failure"] = null) =>
    ({ id: 1, study, step, name: `${study}/${step}`, kind: "script", status, failure }) as ResearchTask;
  const ready = (run: string | null): AutomationReadiness => ({
    run: { state: run === null ? "none" : "ready", run, generated_at: null, blocks: [] },
    reference: { state: "none", run: null },
    events: { state: "none_read", labels: [] },
  });

  it("lists every saved automation that is not retired, one a register row names by its item", () => {
    const rows = handBuilt(
      [saved("xyz-a"), saved("xyz-item", { register: { item: 7, verdict: "passed" } }), saved("xyz-gone")],
      new Set(["xyz-gone"]),
      [],
      undefined,
    );
    expect(rows.map((r) => `${r.name} from ${r.from}`)).toEqual(["xyz-a from builder", "xyz-item from item 7: passed"]);
  });

  it("reads the rule from the blocks, for the structure and the entry", () => {
    const [row] = handBuilt([saved("xyz-a")], new Set(), [], undefined);
    expect(ruleOf(saved("xyz-a"))["entry"]).toEqual({ kind: "time", at: "10:15" });
    expect(shapeWords(row!.automation)).toBe("put spread · 0 days");
  });

  it("says testing, a failed run, a pinned reference, a run with none, or not run", () => {
    const rows = handBuilt(
      [
        saved("xyz-live"),
        saved("xyz-failed"),
        saved("xyz-pinned", { reference: "builder-xyz-pinned-3001010930" }),
        saved("xyz-ran"),
        saved("xyz-new"),
      ],
      new Set(),
      [
        task("builder", "xyz-live-3001021000", "running"),
        task("grid", "xyz-failed-3001020900", "failed", { state: "open", by: null }),
        task("ideas", "xyz-failed-3001020800", "failed", { state: "dismissed", by: null }),
        task("variants", "xyz-ran-3001011200-ask", "cancelled"),
        task("item17", "xyz-new-3001011200", "running"),
      ],
      {
        "xyz-pinned": ready("builder-xyz-pinned-3001010930"),
        "xyz-ran": ready("builder-xyz-ran-3001010800"),
        "xyz-new": ready(null),
      },
    );
    const by = Object.fromEntries(rows.map((r) => [r.name, r]));
    expect(by["xyz-live"]!.state).toBe("testing");
    expect(lastRunWords(by["xyz-live"]!.last)).toBe("explore · running");
    expect(by["xyz-failed"]!.state).toBe("failed");
    expect(by["xyz-failed"]!.failed).toBe(1);
    expect(stateWords(by["xyz-failed"]!)).toBe("1 failed run");
    expect(lastRunWords(by["xyz-failed"]!.last)).toBe("settings · failed");
    expect(by["xyz-pinned"]!.state).toBe("reference");
    expect(stateWords(by["xyz-pinned"]!)).toBe("reference pinned");
    expect(by["xyz-ran"]!.state).toBe("run");
    expect(lastRunWords(by["xyz-ran"]!.last)).toBe("explore · done");
    expect(by["xyz-new"]!.state).toBe("none");
    expect(stateWords(by["xyz-new"]!)).toBe("not run");
    expect(lastRunWords(by["xyz-new"]!.last)).toBe("none yet");
  });

  it("sorts the newest run first, an automation never run last", () => {
    const rows = handBuilt(
      [saved("xyz-b"), saved("xyz-none"), saved("xyz-a")],
      new Set(),
      [task("builder", "xyz-a-3001021000", "queued")],
      { "xyz-b": ready("builder-xyz-b-3001010800") },
    );
    expect(rows.map((r) => r.name)).toEqual(["xyz-a", "xyz-b", "xyz-none"]);
  });

  it("counts the unresolved failed runs across the tab", () => {
    const rows = handBuilt(
      [saved("xyz-a"), saved("xyz-b")],
      new Set(),
      [task("builder", "xyz-a-3001021000", "failed"), task("ideas", "xyz-b-3001021000", "failed", { state: "resolved", by: 9 })],
      undefined,
    );
    expect(failedRuns(rows)).toBe(1);
  });

  it("reads the tab and the open automation from the address, and writes them back keeping the rest", () => {
    expect(tabOf(new URLSearchParams("tab=hand-built"))).toBe("hand-built");
    expect(tabOf(new URLSearchParams("tab=nonsense"))).toBe("worth");
    expect(tabOf(new URLSearchParams(""))).toBe("worth");
    const next = withTab(new URLSearchParams("acct=all&tab=hand-built&automation=xyz-a"), "declared");
    expect(next.toString()).toBe("acct=all&tab=declared");
    expect(withTab(new URLSearchParams("acct=all&tab=declared"), "worth").toString()).toBe("acct=all");
    expect(withAutomation(new URLSearchParams("acct=all&tab=hand-built"), "xyz-a").toString()).toBe(
      "acct=all&tab=hand-built&automation=xyz-a",
    );
    expect(withAutomation(new URLSearchParams("tab=hand-built&automation=xyz-a"), null).toString()).toBe("tab=hand-built");
    expect(openOf(new URLSearchParams("tab=hand-built&automation=xyz-zz"), ["xyz-a"])).toBeNull();
    expect(openOf(new URLSearchParams("tab=hand-built&automation=xyz-a"), ["xyz-a"])).toBe("xyz-a");
    expect(openOf(new URLSearchParams("tab=declared&automation=xyz-a"), ["xyz-a"])).toBeNull();
  });
});

/** The Test it panel's one runs list, merged from the four list reads. */
describe("the panel's runs", () => {
  const t = { id: 1, queued_at: null, finished_at: null, note: null };
  const runs: BuilderRuns = {
    name: "xyz-a",
    tasks: [
      { ...t, run: "builder-xyz-a-3001021000", status: "running", started_at: null, exit_code: null },
      { ...t, run: "builder-xyz-a-3001010900", status: "done", started_at: null, exit_code: 0 },
      { ...t, run: "builder-xyz-a-3001010700", status: "failed", started_at: null, exit_code: 1, note: "exit 1: pre-flight: unpriced" },
    ],
    runs: [
      {
        run: "builder-xyz-a-3001010800",
        summary: { "xyz-a": { sessions: 9, trades: 4, net: 1, mean_net: 1 } },
        net: 1,
        changes: [],
        sizing: "one_contract",
      },
    ] as unknown as BuilderRuns["runs"],
    withheld: 1,
    results_unavailable: false,
  };
  const ideas = {
    name: "xyz-a",
    tasks: [{ ...t, search: "ideas-xyz-a-3001020800", status: "queued" }],
    searches: [],
    withheld: 0,
    results_unavailable: false,
  };
  const grids = {
    name: "xyz-a",
    tasks: [{ ...t, grid: "grid-xyz-a-3001020700", status: "failed", note: "exit 1" }],
    grids: [],
    withheld: 0,
    results_unavailable: false,
  };
  const variants = {
    name: "xyz-a",
    tasks: [
      { ...t, batch: "variants-xyz-a-3001020600", part: "ask" as const, status: "done" },
      { ...t, batch: "variants-xyz-a-3001020600", part: "replay" as const, status: "running" },
    ],
    batches: [{ name: "variants-xyz-a-3001010600" }] as unknown as VariantBatches["batches"],
    withheld: 0,
    results_unavailable: false,
  };

  it("merges the four kinds, newest first, one row for a batch's two parts", () => {
    const rows = panelRuns(runs, ideas, grids, variants);
    expect(rows.map((r) => `${r.kind} ${r.status} ${r.stamp}`)).toEqual([
      "explore run running 3001021000",
      "find ideas queued 3001020800",
      "try settings failed 3001020700",
      "suggest variants running 3001020600",
      "explore run done 3001010800",
      "explore run failed 3001010700",
      "suggest variants done 3001010600",
    ]);
  });

  it("names the result a finished search, grid or batch row opens, and none on any other row", () => {
    const more = { ...grids, grids: [{ name: "grid-xyz-a-3001010500" }, { name: "grid-xyz-a-3001010400" }] as unknown as Grids["grids"] };
    const rows = panelRuns(runs, ideas, more, variants);
    expect(rows.filter((r) => r.result !== null).map((r) => `${r.kind}: ${r.result}`)).toEqual([
      "suggest variants: variants-xyz-a-3001010600",
      "try settings: grid-xyz-a-3001010500",
      "try settings: grid-xyz-a-3001010400",
    ]);
  });

  it("draws the newest result of a kind until a row opens an older one, one pick a kind", () => {
    const grids = [{ name: "grid-xyz-a-3001010400" }, { name: "grid-xyz-a-3001010500" }];
    const batches = [{ name: "variants-xyz-a-3001010600" }, { name: "variants-xyz-a-3001010700" }];
    expect(shownResult(grids, [])).toBe("grid-xyz-a-3001010500");
    expect(shownResult([], ["grid-xyz-a-3001010400"])).toBeNull();
    let picked = withPicked([], [grids, batches, undefined], "grid-xyz-a-3001010400");
    expect(shownResult(grids, picked)).toBe("grid-xyz-a-3001010400");
    // The other kind still draws its newest, and its own pick leaves the grid's alone.
    expect(shownResult(batches, picked)).toBe("variants-xyz-a-3001010700");
    picked = withPicked(picked, [grids, batches], "variants-xyz-a-3001010600");
    expect(picked).toEqual(["grid-xyz-a-3001010400", "variants-xyz-a-3001010600"]);
    // Opening the newest again replaces the older pick of its kind.
    picked = withPicked(picked, [grids, batches], "grid-xyz-a-3001010500");
    expect(picked).toEqual(["variants-xyz-a-3001010600", "grid-xyz-a-3001010500"]);
    // A pick the list no longer holds gives way to the newest.
    expect(shownResult([grids[1]!], ["grid-xyz-a-3001010400"])).toBe("grid-xyz-a-3001010500");
  });

  it("makes no row from a finished task: a withheld licensed result has none", () => {
    expect(panelRuns(runs, ideas, grids, variants).some((r) => r.stamp === "3001010900")).toBe(false);
  });

  it("draws trades and net for a finished explore run only", () => {
    const rows = panelRuns(runs, ideas, grids, variants);
    const figures = rows.filter((r) => r.trades !== null || r.net !== null);
    expect(figures.map((r) => r.stamp)).toEqual(["3001010800"]);
    expect(figures[0]!.sizing).toBe("one contract");
  });

  it("marks only an explore run the pre-flight stopped", () => {
    const rows = panelRuns(runs, ideas, grids, variants);
    expect(rows.filter((r) => r.preflight).map((r) => r.stamp)).toEqual(["3001010700"]);
  });
});

/** Review fixes (#1774): what a failed model call, a stopped run and a withheld run read as. */
describe("the hand-built tab's harder cases", () => {
  const saved = (name: string): BuilderAutomation =>
    ({
      name,
      group: null,
      symbol: "XYZ",
      enabled: false,
      note: null,
      start: null,
      register: null,
      summary: "",
      blocks: [],
      forward: null,
      suggestion: null,
      reference: null,
    }) as BuilderAutomation;
  const task = (study: string, step: string, status: ResearchTask["status"], failure: ResearchTask["failure"] = null) =>
    ({ id: 1, study, step, name: `${study}/${step}`, kind: "script", status, failure }) as ResearchTask;

  it("reads a batch whose model call failed as failed, not as testing behind its held replay", () => {
    const [row] = handBuilt(
      [saved("xyz-a")],
      new Set(),
      [task("variants", "xyz-a-3001021000-ask", "failed", { state: "open", by: null }), task("variants", "xyz-a-3001021000", "queued")],
      undefined,
    );
    expect(row!.state).toBe("failed");
    expect(row!.failed).toBe(1);
  });

  it("counts a stopped run nothing answered, and never calls an unfinished run a run", () => {
    const rows = handBuilt(
      [saved("xyz-a"), saved("xyz-b")],
      new Set(),
      [task("builder", "xyz-a-3001021000", "stopped"), task("builder", "xyz-b-3001021000", "failed", { state: "dismissed", by: null })],
      undefined,
    );
    expect(rows.find((r) => r.name === "xyz-a")!.state).toBe("failed");
    expect(rows.find((r) => r.name === "xyz-b")!.state).toBe("none");
  });

  it("counts a withheld licensed run by its status alone", () => {
    const [row] = handBuilt([saved("xyz-a")], new Set(), [], {
      "xyz-a": {
        run: { state: "withheld", run: null, generated_at: null, blocks: [] },
        reference: { state: "none", run: null },
        events: { state: "none_read", labels: [] },
      },
    });
    expect(row!.state).toBe("run");
    expect(lastRunWords(row!.last)).toBe("explore · done");
  });

  it("shows a batch's failed model call over its held replay, and no failed row once the run finished", () => {
    const t = { id: 1, queued_at: null, finished_at: null };
    const variants = {
      name: "xyz-a",
      tasks: [
        { ...t, batch: "variants-xyz-a-3001020600", part: "ask" as const, status: "failed", note: "the model call failed" },
        { ...t, batch: "variants-xyz-a-3001020600", part: "replay" as const, status: "queued", note: null },
      ],
      batches: [],
      withheld: 0,
      results_unavailable: false,
    };
    const rows = panelRuns(undefined, undefined, undefined, variants);
    expect(rows.map((r) => `${r.status} ${r.note}`)).toEqual(["failed the model call failed"]);
    const runs = {
      name: "xyz-a",
      tasks: [
        { ...t, run: "builder-xyz-a-3001010800", status: "failed", started_at: null, exit_code: 1, note: "exit 1: pre-flight: unpriced" },
      ],
      runs: [{ run: "builder-xyz-a-3001010800", summary: {}, net: 0, changes: [] }] as unknown as BuilderRuns["runs"],
      withheld: 0,
      results_unavailable: false,
    };
    expect(panelRuns(runs, undefined, undefined, undefined).map((r) => r.status)).toEqual(["done"]);
  });
});
