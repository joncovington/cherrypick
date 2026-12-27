import { describe, it, expect } from "vitest";
import { renderToString } from "react-dom/server";
import { MemoryRouter } from "react-router-dom";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import type {
  ArmBacktestReading,
  ChangeRow,
  MeasurementBreak,
  ModuleChanges,
  ModuleExcursionsResult,
  ModulePerformanceGroup,
  ModulePerformanceResult,
} from "@console/shared";
import {
  MeicArmRecord,
  backtestWaiting,
  controlLines,
  excursionsWaiting,
  maeNetWaiting,
  readWindow,
} from "../src/pages/Meic/MeicArmRecord";
import { groupBreaks } from "../src/components/performance/breakGroups";
import { markerHost } from "../src/components/performance/CumulativeCard";
import { statisticsLine } from "../src/components/performance/MetricTiles";

const row = (over: Partial<ChangeRow> = {}): ChangeRow =>
  ({
    kind: "arm",
    name: "bp-25k",
    description: null,
    id: null,
    arm: "bp-25k",
    against: "control",
    status: null,
    gap: {
      per_session: -4470.71,
      per_session_ci: [-22923.95, 16297.34],
      per_trade: -10.31,
      per_trade_ci: [-25.47, 4.49],
      level: 0.95,
      first: "2026-11-03",
      last: "2026-12-04",
    },
    reading: "leaning",
    basis: "per_trade",
    direction: "worse",
    sessions: 21,
    sessions_to_decision: 6,
    ...over,
  }) as ChangeRow;

const flat = (l: ReturnType<typeof controlLines>[number]) => `${l.lead}: ${l.gap ?? ""}${l.tail}`;

describe("the arm page's line against control", () => {
  it("reads the gap per condor with its interval, the sessions, the reading and the sessions to a decision", () => {
    const [l] = controlLines([row()], "bp-25k", "condor");
    expect(flat(l!)).toBe(
      "Against control: -$10.31 per condor [-$25.47, $4.49] over 21 sessions, leaning worse; 6 more sessions to a decision.",
    );
    expect(l!.tone).toBe("pnl-neg");
  });

  it("reads per session where the row is read that way, and says when a decision is out of reach", () => {
    const [l] = controlLines([row({ basis: "per_session", direction: "better", sessions_to_decision: null })], "bp-25k", "condor");
    expect(flat(l!)).toBe(
      "Against control: -$4,470.71 per session [-$22,923.95, $16,297.34] over 21 sessions, leaning better; a decision is out of reach.",
    );
  });

  it("leaves the decision off a ready or closed row, and says a row with no gap has none yet", () => {
    expect(flat(controlLines([row({ reading: "ready", direction: "worse" })], "bp-25k", "condor")[0]!)).toBe(
      "Against control: -$10.31 per condor [-$25.47, $4.49] over 21 sessions, ready worse.",
    );
    expect(flat(controlLines([row({ gap: null, sessions: null, reading: "too_early" })], "bp-25k", "condor")[0]!)).toBe(
      "Against control: no paired session yet, too early.",
    );
    expect(
      flat(controlLines([row({ reading: "too_early", direction: null, sessions: 4, sessions_to_decision: 12 })], "bp-25k", "condor")[0]!),
    ).toBe("Against control: -$10.31 per condor [-$25.47, $4.49] over 4 sessions, too early; 12 more sessions to a decision.");
  });

  it("reads only the arm's own rows, one line each", () => {
    const rows = [
      row(),
      row({ arm: "bp-10k", name: "bp-10k" }),
      row({
        kind: "declared",
        name: "late window",
        against: "",
        reading: "waiting",
        direction: null,
        gap: null,
        sessions: null,
        source: { kind: "idea" },
      } as Partial<ChangeRow>),
    ];
    const lines = controlLines(rows, "bp-25k", "condor");
    expect(lines).toHaveLength(2);
    expect(flat(lines[1]!)).toBe("late window, against its one held-out test: no paired session yet, waiting on its test.");
  });
});

const group = (over: Partial<ModulePerformanceGroup> = {}): ModulePerformanceGroup =>
  ({
    tag: "bp-25k",
    reading: {
      sample: 1319,
      sessions: 44,
      net_pnl: 15736.17,
      win_rate: 0.7915,
      breakeven_win_rate: 0.7727,
      expectancy: 11.93,
      profit_factor: 1.117,
      return_on_capital: 0.0186,
      capture_rate: { value: 0.0735, n: 1319 },
      sharpe: 0.041,
      session_sharpe: 0.054,
      psr: 0.6311,
      worst_session: { session: "2026-11-20", net: -24474.87 },
      max_drawdown: 45890.94,
    },
    sessionNets: [
      ["2026-09-29", 5204.64],
      ["2026-10-01", 1334.01],
      ["2026-12-04", 4800.06],
    ],
    tradeNets: [120, -300, 80],
    rolling: [],
    calendar: [
      { date: "2026-12-03", net: -200 },
      { date: "2026-12-04", net: 4800.06 },
    ],
    loopLog: false,
    strip: "by_session",
    standing: { kind: "trading" },
    ...over,
  }) as unknown as ModulePerformanceGroup;

describe("the read-window line", () => {
  it("names where the record starts and ends, its sessions, that it reads every symbol, and the mode", () => {
    expect(readWindow({ from: "2026-08-21", note: "x", moduleEra: null }, group(), "paper")).toBe(
      "read from 21 Aug, where the suite's evidence window opens, to 4 Dec · 44 sessions with a close · every symbol · paper",
    );
  });

  it("ends a retired arm at its retirement, and reads all time with no window", () => {
    const g = group({ standing: { kind: "retired", since: "2026-11-20" } } as Partial<ModulePerformanceGroup>);
    expect(readWindow({ from: null, note: null, moduleEra: null }, g, "live")).toBe(
      "read over all time to 20 Nov · 44 sessions with a close · every symbol · live",
    );
  });
});

describe("the statistics line", () => {
  it("is the reading's tiles in one line, each figure once", () => {
    expect(statisticsLine(group().reading, "condor")).toBe(
      "win rate 79.1% (break-even 77.3%) · expectancy $11.93 per condor · profit factor 1.12 · return on capital traded 1.9% · capture 7.3% · Sharpe 0.04 per trade, 0.05 per session · P(Sharpe > 0) 63.1% · worst session -$24,474.87 · max drawdown per trade -$45,890.94",
    );
  });

  it("keeps beside P(Sharpe > 0) the arms it was picked among, as its tile does", () => {
    const line = statisticsLine({ psr: 0.97, dsr: 0.4, trials: { arms: 21, scored: 8, sessions: 71 } }, "condor");
    expect(line).toBe("P(Sharpe > 0) 97.0% (picked from 8 arms over 71 sessions, 13 more too short to count, deflated for them 40.0%)");
  });

  it("leaves out a figure the reading lacks", () => {
    expect(statisticsLine({ win_rate: 0.5, sharpe: 0.1 }, "trade")).toBe("win rate 50.0% · Sharpe 0.10 per trade, — per session");
  });
});

const brk = (date: string, key: string, scope: string | null = "*"): MeasurementBreak =>
  ({ date, key, scope, note: null }) as MeasurementBreak;

describe("the cumulative chart's grouped changes", () => {
  const sessions = [
    "2026-09-29",
    "2026-10-01",
    "2026-10-02",
    "2026-10-05",
    "2026-10-06",
    "2026-10-07",
    "2026-10-08",
    "2026-10-09",
    "2026-10-12",
    "2026-10-30",
  ];

  it("puts changes within three sessions of a group's first under one marker, oldest first, counting repeats", () => {
    const groups = groupBreaks(
      [
        brk("2026-10-30", "partial_session"),
        brk("2026-10-07", "gate_changed", "a"),
        brk("2026-10-02", "arm_added", "b"),
        brk("2026-10-01", "arm_added", "a"),
        brk("2026-08-21", "advisor_era_cutover"),
      ],
      sessions,
    );
    expect(groups.map((g) => [g.session, g.from, g.to, g.labels])).toEqual([
      ["2026-09-29", "2026-08-21", "2026-10-02", ["advisor era cutover", "arm added ×2"]],
      ["2026-10-07", "2026-10-07", "2026-10-07", ["gate changed"]],
      ["2026-10-30", "2026-10-30", "2026-10-30", ["partial session"]],
    ]);
  });

  it("places a change between sessions on the next session, and one after the last on the last", () => {
    const groups = groupBreaks([brk("2026-10-03", "cadence"), brk("2026-11-30", "partial_session")], sessions);
    expect(groups.map((g) => g.session)).toEqual(["2026-10-05", "2026-10-30"]);
  });

  it("rides the line with the most sessions, so a late-starting arm's markers keep their dates", () => {
    const short = group();
    const long = group({ tag: "control", sessionNets: [["2026-08-21", 1], ...group().sessionNets] } as Partial<ModulePerformanceGroup>);
    expect(markerHost([short, long])).toBe(1);
    expect(markerHost([long, short])).toBe(0);
    expect(markerHost([short, group({ tag: "x" })])).toBe(0);
  });

  it("joins a change exactly three sessions after the group's first, and starts a new group at four", () => {
    expect(groupBreaks([brk("2026-09-29", "a"), brk("2026-10-05", "b")], sessions)).toHaveLength(1);
    expect(groupBreaks([brk("2026-09-29", "a"), brk("2026-10-06", "b")], sessions)).toHaveLength(2);
  });

  it("draws none on a line with no sessions", () => {
    expect(groupBreaks([brk("2026-10-03", "cadence")], [])).toEqual([]);
  });
});

describe("what folds into the waiting line", () => {
  it("folds a backtest with no matching run, and keeps a matched, withheld or failed one as its card", () => {
    const none = { arm: "bp-25k", chosen: null, error: null, withheld: false, matches: [], reading: null } as unknown as ArmBacktestReading;
    expect(backtestWaiting(none)).toBe("vs its backtest: no stored run has tried bp-25k's settings as they are now");
    expect(backtestWaiting({ ...none, error: "boom" })).toBeNull();
    expect(backtestWaiting({ ...none, chosen: { run: "r" } } as unknown as ArmBacktestReading)).toBeNull();
    expect(backtestWaiting(undefined)).toBeNull();
  });

  it("folds excursions with none of the arm's priced, counting those waiting", () => {
    const data = (positions: Array<{ tag: string }>, byTag: Record<string, Record<string, number>>) =>
      ({
        ok: true,
        error: null,
        data: { positions, maeDistribution: null, mfeDistribution: null, notPriced: {}, notPricedByTag: byTag },
      }) as never;
    expect(excursionsWaiting(data([], { "bp-25k": { "not priced yet": 1319 } }), "bp-25k", "condor")).toBe(
      "excursions: none of its 1,319 condors priced yet",
    );
    expect(excursionsWaiting(data([], {}), "bp-25k", "condor")).toBe("excursions: none of its condors priced yet");
    expect(excursionsWaiting(data([], { "bp-25k": { "not priced yet": 1 } }), "bp-25k", "condor")).toBe(
      "excursions: none of its 1 condor priced yet",
    );
    expect(excursionsWaiting(data([{ tag: "bp-25k" }], {}), "bp-25k", "condor")).toBeNull();
    expect(excursionsWaiting({ ok: false, error: "x", data: null } as never, "bp-25k", "condor")).toBeNull();
  });

  it("folds the worst open loss with no marked position of the arm's", () => {
    const m = (tags: string[]) =>
      ({ ok: true, error: null, pairs: tags.map((tag) => ({ tag, mae: -1, net: 1 })), unmatched: 0, quartiles: null, byTag: {} }) as never;
    expect(maeNetWaiting(m(["other"]), "bp-25k")).toBe("worst open loss: no marked position is tagged bp-25k");
    expect(maeNetWaiting(m(["bp-25k"]), "bp-25k")).toBeNull();
    expect(maeNetWaiting(undefined, "bp-25k")).toBeNull();
    expect(maeNetWaiting({ ok: false, error: "x" } as never, "bp-25k")).toBeNull();
  });
});

const perf = (g: ModulePerformanceGroup, over: Partial<ModulePerformanceResult> = {}): ModulePerformanceResult =>
  ({
    ok: true,
    module: "meic",
    mode: "paper",
    era: { key: "current", from: "2026-08-21", note: "advisor-era cutover", moduleEra: null },
    groups: [g, group({ tag: "control", tradeNets: Array.from({ length: 400 }, () => 1) })],
    exitReasons: [],
    breaks: [brk("2026-09-29", "arm_added", "bp-25k")],
    regime: undefined,
    error: null,
    ...over,
  }) as unknown as ModulePerformanceResult;

const NONE_PRICED = {
  excursions: {
    ok: true,
    error: null,
    data: {
      positions: [],
      maeDistribution: { median: null, p90: null, n: 0 },
      mfeDistribution: { median: null, p90: null, n: 0 },
      notPriced: {},
      notPricedByTag: { "bp-25k": { "not priced yet": 3 } },
    },
  },
  maeNet: { ok: true, error: null, pairs: [], unmatched: 0, quartiles: null, byTag: {} },
} as unknown as ModuleExcursionsResult;

const changes = (rows: ChangeRow[]): ModuleChanges => ({ rows, error: null, withheld: 0, min_sessions: 10 }) as unknown as ModuleChanges;
const noRun = { arm: "bp-25k", chosen: null, error: null, withheld: false, matches: [], reading: null } as unknown as ArmBacktestReading;

const record = (
  name: string,
  seed: {
    perf?: ModulePerformanceResult;
    swings?: ModuleExcursionsResult | null;
    changes?: ModuleChanges;
    reading?: ArmBacktestReading;
    readingFailed?: boolean;
  },
) => {
  // A failed read stays failed on mount (no retry), as a client that already gave up on it reads.
  const qc = new QueryClient({ defaultOptions: { queries: { retryOnMount: false } } });
  if (seed.readingFailed) {
    const error = new Error("down");
    qc.getQueryCache().build(
      qc,
      { queryKey: ["arm-reading", "meic", name] },
      {
        data: undefined,
        dataUpdateCount: 0,
        dataUpdatedAt: 0,
        error,
        errorUpdateCount: 1,
        errorUpdatedAt: 1,
        fetchFailureCount: 1,
        fetchFailureReason: error,
        fetchMeta: null,
        isInvalidated: false,
        status: "error",
        fetchStatus: "idle",
      },
    );
  }
  if (seed.perf) qc.setQueryData(["performance", "meic", "current", "paper"], seed.perf);
  if (seed.swings !== null) qc.setQueryData(["excursions", "meic", "paper", name], seed.swings ?? NONE_PRICED);
  if (seed.changes) qc.setQueryData(["changes", "meic"], seed.changes);
  if (seed.reading) qc.setQueryData(["arm-reading", "meic", name], seed.reading);
  return renderToString(
    <QueryClientProvider client={qc}>
      <MemoryRouter>
        <MeicArmRecord name={name} mode="paper" />
      </MemoryRouter>
    </QueryClientProvider>,
  ).replace(/<!--\s*-->/g, "");
};

describe("a MEIC arm's record", () => {
  const out = record("bp-25k", { perf: perf(group()), changes: changes([row()]), reading: noRun });

  it("leads with the line against control, then the record with its read window as a chip on the first card", () => {
    const at = [
      out.indexOf("Against control:"),
      out.indexOf("How has bp-25k done?"),
      out.indexOf("read from 21 Aug"),
      out.indexOf("Is it holding up, and where does it lose?"),
    ];
    expect(at.every((i) => i > -1)).toBe(true);
    expect([...at].sort((a, b) => a - b)).toEqual(at);
    expect(out).toContain('href="/meic/changes"');
    expect(out).not.toContain("Which changes to it are under test?");
  });

  it("draws the strip beside the calendar, the statistics folded over the per-trade net, then the cumulative chart", () => {
    const rec = out.slice(out.indexOf("How has bp-25k done?"), out.indexOf("Is it holding up"));
    const at = ["where it stands", "closed net by session", "per-trade net", "statistics", "cumulative net P&amp;L"].map((t) =>
      rec.indexOf(t),
    );
    expect(at.every((i) => i > -1)).toBe(true);
    expect([...at].sort((a, b) => a - b)).toEqual(at);
    expect(rec).toMatch(/<details class="ar-stats">/);
    expect(rec).not.toContain('<details class="ar-stats" open');
  });

  it("folds the empty backtest, excursions and worst open loss into one waiting line", () => {
    expect(out).toContain("Waiting on data");
    expect(out).toContain("vs its backtest: no stored run has tried bp-25k");
    expect(out).toContain("excursions: none of its 3 condors priced yet");
    expect(out).toContain("worst open loss: no marked position is tagged bp-25k");
    expect(out).not.toContain("Is it trading the way its backtest did?");
    expect(out).not.toContain("How far did positions swing?");
  });

  it("keeps a card that has something to show, and draws no waiting line when nothing waits", () => {
    const swings = {
      excursions: {
        ok: true,
        error: null,
        data: {
          positions: [{ tag: "bp-25k", mae: -10, mfe: 20 }],
          maeDistribution: { median: -10, p90: -10, n: 1 },
          mfeDistribution: { median: 20, p90: 20, n: 1 },
          notPriced: {},
          notPricedByTag: {},
        },
      },
      maeNet: { ok: true, error: null, pairs: [{ tag: "bp-25k", mae: -10, net: 5 }], unmatched: 0, quartiles: null, byTag: {} },
    } as unknown as ModuleExcursionsResult;
    const full = record("bp-25k", {
      perf: perf(group()),
      swings,
      changes: changes([row()]),
      reading: { ...noRun, error: "the backtest package is not installed" },
    });
    expect(full).not.toContain("Waiting on data");
    expect(full).toContain("Is it trading the way its backtest did?");
    expect(full).toContain("How far did positions swing?");
    expect(full).toContain("worst open loss against net");
  });

  it("moves the drawdown under the shape cards", () => {
    const g = group({
      underwater: {
        series: [
          ["2026-09-29", 0],
          ["2026-10-01", -100],
        ],
        max: -100,
      },
    } as unknown as Partial<ModulePerformanceGroup>);
    const o = record("bp-25k", { perf: perf(g), changes: changes([row()]), reading: noRun });
    const shape = o.slice(o.indexOf("Is it holding up"));
    expect(shape).toContain("drawdown");
    expect(o.indexOf("cumulative net P&amp;L")).toBeLessThan(o.indexOf("Is it holding up"));
  });

  it("passes where the arm's net stops to its drawdown and its regime card (#1858)", () => {
    const g = group({
      sessionNets: [
        ["2026-09-29", 40],
        ["2026-10-01", -100],
        ["2026-10-02", 25],
      ],
      underwater: {
        series: [
          ["2026-09-29", 0],
          ["2026-10-01", -100],
          ["2026-10-02", -75],
        ],
        current: -75,
        max: -100,
        typical: -100,
        recovery_days: null,
        episodes: 1,
        closed: 0,
      },
      firstUnscored: { session: "2026-10-02", records: 1 },
    } as unknown as Partial<ModulePerformanceGroup>);
    const o = record("bp-25k", { perf: perf(g, { regime: { ok: true, labels: {} } }), changes: changes([row()]), reading: noRun });
    expect(o).toContain("n/r from 2026-10-02: net not recorded on 1 trade; the drawdown chart stops before that session");
    expect(o).toContain("n/r from 2026-10-02: net not recorded on 1 trade; its running net stops before that session.");
  });

  it("says the control is the control, and what it waits on while the changes are read", () => {
    expect(record("control", { perf: perf(group({ tag: "control" })), reading: noRun })).toContain(
      "This is the control: every other arm is read against it.",
    );
    expect(record("bp-25k", { perf: perf(group()), reading: noRun })).toContain("Against control: reading the changes…");
    expect(record("bp-25k", { perf: perf(group()), changes: changes([]), reading: noRun })).toContain("Nothing is under test for it.");
  });

  it("puts the statistics in the folded line, and lists the grouped changes under the chart", () => {
    const summary = out.slice(out.indexOf('<details class="ar-stats">'), out.indexOf("</summary>"));
    expect(summary).toContain("win rate 79.1% (break-even 77.3%)");
    expect(out).toContain('<ol class="ar-breaks">');
    expect(out).toContain("29 Sept</b> arm added");
  });

  it("links to the changes tab once, however many rows the arm has", () => {
    const two = record("bp-25k", { perf: perf(group()), changes: changes([row(), row({ against: "bp-10k" })]), reading: noRun });
    expect(two).toContain("Against bp-10k:");
    expect(two.split('href="/meic/changes"').length - 1).toBe(1);
  });

  it("says the changes reader's error, and keeps a failed backtest read as its card", () => {
    const failed = { ...changes([row()]), error: "core.changes failed" } as ModuleChanges;
    expect(record("bp-25k", { perf: perf(group()), changes: failed, reading: noRun })).toContain("Against control: core.changes failed");
    const o = record("bp-25k", { perf: perf(group()), changes: changes([row()]), readingFailed: true });
    expect(o).toContain("Could not read its backtest.");
    expect(o).not.toContain("vs its backtest:");
  });

  it("says when licensed change results are hidden, whatever rows are shown", () => {
    const w = (rows: ChangeRow[]) => ({ ...changes(rows), withheld: 2 }) as ModuleChanges;
    expect(record("bp-25k", { perf: perf(group()), changes: w([]), reading: noRun })).toContain(
      "2 declared items are not shown: their runs are licensed, and licensed results are hidden now.",
    );
    expect(record("bp-25k", { perf: perf(group()), changes: w([row()]), reading: noRun })).toContain("2 declared items are not shown");
    expect(out).not.toContain("declared items are not shown");
  });

  it("draws no strip where core names none, and the tiles then keep their sample and net", () => {
    const o = record("bp-25k", {
      perf: perf(group({ strip: undefined } as Partial<ModulePerformanceGroup>)),
      changes: changes([row()]),
      reading: noRun,
    });
    expect(o).not.toContain("where it stands");
    expect(o).toContain("tile-grid-12");
    expect(out).toContain("where it stands");
    expect(out).toContain("tile-grid-10");
  });

  it("draws no calendar for an arm with no calendar days", () => {
    const o = record("bp-25k", {
      perf: perf(group({ calendar: [] } as Partial<ModulePerformanceGroup>)),
      changes: changes([row()]),
      reading: noRun,
    });
    expect(o).not.toContain("closed net by session");
    expect(out).toContain("closed net by session");
  });

  it("folds neither excursions nor the worst open loss when the excursions read failed", () => {
    const o = record("bp-25k", {
      perf: perf(group()),
      swings: { excursions: { ok: false, error: "x", data: null } },
      changes: changes([row()]),
      reading: noRun,
    });
    expect(o).not.toContain("excursions:");
    expect(o).not.toContain("worst open loss");
  });

  it("draws the record while the swings are still on their way, holding their place", () => {
    const o = record("bp-25k", { perf: perf(group()), swings: null, changes: changes([row()]), reading: noRun });
    expect(o).toContain("where it stands");
    expect(o).toContain("How far did positions swing?");
    expect(o).toContain("wait-chart");
    expect(o).not.toContain("excursions:");
  });

  it("says when the arm has no closed trades in the window", () => {
    const o = record("bp-1k", { perf: perf(group()), changes: changes([]), reading: noRun });
    expect(o).toContain("no closed trades for bp-1k in this window");
  });
});
