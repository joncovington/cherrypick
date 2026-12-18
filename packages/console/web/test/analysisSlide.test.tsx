import { describe, it, expect } from "vitest";
import { renderToString } from "react-dom/server";
import { MemoryRouter } from "react-router-dom";
import type { ArmAnalysis, Breakdowns, CapitalReading, DrawdownEpisode, ExecutionReading } from "@console/shared";
import {
  ArmCard,
  BreakdownTables,
  CapitalTiles,
  EpisodesTable,
  ExecutionTable,
  WindowLine,
} from "../src/components/analysis/AnalysisSlide";

const text = (node: React.ReactElement) => renderToString(node).replace(/<!--\s*-->/g, "");

/** An arm card reads the URL for its open lightbox, so it renders inside a router. */
const card = (a: ArmAnalysis) =>
  text(
    <MemoryRouter>
      <ArmCard module="flies" tag="control" a={a} updatedAt={0} />
    </MemoryRouter>,
  );

const episode = (over: Partial<DrawdownEpisode> = {}): DrawdownEpisode => ({
  peak_session: "2026-10-01",
  peak_equity: 100,
  low_session: "2026-10-05",
  low_equity: 40,
  depth: 60,
  recovered_session: "2026-10-07",
  open: false,
  sessions_falling: 2,
  sessions_recovering: 2,
  days_falling: 4,
  days_recovering: 2,
  ...over,
});

function arm(over: Partial<ArmAnalysis> = {}): ArmAnalysis {
  return {
    version: 1,
    reading: {},
    best_trade: { net: 120, session: "2026-10-01", entry_time: null },
    worst_trade: { net: -80, session: "2026-10-05", entry_time: null },
    streaks: { longest_win: 22, longest_loss: 5, current: { kind: "loss", length: 1 } },
    session_streaks: { longest_win: 3, longest_loss: 2, current: { kind: "loss", length: 1 } },
    drawdowns: { count: 1, open: null, deepest: [episode()], longest_closed: episode() },
    durability: {
      net: 124,
      trades: 20,
      without_top: [
        { fraction: 0.05, asked: 1, removed: 1, removed_net: 100, net: 24, sign_flips: false },
        { fraction: 0.1, asked: 2, removed: 1, removed_net: 150, net: -26, sign_flips: true },
      ],
    },
    stress: {
      historical: 60,
      reordered: null,
      grouped: null,
      sessions: 5,
      quantile: 0.95,
      resamples: 2000,
      block: 5,
      seed: 1,
      withheld: "5 sessions, fewer than 20",
    },
    coverage: { trades: 20, entry_time: 20, exit_time: 20, entry_spot: 18, exit_spot: 20 },
    ...over,
  };
}

describe("ArmCard", () => {
  it("shows a drawdown as a loss and the session runs beside the trade runs", () => {
    const html = card(arm());
    expect(html).toContain("-$60.00");
    expect(html).toContain("22 W / 5 L");
    expect(html).toContain("1 down");
  });

  it("names a withheld stress test and draws its figures as dashes, never zero", () => {
    const html = card(arm());
    expect(html).toContain("stress test withheld");
    expect(html).toContain("5 sessions, fewer than 20");
    expect(html).not.toContain("$0.00");
  });

  it("flags a sign flip and says when fewer winners were removed than asked", () => {
    const html = card(arm());
    expect(html).toContain("sign flips");
    expect(html).toContain(" of 2");
  });

  it("draws days held as its own card, flagged as set by the exits, and none for a same-day book", () => {
    const row = (bucket: string, net: number, thin: boolean) => ({
      bucket,
      trades: 6,
      sessions: thin ? 2 : 6,
      net,
      win_rate: net > 0 ? 0.8 : 0.3,
      avg_net: net / 6,
      best: 50,
      worst: -90,
      thin,
    }); // fmt: skip
    const held = { min_sessions: 5, skipped: 3, too_short: 21, rows: [row("2 days", 240, false), row("21+ days", -310, true)] };
    const html = card(arm({ held }));
    expect(html).toContain("by days held");
    expect(html).toContain("set by the exits");
    expect(html).toContain("21+ days");
    expect(html).toContain("-$310.00");
    expect(html).toContain("3 trades not bucketed");
    expect(html).toContain("21 trades left out: closed within 10 minutes of opening");
    // A book that never holds overnight (null) and a reply from before the cut (absent) draw nothing.
    expect(card(arm({ held: null }))).not.toContain("by days held");
    expect(card(arm())).not.toContain("by days held");
  });

  it("says how many trades carry the spot fields when some do not", () => {
    const html = card(arm());
    expect(html).toContain("18: entry spot");
  });

  it("marks an open drawdown as not yet recovered", () => {
    const open = episode({ recovered_session: null, open: true, sessions_recovering: null, days_recovering: null });
    expect(text(<EpisodesTable episodes={[open]} />)).toContain("not yet");
    // The open drawdown's depth is on the card; the episodes table is behind its button.
    const html = card(arm({ drawdowns: { count: 1, open, deepest: [open], longest_closed: null } }));
    expect(html).toContain("deepest drawdowns");
    expect(html).not.toContain("not yet");
  });

  it("asks its questions in sections and keeps the long tables and the captions out of the card", () => {
    const html = card(arm({ buckets: breakdowns() }));
    for (const q of ["How has it run?", "How deep did it fall", "Does the edge survive", "What was known at entry"]) {
      expect(html).toContain(q);
    }
    // The breakdown tables are a lightbox from the card: its summary and one button per cut stay.
    expect(html).not.toContain("scheduled releases that day");
    expect(html).toContain("not bucketed");
    expect(html).toContain(">release<");
    // The captions are behind the ? ; the amber flag stays beside the title.
    expect(html).not.toContain("historical associations");
    expect(html).not.toContain("winners are removed from the result");
    expect(html).toContain("not predictions");
  });
});

function cap(over: Partial<CapitalReading> = {}): CapitalReading {
  return {
    peak_risk: {
      peak: 5525,
      session: "2026-09-04",
      at: null,
      trades: 37,
      capital_known: 37,
      untimed: 0,
      basis: "session",
      span: "one_session",
      withheld: null,
    },
    return_on_peak_risk: -0.0348,
    max_drawdown_over_peak_risk: 0.3397,
    allocation: {
      declared: [],
      sessions: 30,
      covered: 0,
      uncovered: 0,
      return: null,
      max_drawdown: null,
      max_drawdown_dollars: null,
      current: null,
      capital_over_max_drawdown: null,
    },
    ...over,
  };
}

describe("CapitalTiles", () => {
  it("shows the observed peak and its ratios, and says when no allocation is declared", () => {
    const html = text(<CapitalTiles c={cap()} />);
    expect(html).toContain("$5,525.00");
    expect(html).toContain("-3.5%");
    expect(html).toContain("34.0%");
    expect(html).toContain("none declared");
  });

  it("labels the peak by core's span: at once or in one session (#1722)", () => {
    // The label comes from core's `span`, never from a mapping of `basis` here.
    const withSpan = (span: "at_once" | "one_session", basis: "session" | "intraday" | "book" = "session") =>
      text(<CapitalTiles c={cap({ peak_risk: { ...cap().peak_risk, basis, span } })} />);
    const session = withSpan("one_session");
    expect(session).toContain("peak risk in one session");
    expect(session).not.toContain("at once");
    expect(withSpan("at_once", "intraday")).toContain("peak risk at once");
    expect(withSpan("one_session", "book")).toContain("each book&#x27;s recorded session peak");
  });

  it("labels a peak plainly where core gives no span, or withholds it", () => {
    const none = text(<CapitalTiles c={cap({ peak_risk: { ...cap().peak_risk, span: null } })} />);
    expect(none).toContain(">peak risk<");
    expect(none).toContain("at once or in one session");
    const old = text(<CapitalTiles c={cap({ peak_risk: { ...cap().peak_risk, span: undefined } })} />);
    expect(old).toContain(">peak risk<");
  });

  it("labels a withheld peak plainly even where core gives a span", () => {
    const html = text(
      <CapitalTiles
        c={cap({ peak_risk: { ...cap().peak_risk, peak: null, withheld: "no trade records its capital", span: "at_once" } })}
      />,
    );
    expect(html).toContain(">peak risk<");
    expect(html).not.toContain("peak risk at once");
  });

  it("says in the peak's title how each basis made it, and reads a missing basis as summed by session", () => {
    const title = (basis: "session" | "intraday" | "mixed" | null) =>
      text(<CapitalTiles c={cap({ peak_risk: { ...cap().peak_risk, basis, span: basis === "intraday" ? "at_once" : "one_session" } })} />);
    expect(title("intraday")).toContain("summed where positions&#x27; entry and exit times overlap");
    expect(title("mixed")).toContain("positions open across sessions, plus same-session positions where their times overlap");
    expect(title("session")).toContain("positions summed over every session they were open");
    expect(title(null)).toContain("positions summed over every session they were open");
  });

  it("never names its net-over-largest-peak the performance slide's return on peak risk", () => {
    // Two different ratios: Σ net / Σ session peaks there, whole net / largest peak here.
    const html = text(<CapitalTiles c={cap()} />);
    expect(html).toContain("net / largest peak");
    expect(html.toLowerCase()).not.toContain(">return on peak risk<");
  });

  it("names a withheld peak and draws it as a dash, never zero", () => {
    const html = text(
      <CapitalTiles
        c={cap({
          peak_risk: { ...cap().peak_risk, peak: null, capital_known: 0, withheld: "no trade in this window records its capital at risk" },
          return_on_peak_risk: null,
          max_drawdown_over_peak_risk: null,
        })}
      />,
    );
    expect(html).toContain("peak risk unknown");
    expect(html).not.toContain("$0.00");
  });

  it("reads a declared allocation and counts the sessions before it", () => {
    const allocation = {
      ...cap().allocation,
      declared: [{ from: "2026-09-01", capital: 25000, note: null }],
      covered: 20,
      uncovered: 10,
      return: 0.012,
      max_drawdown: 0.08,
      max_drawdown_dollars: 2000,
      current: 25000,
      capital_over_max_drawdown: 12.5,
    };
    const html = text(<CapitalTiles c={cap({ allocation })} />);
    expect(html).toContain("$25,000.00");
    expect(html).toContain("1.2%");
    expect(html).toContain("12.5×");
    expect(html).toContain("10 of 30 sessions come before the first declared allocation");
  });
});

function ladder(over: Partial<ExecutionReading> = {}): ExecutionReading {
  return {
    trades: 37,
    covered: 37,
    scope: "all",
    basis: "cost",
    net: 2088.04,
    slippage: 625,
    rows: [
      { multiple: 1, extra: 0, net: 2088.04, change: 0 },
      { multiple: 2, extra: -625, net: 1463.04, change: -0.2993 },
    ],
    breakeven_multiple: 4.34,
    withheld: null,
    ...over,
  };
}

describe("ExecutionTable", () => {
  it("shows the net at each multiple and where it reaches zero", () => {
    const html = text(<ExecutionTable e={ladder()} />);
    expect(html).toContain("$1,463.04");
    expect(html).toContain("-29.9%");
    expect(html).toContain("reaches zero at 4.3×");
    expect(html).toContain("charged as its own cost");
  });

  it("says when it reads only the trades that record slippage, and that the net is theirs", () => {
    const html = text(<ExecutionTable e={ladder({ scope: "covered", covered: 137, trades: 301, basis: "in_gross" })} />);
    expect(html).toContain("137 of 301 trades that record slippage");
    expect(html).toContain("already inside gross");
  });

  it("names a withheld ladder and draws no table", () => {
    const html = text(<ExecutionTable e={ladder({ rows: [], withheld: "no trade in this window records its slippage" })} />);
    expect(html).toContain("not computed");
    expect(html).not.toContain("<table");
  });
});

function breakdowns(): Breakdowns {
  const row = (bucket: string, sessions: number, net: number) => ({
    bucket,
    trades: sessions * 7,
    sessions,
    net,
    win_rate: 0.75,
    avg_net: net / (sessions * 7),
    best: 120,
    worst: -90,
    thin: sessions < 5,
  }); // fmt: skip
  return {
    min_sessions: 5,
    weekday: { rows: [row("Mon", 7, 300.35), row("Fri", 9, -1202.66)], skipped: 0 },
    hour: { rows: [], skipped: 40 },
    month: { rows: [row("2026-10", 12, -500)], skipped: 0 },
    event: { rows: [row("none", 25, 1482), row("CPI", 2, -585.21)], skipped: 0 },
  };
}

describe("BreakdownTables", () => {
  it("draws one column set for every dimension", () => {
    const html = text(<BreakdownTables b={breakdowns()} />);
    expect(html).toContain("day of week");
    expect(html).toContain("-$1,202.66");
    expect(html).toContain("scheduled releases that day");
  });

  it("marks a thin row and gives it no tone", () => {
    const html = text(<BreakdownTables b={breakdowns()} />);
    expect(html).toContain(">thin<");
    // The thin CPI row's net is drawn, but never in the loss colour a finding would get.
    expect(html).toMatch(/<td>-\$585\.21<\/td>/);
    expect(html).toMatch(/class="pnl-neg">-\$1,202\.66/);
  });

  it("says when a dimension has nothing to break down, and why", () => {
    const html = text(<BreakdownTables b={breakdowns()} />);
    expect(html).toContain("hour of entry: nothing to break down (40 trades record no entry time)");
  });
});

describe("BreakdownTables, one cut", () => {
  it("draws only the dimension a lightbox tab asks for", () => {
    const html = text(<BreakdownTables b={breakdowns()} only="weekday" />);
    expect(html).toContain("day of week");
    expect(html).not.toContain("scheduled releases that day");
    expect(html).not.toContain("hour of entry");
  });
});

describe("WindowLine", () => {
  it("names an arm's own era and the break that opened it", () => {
    const html = text(
      <WindowLine
        w={{
          scope: "arm_era",
          start: "2026-10-12",
          break: { break_date: "2026-10-12", scope: "range-high", kind: "arm_added", reason: "enters the roster" },
          reason: "its own break",
        }}
      />,
    );
    expect(html).toContain("2026-10-12");
    expect(html).toContain("its era: its own break (arm_added · range-high)");
  });

  it("leads with the arm's first entry where core says it set the read (#1722)", () => {
    const suite = text(
      <WindowLine
        w={{
          scope: "suite",
          start: "2026-08-21",
          first_entry: "2026-11-16",
          read_from: "2026-11-16",
          read_from_set_by: "first_entry",
          break: null,
          reason: "this ledger journals no measurement breaks",
        }}
      />,
    );
    expect(suite).toContain("read from <strong>2026-11-16</strong>, its first entry");
    expect(suite).toContain("within the suite window from 2026-08-21: this ledger journals no measurement breaks");
    const era = text(
      <WindowLine
        w={{
          scope: "arm_era",
          start: "2026-10-12",
          first_entry: "2026-10-13",
          read_from: "2026-10-13",
          read_from_set_by: "first_entry",
          break: { break_date: "2026-10-12", scope: "range-high", kind: "arm_added", reason: "enters the roster" },
          reason: "its own break",
        }}
      />,
    );
    expect(era).toContain("read from <strong>2026-10-13</strong>, its first entry");
    expect(era).toContain("within its era from 2026-10-12: its own break (arm_added · range-high)");
    // Where the window set the read, the line is as it was; the TS never compares the dates itself.
    const before = text(
      <WindowLine
        w={{
          scope: "suite",
          start: "2026-08-21",
          first_entry: "2026-11-16",
          read_from: "2026-08-21",
          read_from_set_by: "window",
          break: null,
          reason: "r",
        }}
      />,
    );
    expect(before).toContain("read from <strong>2026-08-21</strong> — the suite window: r");
  });

  it("names no window bound where the window has no start and the first entry set the read", () => {
    const html = text(
      <WindowLine
        w={{
          scope: "suite",
          start: null,
          first_entry: "2026-11-16",
          read_from: "2026-11-16",
          read_from_set_by: "first_entry",
          break: null,
          reason: "r",
        }}
      />,
    );
    expect(html).toContain("read from <strong>2026-11-16</strong>, its first entry — no window start bounds it: r");
    expect(html).not.toContain("within");
  });

  it("names the suite window and why the arm is read over it", () => {
    const html = text(
      <WindowLine
        w={{ scope: "suite", start: "2026-08-21", break: null, reason: "this module journals module-wide changes with no arm named" }}
      />,
    );
    expect(html).toContain("the suite window: this module journals module-wide changes");
  });
});

describe("the floor marker on an arm's analysis (#1742)", () => {
  it("flags every card beside any flag it has, and says the count under the arm's name", () => {
    const out = card(arm({ modeled: { floor_settled: 1 } }));
    const flags = (out.match(/class="help-flag"/g) ?? []).length;
    expect(flags).toBeGreaterThanOrEqual(3);
    expect((out.match(/⚑ 1 floor/g) ?? []).length).toBe(flags);
    expect(out).toContain("<span>not re-run</span>");
    expect(out).toContain("⚑ 1 trade in this read settled at a floor");
    expect(card(arm())).not.toContain("⚑");
  });
});
