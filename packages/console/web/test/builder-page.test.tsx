import { afterEach, describe, it, expect } from "vitest";
import { renderToString } from "react-dom/server";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { MemoryRouter } from "react-router-dom";
import type { AutomationsReadiness, BuilderAutomation, BuilderSchema, BuilderWindow } from "@console/shared";
import { BuilderPage, NEW_SPEC, runBlocked, SuggestionLine, windowLabel, Workspace } from "../src/pages/Builder/BuilderPage";
import { keepDraft } from "../src/pages/Builder/draftKeep";
import { ruleRows, SavedView, testedWords } from "../src/pages/Builder/SavedView";
import { found, StartPage } from "../src/pages/Builder/StartPage";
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

/** Rendered with the reads it makes already in hand. */
const read = (el: React.ReactElement, reads: Array<[string, unknown]>, at = "/automations/builder") => {
  const client = new QueryClient();
  for (const [key, data] of reads) client.setQueryData([key], data);
  return renderToString(
    <MemoryRouter initialEntries={[at]}>
      <QueryClientProvider client={client}>{el}</QueryClientProvider>
    </MemoryRouter>,
  ).replace(/<!--\s*-->/g, "");
};
const READY: AutomationsReadiness = {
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

describe("a saved automation", () => {
  const view = (a = BASE, reads: Array<[string, unknown]> = []) =>
    read(<SavedView a={a} name="mine" schema={WORDED} onCopy={() => {}} />, reads);

  it("names its switch, its start and what its backtest says, and offers a copy, a read and the code", () => {
    const out = view({ ...BASE, start: "2026-11-23" });
    expect(out).toMatch(/>off</);
    expect(out).toContain("since Nov 23");
    expect(view({ ...BASE, start: "2999-11-23" })).toContain("starts Nov 23");
    expect(out).toMatch(/>no verdict, then changed</);
    expect(out).toContain("Change a copy");
    expect(out).toContain("Would it enter now?");
    expect(out).toContain("As code");
    expect(view()).toContain("no start date");
  });

  it("is never on while its group is off", () => {
    // Each state comes with the automation itself, so it is right on the first drawing, with no other read.
    expect(view({ ...BASE, enabled: true, state: "on" })).toMatch(/class="[^"]*chip-ok[^"]*"[^>]*>on</);
    const off = view({ ...BASE, state: "off_group" });
    expect(off).toContain("on, group off");
    expect(off).not.toMatch(/chip-ok[^>]*>on, group off/);
  });

  it("has nothing that changes, saves, runs or declares it (#1774)", () => {
    const a = { ...BASE, suggestion: { ...POSSIBLE, windows: [DOLT_YEAR, DOLT_ALL] } };
    const out = view(a);
    for (const gone of [
      "Save",
      "Check it",
      "Explore run",
      "Find ideas",
      "Try settings",
      "Suggest variants",
      "Declare…",
      "Promote to paper",
    ])
      expect(out).not.toContain(gone);
    expect(out).not.toMatch(/<(input|select|textarea)/);
  });

  it("links to its tests in Backtest › library, and no retired one", () => {
    const link = 'href="/backtest/library?tab=hand-built&amp;automation=mine"';
    expect(view().split(link)).toHaveLength(2);
    expect(view({ ...BASE, register: null })).toContain(link);
    const retired = view({ ...BASE, state: "retired" });
    expect(retired).not.toContain(link);
    expect(retired).toMatch(/>retired</);
  });

  it("carries its readiness", () => {
    expect(view(BASE, [["automations-readiness", READY]])).toContain("not ready");
  });
});

describe("what a saved automation's backtest says", () => {
  const blocks = [{ block: "exit" as const, state: "backtested" as const, keys: {} }];
  it("gives the register's verdict as the module records it, and says when it was changed since", () => {
    const passed = { register: { item: 75, verdict: "passed" }, blocks };
    expect(testedWords(passed, undefined)).toMatchObject({ label: "passed", tone: "ok" });
    expect(testedWords({ ...passed, blocks: [{ ...blocks[0]!, state: "changed" }] }, undefined)).toMatchObject({
      label: "passed, then changed",
      tone: "warn",
    });
    expect(testedWords({ register: { item: 75, verdict: "failed" }, blocks }, undefined)).toMatchObject({ label: "failed", tone: "warn" });
  });

  it("never calls a finished run a pass, and says when its runs were not read", () => {
    const run = { ...READY.automations["mine"]!.run };
    const none = { register: null, blocks };
    expect(testedWords(none, { ...run, state: "ready" })).toMatchObject({ label: "run finished", tone: "plain" });
    expect(testedWords(none, run).label).toBe("not tested");
    expect(testedWords(none, undefined).label).toBe("not known");
  });
});

describe("a saved automation's rules", () => {
  const spec = {
    symbol: "INDX",
    expiry: { kind: "dte", days: 7 },
    weekdays: [1],
    entry: { kind: "time", at: "10:00" },
    legs: [
      { name: "short_put", action: "STO", qty: 1, side: "put", strike: { rule: "delta", target: 0.16 } },
      { name: "long_put", action: "BTO", qty: 1, side: "put", strike: { rule: "from_leg", leg: "short_put", points: -25 } },
    ],
    gates: [{ gate: "vix_level", max: 25 }],
    exit: {},
    size: { contracts: 1 },
    limits: { max_open: 1 },
  };
  const rows = ruleRows(WORDED.words!, WORDED, spec, "Put credit spread");

  it("gives a row for each rule in plain words, by section", () => {
    expect(rows["structure"]).toEqual([
      ["Strategy", "Put credit spread"],
      ["Trades on", "INDX"],
      ["Expires", "7 days out"],
      ["Sells", "1 put, at 0.16 delta"],
      ["Buys", "1 put, 25 points below it"],
    ]);
    expect(rows["entry"]!.slice(0, 2)).toEqual([
      ["Days", "Tuesdays"],
      ["Enters", "at 10:00 ET"],
    ]);
    expect(rows["gates"]).toEqual([["VIX level", "VIX is at most 25"]]);
    expect(rows["exit"]).toEqual([]);
    expect(rows["size"]!.map((r) => r[1])).toEqual(["1 contract each time", "at most 1 open at once"]);
  });
});

describe("a draft", () => {
  const draft = (p: Partial<React.ComponentProps<typeof Workspace>> = {}) =>
    html(<Workspace schema={WORDED} mode={{ kind: "new", n: 1 }} onSaved={() => {}} onLeave={() => {}} {...p} />);

  it("starts a new automation at the trade, from the keys the loop requires", () => {
    const out = draft();
    expect(out).toMatch(/aria-current="step" aria-label="Trade"/);
    expect(out).toContain('value="my-automation"');
    expect(out).toContain("Any legs on ");
    expect(out).toContain("Save, switched off");
    expect(out).toContain("Check it");
    expect(out).not.toContain("Explore run");
    expect(Object.keys(NEW_SPEC).sort()).toEqual(["entry", "expiry", "legs", "limits", "size", "symbol", "weekdays"]);
  });

  it("offers a copy under a new name, and no form until the saved one is read", () => {
    const out = draft({ mode: { kind: "copy", from: "mine" }, from: BASE });
    expect(out).toContain('value="mine-copy"');
    expect(out).toContain("a copy of mine");
    expect(out).not.toContain('aria-label="Steps"');
    expect(out).toMatch(/<button[^>]*disabled=""[^>]*>Save, switched off/);
  });

  it("is picked up where it was left", () => {
    const spec = { ...NEW_SPEC, symbol: "GLDR" };
    const out = draft({ kept: { name: "half-done", from: null, spec, strategy: null, preset: null } });
    expect(out).toContain('value="half-done"');
    expect(out).toContain('value="GLDR"');
  });
});

describe("the start page", () => {
  const ALL: BuilderAutomation[] = [
    { ...BASE, name: "condor-tuesday", structure: "Iron condor", symbol: "INDX", enabled: true, state: "on" },
    { ...BASE, name: "diagonal-weekly", structure: "Call diagonal", symbol: "BRDX", group: "income", state: "off_group" },
    { ...BASE, name: "old-put", structure: "Long put", symbol: "INDX", state: "retired" },
  ];
  const start = () => read(<StartPage schema={WORDED} automations={ALL} onStrategy={() => {}} onOpen={() => {}} onDraft={() => {}} />, []);
  afterEach(() => keepDraft(null));

  it("finds by any words of the name, the trade, the symbol or the group, and counts a retired one once", () => {
    const names = (find: string) => Object.values(found(ALL, find)).map((l) => l.map((a) => a.name));
    expect(names("")).toEqual([["condor-tuesday"], ["diagonal-weekly"], ["old-put"]]);
    expect(names("INDX condor")).toEqual([["condor-tuesday"], [], []]);
    expect(names("income")).toEqual([[], ["diagonal-weekly"], []]);
    expect(names("condor brdx")).toEqual([[], [], []]);
  });

  it("counts a retired one as retired before any other read arrives", () => {
    for (const t of ["on 1", "off 1", "retired 1"]) expect(start()).toContain(`>${t}</button>`);
  });

  it("counts one waiting for its first day as on, and reads an older module's switch alone", () => {
    const by = found(
      [
        { ...BASE, name: "soon", state: "waiting" },
        { ...BASE, name: "old", enabled: true },
      ],
      "",
    );
    expect(by.on.map((a) => a.name)).toEqual(["soon", "old"]);
  });

  it("offers the strategies and the saved ones that are on", () => {
    const out = start();
    expect(out).toContain('aria-label="Strategies"');
    for (const t of ["on 1", "off 1", "retired 1"]) expect(out).toContain(`>${t}</button>`);
    expect(out).toContain("<b>condor-tuesday</b><small>Iron condor, INDX</small>");
    expect(out).not.toContain("diagonal-weekly");
    expect(out).not.toContain("is not saved yet");
  });

  it("offers a draft that was left", () => {
    keepDraft({ name: "half-done", from: null, spec: {}, strategy: null, preset: null });
    expect(start()).toMatch(/<b>half-done<\/b> is not saved yet\./);
  });
});

describe("which view the address opens", () => {
  const page = (at: string) =>
    read(
      <BuilderPage />,
      [
        ["automations-builder", { date: "2030-01-02", automations: [BASE], error: null }],
        ["automations-builder-schema", { schema: WORDED, error: null }],
      ],
      at,
    );
  it("opens the start page, a saved one, a copy or a new one", () => {
    expect(page("/automations/builder")).toContain("What do you want to build?");
    expect(page("/automations/builder?automation=mine")).toContain("What does it do?");
    expect(page("/automations/builder?copy=mine")).toContain("a copy of mine");
    expect(page("/automations/builder?new=custom")).toContain('aria-label="Steps"');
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
