import { afterEach, describe, it, expect, vi } from "vitest";
import { renderToString } from "react-dom/server";
import { MemoryRouter } from "react-router-dom";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import type { BuilderAutomation, BuilderRuns, Grids, IdeaSearches, LibraryBoard, VariantBatches } from "@console/shared";
import { LibraryBody, LibraryCard } from "../src/pages/Backtest/LibraryTab";
import { HandBuiltList, handBuiltRead, ResultBlock, TestPanelView, emptyWhy, startTest } from "../src/pages/Backtest/LibraryHandBuilt";
import { handBuilt, panelRuns } from "../src/pages/Backtest/libraryView";

/** Backtest › library's Hand-built tab and its Test it panel (#1774), on invented automations only. */

const html = (el: React.ReactElement, at = "/backtest/library") =>
  renderToString(
    <MemoryRouter initialEntries={[at]}>
      <QueryClientProvider client={new QueryClient()}>{el}</QueryClientProvider>
    </MemoryRouter>,
  ).replace(/<!--\s*-->/g, "");

const WINDOW = { key: "own:3000-01-01:3001-01-01", start: "3000-01-01", end: "3001-01-01", source: "our own store", licensed: false };
const saved = (name: string, extra: Partial<BuilderAutomation> = {}): BuilderAutomation =>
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
    suggestion: {
      blocks: ["structure"],
      window: ["3000-01-01", "3001-01-01"],
      needs: [],
      possible: true,
      licensed: false,
      windows: [WINDOW],
    },
    reference: null,
    ...extra,
  }) as BuilderAutomation;

const T = { id: 1, queued_at: null, started_at: null, finished_at: null, exit_code: null, note: null };
const RUNS: BuilderRuns = {
  name: "xyz-a",
  tasks: [
    { ...T, run: "builder-xyz-a-3001021000", status: "running" },
    { ...T, run: "builder-xyz-a-3001010700", status: "failed", note: "exit 1: pre-flight: unpriced" },
  ],
  runs: [
    {
      run: "builder-xyz-a-3001010900",
      summary: { "xyz-a": { sessions: 9, trades: 41, net: 777, mean_net: 1 } },
      net: 777,
      changes: [],
      sizing: "as_saved",
    },
    {
      run: "builder-xyz-a-3001010800",
      summary: { "xyz-a": { sessions: 9, trades: 42, net: 888, mean_net: 1 } },
      net: 888,
      changes: [],
      sizing: "one_contract",
    },
  ] as unknown as BuilderRuns["runs"],
  withheld: 0,
  results_unavailable: false,
};
const IDEAS: IdeaSearches = { name: "xyz-a", tasks: [], searches: [], withheld: 0, results_unavailable: false };
const GRIDS: Grids = {
  name: "xyz-a",
  tasks: [{ id: 2, grid: "grid-xyz-a-3001020700", status: "failed", queued_at: null, finished_at: null, note: "exit 1" }],
  grids: [],
  withheld: 0,
  results_unavailable: false,
};
const VARIANTS: VariantBatches = { name: "xyz-a", tasks: [], batches: [], withheld: 0, results_unavailable: false };

const panel = (over: Partial<Parameters<typeof TestPanelView>[0]> = {}) =>
  html(
    <TestPanelView
      a={saved("xyz-a")}
      versions={RUNS.runs.length}
      rows={panelRuns(RUNS, IDEAS, GRIDS, VARIANTS)}
      withheld={0}
      chosen={WINDOW.key}
      onChoose={() => {}}
      oneContract={false}
      onOneContract={() => {}}
      busy={false}
      note={null}
      onStart={() => {}}
      onRunAnyway={() => {}}
      onOpen={() => {}}
      onPin={() => {}}
      pinning={false}
      variantsOff={null}
      {...over}
    />,
  );

describe("the hand-built list", () => {
  const rows = handBuilt([saved("xyz-a", { reference: "builder-xyz-a-3001010900" }), saved("xyz-b")], new Set(), [], undefined);

  it("has the tab's columns, each automation and its way into the Builder", () => {
    const out = html(<HandBuiltList rows={rows} schema={null} open={null} onOpen={() => {}} panel={() => null} />);
    for (const head of ["Automation", "From", "Symbol", "Structure", "Entry", "Last run", "State"]) expect(out).toContain(`>${head}<`);
    expect(out).toContain("xyz-a");
    expect(out).toContain('href="/automations/builder?automation=xyz-b"');
    expect(out).toContain("open in builder ›");
    expect(out).toContain("reference pinned");
    expect(out).toContain("not run");
  });

  it("says which register item one came from", () => {
    const listed = handBuilt([saved("xyz-item", { register: { item: 7, verdict: "no_verdict" } })], new Set(), [], undefined);
    const out = html(<HandBuiltList rows={listed} schema={null} open={null} onOpen={() => {}} panel={() => null} />);
    expect(out).toContain("item 7: no verdict");
    expect(out).not.toContain("hand-built ·");
  });

  it("opens one row's panel in place", () => {
    const out = html(<HandBuiltList rows={rows} schema={null} open="xyz-b" onOpen={() => {}} panel={(r) => <p>panel of {r.name}</p>} />);
    expect(out).toContain("panel of xyz-b");
    expect(out).not.toContain("panel of xyz-a");
    expect(out.match(/aria-expanded="true"/g)).toHaveLength(1);
  });
});

describe("the Test it panel", () => {
  it("offers the four starts over a chosen window; declaring and switching on are never buttons that work", () => {
    const out = panel();
    expect(out).toContain("Test it");
    expect(out).toMatch(/<select[^>]*aria-label="Over"/);
    expect(out).toContain("3000-01-01 → 3001-01-01 · our own store");
    expect(out).toContain("one contract");
    for (const start of ["Explore run", "Find ideas", "Try settings", "Suggest variants"]) {
      expect(out).toMatch(new RegExp(`<button[^>]*>${start}</button>`));
    }
    expect(out).not.toMatch(/<button[^>]*disabled[^>]*>Explore run<\/button>/);
    expect(out).toMatch(/<button[^>]*disabled[^>]*>Declare…<\/button>/);
    expect(out).toMatch(/<button[^>]*disabled[^>]*>Promote to paper<\/button>/);
  });

  it("says how many versions were tried, that it reads the saved automation, and a licensed window", () => {
    const out = panel();
    expect(out).toContain("2 versions tried");
    expect(out).toContain("saved, unedited");
    expect(out).not.toContain("licensed data");
    const licensed = saved("xyz-a");
    licensed.suggestion!.windows = [{ ...WINDOW, licensed: true }] as never;
    expect(panel({ a: licensed })).toContain("licensed data");
  });

  it("says why Explore run is not offered", () => {
    const out = panel({ a: saved("xyz-a", { suggestion: null }) });
    expect(out).toMatch(/<button[^>]*disabled[^>]*title="every block is backtested already"[^>]*>Explore run<\/button>/);
  });

  it("lists every kind of run in one table, with figures for a finished explore run only", () => {
    const out = panel();
    for (const head of ["Run", "Kind and change", "Trades", "Net after fees and slippage", "Status"]) expect(out).toContain(`>${head}<`);
    expect(out).toContain("try settings");
    expect(out).toContain(">41<");
    expect(out).toContain("$777");
    expect(out).toContain("as saved");
    expect(out).toContain("one contract");
    // One figure pair per finished explore run, none for the grid that failed or the run still going.
    expect(out.match(/class="hb-fig num"/g)).toHaveLength(4);
  });

  it("offers Open result, the pin and Run anyway, and nothing that answers a failed row", () => {
    const out = panel({ a: saved("xyz-a", { reference: "builder-xyz-a-3001010900" }) });
    expect(out.match(/>Open result<\/button>/g)).toHaveLength(2);
    // The pinned run offers Unpin; the one-contract run is never pinned.
    expect(out.match(/>Unpin<\/button>/g)).toHaveLength(1);
    expect(out).not.toContain(">Use as reference</button>");
    expect(panel().match(/>Use as reference<\/button>/g)).toHaveLength(1);
    // Run anyway: the explore run the pre-flight stopped, never the grid that failed.
    expect(out.match(/>Run anyway<\/button>/g)).toHaveLength(1);
    for (const never of ["Retry", "Dismiss", "Stop", "Cancel", "Release"]) expect(out).not.toMatch(new RegExp(`>${never}</button>`));
  });

  it("opens any finished search, grid or batch from its row, and says which one is shown", () => {
    const grids = { ...GRIDS, grids: [{ name: "grid-xyz-a-3001010500" }, { name: "grid-xyz-a-3001010400" }] as unknown as Grids["grids"] };
    const out = panel({ rows: panelRuns(RUNS, IDEAS, grids, VARIANTS), shown: ["grid-xyz-a-3001010500"], onShow: () => {} });
    // Two finished explore runs and the older grid open; the grid shown below says so.
    expect(out.match(/>Open result<\/button>/g)).toHaveLength(3);
    expect(out.match(/>shown below<\/span>/g)).toHaveLength(1);
  });

  it("shows a withheld licensed result as a count alone", () => {
    const shut: BuilderRuns = { ...RUNS, runs: [], withheld: 2 };
    const out = panel({ rows: panelRuns(shut, IDEAS, GRIDS, VARIANTS), versions: 0, withheld: 2 });
    expect(out).toContain("2 licensed result(s) not shown");
    expect(out).not.toContain("$777");
    expect(out).not.toContain("Open result");
    expect(out).not.toContain('class="hb-fig num"');
  });
});

describe("the three result blocks", () => {
  it("say why they are empty", () => {
    expect(emptyWhy(undefined, "idea search")).toBe("Reading…");
    expect(emptyWhy(undefined, "idea search", true)).toBe("The results could not be read.");
    expect(emptyWhy({ tasks: [], results: 0, withheld: 0, unavailable: false }, "idea search")).toBe("No idea search yet.");
    expect(emptyWhy({ tasks: [{ status: "failed" }], results: 0, withheld: 0, unavailable: false }, "settings grid")).toBe(
      "No settings grid yet: its run failed.",
    );
    expect(emptyWhy({ tasks: [{ status: "queued" }], results: 0, withheld: 0, unavailable: false }, "variant batch")).toBe(
      "No variant batch yet: its run is queued.",
    );
    expect(emptyWhy({ tasks: [], results: 0, withheld: 1, unavailable: false }, "idea search")).toBe("1 licensed result(s) not shown.");
    expect(emptyWhy({ tasks: [], results: 2, withheld: 0, unavailable: false }, "idea search")).toBeNull();
  });

  it("carry a title, its help and no held-out chip", () => {
    const out = html(
      <ResultBlock title="Settings · exits and width to declare" help="grid" empty="No settings grid yet: its run failed.">
        {null}
      </ResultBlock>,
    );
    expect(out).toContain("Settings · exits and width to declare");
    expect(out).toContain("No settings grid yet: its run failed.");
    expect(out).toContain('aria-label="About Settings"');
    expect(out).not.toContain("held-out part used");
  });
});

describe("the address", () => {
  const BOARD: LibraryBoard = { results: [], ranking: [], library_trials: 0, withheld: 0 } as unknown as LibraryBoard;
  const rows = handBuilt([saved("xyz-a"), saved("xyz-b")], new Set(), [], undefined);

  it("opens the tab it names, and counts the hand-built in the lead and on the tab", () => {
    const out = html(<LibraryBody board={BOARD} schema={null} hand={rows} />, "/backtest/library?tab=hand-built");
    expect(out).toMatch(/aria-selected="true"[^>]*>Hand-built 2</);
    expect(out).toContain("2 hand-built.");
    expect(out).not.toContain('aria-expanded="true"');
  });

  it("says so when the address names an automation the tab does not list", () => {
    const out = html(<LibraryBody board={BOARD} schema={null} hand={rows} />, "/backtest/library?tab=hand-built&automation=xyz-gone");
    expect(out).toContain("xyz-gone is not listed here: it is retired or no longer saved.");
    expect(html(<LibraryBody board={BOARD} schema={null} hand={rows} />, "/backtest/library?tab=hand-built")).not.toContain(
      "not listed here",
    );
  });

  it("opens the automation it names, and none for a name the tab does not have", () => {
    const open = html(
      <LibraryBody board={BOARD} schema={null} hand={rows} />,
      "/backtest/library?tab=hand-built&automation=xyz-b&acct=all",
    );
    expect(open.match(/aria-expanded="true"/g)).toHaveLength(1);
    expect(open).toContain("Test it");
    const unknown = html(<LibraryBody board={BOARD} schema={null} hand={rows} />, "/backtest/library?tab=hand-built&automation=xyz-zz");
    expect(unknown).toMatch(/aria-selected="true"[^>]*>Hand-built 2</);
    expect(unknown).not.toContain("Test it");
  });

  it("stays on the first tab without one", () => {
    expect(html(<LibraryBody board={BOARD} schema={null} hand={rows} />)).toMatch(/aria-selected="true"[^>]*>Worth a look 0</);
  });
});

describe("the starts' calls", () => {
  afterEach(() => vi.unstubAllGlobals());

  it("are the Builder's own routes with the Builder's own bodies", async () => {
    const calls: Array<{ url: string; body: unknown }> = [];
    vi.stubGlobal("fetch", async (url: string, init?: RequestInit) => {
      if (url === "/api/csrf") return new Response(JSON.stringify({ token: "t" }), { status: 200 });
      calls.push({ url, body: JSON.parse(String(init?.body)) });
      return new Response(JSON.stringify({ ok: true }), { status: 200 });
    });
    await startTest("explore", "xyz-a", { window: WINDOW.key, oneContract: true });
    await startTest("explore", "xyz-a", { window: WINDOW.key, oneContract: false, goOn: true });
    await startTest("ideas", "xyz-a");
    await startTest("settings", "xyz-a");
    await startTest("variants", "xyz-a");
    expect(calls).toEqual([
      { url: "/api/automations/builder/backtest", body: { name: "xyz-a", window: WINDOW.key, one_contract: true } },
      { url: "/api/automations/builder/backtest", body: { name: "xyz-a", window: WINDOW.key, go_on: true } },
      { url: "/api/automations/builder/ideas", body: { name: "xyz-a" } },
      { url: "/api/automations/builder/grid", body: { name: "xyz-a" } },
      { url: "/api/automations/builder/variants", body: { name: "xyz-a" } },
    ]);
  });
});

describe("the library's tabs before its read answers", () => {
  const ROWS = handBuilt([saved("xyz-a"), saved("xyz-b")], new Set(), [], undefined);
  const card = (over: Partial<Parameters<typeof LibraryCard>[0]>, at = "/backtest/library?tab=hand-built") =>
    html(<LibraryCard board={undefined} reason={null} schema={null} hand={ROWS} handNote={null} {...over} />, at);
  const tabs = (out: string) => [...out.matchAll(/role="tab"[^>]*>(.*?)<\/button>/g)].map((m) => m[1]!.replace(/<[^>]+>/g, "").trim());

  it.each([
    ["pending", null],
    ["failed", "timed out after 45 s"],
  ])("lists the saved automations and opens one while the read is %s", (_state, reason) => {
    const out = card({ reason }, `/backtest/library?tab=hand-built&automation=${ROWS[0]!.name}`);
    expect(out).toContain(ROWS[0]!.name);
    expect(out).toContain('aria-label="Runs of this automation"');
    expect(out).not.toContain('class="wait"');
  });

  it.each([
    ["pending", null, "…"],
    ["failed", "timed out after 45 s", "—"],
  ])("states no count nobody read while the read is %s", (_state, reason, mark) => {
    const out = card({ reason });
    expect(tabs(out)).toEqual([
      `Worth a look ${mark}`,
      `Declared ${mark}`,
      `Screened out ${mark}`,
      `Hand-built ${ROWS.length}`,
      "Not covered …",
    ]);
    expect(out).not.toMatch(/0 candidates|0 tries|0 worth/);
    expect(out).toContain(`${ROWS.length} hand-built.`);
  });

  it("does not count the saved automations before they are read, nor when they cannot be", () => {
    const reading = card({ hand: [], handNote: "Reading the saved automations…", handReading: true });
    expect(tabs(reading)[3]).toBe("Hand-built …");
    expect(reading).not.toContain("hand-built.");
    expect(tabs(card({ hand: [], handNote: "The saved automations could not be read." }))[3]).toBe("Hand-built —");
    expect(tabs(card({ hand: [] }))[3]).toBe("Hand-built 0");
  });

  it("never says an automation has not run before its runs are read", () => {
    const unread = handBuilt([saved("xyz-a")], new Set(), [], undefined, false);
    const out = card({ hand: unread });
    expect(out).toContain("not read");
    expect(out).not.toMatch(/not run|none yet/);
    // A pinned reference is the automation's own, and is known without them.
    const pinned = handBuilt([saved("xyz-a", { reference: "builder-xyz-a-3001010900" as never })], new Set(), [], undefined, false);
    expect(card({ hand: pinned })).toContain("reference pinned");
  });

  it("states no number of versions tried before the runs are read", () => {
    const out = card({}, "/backtest/library?tab=hand-built&automation=xyz-a");
    expect(out).toContain("versions tried: not read");
    expect(out).not.toContain("0 versions");
  });

  it("lists none and counts none when the groups cannot say which are retired", () => {
    const at = { automations: [saved("xyz-a")], error: null };
    const got = (groups: { data?: unknown; isLoading: boolean }) => handBuiltRead({ data: at, isLoading: false }, groups as never, [], {});
    expect(got({ isLoading: false })).toMatchObject({
      rows: [],
      reading: false,
      note: expect.stringContaining("groups could not be read"),
    });
    expect(got({ isLoading: true })).toMatchObject({ rows: [], reading: true });
    const groups = { data: { groups: [], ungrouped: [] }, isLoading: false };
    expect(got(groups).rows).toHaveLength(1);
    // A later read that fails keeps the rows the last good one gave.
    const later = handBuiltRead({ data: at, isLoading: false, error: new Error("502") } as never, groups as never, [], {});
    expect(later.rows).toHaveLength(1);
  });

  it("dims a board gone stale, not tabs that never waited on it", () => {
    const failed = "timed out after 45 s";
    expect(card({ reason: failed })).not.toContain("card-stale");
    const board = { results: [], ranking: [], library_trials: 0, withheld: 0 } as unknown as LibraryBoard;
    expect(card({ reason: failed, board })).toContain("card-stale");
  });

  it("keeps the library's own tabs waiting on it", () => {
    expect(card({}, "/backtest/library")).toContain('class="wait"');
    const failed = card({ reason: "timed out after 45 s" }, "/backtest/library");
    expect(failed).toContain("No read of the library to show yet.");
    expect(failed).not.toContain('class="wait"');
    expect(failed).not.toContain("No candidate");
  });
});
