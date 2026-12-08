import { describe, it, expect } from "vitest";
import { renderToString } from "react-dom/server";
import type { StudyCompare, StudyCompareCell, StudyCompareStudy } from "@console/shared";
import { ComparisonView, WindowStrip, columnRole, parsePicks, spanLabel } from "../src/pages/Compare/StudiesTab";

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
  arms: [{ arm: "stop1", verdict: "fail", why: "the design part failed on delta", cells }],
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
