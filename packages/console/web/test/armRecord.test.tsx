import { describe, it, expect } from "vitest";
import { renderToString } from "react-dom/server";
import { MemoryRouter } from "react-router-dom";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import type { ArmAnalysis, ModuleAnalysisResult, ModulePerformanceGroup, ModulePerformanceResult } from "@console/shared";
import { ARM_RECORD_JUMPS, ArmRecord, armReadLine, armTileOmissions, armWaiting } from "../src/components/armpage/ArmRecord";
import { niceTicks } from "../src/components/chart/scales";
import { MetricTiles } from "../src/components/performance/MetricTiles";
import { TailCard } from "../src/components/performance/PerformanceViews";

const text = (node: React.ReactElement, client = new QueryClient()) =>
  renderToString(
    <QueryClientProvider client={client}>
      <MemoryRouter>{node}</MemoryRouter>
    </QueryClientProvider>,
  )
    .replace(/<!--\s*-->/g, "")
    .replace(/ data-discover="true"/g, "");

const nets: Array<[string, number]> = [
  ["2026-11-16", 120],
  ["2026-11-17", -40],
  ["2026-11-18", 300],
  ["2026-11-19", -90],
  ["2026-11-20", 210],
];

function group(over: Partial<ModulePerformanceGroup> = {}): ModulePerformanceGroup {
  return {
    tag: "tight",
    reading: {
      sample: 9,
      sessions: 5,
      net_pnl: 500,
      win_rate: 0.6,
      expectancy: 55.56,
      profit_factor: 2.1,
      sharpe: 0.31,
      session_sharpe: null,
      psr: null,
      cvar: null,
      cvar_min_sessions: 20,
      worst_session: { session: "2026-11-19", net: -90 },
      max_drawdown: 90,
      capture_rate: { value: null, n: 0 },
    },
    sessionNets: nets,
    tradeNets: [120, -40, 300, -90, 210, 10, 20, -30, 0],
    rolling: [{ start: "2026-11-16", end: "2026-11-20", sessions: 5, points: [] }],
    tail: null,
    marked: {
      basis: "gross_at_bid",
      at: "bid",
      closed: 500,
      open: -120,
      open_n: 2,
      marked: 380,
      as_of: "2026-11-20T15:59:00-05:00",
      ticks: 100,
      deepest: { depth: -211, at: "2026-11-19T11:44:00-05:00", high: 380, high_at: "2026-11-18T15:00:00-05:00" },
    },
    strip: "marked",
    ...over,
  };
}

function analysis(over: Partial<ArmAnalysis> = {}): ArmAnalysis {
  return {
    version: 1,
    reading: {},
    best_trade: { net: 300, session: "2026-11-18", entry_time: null },
    worst_trade: { net: -90, session: "2026-11-19", entry_time: null },
    streaks: { longest_win: 3, longest_loss: 1, current: { kind: "win", length: 1 } },
    session_streaks: { longest_win: 1, longest_loss: 1, current: { kind: "win", length: 1 } },
    drawdowns: { count: 2, open: null, deepest: [], longest_closed: null },
    durability: { net: 500, trades: 9, without_top: [] },
    stress: {
      historical: 90,
      reordered: null,
      grouped: null,
      sessions: 5,
      quantile: 0.95,
      resamples: 2000,
      block: 5,
      seed: 1,
      withheld: "5 sessions, fewer than 20",
    },
    coverage: { trades: 9, entry_time: 9, exit_time: 9, entry_spot: 9, exit_spot: 9 },
    held: {
      min_sessions: 5,
      skipped: 0,
      rows: [{ bucket: "1-6 days", trades: 9, sessions: 5, wins: 5, win_rate: 0.6, avg_net: 55.56, net: 500, thin: false }],
    } as unknown as ArmAnalysis["held"],
    buckets: {
      min_sessions: 5,
      weekday: { rows: [] },
      event: { rows: [] },
      vix: { rows: [] },
      term: { rows: [] },
    } as unknown as ArmAnalysis["buckets"],
    window: {
      scope: "suite",
      start: "2026-11-03",
      break: null,
      reason: "nothing has broken since the window opened",
      first_entry: "2026-11-16",
      read_from: "2026-11-16",
      read_from_set_by: "first_entry",
    },
    capital: {
      peak_risk: {
        peak: 4000,
        session: "2026-11-18",
        at: null,
        trades: 9,
        capital_known: 9,
        untimed: 0,
        basis: "book",
        span: "at_once",
        withheld: null,
      },
      return_on_peak_risk: 0.125,
      max_drawdown_over_peak_risk: 0.02,
      allocation: {
        declared: [],
        sessions: 5,
        covered: 0,
        uncovered: 5,
        return: null,
        max_drawdown: null,
        max_drawdown_dollars: null,
        current: null,
        capital_over_max_drawdown: null,
      },
    },
    ...over,
  };
}

const THRESHOLDS = { stressSessions: 20, sharpeSessions: 14, rollingSessions: 20 };

function perf(g: ModulePerformanceGroup, module: "ladder" | "contango" = "ladder"): ModulePerformanceResult {
  return {
    ok: true,
    module,
    mode: "paper",
    schema: "ladder_lot",
    era: { key: "current", from: "2026-11-03", note: null, moduleEra: null },
    nRecords: 9,
    groups: [g],
    exitReasons: [],
    heldBack: [],
    pairs: [],
    breaks: [],
    excursions: { ok: false } as ModulePerformanceResult["excursions"],
    error: null,
  };
}

function read(a: ArmAnalysis, holdsShares: boolean, module: "ladder" | "contango" = "ladder"): ModuleAnalysisResult {
  return {
    ok: true,
    module,
    mode: "paper",
    schema: "ladder_lot",
    era: { key: "current", from: "2026-11-03", note: null, moduleEra: null },
    nRecords: 9,
    allocations: { path: null, error: null },
    holdsShares,
    thresholds: THRESHOLDS,
    groups: [{ tag: "tight", analysis: a }],
    error: null,
  };
}

function page(holdsShares: boolean, g = group(), a = analysis()) {
  const c = new QueryClient();
  c.setQueryData(["performance", "ladder", "current", "paper"], perf(g));
  c.setQueryData(["analysis", "ladder", "current", "paper"], read(a, holdsShares));
  c.setQueryData(["changes", "ladder"], { rows: [], error: null, withheld: 0 });
  return text(<ArmRecord module="ladder" name="tight" holdings={<p>the lots held</p>} />, c);
}

/** Every tile label on a page, in order. */
const labels = (html: string) => [...html.matchAll(/<span class="stat-label">([^<]*)<\/span>/g)].map((m) => m[1]);

describe("what waits on an arm's page", () => {
  it("folds each figure short of data with its threshold, from core's numbers", () => {
    const said = armWaiting({ g: group(), a: analysis(), thresholds: THRESHOLDS, excursions: null, maeNet: null });
    expect(said).toEqual([
      { when: "At 14 sessions (5 now)", what: "per-session Sharpe and P(Sharpe > 0)" },
      { when: "At 20 sessions (5 now)", what: "the rolling mean and Sharpe" },
      { when: "At 20 sessions (5 now)", what: "session CVaR" },
      { when: "At 20 sessions (5 now)", what: "the reordered and block stress tests" },
      { when: "Not set", what: "an allocation, so no return on allocation" },
    ]);
    // Past every threshold, with an allocation declared, nothing waits.
    const ready = group({
      reading: { ...group().reading, sessions: 25, session_sharpe: 0.2, psr: 0.7, cvar: -80 },
      rolling: [{ start: "2026-11-16", end: "2026-12-20", sessions: 25, points: [["2026-12-20", 10, 0.2]] }],
    });
    const declared = analysis({
      stress: { ...analysis().stress, sessions: 25, withheld: null, reordered: 100, grouped: 120 },
      capital: { ...analysis().capital!, allocation: { ...analysis().capital!.allocation, current: 10000 } },
    });
    expect(armWaiting({ g: ready, a: declared, thresholds: THRESHOLDS, excursions: null, maeNet: null })).toEqual([]);
  });

  it("states a withheld stress test in core's words where core names no threshold", () => {
    expect(armWaiting({ g: group(), a: analysis(), thresholds: undefined, excursions: null, maeNet: null })).toContainEqual({
      when: null,
      what: "stress test withheld: 5 sessions, fewer than 20",
    });
  });
});

describe("the read line", () => {
  it("reads from core's read_from, saying what set it", () => {
    expect(armReadLine(analysis().window!, 5, "paper")).toBe("read from 16 Nov, its first entry · 5 sessions with a close · paper");
    const byWindow = { ...analysis().window!, read_from: "2026-11-03", read_from_set_by: "window" as const };
    expect(armReadLine(byWindow, 5, "live")).toBe("read from 3 Nov, where the suite window opens · 5 sessions with a close · live");
  });
});

describe("the tiles under the strip, each figure once", () => {
  it("leaves out the per-trade drawdown, and capture rate for a book of shares", () => {
    const shares = armTileOmissions(group(), true, THRESHOLDS);
    expect(shares.has("maxDrawdown")).toBe(true);
    expect(shares.has("capture")).toBe(true);
    // The per-session pair waits until 14 sessions; it is said on the waiting line instead.
    expect(shares.has("sessionSharpe")).toBe(true);
    expect(shares.has("psr")).toBe(true);
    const options = armTileOmissions(group({ reading: { ...group().reading, sessions: 25, session_sharpe: 0.2 } }), false, THRESHOLDS);
    expect(options.has("capture")).toBe(false);
    expect(options.has("sessionSharpe")).toBe(false);
  });

  it("leaves the sample and net tiles in with no strip above, and still omits what it is told", () => {
    const html = text(<MetricTiles reading={group().reading} omit={new Set(["capture", "maxDrawdown"])} />);
    expect(html).toContain('stat-label">sample');
    expect(html).toContain('stat-label">net P&amp;L');
    // They lead the edge row, ahead of the win rate.
    expect(html.indexOf('stat-label">sample')).toBeLessThan(html.indexOf('stat-label">win rate'));
    expect(html).not.toContain("capture rate");
    expect(html).not.toContain("max drawdown (per trade)");
  });

  it("draws only the tiles not omitted", () => {
    const html = text(<MetricTiles reading={group().reading} underStrip omit={new Set(["capture", "maxDrawdown"])} />);
    expect(html).not.toContain("capture rate");
    expect(html).not.toContain("max drawdown (per trade)");
    expect(html).toContain("worst session");
  });
});

describe("the cumulative chart's y-axis", () => {
  it("is fitted near the top value, on round steps that hold zero", () => {
    const t = niceTicks(-211, 880, 4, { steps: [1, 2, 2.5, 5, 10], cover: true });
    const step = t[1]! - t[0]!;
    expect(t.at(-1)!).toBeGreaterThanOrEqual(880);
    expect(t.at(-1)! - 880).toBeLessThan(step);
    expect(t[0]!).toBeLessThanOrEqual(-211);
    expect(t).toContain(0);
    expect([1, 2, 2.5, 5].some((m) => Number.isInteger(step / m) && Math.log10(step / m) % 1 === 0)).toBe(true);
    // Without the option the shared helper is unchanged: ticks inside the range, round steps of 1, 2, 5.
    expect(niceTicks(10, 90, 4)).toEqual([20, 40, 60, 80]);
    expect(niceTicks(0, 0, 4, { cover: true })).toEqual([0]);
  });
});

describe("the session-nets histogram", () => {
  it("gets an x-axis: its low end, $0 and its high end", () => {
    const html = text(<TailCard sessionNets={nets} tail={null} cvar={null} />);
    expect(html).toContain('class="pv-xaxis');
    expect(html).toMatch(/pv-xaxis[^>]*>.*-\$100.*\$0.*\$400/s);
  });

  it("on an arm's page drops the worst session the tiles carry, and a CVaR still waiting", () => {
    const html = text(<TailCard sessionNets={nets} tail={null} cvar={null} armPage />);
    expect(html).not.toContain('stat-label">worst session');
    expect(html).not.toContain('stat-label">CVaR');
    expect(html).toContain("best session");
  });
});

describe("an arm's record page", () => {
  it("holds a placeholder of fixed height, with every jump's anchor, until both reads land", () => {
    const html = text(<ArmRecord module="ladder" name="tight" />);
    expect(html).toContain("ar-loading");
    expect(html).toContain('class="skeleton');
    for (const j of ARM_RECORD_JUMPS) expect(html).toContain(`id="${j.id}"`);
  });

  it("runs strip, tiles, chart, risk, run, edge, then the waiting line", () => {
    const html = page(true);
    const at = [
      "read from 16 Nov",
      "deepest below its high",
      "expectancy",
      "cumulative net, by session",
      "the lots held",
      "by calendar days held",
      "without the biggest winners",
      "Waiting on data",
    ].map((s) => html.indexOf(s));
    expect(at.every((i) => i > -1)).toBe(true);
    expect([...at].sort((a, b) => a - b)).toEqual(at);
    for (const j of ARM_RECORD_JUMPS) expect(html).toContain(`id="${j.id}"`);
  });

  it("states each figure once", () => {
    const seen = labels(page(false));
    expect(seen.length).toBeGreaterThan(10);
    expect(seen.filter((l, i) => seen.indexOf(l) !== i)).toEqual([]);
  });

  it("drops capture rate and the release, VIX and term cuts for a book of shares", () => {
    const shares = page(true);
    expect(shares).not.toContain("capture rate");
    expect(shares).not.toMatch(/>release</);
    expect(shares).not.toMatch(/>VIX</);
    const options = page(false);
    expect(options).toContain("capture rate");
  });

  it("marks the arm now and its deepest fall on the chart, from core's figures", () => {
    const html = page(true);
    expect(html).toContain("marked now $380.00");
    expect(html).toContain("deepest -$211.00 below its high, 19 Nov 11:44");
  });
});
