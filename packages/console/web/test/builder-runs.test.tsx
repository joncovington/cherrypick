import { describe, it, expect } from "vitest";
import { renderToString } from "react-dom/server";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import type { BuilderRunCard, BuilderRunRobustness, BuilderRuns } from "@console/shared";
import {
  changeLine,
  chartPaths,
  closesHow,
  clock,
  entriesLine,
  ExploreRunsList,
  legChain,
  RunCardView,
  runLabel,
  stoppedByPreflight,
} from "../src/pages/Builder/BuilderRunCard";

const html = (el: React.ReactElement) =>
  renderToString(<QueryClientProvider client={new QueryClient()}>{el}</QueryClientProvider>).replace(/<!--\s*-->/g, "");

const RUN = {
  symbol: "SPX",
  source: "recorded-0dte",
  licensed: false,
  cadence: "stored minutes",
  sessions: ["2026-10-13", "2026-11-13"] as [string, string],
  session_count: 23,
  summary: { mine: { sessions: 23, trades: 20, net: 150, mean_net: 7.5 } },
  still_open: 0,
  generated_at: "2026-11-16T17:31:00-05:00",
  spark: [0, 40, 20, 150],
  net: 150,
};

describe("the explore-runs list", () => {
  const data: BuilderRuns = {
    name: "mine",
    tasks: [
      {
        id: 403,
        run: "builder-mine-2611161900",
        status: "queued",
        queued_at: null,
        started_at: null,
        finished_at: null,
        exit_code: null,
        note: null,
      },
      {
        id: 402,
        run: "builder-mine-2611161800",
        status: "failed",
        queued_at: null,
        started_at: null,
        finished_at: null,
        exit_code: 2,
        note: "no source covers",
      },
    ],
    runs: [
      { ...RUN, run: "builder-mine-2611161730", changes: [{ key: "exit.stop", before: 1.5, after: 2 }] },
      { ...RUN, run: "builder-mine-2611151730", changes: [] },
    ],
    withheld: 1,
    results_unavailable: false,
  };

  it("names each run by its time, says what it changed, and shows the queue and failures", () => {
    const out = html(<ExploreRunsList data={data} onOpen={() => {}} />);
    expect(out).toContain(">11-16 17:30</button>");
    expect(out).toContain("exit.stop 1.5 → 2");
    expect(out).toContain("first run");
    expect(out).toContain("task 403 · builder-mine-2611161900 · queued");
    expect(out).toContain("11-16 18:00 failed: no source covers");
    expect(out).toContain("Explore runs are not trials");
    expect(out).toContain("1 licensed result(s) not shown.");
  });

  it("offers each run as the reference, and marks the pinned one with an unpin", () => {
    const none = html(<ExploreRunsList data={data} onOpen={() => {}} onPin={() => {}} />);
    expect(none.match(/>Use as reference<\/button>/g)?.length).toBe(2);
    expect(none).toContain("No run is this automation&#x27;s backtest reference yet.");
    const pinned = html(<ExploreRunsList data={data} onOpen={() => {}} reference="builder-mine-2611151730" onPin={() => {}} />);
    expect(pinned.match(/>Use as reference<\/button>/g)?.length).toBe(1);
    expect(pinned).toContain('<span class="chip chip-ok">reference</span>');
    expect(pinned).toContain(">Unpin</button>");
    expect(pinned).toContain("Paper is set against 11-15 17:30 on the automation&#x27;s page.");
  });

  it("offers no pin where the page gives no way to save one", () => {
    const out = html(<ExploreRunsList data={data} onOpen={() => {}} />);
    expect(out).not.toContain("Use as reference");
    expect(out).not.toContain(">Reference</th>");
  });

  it("says so when nothing was queued", () => {
    expect(html(<ExploreRunsList data={{ ...data, tasks: [], runs: [], withheld: 0 }} onOpen={() => {}} />)).toContain(
      "No backtest queued from here yet.",
    );
  });

  it("labels a run and its changes the page's way", () => {
    expect(runLabel("builder-mine-2611161730")).toBe("11-16 17:30");
    expect(clock(630)).toBe("10:30");
    expect(clock(965)).toBe("16:05");
    expect(clock("12:00")).toBe("12:00");
    const legs = [
      { side: -1, right: "P", strike: 5900 },
      { side: 1, right: "P", strike: 5880 },
    ];
    const t = { legs, quantity: 2, expiry: "2026-11-16" } as unknown as Parameters<typeof legChain>[0];
    expect(legChain(t).split("\n")).toEqual(["STO 2 2026-11-16 5900P", "BTO 2 2026-11-16 5880P"]);
    expect(changeLine([], false)).toBe("first run");
    expect(changeLine([], true)).toBe("no change");
    const three = ["a", "b", "c"].map((k) => ({ key: k, before: 1, after: 2 }));
    expect(changeLine(three, true)).toBe("a 1 → 2; b 1 → 2 (+1 more)");
  });
});

describe("one run's card", () => {
  const card: BuilderRunCard = {
    run: "builder-mine-2611161730",
    automation: "mine",
    symbol: "SPX",
    source: "recorded-0dte",
    store: "gex/history.db",
    cadence: "stored minutes",
    sessions: ["2026-10-13", "2026-11-13"],
    session_count: 23,
    still_open: 0,
    generated_at: null,
    licensed: false,
    tiles: { net: 10, net_mid: 12, gross: 40, trades: 4, sessions: 23, per_trade: 2.5, win_rate: 0.5, max_dd: -130, net_over_dd: 0.08 },
    curve: [
      { i: 1, session: "2025-03-03", net: 100, gross: 110, dd: 0 },
      { i: 2, session: "2025-06-02", net: 20, gross: 40, dd: -80 },
      { i: 3, session: "2026-01-02", net: -30, gross: 0, dd: -130 },
    ],
    years: [
      { period: "2025", trades: 2, gross: 40, fees: 2.6, settlement: 12, slippage: 1, net: 24.4, net_mid: 25.4, max_dd: -80 },
      { period: "All", trades: 2, gross: 40, fees: 2.6, settlement: 12, slippage: 1, net: 24.4, net_mid: 25.4, max_dd: -80 },
    ],
    skips: [{ reason: "no_signal", sessions: 19 }],
    previous: "builder-mine-2611151730",
    changes: [{ key: "exit.stop", before: 1.5, after: 2 }],
    trades: [],
  };

  it("draws the tiles, the years with every money column, the skips and the change", () => {
    const out = html(<RunCardView card={card} />);
    expect(out).toContain("explore · descriptive, not a verdict");
    expect(out).toContain("of 23 sessions");
    expect(out).toContain("50%");
    expect(out).toContain('<th scope="col">Settlement</th>');
    expect(out).toContain("no signal");
    expect(out).toContain("exit.stop: 1.5 → 2");
    expect(out).toContain("11-15 17:30 → 11-16 17:30");
    expect(out).toMatch(/<button[^>]*disabled[^>]*>Declare this spec…<\/button>/);
  });

  it("shows the net at mid beside the P&L, labelled as before slippage, and a dash for an older run", () => {
    const out = html(<RunCardView card={card} />);
    expect(out).toContain("Net at mid");
    expect(out).toContain("filled at mid: P&amp;L before slippage");
    expect(out).toContain("$25.40");
    const old = { ...card, tiles: { ...card.tiles, net_mid: undefined }, years: card.years.map(({ net_mid: _m, ...y }) => y) };
    const before = html(<RunCardView card={old} />);
    expect(before).not.toContain("filled at mid: P&amp;L");
    expect(before).toContain("<td>—</td>");
  });

  it("sets the floor-settled count and the P&L without them beside the whole P&L, and draws nothing for an older run", () => {
    const floor = {
      ...card,
      tiles: { ...card.tiles, net: -300, floor_settled: 2, net_priced: 150 },
      years: card.years.map((y) => ({ ...y, floor_settled: 2, net_priced: 150 })),
      trades: [
        {
          session: "2026-01-02",
          entry_minute: 600,
          exit_session: "2026-01-16",
          exit_minute: 945,
          exit_kind: "settlement",
          expiry: null,
          legs: [],
          quantity: 1,
          entry_mid: null,
          exit_mid: null,
          gross: -90,
          fees: 1,
          settlement: 0,
          slippage: 1,
          net: -92,
          floor_settled: true,
        },
      ],
    };
    const out = html(<RunCardView card={floor} />);
    expect(out).toContain("Settled at a floor");
    expect(out).toContain("P&amp;L without them $150.00");
    expect(out).toContain("-$300.00");
    expect(out).toContain("2025 2, $150.00");
    expect(html(<RunCardView card={card} />)).not.toContain("Settled at a floor");
    expect(html(<RunCardView card={{ ...card, tiles: { ...card.tiles, floor_settled: 0, net_priced: 10 } }} />)).not.toContain(
      "Settled at a floor",
    );
  });

  it("puts the worst drawdown lowest and the zero line between the net's high and low", () => {
    const p = chartPaths(card.curve);
    const ys = [...p.dd.matchAll(/L[\d.]+ ([\d.]+)/g)].map((m) => Number(m[1]));
    expect(Math.max(...ys)).toBeCloseTo(p.ddTop + 60);
    expect(Number(p.zero)).toBeGreaterThan(8);
    expect(Number(p.zero)).toBeLessThan(212);
  });

  const robust: BuilderRunRobustness = {
    best_sessions: { k: 5, n: 40, sessions: [], best_net: 900, total_net: 1000, share: 0.9, rest_mean: -2.5, rests_on_best: true },
    cost_stress: {
      rows: [
        { multiplier: 1, mean_net: 4 },
        { multiplier: 1.5, mean_net: 1.5 },
        { multiplier: 2, mean_net: -1 },
      ],
      pass_stress: 1.5,
      survives: true,
    },
    drawdown: {
      actual: 130,
      evidence_trades: 120,
      horizon: 120,
      resamples: 2000,
      drawdown_reduce: 310,
      drawdown_block: 420,
      streak_reduce: 6,
      streak_block: 8,
    },
    quarters: {
      rows: [
        { quarter: "2025-Q1", trades: 30, sessions: 20, net: 300, counted: true },
        { quarter: "2025-Q2", trades: 30, sessions: 20, net: -50, counted: true },
        { quarter: "2025-Q3", trades: 3, sessions: 3, net: 40, counted: false },
      ],
      min_sessions: 10,
      counted: 2,
      profitable: 1,
    },
  };

  it("shows how the run holds up, and says when the result is its best days", () => {
    const out = html(<RunCardView card={{ ...card, robustness: robust }} />);
    expect(out).toContain("How it holds up");
    expect(out).toContain("the result is those days");
    expect(out).toContain("$900.00 of $1,000.00 · 90%");
    expect(out).toContain("Still pays at 1.5×");
    expect(out).toContain("p95 -$310.00");
    expect(out).toContain("1 of 2 profitable");
    expect(out).toContain("1 thinner shown, not counted");
    expect(out).toMatch(/class="builder-quarter up thin"/);
  });

  it("says when a run is too short to read, and leaves the section out for an older run", () => {
    const thin: BuilderRunRobustness = {
      ...robust,
      best_sessions: { k: 5, n: 3, insufficient: true },
      drawdown: { actual: 130, insufficient: true, evidence_trades: 4, min_evidence: 100 },
    };
    const out = html(<RunCardView card={{ ...card, robustness: thin }} />);
    expect(out).toContain("Too few sessions (3)");
    expect(out).toContain("Too few trades to reshuffle (4 of 100)");
    expect(html(<RunCardView card={card} />)).not.toContain("How it holds up");
  });
});

describe("what a run read and how it was sized (#1702-#1705)", () => {
  const base = {
    run: "builder-mine-2611161730",
    automation: "mine",
    symbol: "SPX",
    source: "recorded-0dte",
    store: null,
    cadence: null,
    sessions: null,
    session_count: 40,
    still_open: 0,
    generated_at: null,
    licensed: false,
    tiles: { net: -28, gross: 0, trades: 5, sessions: 40, per_trade: -5.6, win_rate: 0.4, max_dd: -30, net_over_dd: null },
    curve: [],
    years: [],
    skips: [],
    previous: null,
    changes: [],
    trades: [],
  } satisfies BuilderRunCard;
  const full: BuilderRunCard = {
    ...base,
    sizing: "one_contract",
    saved_size: { allocation_pct: 5 },
    preflight: { reports: [], refused: ["mine: expiry"], went_on: true },
    entries: {
      entered: 5,
      available: 25,
      passed_over: 15,
      share: 0.2,
      floor: 0.5,
      lost: [{ step: "limits", sessions: 12, causes: [{ reason: "no_far_expiry", sessions: 12 }] }],
      warning:
        "entered 5 of the 25 sessions open to it (20%), under the 50% floor; most were lost at limits (12), chiefly no_far_expiry (12)",
    },
    fill_model: {
      net: { mid: -25.5, verdict: -28, stress: -30.5 },
      closes: [
        { kind: "settlement", trades: 2, net: -23, quoted: 0, estimated: 0, floor_settled: 1, settled: 1 },
        { kind: "time", trades: 2, net: -10, quoted: 1, estimated: 1, floor_settled: 0, settled: 0 },
      ],
    },
    exit_rules: { close_before_expiry_min: 60, _note: "hidden" },
  };

  it("warns of few entries and a run past the pre-flight, and says it ran at one contract", () => {
    const out = html(<RunCardView card={full} />);
    expect(out).toContain("Few entries: entered 5 of the 25 sessions open to it");
    expect(out).toContain("chiefly no_far_expiry (12)");
    expect(out).toContain("Replayed past the pre-flight");
    expect(out).toContain("mine: expiry");
    expect(out).toContain("one contract · the group&#x27;s caps set aside");
    expect(out).toContain("5 of 25 (20%)");
  });

  it("sets the three slippage cases side by side and says how each kind of close was read", () => {
    const out = html(<RunCardView card={full} />);
    expect(out).toContain("P&amp;L filled at mid");
    expect(out).toContain("P&amp;L at stress slippage");
    expect(out).toContain("1 at the print · 1 at a floor");
    expect(out).toContain("1 from quotes · 1 estimated");
    expect(out).toContain("close before expiry min: 60");
    expect(out).not.toContain("hidden");
  });

  it("draws none of it for a run written before, and no warning above the floor", () => {
    const out = html(<RunCardView card={base} />);
    expect(out).not.toContain("Few entries");
    expect(out).not.toContain("Fills and closes");
    expect(out).not.toContain("one contract");
    expect(out).not.toContain("Replayed past the pre-flight");
    const fine = html(<RunCardView card={{ ...full, entries: { ...full.entries!, warning: null }, preflight: null }} />);
    expect(fine).not.toContain("Few entries");
  });

  it("words the pieces the page's way", () => {
    expect(entriesLine({ entered: 0, available: 0, share: null })).toBe("0 of 0");
    expect(closesHow({ kind: "stop", trades: 3, net: 1, quoted: 3, estimated: 0, floor_settled: 0, settled: 0 })).toBe("3 from quotes");
    expect(stoppedByPreflight("exit 2: pre-flight: most sampled sessions fail a: expiry")).toBe(true);
    expect(stoppedByPreflight("exit 2: no store covers SPX")).toBe(false);
    expect(stoppedByPreflight(null)).toBe(false);
  });

  it("marks a one-contract run in the list, never offers it as the reference, and flags few entries", () => {
    const data: BuilderRuns = {
      name: "mine",
      tasks: [
        {
          id: 9,
          run: "builder-mine-2611161900",
          status: "failed",
          queued_at: null,
          started_at: null,
          finished_at: null,
          exit_code: 2,
          note: "exit 2: pre-flight: most sampled sessions fail mine: expiry",
        },
      ],
      runs: [
        { ...RUN, run: "builder-mine-2611161730", changes: [], sizing: "one_contract", entry_warning: "entered 5 of the 25" },
        { ...RUN, run: "builder-mine-2611151730", changes: [], sizing: "as_saved", entry_warning: null },
      ],
      withheld: 0,
      results_unavailable: false,
    };
    const out = html(<ExploreRunsList data={data} onOpen={() => {}} onPin={() => {}} onRunAnyway={() => {}} />);
    expect(out).toContain('<span class="chip">one contract</span>');
    expect(out).toContain("few entries");
    expect(out.match(/>Use as reference<\/button>/g)?.length).toBe(1);
    expect(out).toContain(">Run anyway</button>");
    const without = html(<ExploreRunsList data={data} onOpen={() => {}} />);
    expect(without).not.toContain("Run anyway");
  });
});
