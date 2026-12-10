import { describe, it, expect } from "vitest";
import { renderToString } from "react-dom/server";
import type { StudyCompare, StudyCompareCell, StudyCompareDetail, StudyCompareStudy } from "@console/shared";
import { ComparisonView, Picker, WindowStrip, columnRole, parsePicks, spanLabel } from "../src/pages/Compare/StudiesTab";
import { Cumulative, Facts, defaultLines } from "../src/pages/Compare/StudiesDetail";
import { LineChart } from "../src/components/Charts";
import { lineOptions } from "../src/components/chart/TimeLineChart";
import { LICENCE_LINE, PrintHead, printPageRule, printTitle } from "../src/pages/Compare/StudiesPrint";
import { CompareHeaderControls } from "../src/lightbox/manifests/CompareLightbox";
import { Card } from "../src/components/DataTable";
import fs from "node:fs";
import path from "node:path";
import { css, block, SRC } from "./cssBlock";

/**
 * Compare › studies draws what the bridge gives it: a VERDICT mark only on a verdict cell, a reading
 * marked as one, an empty cell's words (never a zero), and verdict colours that are never a P&L's.
 * Every figure here is invented.
 */

const cell = (column: string, kind: StudyCompareCell["kind"], extra: Partial<StudyCompareCell> = {}): StudyCompareCell => ({
  column,
  kind,
  words: null,
  verdict: null,
  n: 120,
  capitalT: 1.25,
  deltaT: 0.5,
  bars: { capital: { verdict: "pass", why: null }, tail: { verdict: "fail", why: null }, delta: { verdict: "fail", why: null } },
  meanNet: 25,
  rows: 120,
  first: "2020-01-02",
  last: "2022-05-13",
  via: null,
  ...extra,
});

const study = (s: string, cells: StudyCompareCell[], extra: Partial<StudyCompareStudy> = {}): StudyCompareStudy => ({
  study: s,
  id: Number(s.slice(4)),
  title: `${s} title`,
  hypothesis: null,
  status: "rejected",
  outcome: null,
  provisional: false,
  holdoutSeen: false,
  stale: false,
  comparable: true,
  why: null,
  verdictFill: "model",
  fills: ["model", "mid"],
  windows: [],
  arms: [{ arm: "stop1", verdict: "fail", why: "the design part failed on delta", baseline: true, failed: ["delta"], cells }],
  cutBefore: null,
  observation: null,
  ...extra,
});

const DATA: StudyCompare = {
  fill: "model",
  columns: [
    { key: "c0", from: "2020-01-02", through: "2022-05-13", judged: ["item124"], reported: [], observed: [], whole: false },
    { key: "c1", from: "2022-05-16", through: "2026-12-04", judged: ["item123"], reported: ["item124"], observed: [], whole: false },
    { key: "c2", from: "2020-01-02", through: "2026-12-04", judged: [], reported: [], observed: [], whole: true },
  ],
  studies: [
    study("item124", [cell("c0", "verdict", { verdict: "fail" }), cell("c1", "reading", { meanNet: -6 }), cell("c2", "reading")]),
    study("item123", [
      cell("c0", "empty", { words: "not replayed here", meanNet: null, bars: {} }),
      cell("c1", "verdict", { verdict: "fail" }),
      cell("c2", "empty", { words: "replayed for part of this window", meanNet: null, bars: {} }),
    ]),
    study("item99", [], { comparable: false, why: "no rows file", arms: [] }),
  ],
  definitions: [{ term: "Capital bar", text: "beats bills" }],
  facts: [],
  detail: null,
  withheld: false,
};

const html = (d: StudyCompare) => renderToString(<ComparisonView data={d} />).replace(/<!--\s*-->/g, "");

describe("the picks and the columns", () => {
  it("keeps slugs only, once each, at most six", () => {
    expect(parsePicks("item1,Item2,item1,../x,item3")).toEqual(["item1", "item3"]);
    expect(parsePicks("a1,a2,a3,a4,a5,a6,a7")).toHaveLength(6);
    expect(parsePicks(null)).toEqual([]);
  });

  it("names each window by its years and who was judged or only read there", () => {
    expect(spanLabel(DATA.columns[0]!)).toBe("2020 – 2022");
    expect(spanLabel({ from: "2021-01-04", through: "2021-12-31" })).toBe("2021");
    expect(columnRole(DATA.columns[1]!, DATA.studies)).toEqual({ role: "judged", who: "item 123 judged here; read by item 124" });
    expect(columnRole(DATA.columns[2]!, DATA.studies).role).toBe("whole span");
    const strip = renderToString(<WindowStrip columns={DATA.columns} studies={DATA.studies} />).replace(/<!--\s*-->/g, "");
    expect(strip).toContain("2020 – 2022 · judged");
    expect(strip).not.toContain("whole span");
  });
});

describe("the cells", () => {
  it("marks VERDICT once per recorded part and a reading as a reading", () => {
    const h = html(DATA);
    expect(h.match(/VERDICT/g)).toHaveLength(2);
    expect(h.match(/scs-mark scs-reading/g)).toHaveLength(2);
    expect(h).toContain("Everything else here is a reading, never a verdict.");
  });

  it("never marks a reading as a verdict, whatever its bars say", () => {
    const allPass = {
      capital: { verdict: "pass", why: null },
      tail: { verdict: "pass", why: null },
      delta: { verdict: "pass", why: null },
    };
    const only = { ...DATA, columns: DATA.columns.slice(1, 2), studies: [study("item124", [cell("c1", "reading", { bars: allPass })])] };
    const h = html(only);
    expect(h).not.toContain("VERDICT");
    expect(h).toContain("reading");
  });

  it("says why a cell is empty and never shows it as zero", () => {
    const h = html(DATA);
    expect(h).toContain("not replayed here");
    expect(h).toContain("replayed for part of this window");
    expect(h).not.toContain("$0.00");
  });

  it("colours bars as verdicts, never as a P&L's sign", () => {
    const h = html(DATA);
    expect(h).toContain("scs-tag verdict-pass");
    expect(h).toContain("scs-tag verdict-fail");
    expect(h).not.toMatch(/pnl-(pos|neg)/);
  });

  it("shows a study that cannot be compared with its reason, and no table without rows", () => {
    expect(html(DATA)).toContain("cannot be compared: no rows file");
    const none = { ...DATA, studies: [DATA.studies[2]!] };
    const h = html(none);
    expect(h).not.toContain("Every structure, each window");
    expect(h).toContain("None of these studies has rows beside its result yet");
  });

  it("labels the mean by fill, so a mid figure never passes as the model's", () => {
    expect(html(DATA)).toContain(">Mean<");
    const mid = html({
      ...DATA,
      fill: "mid",
      studies: [study("item124", [cell("c0", "reading"), cell("c1", "reading"), cell("c2", "reading")])],
    });
    expect(mid).toContain("Mean at mid");
    expect(mid).not.toContain("VERDICT");
  });

  it("says a seen holdout and a stale result in words", () => {
    const h = html({ ...DATA, studies: [study("item122", [], { holdoutSeen: true, stale: true })] });
    expect(h).toContain("its holdout was seen: its design part only");
    expect(h).toContain("stale");
  });
});

// --------------------------------------------------------------------------- slice 2: under the table
const DETAIL: StudyCompareDetail = {
  cumulative: [
    {
      study: "item124",
      arm: "stop1",
      points: [
        ["2020-01-02", 1200],
        ["2020-01-02", 1500],
        ["2020-01-03", 900],
      ],
      judged: [{ from: "2020-01-02", through: "2022-05-13" }],
      words: null,
    },
    { study: "item123", arm: "stop1", points: [["2022-05-16", 300]], judged: [{ from: "2022-05-16", through: "2026-12-04" }], words: null },
  ],
  pairs: [
    {
      kind: "across",
      a: { study: "item123", arm: "stop1" },
      b: { study: "item124", arm: "stop1" },
      cells: [
        { column: "c0", sessions: null, meanDiff: null, t: null, words: "not replayed here" },
        { column: "c1", sessions: 280, meanDiff: 7.6, t: 1.12, words: null },
        { column: "c2", sessions: 280, meanDiff: 1.5, t: null, words: "the same difference every shared session: no t" },
      ],
    },
  ],
  bands: {
    bands: [
      { name: "low", top: 18 },
      { name: "elevated", top: 25 },
      { name: "high", top: 35 },
      { name: "crisis", top: null },
    ],
    words: null,
    arms: [
      {
        study: "item124",
        arm: "stop1",
        words: null,
        groups: [
          { band: "low", n: 0, meanNet: null, words: "filtered out" },
          { band: "elevated", n: 390, meanNet: 21, words: null },
          { band: "high", n: 140, meanNet: 26, words: null },
          { band: "crisis", n: 0, meanNet: null, words: "no sessions" },
          { band: "no prior close", n: 0, meanNet: null, words: "no sessions" },
        ],
      },
    ],
  },
  filters: [
    {
      child: "item124",
      parent: "item123",
      words: "prior session's VIX close above 18",
      note: null,
      arms: [{ arm: "stop1", kept: { n: 288, meanNet: 19 }, setAside: { n: 324, meanNet: 3 }, noPrior: 2, diff: 16, t: 1.48 }],
    },
  ],
  years: {
    years: [2020, 2021],
    arms: [
      {
        study: "item123",
        arm: "stop1",
        words: null,
        cells: [
          { year: 2020, n: null, meanNet: null, words: "not replayed here" },
          { year: 2021, n: 4, meanNet: 2.5, words: null },
        ],
      },
    ],
  },
  whole: [
    {
      study: "item124",
      arm: "stop1",
      trades: 541,
      from: "2020-01-02",
      through: "2026-12-04",
      perYear: 78,
      yearNet: 1300,
      drawdownP99Year: 1600,
      worst: -410,
      source: "reading",
      words: null,
    },
    {
      study: "item123",
      arm: "stop1",
      trades: 30,
      from: "2022-05-16",
      through: "2022-09-01",
      perYear: null,
      yearNet: null,
      drawdownP99Year: null,
      worst: -50,
      source: "reading",
      words: "under 100 trades for the bootstrap",
    },
  ],
};

const FACTS = [
  { key: "passed", count: 0, of: 2, words: "arms passed on their recorded verdict", rule: "recorded verdicts that read pass" },
  { key: "cleared", count: 1, of: 3, words: "readings clear all three bars", rule: "every applicable bar passes" },
];

const WITH = { ...DATA, facts: FACTS, detail: DETAIL };
const TITLES = [
  "What the record says",
  "Cumulative net, every pick",
  "What each change did",
  "What the filter did",
  "By VIX band",
  "By year",
  "Whole span in detail",
];

describe("the readings under the table", () => {
  it("draws the seven cards between the table and the definitions, in order", () => {
    const h = html(WITH);
    const table = h.indexOf("Every structure, each window");
    const at = TITLES.map((t) => h.indexOf(t, table));
    expect(at.every((i) => i > table)).toBe(true);
    expect(at).toEqual([...at].sort((a, b) => a - b));
    expect(at[at.length - 1]!).toBeLessThan(h.indexOf("Definitions"));
  });

  it("marks every card a reading and adds no VERDICT", () => {
    const h = html(WITH);
    expect(h.match(/VERDICT/g)).toHaveLength(2);
    expect(h.match(/scs-reading-chip">reading</g)).toHaveLength(6);
    expect(h).toContain("counted, not judged");
  });

  it("shows each fact with its rule", () => {
    const h = html(WITH);
    expect(h).toContain("0 of 2");
    expect(h).toContain("rule: recorded verdicts that read pass");
  });

  it("says why a figure is missing, never a zero", () => {
    const h = html(WITH);
    for (const w of [
      "filtered out",
      "not replayed here",
      "under 100 trades for the bootstrap",
      "the same difference every shared session: no t",
    ]) {
      expect(h).toContain(w);
    }
    expect(h).not.toContain("$0.00");
  });

  it("shows the filter card only when the reply carries one", () => {
    expect(html(WITH)).toContain("declares item 123 as its parent");
    expect(html({ ...WITH, detail: { ...DETAIL, filters: [] } })).not.toContain("What the filter did");
  });

  it("draws the judged windows as their own calendar strip under the chart, with its end dates", () => {
    const h = html(WITH);
    const card = h.slice(h.indexOf("Cumulative net, every pick"), h.indexOf("What each change did"));
    expect(card).toContain("Judged windows by calendar date");
    expect(card).toContain("2020-01-02");
    expect(card).toContain("2022-05-16");
    expect(card.indexOf("scs-bands")).toBeGreaterThan(card.indexOf("scs-lines"));
  });

  it("says in the chart's card why a study has no line on this fill", () => {
    const only = "this study recorded the model fill only";
    const cumulative = DETAIL.cumulative.map((c) => (c.study === "item123" ? { ...c, points: [], words: only } : c));
    const h = html({ ...WITH, fill: "mid", detail: { ...DETAIL, cumulative } });
    const card = h.slice(h.indexOf("Cumulative net, every pick"), h.indexOf("What each change did"));
    expect(card).toContain(`scs-words-inline">${only}`);
  });

  it("labels money by the fill read", () => {
    expect(html(WITH)).toContain("(model fill)");
    expect(html({ ...WITH, fill: "mid" })).toContain("at mid after fees with no slippage");
  });

  it("draws each study's baseline arm by default", () => {
    const two = [
      study("item1", [], {
        arms: [
          { arm: "hold", verdict: "fail", why: null, baseline: true, failed: [], cells: [] },
          { arm: "stop1", verdict: "fail", why: null, baseline: false, failed: [], cells: [] },
        ],
      }),
      study("item2", [], { arms: [{ arm: "a", verdict: "fail", why: null, baseline: true, failed: [], cells: [] }] }),
    ];
    expect(defaultLines(two)).toEqual(["item1:hold", "item2:a"]);
  });

  it("keeps every table of six picks and four arms inside a scrolling wrapper", () => {
    const arms = ["hold", "stop1", "stop2", "stop3"];
    const picks = [1, 2, 3, 4, 5, 6].map((i) =>
      study(`item${i}`, [cell("c0", "reading")], {
        arms: arms.map((a, k) => ({ arm: a, verdict: "fail", why: null, baseline: k === 0, failed: [], cells: [cell("c0", "reading")] })),
      }),
    );
    const refs = picks.flatMap((p) => arms.map((arm) => ({ study: p.study, arm })));
    const detail: StudyCompareDetail = {
      ...DETAIL,
      cumulative: refs.map((r) => ({ ...r, points: [["2020-01-02", 100]], judged: [], words: null })),
      bands: { ...DETAIL.bands, arms: refs.map((r) => ({ ...r, words: null, groups: DETAIL.bands.arms[0]!.groups })) },
      years: { years: [2020, 2021], arms: refs.map((r) => ({ ...r, words: null, cells: DETAIL.years.arms[0]!.cells })) },
      whole: refs.map((r) => ({ ...DETAIL.whole[0]!, ...r })),
    };
    const h = html({ ...WITH, columns: DATA.columns.slice(0, 1), studies: picks, detail });
    const tables = h.match(/<table/g)!.length;
    expect(tables).toBeGreaterThanOrEqual(6);
    expect(h.match(/<div class="scs-table-wrap"><table/g)).toHaveLength(tables);
  });

  it("makes the chart's line chips, the picker's controls and the fill switch 44px on a tablet, a phone or a coarse pointer", () => {
    expect(css).toMatch(
      /@media \(max-width: 820px\), \(pointer: coarse\) \{\s*\.scs-line,\s*\.scs-print,\s*\.scs-x,\s*\.scs-add select,\s*\.scs-fill button \{ min-height: 44px; \}\s*\.scs-x \{ min-width: 44px; \}/,
    );
  });
});

// --------------------------------------------------------------------------- slice 3: print
const strip = (s: string) => s.replace(/<!--\s*-->/g, "");

describe("printing the comparison", () => {
  it("puts a Print button beside the source chip on the studies tab only, and it only opens the browser's print", () => {
    const on = strip(renderToString(<CompareHeaderControls slide="studies" mode="paper" setMode={() => undefined} />));
    expect(on).toContain("source: orchestrator study-compare");
    expect(on).toMatch(/<button[^>]*class="[^"]*scs-print[^"]*"[^>]*>.*Print<\/button>/);
    for (const other of ["scorecard", "arms", "slices", "signals"]) {
      expect(strip(renderToString(<CompareHeaderControls slide={other} mode="paper" setMode={() => undefined} />))).not.toContain(
        "scs-print",
      );
    }
    const src = fs.readFileSync(path.join(SRC, "pages", "Compare", "StudiesPrint.tsx"), "utf8");
    expect(src).toMatch(/onClick=\{\(\) => window\.print\(\)\}/);
  });

  it("opens the paper with a head naming every pick in order and the fill", () => {
    expect(printTitle(["item124", "item123", "item99"])).toBe("Items 124, 123 and 99, compared");
    expect(printTitle(["item122"])).toBe("Item 122, compared");
    expect(printTitle(["item1", "item2"])).toBe("Items 1 and 2, compared");
    expect(printTitle([])).toBe("No studies picked");
    const head = strip(renderToString(<PrintHead picks={["item124", "item123", "item99"]} fill="model" />));
    expect(head).toContain("scs-print-only scs-print-head");
    expect(head).toContain("Items 124, 123 and 99, compared");
    expect(head).toContain("Model fill");
    expect(strip(renderToString(<PrintHead picks={["item1"]} fill="mid" />))).toContain(
      "every figure at mid is a reading; the verdicts stand on the model fill",
    );
    // The head opens page 1: the tab draws it before the picker's card.
    const tab = fs.readFileSync(path.join(SRC, "pages", "Compare", "StudiesTab.tsx"), "utf8");
    expect(tab.indexOf("<PrintHead picks={picks} fill={fill} />")).toBeGreaterThan(-1);
    expect(tab.indexOf("<PrintHead picks={picks} fill={fill} />")).toBeLessThan(tab.indexOf('<Card title="Set side by side"'));
  });

  it("prints the counted facts on page 1 and leaves the screen's order alone", () => {
    const h = html(WITH);
    const table = h.indexOf("Every structure, each window");
    const first = h.indexOf("What the record says");
    expect(first).toBeGreaterThan(-1);
    expect(first).toBeLessThan(table);
    expect(h.lastIndexOf("scs-print-only", first)).toBeGreaterThan(h.lastIndexOf("</section>", first));
    const screen = h.indexOf("What the record says", table);
    expect(h.lastIndexOf("scs-screen-only", screen)).toBeGreaterThan(table);
  });

  it("draws the chart's paper twin from the lines on now, with a legend", () => {
    const d = strip(renderToString(<Cumulative detail={DETAIL} studies={WITH.studies.filter((s) => s.comparable)} fill="model" />));
    const twin = d.slice(d.indexOf("scs-print-chart"));
    expect(d).toContain("scs-print-chart");
    expect(twin.match(/<polyline/g)).toHaveLength(2);
    expect(twin).toContain("scs-print-legend");
    expect(twin).toContain("124 stop1");
    expect(twin).toContain("123 stop1");
    const none = WITH.studies.filter((s) => s.comparable).map((s) => ({ ...s, arms: s.arms.map((a) => ({ ...a, baseline: false })) }));
    expect(strip(renderToString(<Cumulative detail={DETAIL} studies={none} fill="model" />))).not.toContain("scs-print-chart");
  });

  it("prints a collapsed card open when asked, and leaves every other card as it was", () => {
    const open = strip(
      renderToString(
        <Card title="Print me" collapseKey="test-print-open" defaultCollapsed printOpen>
          <p>inside</p>
        </Card>,
      ),
    );
    expect(open).toMatch(/class="[^"]*card-print-body[^"]*"[^>]*><p>inside<\/p>/);
    const shut = strip(
      renderToString(
        <Card title="Leave me" collapseKey="test-print-shut" defaultCollapsed>
          <p>inside</p>
        </Card>,
      ),
    );
    expect(shut).not.toContain("inside");
    for (const f of ["StudiesTab.tsx", "StudiesDetail.tsx"]) {
      const src = fs.readFileSync(path.join(SRC, "pages", "Compare", f), "utf8");
      const cards = src.match(/<Card\b[^>]*>/gs) ?? [];
      expect(cards.length).toBeGreaterThan(0);
      for (const c of cards) expect(c, `${f}: ${c}`).toContain("printOpen");
    }
  });

  it("keeps one print block: the app's chrome hidden, the frame released, paper colours, page breaks", () => {
    const p = block(/@media print \{(?=\s*\/\* The app around the page)/);
    const paper = block(/@media print \{(?=\s*html:root:has\(\.study-compare\) \{)/);
    const scoped = (sel: string) => new RegExp(`:root:has\\(\\.study-compare\\)[^{]*${sel.replace(/[.*+?^${}()|[\]\\]/g, "\\$&")}`);
    for (const sel of [
      ".mf-nav",
      ".brand-block",
      ".status-header",
      ".statusbar-wrap",
      ".toast-stack",
      ".mf-sub",
      ".scs-x",
      ".scs-add",
      ".scs-fill",
      ".collapse-toggle",
      ".scs-line",
      ".scs-line-group:not(:has(.scs-words-inline))",
      ".scs-screen-chart",
      ".scs-licence",
      ".scs-screen-only",
      ".cs-q",
    ]) {
      expect(p, sel).toMatch(scoped(sel));
    }
    expect(p).toMatch(/\.scs-print-only[^{]*\{[^}]*display: block/);
    for (const sel of [".shell", ".shell-content", ".view-fill", ".mf-layout", ".mf-body"]) expect(p, sel).toMatch(scoped(sel));
    expect(p).toMatch(/height: auto/);
    // A card body fades in on screen; one shown only by print would be caught at the fade's first frame, blank.
    expect(p).toMatch(/\.view-fade[^{]*\{[^}]*animation: none;[^}]*opacity: 1;/);
    expect(p).toMatch(/overflow: visible/);
    expect(paper).toMatch(/--canvas: #fff;/);
    expect(paper).toMatch(/--surface: #fff;/);
    expect(paper).toMatch(/print-color-adjust: exact/);
    expect(p, "the print rules name no colour of their own").not.toMatch(/#[0-9a-f]{3,8}/i);
    expect(p).toMatch(/\.scs-table-card[^{]*\{[^}]*break-before: page/);
    // The chart's page opens with the line that says everything below is a reading, never strands it.
    expect(p).toMatch(/\.scs-detail-head[^{]*\{[^}]*break-before: page/);
    expect(p).toMatch(/\.scs-detail-head[^{]*\{[^}]*break-after: avoid/);
    expect(p).not.toMatch(/\.scs-chart-card[^{]*\{[^}]*break-before/);
    expect(p).toMatch(/\.card[^{]*\{[^}]*break-inside: avoid/);
    expect(p).toMatch(/tr[^{]*\{[^}]*break-inside: avoid/);
    expect(p).toMatch(/\.card-head[^{]*\{[^}]*break-after: avoid/);
    expect(p).not.toMatch(/(Filters|Bands|Years|Whole|scs-defs)[^{]*\{[^}]*break-before/);
  });

  it("builds the page rule: landscape Letter, the licence line, the picks, the fill, the time and the page count", () => {
    const one = printPageRule(["item122"], "model", "12/8/2026 8:02 PM ET");
    expect(one).toContain("size: letter landscape");
    expect(one).toMatch(
      /@bottom-left \{[^}]*content: "Derived from licensed vendor data: for the account holder's own use on this machine, not to be shared\."/,
    );
    expect(one).toMatch(/@bottom-center \{[^}]*content: "item 122 \\00B7  model fill \\00B7  printed 12\/8\/2026 8:02 PM ET"/);
    expect(one).toMatch(/@bottom-right \{[^}]*content: "page " counter\(page\) " of " counter\(pages\)/);
    const three = printPageRule(["item122", "item123", "item124"], "mid", "12/8/2026 8:02 PM ET");
    expect(three).toContain("items 122, 123, 124 \\00B7  mid fill");
    expect(printPageRule(['item1"} body{x'] as string[], "model", "t")).not.toContain("body{x");
  });

  it("never lets a page print without the licence line, on paper or on screen", () => {
    for (const picks of [[], ["item1"], ["item1", "item2", "item3", "item4", "item5", "item6"]]) {
      for (const fill of ["model", "mid"] as const) {
        const rule = printPageRule(picks, fill, "t");
        expect(rule.slice(rule.indexOf("@bottom-left"))).toContain(LICENCE_LINE);
      }
    }
    const tab = fs.readFileSync(path.join(SRC, "pages", "Compare", "StudiesTab.tsx"), "utf8");
    expect(tab).toMatch(/\{LICENCE_LINE\}/);
    expect(tab).not.toContain("never exported or shared");
  });

  it("gives the page no way out but the browser's print", () => {
    for (const f of [
      ["pages", "Compare", "StudiesTab.tsx"],
      ["pages", "Compare", "StudiesDetail.tsx"],
      ["pages", "Compare", "StudiesPrint.tsx"],
      ["lightbox", "manifests", "CompareLightbox.tsx"],
    ]) {
      const src = fs.readFileSync(path.join(SRC, ...f), "utf8");
      for (const word of [
        "download",
        "createObjectURL",
        "toDataURL",
        "toBlob",
        "takeScreenshot",
        "fetch(",
        "navigator.share",
        "clipboard",
      ]) {
        expect(src, `${f.join("/")}: ${word}`).not.toContain(word);
      }
      expect(
        (src.match(/\/api\/[a-z/-]+/g) ?? []).filter((r) => r !== "/api/compare/studies"),
        f.join("/"),
      ).toEqual([]);
    }
  });
});

// --------------------------------------------------------------------------- slice 4: observations
const OBS_REPLAY = study("item9300", [], {
  status: "observation",
  verdictFill: null,
  observation: { replays: { r_hold: { study: "item124", arm: "stop1" } }, alreadyRead: "Those sessions were already read by item 124." },
  arms: [],
});
const OBS_NEW = study("item9301", [], {
  title: "a condor beside them",
  status: "observation",
  verdictFill: null,
  observation: { replays: {}, alreadyRead: null },
  arms: [
    {
      arm: "hold",
      verdict: null,
      why: null,
      baseline: true,
      failed: [],
      cells: [cell("c0", "reading"), cell("c1", "reading"), cell("c2", "reading")],
    },
  ],
});
const HOST = study("item124", [
  cell("c0", "verdict", { verdict: "fail" }),
  cell("c1", "reading", { via: "item9300", meanNet: 7 }),
  cell("c2", "reading"),
]);
const OBS_DATA: StudyCompare = {
  ...DATA,
  columns: [
    { ...DATA.columns[0]!, observed: ["item9301"] },
    { key: "c1", from: "2022-05-16", through: "2026-12-04", judged: [], reported: [], observed: ["item9300", "item9301"], whole: false },
    { ...DATA.columns[2]!, observed: ["item9301"] },
  ],
  studies: [HOST, OBS_REPLAY, OBS_NEW],
};
const ONLY_OBS: StudyCompare = {
  ...OBS_DATA,
  studies: [{ ...OBS_REPLAY, arms: OBS_NEW.arms.map((a) => ({ ...a, arm: "r_hold" })) }, OBS_NEW],
};

describe("observations", () => {
  const picker = (picks: string[], list: StudyCompareStudy[], shown: StudyCompareStudy[]) =>
    renderToString(<Picker picks={picks} list={list} shown={shown} setPicks={() => undefined} />).replace(/<!--\s*-->/g, "");

  it("marks an observation's chip with the observation mark and no verdict tag", () => {
    const h = picker(["item124", "item9301"], [], OBS_DATA.studies);
    const chip = h.slice(h.indexOf("item 9301"));
    expect(chip).toContain('scs-tag scs-obs">observation<');
    expect(chip).not.toContain("no verdict");
    expect(chip).not.toMatch(/verdict-(pass|fail|none)/);
    expect(h.slice(0, h.indexOf("item 9301"))).toContain("scs-tag verdict-fail");
  });

  it("ends each add-a-study option with its status, and a non-comparable one with why", () => {
    const list = [
      { ...OBS_NEW, comparable: true },
      { ...OBS_NEW, study: "item65", title: "a map", comparable: false, why: "no rows file" },
      { ...HOST, study: "item126", status: "declared", comparable: false, why: "no result" },
    ];
    const h = picker([], list, []);
    expect(h).toContain("item9301 · a condor beside them · observation</option>");
    expect(h).toContain("item65 · a map · observation · not comparable: no rows file</option>");
    expect(h).toContain("item126 · item124 title · declared · not comparable: no result</option>");
    expect(h).not.toContain("no verdict");
  });

  it("says in the verdict box what each observation is, with no arm list and no verdict word", () => {
    const h = html(OBS_DATA);
    const box = h.slice(h.indexOf("scs-verdicts"), h.indexOf("scs-reading-note")).replace(/&#x27;/g, "'");
    const replay = box.slice(box.indexOf("Item 9300"), box.indexOf("Item 9301"));
    expect(replay).toContain('scs-tag scs-obs">observation<');
    expect(replay).toContain("no rule, so no verdict");
    expect(replay).toContain(
      "It replays item 124's arms; its figures fill those arms' \u201cnot replayed here\u201d cells, marked via 9300.",
    );
    expect(replay).toContain("Those sessions were already read by item 124.");
    expect(replay).not.toContain("<li");
    const fresh = box.slice(box.indexOf("Item 9301"));
    expect(fresh).toContain("A structure no study judged: its rows are readings on its declared reading bars, every window.");
    expect(fresh).not.toContain("<li");
    expect(box).not.toContain("no verdict<");
    expect(h).toContain("Everything else here is a reading, never a verdict.");
  });

  it("closes the box saying no pick carries a verdict when only observations are picked", () => {
    const h = html(ONLY_OBS);
    expect(h).toContain("No pick here carries a verdict: every figure on this page is a reading.");
    expect(h).not.toContain("Everything else here is a reading");
  });

  it("names who read each window, observations included", () => {
    expect(columnRole(OBS_DATA.columns[0]!, OBS_DATA.studies)).toEqual({ role: "judged", who: "item 124 judged here; read by item 9301" });
    expect(columnRole(OBS_DATA.columns[1]!, OBS_DATA.studies)).toEqual({ role: "read", who: "read by item 9300, item 9301" });
    expect(columnRole(DATA.columns[1]!, DATA.studies)).toEqual({ role: "judged", who: "item 123 judged here; read by item 124" });
  });

  it("marks an observation's group, shows a via cell as a reading, and never VERDICT on an observation", () => {
    const h = html(OBS_DATA);
    const table = h.slice(h.indexOf("scs-table-wrap"));
    expect(table.match(/VERDICT/g)).toHaveLength(1);
    expect(table).toContain(
      '<span class="scs-mark scs-reading">reading</span><span class="scs-via" title="item 9300\u2019s replay, read on its own reading bars">via 9300</span>',
    );
    const group = table.slice(table.indexOf("Item 9301"));
    expect(group).toContain('scs-tag scs-obs">observation<');
    expect(group).not.toContain("VERDICT");
    // Every arm of item 9300 sits under item 124's: its own group would be empty, so it is not drawn.
    expect(table).not.toContain("Item 9300");
  });

  it("never draws VERDICT on an observation's cell, even one the reply calls a verdict", () => {
    const forged = { ...OBS_NEW, arms: [{ ...OBS_NEW.arms[0]!, cells: [cell("c0", "verdict", { verdict: "pass" })] }] };
    const h = html({ ...OBS_DATA, studies: [forged] });
    expect(h).not.toContain("VERDICT");
    expect(h).toContain('<span class="scs-mark scs-reading">reading</span>');
  });

  it("draws a tile with nothing to count as its words, and the delta tile as a dash", () => {
    const facts = [
      { key: "passed", count: null, of: null, words: "no recorded verdict", rule: "recorded verdicts" },
      { key: "cleared", count: 1, of: 4, words: "readings clear all three bars", rule: "reading cells" },
      { key: "delta_only", count: null, of: null, words: "no recorded verdict", rule: "recorded fails" },
    ];
    const h = strip(renderToString(<Facts data={{ ...ONLY_OBS, facts }} />));
    expect(h).toContain('<span class="scs-fact-count">no recorded verdict</span>');
    expect(h).toContain('<span class="scs-fact-count">1 of 4</span>');
    expect(h).toContain('<span class="scs-fact-count">—</span>');
    expect(h).not.toContain("null");
  });

  it("dashes an observation's lines and swatches, and draws its replays by the replayed baseline", () => {
    const detail: StudyCompareDetail = {
      ...DETAIL,
      cumulative: [
        ...DETAIL.cumulative.filter((c) => c.study === "item124"),
        {
          study: "item9300",
          arm: "r_hold",
          points: [
            ["2022-05-16", 100],
            ["2022-05-17", 200],
          ],
          judged: [],
          words: null,
        },
        {
          study: "item9301",
          arm: "hold",
          points: [
            ["2020-01-02", 50],
            ["2020-01-03", 60],
          ],
          judged: [],
          words: null,
        },
      ],
    };
    const shown = OBS_DATA.studies;
    expect(defaultLines(shown)).toEqual(["item124:stop1", "item9300:r_hold", "item9301:hold"]);
    const d = strip(renderToString(<Cumulative detail={detail} studies={shown} fill="model" />));
    const twin = d.slice(d.indexOf("scs-print-chart"));
    expect(twin.match(/stroke-dasharray/g)).toHaveLength(2);
    expect(d).toContain("scs-swatch scs-dashed");
    // The judged-window strip has no row for an observation: it judged nothing.
    expect(d).toContain("124 judged");
    expect(d).not.toContain("9300 judged");
    expect(d).not.toContain("9301 judged");
    // With only observations picked there is nothing judged to draw: no strip at all.
    const only = strip(renderToString(<Cumulative detail={detail} studies={ONLY_OBS.studies} fill="model" />));
    expect(only).not.toContain("Judged windows by calendar date");
  });

  it("leaves a line without the flag as it was", () => {
    const pts = [
      { x: "2020-01-02", y: 1 },
      { x: "2020-01-03", y: 2 },
    ];
    expect(renderToString(<LineChart series={[{ label: "a", points: pts }]} />)).not.toContain("stroke-dasharray");
    expect(renderToString(<LineChart series={[{ label: "a", points: pts, dashed: true }]} />)).toContain("stroke-dasharray");
    expect(lineOptions({ label: "a", points: pts }, "#fff").lineStyle).toBe(0);
    expect(lineOptions({ label: "a", points: pts, dashed: true }, "#fff").lineStyle).not.toBe(0);
  });

  it("names the observations on paper when both kinds are picked, and only then", () => {
    const sentence = "Items 9300 and 9301 are observations: every figure of theirs is a reading.";
    const h = html(OBS_DATA);
    expect(h).toContain(sentence);
    expect(h.lastIndexOf("scs-print-only", h.indexOf(sentence))).toBeGreaterThan(h.indexOf("scs-verdicts") - 1);
    expect(html(ONLY_OBS)).not.toContain("are observations");
    expect(html(DATA)).not.toContain("observation");
  });
});
