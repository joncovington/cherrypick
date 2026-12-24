import { describe, it, expect } from "vitest";
import { renderToString } from "react-dom/server";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { MemoryRouter } from "react-router-dom";
import type { AutomationsReadiness, BuilderAutomation, BuilderSchema, BuilderWindow } from "@console/shared";
import { firstOpen, NEW_SPEC, runBlocked, SuggestionLine, windowLabel, Workspace } from "../src/pages/Builder/BuilderPage";
import FIXTURE from "./fixtures/builderSchema.json";

const html = (el: React.ReactElement) =>
  renderToString(
    <MemoryRouter>
      <QueryClientProvider client={new QueryClient()}>{el}</QueryClientProvider>
    </MemoryRouter>,
  ).replace(/<!--\s*-->/g, "");

const BASE: BuilderAutomation = {
  name: "mine",
  group: "default",
  symbol: "SPX",
  enabled: false,
  note: null,
  start: null,
  register: { item: 75, verdict: "no_verdict" },
  summary: "structure backtested (item 75, no_verdict); exit changed since its backtest",
  blocks: [
    { block: "structure", state: "backtested", keys: { symbol: "SPX" } },
    { block: "exit", state: "changed", keys: { exit: { close_at_dte: 1 } } },
    { block: "size", state: "not_backtested", keys: {} },
  ],
  forward: null,
  suggestion: null,
};

const SCHEMA: BuilderSchema = {
  blocks: {},
  entry: { time: { at: true, window: false } },
  orb_directions: ["above", "below"],
  trigger_forms: {},
  signals: {},
  signal_rules: [],
  weekdays: [0, 1, 2, 3, 4],
  event_labels: [],
  expiry: { dte: { days: true } },
  strike_rules: {},
  gates: [],
  exits: [],
  limits: ["max_open", "per_day"],
  sizes: { contracts: ["contracts"] },
  progression: [],
};

/** The module's own schema, words and all (`cli builder-schema`). */
const WORDED = FIXTURE as unknown as BuilderSchema;

const POSSIBLE = { blocks: ["exit"], window: ["2025-11-13", "2026-11-13"] as [string, string], needs: [], possible: true, licensed: false };
const win = (source: string, start: string, licensed = false, density: number | null = 1): BuilderWindow => ({
  key: `${source}:${start}:2026-11-13`,
  start,
  end: "2026-11-13",
  source,
  licensed,
  density,
  thin: density !== null && density < 0.95,
  holds: `${source} holds it`,
});
const DOLT_YEAR = win("dolt-chains", "2025-11-13");
const DOLT_ALL = win("dolt-chains", "2019-02-11", false, 0.673);
const VENDOR = win("vendor-eod-chains", "2016-01-04", true);

describe("the workspace", () => {
  it("names a saved automation's switch, group, start and register label, and offers JSON", () => {
    const out = html(<Workspace a={BASE} schema={SCHEMA} mode={{ kind: "saved", name: "mine" }} onSaved={() => {}} />);
    expect(out).toContain('value="mine"');
    expect(out).toContain('class="chip">off</span>');
    expect(out).toContain("group default");
    expect(out).toContain("start not set");
    expect(out).toContain("item 75: no verdict");
    expect(out).toContain(">View as JSON</button>");
    expect(out).toContain('aria-expanded="false">Today, live</button>');
  });

  it("tests nothing itself: a saved automation has no run, search or declare control (#1774)", () => {
    const a = { ...BASE, suggestion: { ...POSSIBLE, windows: [DOLT_YEAR, DOLT_ALL] } };
    const out = html(<Workspace a={a} schema={SCHEMA} mode={{ kind: "saved", name: "mine" }} onSaved={() => {}} onCopy={() => {}} />);
    for (const gone of [
      "Explore run",
      "one contract",
      "builder-window",
      "Find ideas",
      "Try settings",
      "Suggest variants",
      "Ideas · entry filters",
      "Settings · exits and width",
      "Variants · changes a model",
      "Declare…",
      "Promote to paper",
      "Our own data covers a backtest",
    ]) {
      expect(out).not.toContain(gone);
    }
    // What stays: the read-only note and its copy, the paragraph's card, today and the JSON view.
    expect(out).toContain(">Copy as new</button>");
    expect(out).toContain("This automation");
    expect(out).toContain(">Today, live</button>");
    expect(out).toContain(">View as JSON</button>");
  });

  it("links a saved automation to its tests in Backtest › library, and no draft, copy or retired one", () => {
    const hand = { ...BASE, register: null };
    const out = html(<Workspace a={hand} schema={SCHEMA} mode={{ kind: "saved", name: "mine" }} onSaved={() => {}} />);
    expect(out).toMatch(/<a class="btn"[^>]*href="\/backtest\/library\?tab=hand-built&amp;automation=mine"[^>]*>Test it ›<\/a>/);
    expect(out.match(/Test it ›/g)).toHaveLength(1);
    // One with a register row is on that tab too.
    expect(html(<Workspace a={BASE} schema={SCHEMA} mode={{ kind: "saved", name: "mine" }} onSaved={() => {}} />)).toContain("Test it ›");
    // A retired one is not: the tab lists none.
    const client = new QueryClient();
    client.setQueryData(["automations-groups-edit"], { groups: [], ungrouped: [{ name: "mine", state: "retired" }] });
    const retired = renderToString(
      <MemoryRouter>
        <QueryClientProvider client={client}>
          <Workspace a={hand} schema={SCHEMA} mode={{ kind: "saved", name: "mine" }} onSaved={() => {}} />
        </QueryClientProvider>
      </MemoryRouter>,
    );
    expect(retired).not.toContain("Test it ›");
    for (const mode of [
      { kind: "new" as const, n: 1 },
      { kind: "copy" as const, from: "mine" },
    ]) {
      expect(html(<Workspace a={hand} schema={SCHEMA} mode={mode} onSaved={() => {}} />)).not.toContain("Test it ›");
    }
  });

  it("shows a saved automation's readiness at the top right, and none on a draft or a copy", () => {
    const read: AutomationsReadiness = {
      date: "2030-01-02",
      error: null,
      automations: {
        mine: {
          run: { state: "none", run: null, generated_at: null, blocks: [] },
          reference: { state: "none", run: null },
          events: { state: "none_read", labels: [] },
        },
      },
    };
    const withRead = (el: React.ReactElement) => {
      const client = new QueryClient();
      client.setQueryData(["automations-readiness"], read);
      return renderToString(
        <MemoryRouter>
          <QueryClientProvider client={client}>{el}</QueryClientProvider>
        </MemoryRouter>,
      );
    };
    const out = withRead(<Workspace a={BASE} schema={SCHEMA} mode={{ kind: "saved", name: "mine" }} onSaved={() => {}} />);
    expect(out).toContain("no finished run");
    expect(out).toContain("no reference pinned");
    for (const mode of [
      { kind: "new" as const, n: 1 },
      { kind: "copy" as const, from: "mine" },
    ]) {
      expect(withRead(<Workspace a={BASE} schema={SCHEMA} mode={mode} onSaved={() => {}} />)).not.toContain("no finished run");
    }
  });

  it("starts a new automation from the keys the loop requires, and has no runs yet", () => {
    const out = html(<Workspace a={null} schema={WORDED} mode={{ kind: "new", n: 1 }} onSaved={() => {}} />);
    expect(out).toMatch(/<details class="b-sec" id="b-sec-trade" open="">/);
    expect(out).toContain('class="chip">draft · off</span>');
    expect(out).toContain("This automation");
    expect(out).toContain("After you save:");
    expect(out).toMatch(/After you save:<\/span><span class="b-step">Test it<\/span>/);
    expect(out).toContain("Switched on from its next entry");
    expect(out).toMatch(/<a class="b-step" href="\/automations\/groups"[^>]*>Add to a group<\/a>/);
    expect(out).not.toContain("Explore run");
    expect(Object.keys(NEW_SPEC).sort()).toEqual(["entry", "expiry", "legs", "limits", "size", "symbol", "weekdays"]);
  });

  it("shows a saved automation read-only: no Check or Save, and a copy is the way to change it", () => {
    const out = html(<Workspace a={BASE} schema={SCHEMA} mode={{ kind: "saved", name: "mine" }} onSaved={() => {}} onCopy={() => {}} />);
    expect(out).toContain("A saved automation is read-only here. For a similar one, copy it as new");
    expect(out).toContain(">Copy as new</button>");
    expect(out).not.toContain(">Check</button>");
    expect(out).not.toContain(">Save (off)</button>");
  });

  it("keeps a new automation and a copy editable", () => {
    for (const mode of [
      { kind: "new" as const, n: 1 },
      { kind: "copy" as const, from: "mine" },
    ]) {
      const out = html(<Workspace a={BASE} schema={SCHEMA} mode={mode} onSaved={() => {}} />);
      expect(out).toContain(">Check</button>");
      expect(out).toContain(">Save (off)</button>");
      expect(out).not.toContain("read-only");
    }
  });

  it("offers a copy under a new name", () => {
    const out = html(<Workspace a={BASE} schema={SCHEMA} mode={{ kind: "copy", from: "mine" }} onSaved={() => {}} />);
    expect(out).toContain('value="mine-copy"');
    expect(out).not.toMatch(/<input id="builder-name"[^>]*disabled/);
  });
});

describe("the sections a workspace opens with", () => {
  it("opens a new automation and a copy at the trade, and a saved one closed", () => {
    expect(firstOpen({ kind: "new", n: 1 })).toEqual({ trade: true, entry: false, filters: false, exits: false, size: false });
    expect(firstOpen({ kind: "copy", from: "mine" }).trade).toBe(true);
    expect(Object.values(firstOpen({ kind: "saved", name: "mine" })).some(Boolean)).toBe(false);
  });

  it("says the automation in the module's words above the sections", () => {
    const out = html(<Workspace a={null} schema={WORDED} mode={{ kind: "new", n: 1 }} onSaved={() => {}} />);
    expect(out).toMatch(
      /<p class="b-para">Any legs on <span class="said">SPX<\/span>, expiring <span class="said">0<\/span> days out\. Enter at <span class="said">10:00<\/span> ET/,
    );
  });
});

describe("whether an explore run is offered", () => {
  it("offers Explore run only for a saved, unedited automation our data covers", () => {
    const saved = { kind: "saved", name: "mine" } as const;
    expect(runBlocked({ ...BASE, suggestion: POSSIBLE }, false, saved)).toBeNull();
    expect(runBlocked({ ...BASE, suggestion: POSSIBLE }, true, saved)).toContain("save the edit first");
    expect(runBlocked({ ...BASE, suggestion: { ...POSSIBLE, possible: false } }, false, saved)).toContain("does not cover");
    expect(runBlocked(BASE, false, saved)).toBe("every block is backtested already");
    expect(runBlocked(null, false, { kind: "new", n: 1 })).toBe("save the automation first");
  });

  it("offers a window our stores hold even where the last year is not covered", () => {
    const saved = { kind: "saved", name: "mine" } as const;
    const short = { ...POSSIBLE, possible: false, windows: [DOLT_ALL] };
    expect(runBlocked({ ...BASE, suggestion: short }, false, saved)).toBeNull();
    expect(html(<SuggestionLine s={short} />)).toContain("Our stores hold other windows for it");
  });
});

describe("a window's label", () => {
  it("names its store, a thin span's share and a licensed one", () => {
    expect(windowLabel(DOLT_ALL)).toBe("2019-02-11 → 2026-11-13 · dolt-chains · thin: 67% of sessions");
    expect(windowLabel(VENDOR)).toBe("2016-01-04 → 2026-11-13 · vendor-eod-chains · licensed");
  });
});

describe("the coverage line", () => {
  it("says whether our own data covers a backtest, and the nearest store when not", () => {
    const yes = html(<SuggestionLine s={POSSIBLE} />);
    expect(yes).toContain('data-possible="yes"');
    expect(yes).toContain("Our own data covers a backtest of exit from 2025-11-13 to 2026-11-13.");
    const no = html(
      <SuggestionLine
        s={{
          blocks: ["exit"],
          window: ["2025-11-13", "2026-11-13"],
          possible: false,
          licensed: false,
          needs: [
            {
              field: "chain",
              expiry: "0dte",
              cadence: "1m",
              covered: false,
              source: null,
              licensed: false,
              nearest: { source: "recorded-0dte", first: "2026-10-13", last: "2026-11-13", why: "starts 2026-10-13" },
            },
            { field: "spot", cadence: "1m", covered: true, source: "spot-trail", licensed: false },
          ],
        }}
      />,
    );
    expect(no).toContain('data-possible="no"');
    expect(no).toContain("chain (0dte) at 1m");
    expect(no).not.toContain("spot at 1m");
    expect(no).toContain("nearest for chain: recorded-0dte 2026-10-13 to 2026-11-13 (starts 2026-10-13)");
  });

  it("names the licensed store when the vendor's covers what our own data does not", () => {
    const need = (field: string) => ({ field, cadence: "1m", covered: true, source: "vendor-0dte-spx-60s", licensed: true });
    const out = html(<SuggestionLine s={{ ...POSSIBLE, licensed: true, needs: [need("chain"), need("greeks")] }} />);
    expect(out).toContain('data-licensed="yes"');
    expect(out).toContain("The licensed vendor store (vendor-0dte-spx-60s) covers a backtest of exit");
    expect(out).toContain("Its result is licensed");
    expect(out).not.toContain("Our own data covers");
  });
});
