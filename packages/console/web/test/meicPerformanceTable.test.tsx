import { describe, it, expect } from "vitest";
import { renderToString } from "react-dom/server";
import { MemoryRouter } from "react-router-dom";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { meicSetApartGroup, type ChangeRow, type ModulePerformanceResult } from "@console/shared";
import {
  MeicPerformanceTab,
  PoweredTable,
  VsControl,
  setApartWords,
  splitStudyArms,
  vsControlByArm,
} from "../src/pages/Meic/MeicPerformanceTab";
import { MEIC_SLIDES, NAV_DECL } from "../src/lightbox/navGroups";
import { PerformanceSlide } from "../src/components/performance/PerformanceSlide";

const html = (el: React.ReactElement, client = new QueryClient()) =>
  renderToString(
    <QueryClientProvider client={client}>
      <MemoryRouter>{el}</MemoryRouter>
    </QueryClientProvider>,
  )
    .replace(/<!--\s*-->/g, "")
    .replace(/ data-discover="true"/g, "");

const GAP = {
  per_session: 400,
  per_session_ci: [100, 700] as [number, number],
  per_trade: -30.99,
  per_trade_ci: [-79.25, 11.47] as [number, number],
  level: 0.95,
  first: null,
  last: null,
};

function row(over: Partial<ChangeRow>): ChangeRow {
  return {
    kind: "arm",
    name: "bp-10k",
    description: null,
    id: null,
    arm: "bp-10k",
    against: "control",
    status: null,
    gap: GAP,
    reading: "leaning",
    basis: "per_trade",
    direction: "worse",
    sessions: 14,
    sessions_to_decision: 6,
    ...over,
  };
}

describe("the performance tab's cuts by session quality and IV rank (#1739)", () => {
  const b = (bucket: string, sessions: number) => ({ bucket, trades: 4, sessions, winPct: 50, avgNet: 2 });

  it("draws a cut with buckets to compare as the shared table", () => {
    const out = html(<PoweredTable rows={[b("calm", 3), b("busy", 2)]} head="session" />);
    expect(out).toContain("<th>session</th>");
    expect(out).toContain("<td>calm</td>");
  });

  it("withholds a cut with one bucket, saying why, and draws no table", () => {
    const out = html(<PoweredTable rows={[b("calm", 3)]} head="IV rank" />);
    expect(out).toContain("Single bucket (calm)");
    expect(out).not.toContain("<table");
  });
});

describe("MEIC's arms in one table", () => {
  it("keys each arm's line against control by its tag, leaving declared items out", () => {
    const m = vsControlByArm([row({}), row({ kind: "declared", arm: "bp-10k", name: "x" }), row({ kind: "advised", arm: "advised:late" })]);
    expect([...m.keys()]).toEqual(["bp-10k", "advised:late"]);
    expect(m.get("bp-10k")?.kind).toBe("arm");
  });

  it("shows the gap per trade and the reading, the interval in its title, and a dash without one", () => {
    expect(html(<VsControl row={row({})} arm="bp-10k" />)).toContain("-$30.99/trade");
    expect(html(<VsControl row={row({})} arm="bp-10k" />)).toContain('title="-$30.99 a trade [-$79.25, $11.47]');
    expect(html(<VsControl row={row({})} arm="bp-10k" />)).toContain("leaning worse");
    expect(html(<VsControl row={undefined} arm="bp-5k" />)).toContain("—");
    expect(html(<VsControl row={undefined} arm="control" />)).toContain("—");
  });

  it("draws no per-arm cards where the module compares its arms in a table of its own", () => {
    const perf: ModulePerformanceResult = {
      ok: true,
      module: "meic",
      mode: "paper",
      schema: "meic_ic",
      era: { key: "current", from: null, note: null, moduleEra: null },
      nRecords: 2,
      groups: [{ tag: "control", reading: { sample: 2 }, sessionNets: [["2026-11-20", 10]], tradeNets: [5, 5] }],
      exitReasons: [],
      heldBack: [],
      pairs: [],
      breaks: [],
      excursions: { ok: false } as ModulePerformanceResult["excursions"],
      error: null,
    };
    const client = () => {
      const c = new QueryClient();
      c.setQueryData(["performance", "meic", "current", "paper"], perf);
      return c;
    };
    expect(html(<PerformanceSlide module="meic" />, client())).toContain("How has each arm done?");
    // With every arm and MEIC's rule, control draws beneath on an axis of its own (#1779); a picked arm,
    // or a module with no rule, keeps one axis.
    expect(html(<PerformanceSlide module="meic" armCards={false} setApart={meicSetApartGroup} />, client())).toContain(
      "set apart, on an axis of their own",
    );
    expect(html(<PerformanceSlide module="meic" armCards={false} />, client())).not.toContain("set apart, on an axis");
    const out = html(<PerformanceSlide module="meic" armCards={false} />, client());
    expect(out).not.toContain("How has each arm done?");
    expect(out).toContain("cumulative net P&amp;L");
  });

  it("reads an arm's net, win rate, expectancy, profit factor and drawdown n/r while a condor there has no fees recorded (#1829)", () => {
    const empty = {
      equity: [],
      risk: {
        sharpe: null,
        sortino: null,
        calmar: null,
        recoveryFactor: null,
        sampleSize: 0,
        undersampledFlag: true,
        sharpeOverfitFlag: false,
      },
      periods: [],
      studyArms: [],
      bySession: [],
      byIvRank: [],
      regimeCoverage: [],
    };
    const arm = { arm: "bp-10k", trades: 10, sessions: 5, grossPnl: 120, fees: 20 };
    const c = new QueryClient();
    c.setQueryData(["meic-performance", "paper", "daily", null, null, null], {
      ...empty,
      arms: [{ ...arm, netPnl: null, winRatePct: null, expectancy: null, profitFactor: null, maxDrawdown: null }],
    });
    c.setQueryData(["performance", "meic", "ALL", "paper"], { ok: true, groups: [] });
    const out = html(<MeicPerformanceTab mode="paper" symbol={null} profile={null} />, c);
    const row = /<a href="\/meic\/arm\/bp-10k">bp-10k<\/a>[\s\S]*?<\/tr>/.exec(out)?.[0] ?? "";
    expect(row.match(/<span class="muted">n\/r<\/span>/g)).toHaveLength(5);
  });

  it("marks each arm's standing in the table: retired chipped with its date and faded, history folded", () => {
    const arm = (name: string, net: number) => ({
      arm: name,
      trades: 10,
      sessions: 5,
      grossPnl: net + 20,
      fees: 20,
      netPnl: net,
      winRatePct: 50,
      expectancy: net / 10,
      profitFactor: 1.2,
      maxDrawdown: 100,
    });
    const meicPerf = {
      arms: [arm("control", 300), arm("bp-10k", 200), arm("gex-open", -50), arm("advised:late", 10)],
      equity: [],
      risk: {
        sharpe: null,
        sortino: null,
        calmar: null,
        recoveryFactor: null,
        sampleSize: 0,
        undersampledFlag: true,
        sharpeOverfitFlag: false,
      },
      periods: [],
      studyArms: [],
      bySession: [],
      byIvRank: [],
      regimeCoverage: [],
    };
    const group = (tag: string, kind: "trading" | "retired" | "history", since: string | null = null) => ({
      tag,
      reading: {},
      sessionNets: [],
      tradeNets: [],
      standing: { kind, since },
    });
    const c = new QueryClient();
    c.setQueryData(["meic-performance", "paper", "daily", null, null, null], meicPerf);
    c.setQueryData(["performance", "meic", "ALL", "paper"], {
      ok: true,
      groups: [
        group("control", "trading"),
        group("bp-10k", "trading"),
        group("gex-open", "retired", "2026-11-10"),
        group("advised:late", "history"),
      ],
    });
    const out = html(<MeicPerformanceTab mode="paper" symbol={null} profile={null} />, c);
    expect(out).toContain(
      '<tr class="mp-faint"><td><a href="/meic/arm/gex-open">gex-open</a><span class="al-st">retired 2026-11-10</span>',
    );
    expect(out).toMatch(/<tr><td><a href="\/meic\/arm\/bp-10k">bp-10k<\/a><\/td>/);
    expect(out).not.toContain("advised:late");
    expect(out).toContain("Show 1 history arm<");
    // The header's pick narrows the table to one arm, which shows even when it is history.
    const picked = { ...meicPerf, arms: [arm("advised:late", 10)] };
    c.setQueryData(["meic-performance", "paper", "daily", null, "advised:late", null], picked);
    const one = html(<MeicPerformanceTab mode="paper" symbol={null} profile="advised:late" />, c);
    expect(one).toContain('href="/meic/arm/advised%3Alate"');
    expect(one).not.toContain("history arm<");
  });

  it("draws the study lines of the set-apart arms on an axis of their own, beneath the arms' (#1763)", () => {
    const line = (arm: string, cumulative: number) => ({ arm, points: [{ date: "2026-12-04", cumulative }] });
    const lines = [line("bp-25k", 15_700), line("control", 983_000), line("advised:late", 400_000), line("bp-10k", 9_000)];
    expect(splitStudyArms(lines)).toEqual({
      arms: [lines[0], lines[3]],
      setApart: [lines[1], lines[2]],
    });
    const c = new QueryClient();
    c.setQueryData(["meic-performance", "paper", "daily", null, null, null], {
      arms: [],
      equity: [],
      risk: {
        sharpe: null,
        sortino: null,
        calmar: null,
        recoveryFactor: null,
        sampleSize: 0,
        undersampledFlag: true,
        sharpeOverfitFlag: false,
      },
      periods: [],
      studyArms: lines,
      bySession: [],
      byIvRank: [],
      regimeCoverage: [],
    });
    const out = html(<MeicPerformanceTab mode="paper" symbol={null} profile={null} />, c);
    // Each axis's legend holds its own lines: the arms before the second axis's heading, the set-apart arms after it.
    const [first, second] = out.split("set apart, on an axis of their own");
    expect(second).toBeDefined();
    const studyFirst = first!.slice(first!.lastIndexOf("ignores the header"));
    for (const arm of ["bp-25k", "bp-10k"]) {
      expect(studyFirst).toContain(`> ${arm}<`);
      expect(second).not.toContain(`> ${arm}<`);
    }
    for (const arm of ["control", "advised:late"]) {
      expect(studyFirst).not.toContain(`> ${arm}<`);
      expect(second).toContain(`> ${arm}<`);
    }
    expect(second).toContain("Control and 1 advised arm: each trades hundreds");
    // One set-apart line speaks of one arm.
    expect(setApartWords([lines[1]!])).toBe("Control: trades hundreds of condors a session, so on the arms' axis it would flatten them.");
    // With nothing set apart the card is the arms' one axis, and says nothing of a second.
    c.setQueryData(["meic-performance", "paper", "daily", null, null, null], {
      ...c.getQueryData(["meic-performance", "paper", "daily", null, null, null])!,
      studyArms: [lines[0]],
    });
    expect(html(<MeicPerformanceTab mode="paper" symbol={null} profile={null} />, c)).not.toContain("set apart, on an axis");
  });

  it("has no analysis tab: each arm's page holds it, and the old address reaches performance", () => {
    expect(MEIC_SLIDES.map((x) => x.id as string)).not.toContain("analysis");
    expect(NAV_DECL.meic.legacy?.["analysis"]).toBe("performance");
  });
});
