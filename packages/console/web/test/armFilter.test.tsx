import { describe, it, expect } from "vitest";
import { renderToString } from "react-dom/server";
import type { ArmAnalysis, ArmStanding, RegimeArm, RegimeCuts } from "@console/shared";
import { MemoryRouter } from "react-router-dom";
import { matchesArm } from "../src/lib/armTag";
import { cutsForArm } from "../src/components/RegimeCutsTab";
import { pickerRow } from "../src/components/analysis/AnalysisSlide";
import { ArmList, openingArm } from "../src/components/performance/ArmList";
import { ArmListSection, armRow } from "../src/components/performance/ArmListSection";

const text = (node: React.ReactElement) => renderToString(node).replace(/<!--\s*-->/g, "");

describe("the arm picker's tag rule", () => {
  it("a group is its arm: picking one keeps that arm alone (#1579)", () => {
    expect(matchesArm("advised:x", "advised:x")).toBe(true);
    expect(matchesArm("advised:x@exp-1", "advised:x")).toBe(false);
    expect(matchesArm("control", "advised:x")).toBe(false);
  });

  it("passes everything when no arm is picked", () => {
    expect(matchesArm("anything", null)).toBe(true);
    expect(matchesArm("anything", undefined)).toBe(true);
  });
});

describe("cutsForArm", () => {
  const arm = (name: string) => ({ arm: name }) as RegimeArm;
  const cuts = {
    arms: [arm("control"), arm("range-high")],
    crossTabs: [
      {
        dims: ["gex", "trend"],
        arms: [
          { arm: "control", cells: [] },
          { arm: "range-high", cells: [] },
        ],
      },
    ],
    multiplicity: { intervals: 40 },
  } as unknown as RegimeCuts;

  it("narrows every table and cross-tab to the picked arm, and leaves document stamps alone", () => {
    const one = cutsForArm(cuts, "range-high");
    expect(one.arms.map((a) => a.arm)).toEqual(["range-high"]);
    expect(one.crossTabs[0]?.arms.map((a) => a.arm)).toEqual(["range-high"]);
    expect(one.multiplicity).toBe(cuts.multiplicity);
  });

  it("is the whole cut when no arm is picked", () => {
    expect(cutsForArm(cuts, null)).toBe(cuts);
  });
});

describe("the arm list as the analysis picker", () => {
  const a = (net: number) =>
    ({
      reading: { net_pnl: net },
      stress: { sessions: 12 },
      coverage: { trades: 30 },
      drawdowns: { deepest: [{ depth: 400 }] },
      worst_trade: { net: -120 },
    }) as unknown as ArmAnalysis;
  const trading: ArmStanding = { kind: "trading", since: null };
  const retired: ArmStanding = { kind: "retired", since: "2026-10-15" };
  const history: ArmStanding = { kind: "history", since: null };

  it("lists every arm with its net toned by sign, its deepest fall as a loss, and marks the picked one", () => {
    const rows = [pickerRow("control", a(1545.88), trading), pickerRow("range-high", a(-2795.66), trading)];
    const html = text(<ArmList rows={rows} worstHead="worst trade" picked="range-high" onPick={() => {}} />);
    expect(html).toMatch(/al-net num pnl-pos">\$1,545\.88/);
    expect(html).toMatch(/al-net num pnl-neg">-\$2,795\.66/);
    expect(html).toMatch(/pnl-neg">-\$400\.00/);
    expect(html).toContain('aria-pressed="true" title="Show range-high');
    expect(html).toContain('aria-pressed="false" title="Show control');
  });

  it("groups trading, then retired with its date, then history folded", () => {
    const rows = [
      pickerRow("strat_test:double_calendar", a(-1), retired),
      pickerRow("advised:x:iron_fly", a(1), history),
      pickerRow("strat_test:iron_condor", a(1), trading),
    ];
    const html = text(<ArmList rows={rows} worstHead="worst trade" picked="strat_test:iron_condor" onPick={() => {}} />);
    expect(html.indexOf("trading · 1")).toBeLessThan(html.indexOf("retired · 1"));
    expect(html.indexOf("retired · 1")).toBeLessThan(html.indexOf("history · 1"));
    expect(html).toContain("retired 2026-10-15");
    expect(html).toContain("Show 1 history arm<");
    expect(html).not.toContain("advised:x:");
  });

  it("opens history when the picked arm is one", () => {
    const html = text(
      <ArmList
        rows={[pickerRow("advised:x:iron_fly", a(1), history)]}
        worstHead="worst trade"
        picked="advised:x:iron_fly"
        onPick={() => {}}
      />,
    );
    expect(html).toContain("Hide history arms");
    expect(html).toContain("advised:x:");
  });

  it("opens on the address's arm when it was read, else the first still trading, never a history arm", () => {
    const rows = [
      { tag: "advised:x", standing: history },
      { tag: "double_calendar", standing: retired },
      { tag: "iron_condor", standing: trading },
    ];
    expect(openingArm(rows, null)).toBe("iron_condor");
    expect(openingArm(rows, "advised:x")).toBe("advised:x");
    expect(openingArm(rows, "gone")).toBe("iron_condor");
    expect(openingArm([{ tag: "control" }], null)).toBe("control");
    expect(openingArm([], "control")).toBeNull();
    expect(
      openingArm(
        [
          { tag: "h", standing: history },
          { tag: "r", standing: retired },
        ],
        null,
      ),
    ).toBe("r");
    expect(openingArm([{ tag: "h", standing: history }], null)).toBe("h");
  });

  it("reads a performance row's figures from the reading: worst_session is {session, net}", () => {
    const row = armRow({
      tag: "iron_condor",
      reading: { sessions: 37, sample: 105, net_pnl: 4775.13, worst_session: { session: "2026-11-05", net: -2829.73 } },
      sessionNets: [],
      tradeNets: [],
      underwater: { series: [], current: -2355, max: -2829.73, typical: -767, recovery_days: 19, episodes: 4, closed: 3 },
      standing: trading,
    });
    expect(row).toEqual({
      tag: "iron_condor",
      standing: trading,
      sessions: 37,
      trades: 105,
      net: 4775.13,
      fall: -2829.73,
      worst: -2829.73,
    });
    expect(armRow({ tag: "x", reading: { worst_session: null }, sessionNets: [], tradeNets: [] }).worst).toBeNull();
  });

  it("reads the fall the strip reads: marked whole where the module marks its arms (#1740)", () => {
    const marked = (deepest: { depth: number; at: string; high: number; high_at: string | null } | null) => ({
      basis: "bid, gross",
      at: "bid",
      closed: 940.23,
      open: -263.16,
      open_n: 3,
      marked: 677.07,
      as_of: "2026-12-04T19:59:00-05:00",
      ticks: 9000,
      deepest,
    });
    const base = {
      tag: "session",
      reading: { sessions: 10 },
      sessionNets: [],
      tradeNets: [],
      underwater: { series: [], current: 0, max: 0, typical: 0, recovery_days: null, episodes: 0, closed: 0 },
    };
    const deep = { depth: -1484.98, at: "2026-11-25T11:44:00-05:00", high: 774.13, high_at: null };
    expect(armRow({ ...base, marked: marked(deep), strip: "marked" }).fall).toBe(-1484.98);
    expect(armRow({ ...base, marked: marked(null), strip: "marked" }).fall).toBe(0);
    expect(armRow(base).fall).toBe(0); // no mark: the closed fall, by session
  });

  it("says the sessions column counts sessions with a close (#1740)", () => {
    const html = renderToString(<ArmList rows={[]} worstHead="worst session" onPick={() => {}} />);
    expect(html).toContain("sessions with a close");
    // A phone's row says it too, under the arm's name.
    const row = { tag: "session", sessions: 10, trades: 20, net: 940.23, fall: -1484.98, worst: 38.31 };
    const one = renderToString(<ArmList rows={[row]} worstHead="worst session" onPick={() => {}} />).replace(/<!--\s*-->/g, "");
    expect(one).toMatch(/<span class="num">10<\/span> sessions with a close ·/);
  });

  it("links each row to its page where the module has them", () => {
    const html = renderToString(
      <MemoryRouter>
        <ArmList rows={[pickerRow("iron_condor", a(1), trading)]} worstHead="worst session" href={(t) => `/earnings/arm/${t}`} />
      </MemoryRouter>,
    );
    expect(html).toContain('href="/earnings/arm/iron_condor"');
    expect(html).toContain("Open iron_condor&#x27;s page");
  });

  it("is one section for every module that lists its arms: its card, its rows, and its empty line where given", () => {
    const section = (el: React.ReactElement) => text(<MemoryRouter>{el}</MemoryRouter>);
    const group = {
      tag: "iron_condor",
      reading: { sessions: 3, sample: 4, net_pnl: 12 },
      sessionNets: [],
      tradeNets: [],
      standing: trading,
    };
    const listed = section(
      <ArmListSection
        module="weeklyput"
        groups={[group]}
        href={(t) => `/weeklyput/arm/${t}`}
        question="Which arm?"
        empty="reading the arms…"
      />,
    );
    expect(listed).toContain("arms · 1");
    expect(listed).toContain('href="/weeklyput/arm/iron_condor"');
    expect(listed).not.toContain("reading the arms…");
    const none = section(<ArmListSection module="weeklyput" groups={[]} href={(t) => t} question="Which arm?" empty="reading the arms…" />);
    expect(none).toContain("arms · 0");
    expect(none).toContain("reading the arms…");
  });
});
