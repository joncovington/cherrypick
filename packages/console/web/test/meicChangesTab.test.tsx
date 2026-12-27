import { describe, expect, it } from "vitest";
import { renderToString } from "react-dom/server";
import { MemoryRouter } from "react-router-dom";
import type { MeicChange, MeicChanges } from "@console/shared";
import {
  axisOf,
  between,
  endedAs,
  kindWord,
  monthsIn,
  pastInOrder,
  pathLabels,
  pathScale,
  progressOf,
  readingOf,
  restOf,
} from "../src/lib/meicChanges";
import { ChangesBody, CoversCard, EveryChangeCard, OneChangeCard, PastCard, RulesCard, changesRead } from "../src/pages/Meic/MeicChanges";

/** MEIC's changes tab: what each reading is called, and what every card says of the arm pressed. */

const html = (el: React.ReactElement) => renderToString(<MemoryRouter>{el}</MemoryRouter>).replace(/<!--\s*-->/g, "");
const text = (el: React.ReactElement) =>
  html(el)
    .replace(/<[^>]+>/g, " ")
    .replace(/&#x27;/g, "'")
    .replace(/\s+/g, " ");

const change = (over: Partial<MeicChange> = {}): MeicChange => ({
  arm: "arm-a",
  against: "control",
  asked: null,
  state: "running",
  says: "samples less",
  starts: null,
  first: "2026-10-01",
  last: "2026-12-01",
  since: "2026-11-03",
  settings: [{ label: "Most open", against: "no limit", own: "$5000" }],
  sessions: 20,
  gap: -12.5,
  range: [-30, 5],
  reading: "leaning",
  direction: "worse",
  toGo: 8,
  better: 7,
  trimmed: -10,
  pairedFirst: "2026-11-03",
  pairedLast: "2026-12-01",
  unscored: 0,
  path: Array.from({ length: 18 }, (_, i): [string, number, number, number] => [
    `2026-11-${String(i + 5).padStart(2, "0")}`,
    -12.5,
    -30,
    5,
  ]),
  ...over,
});
const ready = change({ arm: "arm-r", reading: "ready", range: [-40, -4], toGo: 0 });
const later = change({
  arm: "arm-z",
  state: "later",
  starts: "2027-01-04",
  first: null,
  last: null,
  since: null,
  sessions: 0,
  gap: null,
  range: null,
  reading: "too_early",
  direction: null,
  toGo: null,
  path: [],
});
const none = change({
  arm: "arm-n",
  since: "2026-11-24",
  sessions: 0,
  gap: null,
  range: null,
  reading: "too_early",
  direction: null,
  toGo: null,
  path: [],
});
const past = [
  change({ arm: "old-few", state: "retired", sessions: 3, last: "2026-11-20", says: "gone" }),
  change({ arm: "advised:long", state: "study", range: [2, 900], gap: 400, last: "2026-10-20", says: null }),
];
const doc = (over: Partial<MeicChanges> = {}): MeicChanges => ({
  error: null,
  scope: "since",
  needed: 10,
  first: "2026-10-01",
  last: "2026-12-01",
  changes: [ready, change(), none, later],
  past,
  unscored: { changes: 0, past: 0 },
  rules: [
    { date: "2026-11-24", kind: "stop_rule_changed", reason: "a stop waits", arms: ["arm-n"], sessions: 1 },
    { date: "2026-11-03", kind: "novel_kind", reason: "something", arms: ["control", "arm-a"], sessions: 20 },
  ],
  ...over,
});
const colours = new Map([["arm-a", "red"]]);

describe("what a change is called", () => {
  it("names the reading, and colors only one that is ready", () => {
    expect(readingOf(ready)).toEqual({ word: "worse, ready", tone: "bad" });
    expect(readingOf({ ...ready, direction: "better" })).toEqual({ word: "better, ready", tone: "ok" });
    expect(readingOf(change())).toEqual({ word: "worse, leaning", tone: "" });
    expect(readingOf(change({ reading: "too_early" })).word).toBe("too early");
    expect(readingOf(later).word).toBe("not started");
  });

  it("says how far a decision is", () => {
    const word = (over: Partial<MeicChange>) => progressOf(change(over), 10).word;
    expect(word({ reading: "ready" })).toBe("enough");
    expect(word({})).toBe("8 to go");
    expect(word({ toGo: 0 })).toBe("close");
    expect(word({ toGo: 201 })).toBe("out of reach");
    expect(word({ toGo: null })).toBe("out of reach");
    expect(word({ toGo: null, sessions: 4 })).toBe("6 to go at least");
    expect(word({ toGo: null, sessions: 0 })).toBe("none yet");
    expect(progressOf(change(), 10).share).toBeCloseTo(20 / 28);
    expect(progressOf(change({ toGo: 0 }), 10).share).toBeLessThan(1);
  });

  it("reads how one ended only once it had the sessions", () => {
    expect(past.map((c) => endedAs(c, 10).word)).toEqual(["ended early", "better"]);
    expect(endedAs(ready, 10)).toEqual({ word: "worse", tone: "bad" });
    expect(endedAs(change(), 10).word).toBe("no clear gap");
    expect(endedAs(change({ sessions: 10, range: null }), 10).word).toBe("ended early");
  });

  it("counts the rest, puts the readable past first, and spells a kind it does not know", () => {
    expect(restOf(doc().changes)).toBe("1 leaning, 1 too early, 1 not started");
    expect(pastInOrder(doc()).map((c) => c.arm)).toEqual(["advised:long", "old-few"]);
    expect([kindWord("stop_rule_changed"), kindWord("novel_kind")]).toEqual(["Stop rule", "Novel kind"]);
  });
});

describe("the scales", () => {
  it("holds every range a card draws, and none it does not", () => {
    expect(axisOf([ready, change()], 10)).toBe(40);
    expect(axisOf([change(), change({ sessions: 9, range: [-900, 900] })], 10)).toBe(30);
  });

  it("takes the chart's scale without the first, widest ranges", () => {
    const wild: MeicChange["path"] = change().path.map((p, i) => (i < 4 ? [p[0], p[1], -900, 900] : p));
    expect(Math.max(...pathScale(wild).map(Math.abs))).toBeLessThan(100);
    expect(Math.max(...pathScale(wild.slice(0, 5)).map(Math.abs))).toBeGreaterThanOrEqual(900);
  });

  it("names round counts that stand clear of the ends", () => {
    expect(pathLabels(3, 34)).toEqual([3, 10, 20, 34]);
    expect(pathLabels(3, 11)).toEqual([3, 11]);
    expect(pathLabels(3, 3)).toEqual([3]);
  });

  it("places a day and each month in the span", () => {
    expect(between("2026-10-06", "2026-10-01", "2026-10-11")).toBeCloseTo(0.5);
    expect(between("2027-01-01", "2026-10-01", "2026-10-11")).toBe(1);
    expect(between("2026-10-01", "2026-10-01", "2026-10-01")).toBe(0);
    expect(monthsIn("2026-10-15", "2026-12-02").map((m) => m.day)).toEqual(["2026-11-01", "2026-12-01"]);
  });
});

describe("the cards", () => {
  it("lists every arm, with no gap where there are too few sessions", () => {
    const t = text(<EveryChangeCard x={doc()} colours={colours} picked="arm-a" onPick={() => undefined} />);
    expect(t).toContain("1 of 4 ready to decide");
    for (const s of ["arm-r", "arm-a", "arm-n", "arm-z", "starts Jan 4", "-$12.50", "8 to go"]) expect(t).toContain(s);
    const few = text(
      <EveryChangeCard x={doc({ changes: [change({ sessions: 4 })] })} colours={colours} picked={null} onPick={() => undefined} />,
    );
    expect(few).toContain("under 10 sessions");
    expect(few).not.toContain("$12.50");
    expect(text(<EveryChangeCard x={doc({ changes: [] })} colours={colours} picked={null} onPick={() => undefined} />)).toContain(
      "nothing is under test",
    );
  });

  it("presses the one picked and no other", () => {
    const h = html(<EveryChangeCard x={doc()} colours={colours} picked="arm-a" onPick={() => undefined} />);
    expect(h.match(/aria-pressed="true"/g)).toHaveLength(1);
    expect(h).toMatch(/aria-pressed="true"><span class="cg-what"><b><i[^>]*><\/i>arm-a/);
  });

  it("says what the one picked changes and how it did", () => {
    const t = text(<OneChangeCard c={change()} colours={colours} needed={10} />);
    for (const s of [
      "arm-a against control",
      "-$12.50 a condor",
      "worse than control, 20 sessions paired since Nov 3",
      "7 of 20",
      "-$10.00",
      "about 8 more",
      "one setting",
      "no limit",
      "$5000",
    ])
      expect(t).toContain(s);
    expect(t).toContain("session 20");
    expect(text(<OneChangeCard c={ready} colours={colours} needed={10} />)).toContain("enough now");
    expect(text(<OneChangeCard c={change({ sessions: 4 })} colours={colours} needed={10} />)).toContain("too few to read");
  });

  it("warns from three settings up, and folds a long list", () => {
    const settings = (n: number) => Array.from({ length: n }, (_, i) => ({ label: `set ${String(i)}`, against: "a", own: "b" }));
    const h = (n: number) => html(<OneChangeCard c={change({ settings: settings(n) })} colours={colours} needed={10} />);
    expect(h(2)).toContain("2 settings differ");
    expect(h(2)).not.toContain("chip-warn");
    expect(h(3)).toContain("chip-warn");
    expect(h(3)).toContain("3 settings differ");
    expect(h(7)).toContain("2 more settings");
    expect(h(7)).not.toContain("set 5");
    expect(h(0)).toContain("the same settings now");
  });

  it("draws no chart or figures for one with no session, and says since when", () => {
    const t = text(<OneChangeCard c={none} colours={colours} needed={10} />);
    expect(t).toContain("0 sessions paired since Nov 24");
    expect(t).not.toContain("Sessions it did better");
    expect(text(<OneChangeCard c={later} colours={colours} needed={10} />)).toMatch(/Jan 4, 2027 its first session/);
  });

  it("warns of condors with no net and of an arm named that is not there", () => {
    const t = text(<OneChangeCard c={change({ unscored: 2, asked: "nobody" })} colours={colours} needed={10} />);
    expect(t).toContain("2 with no net");
    expect(t).toContain("ask to be read against nobody");
    expect(text(<OneChangeCard c={change()} colours={colours} needed={10} />)).not.toContain("with no net");
  });

  it("counts the condors with no net as MEIC did, not once for each pair", () => {
    const x = doc({ changes: [change({ unscored: 1 }), change({ arm: "arm-b", unscored: 1 })], unscored: { changes: 1, past: 4 } });
    expect(text(<EveryChangeCard x={x} colours={colours} picked={null} onPick={() => undefined} />)).toContain("1 with no net");
    expect(text(<PastCard x={x} />)).toContain("4 with no net");
  });

  it("draws what came before a rule change apart from what is counted", () => {
    const covers = (x: MeicChanges) => html(<CoversCard x={x} colours={colours} picked="arm-a" onLog={() => undefined} />);
    expect(covers(doc({ changes: [change()] }))).toContain("is-before");
    const whole = covers(doc({ scope: "all", changes: [change({ since: "2026-10-01" })] }));
    expect(whole).not.toContain("is-before");
    expect(whole).not.toContain("not counted");
    // An arm that began before the other did has uncounted days under Whole era too, and the legend says so.
    expect(covers(doc({ scope: "all", changes: [change()] }))).toContain("not counted");
    expect(covers(doc())).toContain("not started");
  });

  it("lists the rule changes with the arms each touched", () => {
    const rules = (x: MeicChanges) => text(<RulesCard x={x} colours={colours} onLog={() => undefined} />);
    expect(rules(doc())).toMatch(/Stop rule a stop waits arm-n 1 session since .*Novel kind something control arm-a 20 sessions since/);
    expect(rules(doc())).toContain("restarts only what it touched");
    expect(rules(doc({ scope: "all" }))).toContain("none restarts a count here");
    expect(rules(doc({ rules: [] }))).toContain("no rule changed");
    const many = Array.from({ length: 6 }, (_, i) => ({ ...doc().rules[0]!, kind: `kind_${String(i)}` }));
    expect(rules(doc({ rules: many }))).toContain("2 more");
  });

  it("reads the past against the same bar", () => {
    const t = text(<PastCard x={doc()} />);
    for (const s of ["1 past study", "1 retired arm", "long", "+$400.00", "better", "ended early", "Nov 3 to Dec 1"])
      expect(t).toContain(s);
    expect(t).not.toContain("advised:");
    expect(text(<PastCard x={doc({ past: [] })} />)).toContain("nothing tried here has ended yet");
  });
});

describe("the page", () => {
  const body = (arm: string | null, x = doc()) => text(<ChangesBody x={x} arm={arm} onArm={() => undefined} onLog={() => undefined} />);
  it("opens the arm picked, else the first change", () => {
    expect(body("arm-a")).toContain("What does arm-a change, and did it help?");
    expect(body(null)).toContain("What does arm-r change");
    expect(body("control")).toContain("What does arm-r change");
    expect(body(null, doc({ changes: [] }))).not.toContain("What does");
  });

  it("asks for every filter picked", () => {
    expect(changesRead("since", { symbol: null, era: null })).toBe("/api/meic/changes?count=since");
    expect(changesRead("all", { symbol: "XSP", era: "ALL" })).toBe("/api/meic/changes?count=all&symbol=XSP&era=ALL");
  });
});
