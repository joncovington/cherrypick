import { describe, it, expect } from "vitest";
import { renderToString } from "react-dom/server";
import { MemoryRouter } from "react-router-dom";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import type { GroupsEditView, AutomationsGroupUnit, AutomationsGroupsRead, AutomationsLine, AutomationsPerformance } from "@console/shared";
import { groupHref, groupRows, NO_GROUP_LABEL } from "../src/pages/Automations/GroupUnit";
import { GroupsFlow } from "../src/pages/Automations/AutomationsGroups";
import { AutomationsCosts, AutomationsPerformancePage } from "../src/pages/Automations/AutomationsPages";

const html = (el: React.ReactElement, url = "/") =>
  renderToString(
    <QueryClientProvider client={new QueryClient()}>
      <MemoryRouter initialEntries={[url]}>{el}</MemoryRouter>
    </QueryClientProvider>,
  )
    .replace(/<!--\s*-->/g, "")
    .replace(/ data-discover="true"/g, "");

function line(net: number, drawdown = 0): AutomationsLine {
  return {
    trades: 3,
    net,
    gross: net + 9,
    fees: 3,
    settlement: 0,
    slippage: 6,
    netStress: net - 3,
    netMid: net + 6,
    wins: 2,
    mean: net / 3,
    worst: -50,
    drawdown,
    curve: [{ x: "2026-11-03", y: net }],
  };
}

const UNIT: AutomationsGroupUnit = {
  name: "default",
  enabled: true,
  allocation: 10000,
  max_risk: 2000,
  shares: { a: 60, b: 40 },
  members: ["a", "b"],
  line: line(-200, 500),
  against_allocation: { net: -0.02, drawdown: 0.05 },
  risk: { peak: 1600, session: "2026-11-06", cap: 2000, of_cap: 0.8 },
  member_risk: [
    { name: "a", share: 60, peak: 900, session: "2026-11-06", limit: 1200, of_limit: 0.75 },
    { name: "b", share: 40, peak: 900, session: "2026-11-05", limit: 800, of_limit: 1.125 },
  ],
  refused: { cap: 2, share: 1, unknown: 0, latest: [{ session: "2026-11-05", automation: "a", by: "cap" }] },
  together: {
    pairs: [{ a: "a", b: "b", zero_filled: 0.42, zero_filled_periods: 31, similarity: 0.8, similarity_periods: 12, thin: true }],
    effective_members: 1.38,
    members_counted: ["a", "b"],
    shared_periods: 31,
    thin: false,
    drawdown: { combined: 500, sum_of_arms: 800, benefit: 0.375 },
    min_periods: 20,
  },
};

/** One group's page on a made-up read of it. */
const shown = (over: Partial<AutomationsGroupUnit> = {}, perf?: AutomationsPerformance, words?: Record<string, string>, dated = false) => {
  const view = {
    today: "2026-11-18",
    next_session: "2026-11-19",
    counts: { on: 2, waiting: 0, off_group: 0, off_own: 0, retired: 0 },
    groups: [
      {
        name: "default",
        enabled: true,
        allocation: 10000,
        max_risk: 2000,
        shares: { a: 60, b: 40 },
        ...(dated ? { budget: { today: { allocation: 10000 }, pending: null, dated, history: [] } } : {}),
        members: ["a", "b"].map((name) => ({ name, enabled: true, start: null, state: "on", from: null, verdict: null, symbol: "XYZ" })),
      },
    ],
    ungrouped: [],
  } as unknown as GroupsEditView;
  const c = new QueryClient();
  c.setQueryData(["automations-group-units"], { groups: [{ ...UNIT, ...over }], ungrouped: { members: [], line: line(0) }, error: null });
  c.setQueryData(
    ["automations-performance"],
    perf ?? { dbPresent: true, arms: { a: line(100), b: line(-300) }, open: {}, combined: line(-200) },
  );
  if (words) c.setQueryData(["automations-builder-schema"], { schema: { words: { group_refused: words } }, error: null });
  return renderToString(
    <QueryClientProvider client={c}>
      <MemoryRouter initialEntries={["/automations/groups?group=default"]}>
        <GroupsFlow view={view} />
      </MemoryRouter>
    </QueryClientProvider>,
  )
    .replace(/<!--\s*-->/g, "")
    .replace(/ data-discover="true"/g, "");
};

describe("a group as one", () => {
  it("reads its net, worst fall and risk against its money and its cap", () => {
    const out = shown();
    expect(out).toContain("-$200.00");
    expect(out).toContain("3 trades, -2.0% of its $10,000");
    expect(out).toContain("-5.0% of its $10,000");
    expect(out).toContain("on Nov 6, 80% of its $2,000 cap");
    expect(out).toContain('aria-label="$1,600 of a $2,000 cap"');
    // Each automation against its share: one over it is drawn so.
    expect(out).toContain("$900 of $1,200");
    expect(out).toMatch(/class="is-over" style="width:100%".{0,120}\$900 of \$800/);
  });

  it("says since when its money is read, where trades closed before it had any, and names no one amount once it changed", () => {
    const out = shown({ against_allocation: { net: -0.02, drawdown: 0.05, since: "2026-11-05", changes: ["2026-11-04"] } });
    expect(out).toContain("3 trades, -2.0% of its money since Nov 5");
  });

  it("says the cap it had then, when that is no longer its cap", () => {
    const out = shown({ risk: { peak: 1600, session: "2026-11-06", cap: 3000, of_cap: 0.5333 } });
    expect(out).toContain("53% of the $3,000 cap it had then");
  });

  it("gives what is open at the middle price, and n/r while one has no price", () => {
    expect(shown({ open: { positions: 2, marked: 75.5 } })).toContain("2 trades, middle price");
    const out = shown({ open: { positions: 2, marked: null } });
    expect(out).toContain("2 trades, not all priced yet");
    expect(out).not.toContain("$0.00");
  });

  it("draws the running net with the stretch of its worst fall, and no graph for one trade", () => {
    const l = { ...line(50, 30), curve: [10, 60, 30, 50].map((y, i) => ({ x: `2026-11-0${i + 2}`, y })), fall: { start: 1, end: 2 } };
    const out = shown({ line: l });
    expect(out.match(/class="is-fall" points="([^"]*)"/)?.[1]?.split(" ")).toHaveLength(2);
    expect(out).toContain("Closed net added up over 4 trades, Nov 2 to Nov 5");
    // A fall from the zero before the first trade starts at the left edge.
    const zero = shown({ line: { ...l, curve: l.curve.map((p) => ({ ...p, y: p.y - 100 })), fall: { start: null, end: 0 } } });
    expect(zero).toMatch(/class="is-fall" points="0\.00,/);
    expect(shown()).not.toContain("ag-plot");
  });

  it("counts every rule that stopped an entry and says what bound each, in the module's words (#1732)", () => {
    const out = shown(
      {
        refused: {
          cap: 2,
          share: 0,
          unknown: 0,
          per_day: 3,
          max_open: 0,
          same_side: 1,
          latest: [
            { session: "2026-11-06", automation: "b", by: "same_side", words: "the same bet: XYZ already held leaning bullish" },
            { session: "2026-11-05", automation: "a", by: "per_day" },
          ],
        },
      },
      undefined,
      { cap: "the group's cap", per_day: "the group's entries a day", same_side: "the same bet" },
    );
    expect(out).toContain(">6 stopped<");
    expect(out).toContain("2 by the group&#x27;s cap · 3 by the group&#x27;s entries a day · 1 by the same bet");
    expect(out).toContain("the same bet: XYZ already held leaning bullish");
    expect(out).toContain("<span>the group&#x27;s entries a day</span>");
  });

  it("says how its automations move together, and marks too few days", () => {
    const out = shown();
    expect(out).toMatch(/1\.4.{0,60}of 2/);
    expect(out).toContain('title="b and a: 0.42 over 31 days"');
    expect(out).toContain("-$500.00");
    expect(out).toContain("-$800.00");
    expect(out).toContain(">31 days</span>");
    const thin = shown({ together: { ...UNIT.together!, shared_periods: 12, thin: true, effective_members: null } });
    expect(thin).toContain("thin, 12 days");
    expect(thin).toContain("too few days to tell");
  });

  it("writes a link of nothing without a sign", () => {
    const pairs = [{ ...UNIT.together!.pairs[0]!, zero_filled: -0.001 }];
    expect(shown({ together: { ...UNIT.together!, pairs } })).toContain("b and a: 0.00 over");
  });

  it("lets a running group's first day be changed while its budget is fixed", () => {
    const out = shown({}, undefined, undefined, true);
    expect(out).toContain("fixed while it runs");
    expect(out).toContain('id="grp-default-start"');
    expect(out).not.toContain('id="grp-default-allocation"');
  });

  it("says so when fewer than two have closed a trade", () => {
    expect(shown({ together: null })).toContain("once two of its automations have closed a trade");
  });

  it("says nothing has traded, with no money and no bar, for a group that has not", () => {
    const none = { ...line(0), trades: 0, curve: [] };
    const out = shown(
      { line: none, risk: null, together: null, against_allocation: null },
      { dbPresent: true, arms: {}, open: {}, combined: none },
    );
    expect(out).toContain("Nothing has traded yet");
    expect(out).toContain("What may it spend and risk?");
    expect(out).not.toContain("$0.00");
    expect(out).not.toContain("Do they help each other?");
  });

  it("lists each group's line and the automations in none, each name leading to Groups", () => {
    const read: AutomationsGroupsRead = { groups: [UNIT], ungrouped: { members: ["c"], line: line(999) }, error: null };
    expect(groupRows(read).map(([n]) => n)).toEqual(["default", NO_GROUP_LABEL]);
    expect(groupRows({ ...read, ungrouped: { members: [], line: line(0) } }).map(([n]) => n)).toEqual(["default"]);
    expect(groupHref("default")).toBe("/automations/groups?group=default");
    expect(groupHref(NO_GROUP_LABEL)).toBe("/automations/groups?group=_none");
  });
});

describe("a line with no closed trade (#1742)", () => {
  const none: AutomationsLine = { ...line(0), trades: 0, wins: 0, mean: null, worst: null, netStress: 0, netMid: 0 };
  const perf: AutomationsPerformance = {
    dbPresent: true,
    arms: { held: none, idle: none, a: line(100) },
    open: { held: { positions: 2, marked: -1107.5 } },
    combined: line(100),
  };

  it("reads what it holds at its mark, or a dash with nothing open, never a green $0", () => {
    const out = html(<AutomationsPerformancePage perf={perf} />);
    expect(out).toContain('<span class="muted">open -$1,107.50 marked</span>');
    expect(out).toContain('<span class="muted">—</span>');
    // The stress and mid nets of a line with no closed trade are no figure either.
    // Only the drawdown tile reads $0.00 now: the two arms with no trade read a dash.
    expect((out.match(/\$0\.00/g) ?? []).length).toBe(1);
    expect(out).not.toContain('pnl-pos">$0.00');
  });

  it("stands in the net tile while nothing at all has closed", () => {
    const flat: AutomationsPerformance = { ...perf, arms: { held: none }, combined: none };
    expect(html(<AutomationsPerformancePage perf={flat} />)).toContain("open -$1,107.50 marked");
  });
});

describe("where the open mark stands, row by row (#1742)", () => {
  const none: AutomationsLine = { ...line(0), trades: 0, wins: 0, mean: null, worst: null, netStress: 0, netMid: 0 };
  const seeded = (read: AutomationsGroupsRead, el: React.ReactElement, url: string) => {
    const client = new QueryClient();
    client.setQueryData(["automations-group-units"], read);
    return renderToString(
      <QueryClientProvider client={client}>
        <MemoryRouter initialEntries={[url]}>{el}</MemoryRouter>
      </QueryClientProvider>,
    );
  };

  it("sums a group's members and the whole book on the by-group rows, and names the automations in none", () => {
    const read: AutomationsGroupsRead = {
      groups: [{ ...UNIT, name: "g", members: ["x", "y"], line: none }],
      ungrouped: { members: ["z"], line: none },
      error: null,
    };
    const perf: AutomationsPerformance = {
      dbPresent: true,
      arms: { x: none, y: none, z: none },
      open: { x: { positions: 1, marked: -100 }, y: { positions: 1, marked: 25.5 }, z: { positions: 1, marked: 7 } },
      combined: none,
    };
    const out = seeded(read, <AutomationsPerformancePage perf={perf} />, "/automations/performance?by=group").replace(/<!--\s*-->/g, "");
    expect(out).toContain("open -$74.50 marked"); // the group: -100 + 25.5
    expect(out).toContain("open $7.00 marked"); // the automations in none
    expect(out.match(/open -\$67\.50 marked/g)).toHaveLength(2); // the net tile and the all-arms row
    expect(groupRows(read).map(([, , members]) => members)).toEqual([["x", "y"], ["z"]]);
  });

  it("keeps the net of a line with a closed trade, even one trade, whatever it holds open", () => {
    const one: AutomationsLine = { ...line(41.25), trades: 1 };
    const perf: AutomationsPerformance = {
      dbPresent: true,
      arms: { one, three: line(100) },
      open: { one: { positions: 1, marked: 7.25 }, three: { positions: 1, marked: 8.5 } },
      combined: line(141.25),
    };
    const out = html(<AutomationsPerformancePage perf={perf} />);
    expect(out).toContain("$41.25");
    expect(out).toContain("$100.00");
    expect(out).not.toContain("open $7.25 marked");
    expect(out).not.toContain("open $8.50 marked");
  });

  it("stands in the net tile alone, with the stress and mid tiles a dash, while nothing has closed", () => {
    // `ghost` holds the only open mark and has no row of its own, so only the tile can show it.
    const perf: AutomationsPerformance = {
      dbPresent: true,
      arms: {},
      open: { ghost: { positions: 1, marked: -33 } },
      combined: none,
    };
    const out = html(<AutomationsPerformancePage perf={perf} />);
    expect(out).toContain("open -$33.00 marked");
    expect(out).not.toContain("$0.00");
  });
});

describe("performance and costs by group", () => {
  const perf: AutomationsPerformance = { dbPresent: true, arms: { a: line(100) }, open: {}, combined: line(100) };

  it("shows each automation by default, with the switch", () => {
    const out = html(<AutomationsPerformancePage perf={perf} />);
    expect(out).toContain("net and drawdown by arm");
    expect(out).toContain('aria-pressed="true">by automation');
  });

  it("switches to groups from the address", () => {
    const out = html(<AutomationsPerformancePage perf={perf} />, "/automations/performance?by=group");
    expect(out).toContain("net and drawdown by group");
    expect(out).toContain('aria-pressed="true">by group');
    const costs = html(<AutomationsCosts perf={perf} />, "/automations/costs?by=group");
    expect(costs).toContain("costs by group");
  });
});
