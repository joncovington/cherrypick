import { describe, it, expect } from "vitest";
import { renderToString } from "react-dom/server";
import type { StudyCompare, StudyCompareCell, StudyCompareDetail, StudyCompareStudy } from "@console/shared";
import { ComparisonView, WindowStrip, columnRole, parsePicks, spanLabel } from "../src/pages/Compare/StudiesTab";
import { defaultLines } from "../src/pages/Compare/StudiesDetail";
import { css } from "./cssBlock";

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
  ...extra,
});

const DATA: StudyCompare = {
  fill: "model",
  columns: [
    { key: "c0", from: "2020-01-02", through: "2022-05-13", judged: ["item124"], reported: [], whole: false },
    { key: "c1", from: "2022-05-16", through: "2026-12-04", judged: ["item123"], reported: ["item124"], whole: false },
    { key: "c2", from: "2020-01-02", through: "2026-12-04", judged: [], reported: [], whole: true },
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
    const at = TITLES.map((t) => h.indexOf(t));
    expect(at.every((i) => i > h.indexOf("Every structure, each window"))).toBe(true);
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

  it("makes the chart's line chips 44px on a tablet, a phone or a coarse pointer", () => {
    expect(css).toMatch(/@media \(max-width: 820px\), \(pointer: coarse\) \{\s*\.scs-line \{ min-height: 44px; \}/);
  });
});
