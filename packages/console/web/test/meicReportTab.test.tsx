import { describe, expect, it } from "vitest";
import { renderToString } from "react-dom/server";
import { MemoryRouter } from "react-router-dom";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import type { MeicGroup, MeicReport, MeicReportRules, MeicReportStudies, MeicSplit, MeicSplitKey } from "@console/shared";
import { clearIn, groupWord, leadsOf, lossesHref, luckWords, standingOf, stepsOf, tradeHref, traitsOf } from "../src/lib/meicReport";
import { recordRead } from "../src/pages/Meic/MeicRecord";
import { useClosedTable } from "../src/pages/Meic/MeicTables";
import { GroupsCard, LeadsCard, ReportBody, Rules, TraitsCard } from "../src/pages/Meic/MeicReport";

/** MEIC's report tab: what it picks out itself, and what each card says of the arm picked. */

const html = (el: React.ReactElement) =>
  renderToString(
    <QueryClientProvider client={new QueryClient()}>
      <MemoryRouter>{el}</MemoryRouter>
    </QueryClientProvider>,
  ).replace(/<!--\s*-->/g, "");
const text = (el: React.ReactElement) =>
  html(el)
    .replace(/<[^>]+>/g, " ")
    .replace(/&#x27;/g, "'")
    .replace(/\s+/g, " ");

const group = (key: string, over: Partial<MeicGroup> = {}): MeicGroup => ({
  key,
  condors: 50,
  sessions: 20,
  net: 500,
  perCondor: 10,
  range: [-10, 30],
  sign: "unclear",
  inWorst: 5,
  ...over,
});
const up = (key: string, per = 40, over: Partial<MeicGroup> = {}) =>
  group(key, { perCondor: per, range: [per - 5, per + 5], sign: "up", ...over });
const down = (key: string, per = -60, over: Partial<MeicGroup> = {}) =>
  group(key, { perCondor: per, range: [per - 5, per + 5], sign: "down", ...over });
const few = (key: string) => group(key, { sessions: 9, range: null, sign: "few", perCondor: -900 });
const split = (key: MeicSplitKey, groups: MeicGroup[], after = false): MeicSplit => ({ key, after, error: null, groups });

const SPLITS = [
  split("entry", [group("10"), group("11")]),
  split("vix", [up("low"), few("high")]),
  split("gamma", [group("positive"), down("negative"), down("none", -999)]),
  split("ending", [up("expired", 150), down("settled", -500)], true),
];
const TREND = split("trend", [group("uptrend"), down("downtrend", -70)]);

const report = (over: Partial<MeicReport["own"]> = {}, rest: Partial<MeicReport> = {}): MeicReport => ({
  mode: "paper",
  arms: [
    { arm: "bp-25k", group: null, retired: false, condors: 80 },
    { arm: "pm1400-n1", group: null, retired: false, condors: 20 },
    { arm: "old-arm", group: null, retired: true, condors: 7 },
    { arm: "control", group: "control", retired: false, condors: 900 },
    { arm: "advised:gone", group: "advised", retired: false, condors: 60 },
  ],
  pooled: 107,
  needed: 50,
  own: {
    condors: 100,
    sessions: 20,
    net: 1000,
    perCondor: 10,
    range: [-10, 30],
    sign: "unclear",
    first: "2026-11-02",
    last: "2026-12-01",
    changes: [],
    sorted: {
      won: { condors: 75, net: 9000 },
      lost: { condors: 25, net: -8000 },
      topThree: 0.123,
      capped: 4321,
      worst: { condors: 10, net: -5000, share: 0.625, sessions: 6 },
      curve: [
        [0, -600],
        [25, 50],
        [99, 200],
      ],
      largest: [
        {
          id: "A-1",
          arm: "bp-25k",
          symbol: "SPX",
          day: "2026-11-20",
          entryTime: "2026-11-20 13:07:36.755326-05:00",
          ending: "settled",
          net: -600,
          timesCredit: 4.26,
        },
      ],
    },
    ...over,
  },
  splits: SPLITS,
  ...rest,
});
const STUDIES: MeicReportStudies = {
  error: null,
  studies: [
    { split: "vix", id: 12, title: "first", status: "passed" },
    { split: "vix", id: 31, title: "second", status: "failed" },
  ],
};
const RULES: MeicReportRules = { mode: "paper", rules: ["a rule"], fills: ["a fill"], caveat: "a caveat", reason: null };
const body = (x: MeicReport, over: Partial<React.ComponentProps<typeof ReportBody>> = {}) => (
  <ReportBody x={x} trend={{ mode: "paper", split: TREND }} studies={STUDIES} rules={RULES} arm={null} onArm={() => undefined} {...over} />
);

describe("what the page asks for", () => {
  it("names every filter in the address and the key of both reads", () => {
    const scope = { symbol: "SPX", profile: "bp-25k", era: "advisor", day: null };
    for (const what of ["report", "report/trend"] as const) {
      const { url, key } = recordRead(what, "paper", scope);
      expect(url).toBe(`/api/meic/${what}?mode=paper&symbol=SPX&era=advisor&profile=bp-25k`);
      for (const other of [{ symbol: "XSP" }, { profile: null }, { era: "ALL" }])
        expect(recordRead(what, "paper", { ...scope, ...other }).key).not.toEqual(key);
      expect(recordRead(what, "live", scope).key).not.toEqual(key);
    }
  });
});

describe("what a group is called", () => {
  it("in words, edges and all", () => {
    const words = (s: MeicSplitKey, keys: string[]) => keys.map((k) => groupWord(s, k));
    expect(words("entry", ["9", "11", "12", "15", "none"])).toEqual([
      "9:00 to 10:00",
      "11:00 to noon",
      "noon to 1:00",
      "3:00 to 4:00",
      "not recorded",
    ]);
    expect(words("iv", ["0.25", "0.5", "0.75", "over"])).toEqual(["under 25%", "25 to 50%", "50 to 75%", "75% and over"]);
    expect(words("delta", ["0.05", "0.15", "over"])).toEqual(["under 0.05", "0.10 to 0.15", "0.20 and over"]);
    expect(words("vix", ["low", "crisis", "none"])).toEqual(["18 and under", "over 35", "no earlier close"]);
    expect(words("trend", ["range", "none"])).toEqual(["sideways", "not read"]);
    expect(words("width", ["10"])).toEqual(["10 points"]);
    expect(words("ending", ["settled"])).toEqual(["settled in the money"]);
  });
});

describe("worth testing", () => {
  const { leads, of, byLuck } = leadsOf([...SPLITS, TREND]);
  it("lists what was known before entry, on enough sessions, clear of zero, the furthest first", () => {
    expect(leads.map((l) => [l.split, l.g.key])).toEqual([
      ["trend", "downtrend"],
      ["gamma", "negative"],
      ["vix", "low"],
    ]);
  });
  it("counts only the groups that could have been listed", () => {
    // Two hours, one VIX band, two gammas and two trends: not the nine-session one, the unrecorded or the endings.
    expect(of).toBe(7);
    expect(byLuck).toBeCloseTo(0.7);
    expect(luckWords(0.7)).toBe("fewer than one would be by luck alone");
    expect(luckWords(1.9)).toBe("about 2 would be by luck alone");
  });
  const card = (over: Partial<React.ComponentProps<typeof LeadsCard>> = {}) => (
    <LeadsCard splits={[...SPLITS, TREND]} studies={STUDIES} arm={null} colour="red" {...over} />
  );
  it("says what to test and where each stands", () => {
    const t = text(card());
    expect(t).toContain("3 of 7 groups clear of zero fewer than one would be by luck alone");
    expect(t).toMatch(/downtrend SPX trend, prior days skip then .*? no study listed/);
    expect(t).toMatch(/18 and under VIX, prior close trade only then .*? item 31 failed/);
    expect(t).not.toContain("expired worthless");
  });
  it("counts nothing until the trend is in, and says when it could not be read", () => {
    expect(text(card({ splits: null }))).not.toContain("groups clear of zero fewer");
    expect(html(card({ splits: null }))).toContain("skeleton");
    const failed = text(card({ splits: [...SPLITS, { ...TREND, error: "no bars", groups: [] }] }));
    expect(failed).toContain("SPX trend not read");
    expect(failed).toContain("2 of 5");
  });
  it("tells a register still being read, and one that could not be, from no study", () => {
    expect(text(card({ studies: null }))).not.toContain("no study listed");
    const t = text(card({ studies: { error: "not installed", studies: [] } }));
    expect(t).toContain("not read");
    expect(t).not.toContain("no study listed");
  });
  it("leads with the newest study and names them all", () => {
    expect(standingOf("vix", STUDIES.studies)).toEqual({
      word: "item 31 failed",
      tone: "plain",
      all: ["Item 31, failed: second", "Item 12, passed: first"],
    });
    expect(standingOf("vix", [{ split: "vix", id: 9, title: "t", status: "declared" }])!.word).toBe("item 9 waiting");
    expect(standingOf("gamma", STUDIES.studies)).toBeNull();
    expect(text(card())).toContain("Item 12, passed: first");
  });
});

describe("the worst tenth", () => {
  it("lists the widest gaps, and never the ending, the width or what was not recorded", () => {
    const splits = [
      split("entry", [group("10", { condors: 30, inWorst: 6 }), group("11", { condors: 70, inWorst: 4 })]),
      split("gamma", [group("negative", { condors: 50, inWorst: 9 }), group("none", { condors: 1, inWorst: 1 })]),
      // The most common of all in the worst tenth, and barely less so in the rest.
      split("iv", [group("over", { condors: 95, inWorst: 10 })]),
      split("width", [group("10", { condors: 50, inWorst: 10 })]),
      split("ending", [group("settled", { condors: 20, inWorst: 10 })], true),
    ];
    expect(traitsOf(splits, 100, 10).map((t) => [t.split, t.key, t.worst, t.all])).toEqual([
      ["gamma", "negative", 90, 50],
      ["entry", "10", 60, 30],
      ["iv", "over", 100, 95],
    ]);
    expect(traitsOf(splits, 100, 10, 1)).toHaveLength(1);
  });
  it("waits for the trend, and says when nothing stands out", () => {
    const card = (splits: MeicSplit[] | null) => <TraitsCard x={report()} splits={splits} arm={null} colour="red" />;
    expect(html(card(null))).toContain("skeleton");
    expect(text(card([split("entry", [group("10", { condors: 100, inWorst: 10 })])]))).toContain("nothing stands out");
    expect(text(card(SPLITS))).toContain("6 sessions");
  });
});

describe("the groups card", () => {
  const card = (over: Partial<React.ComponentProps<typeof GroupsCard>> = {}) => (
    <GroupsCard x={report()} splits={[...SPLITS, TREND]} trendWaits={false} arm={null} colour="red" everyArm={null} {...over} />
  );
  it("counts the clear ones of each split, and marks what is known after", () => {
    const t = text(card());
    expect(t).toMatch(
      /Entry time 0 of 2 VIX, prior close 1 of 2 Dealer gamma 1 of 2 SPX trend, prior days 1 of 2 .*?How it ended known after 2 of 2/,
    );
    expect(clearIn(SPLITS[2]!)).toEqual({ clear: 1, of: 2 });
  });
  it("draws no bar under ten sessions, and the whole under the groups", () => {
    const t = text(card());
    expect(t).toMatch(/25 to 35 9 50 too few sessions -\$900\.00/);
    expect(t).toMatch(/All 20 100 .*?\+\$10\.00 \+\$1,000\.00/);
  });
  it("holds the trend's place while it loads", () => {
    expect(text(card({ splits: SPLITS, trendWaits: true }))).toContain("SPX trend, prior days …");
  });
});

describe("the page", () => {
  it("asks its four questions of an arm with enough condors", () => {
    const t = text(body(report()));
    for (const q of [
      "Where did the money go?",
      "What do the worst losses share?",
      "Which condors did better or worse?",
      "Is anything worth testing?",
    ])
      expect(t).toContain(q);
    expect(t).toMatch(/worst tenth 10 condors net -\$5,000\.00 of every loss 63%/);
    expect(t).toMatch(/Average win \+\$120\.00 Average loss -\$320\.00 Three largest, of every loss 12\.3%/);
    expect(t).toContain("If no loss passed its credit +$4,321.00");
    expect(t).toMatch(/Nov 20, 1:07 bp-25k, settled in the money 4\.3× -\$600\.00/);
    expect(t).toContain("paper fills run optimistic");
  });
  it("neither splits nor suggests from too few, and offers the whole", () => {
    const x = report({ condors: 20 }, { splits: [] });
    const t = text(body(x, { arm: "pm1400-n1" }));
    expect(t).toContain("20 of 50 condors");
    expect(t).toContain("pm1400-n1 needs 30 more");
    expect(t).toContain("Read all 2 arms");
    expect(t).not.toContain("More common in the worst tenth");
    expect(t).not.toContain("Is anything worth testing?");
    expect(text(body(x, { arm: null }))).not.toContain("Read all 2 arms");
  });
  it("lists each arm with its condors, control apart, the retired and past ones behind a button", () => {
    const t = text(body(report()));
    expect(t).toMatch(/all 2 arms and 1 retired 107 bp-25k 80 pm1400-n1 too few 20 control 900 1 retired arm 1 past study/);
    expect(t).not.toMatch(/old-arm|gone/);
    expect(text(body(report(), { arm: "advised:gone" }))).toMatch(/control 900 gone 60/);
    expect(text(body(report(), { arm: "old-arm" }))).toContain("old-arm retired too few 7");
  });
  it("shows none of the last arm's figures while another loads", () => {
    const t = text(body(report(), { arm: "pm1400-n1", loading: true }));
    expect(t).toContain("bp-25k 80");
    expect(t).not.toMatch(/\$1,000|\$600|clear of zero/);
  });
  it("counts no leads and no traits before the trend is in, and both once it has failed", () => {
    const waits = text(body(report(), { trend: null }));
    expect(waits).not.toMatch(/groups clear of zero (about|fewer)|Worst tenth All/);
    const failed = text(body(report(), { trend: null, trendError: "no bars" }));
    expect(failed).toContain("2 of 5 groups clear of zero");
    expect(failed).toContain("SPX trend not read");
  });
  it("marks a rule change inside the record", () => {
    const changes = [{ date: "2026-11-05", key: "stop_rule_changed", note: null }];
    const t = text(body(report({ changes })));
    expect(t).toContain("1 rule change");
    expect(t).toContain("Nov 5, stop rule changed");
    expect(text(body(report()))).not.toContain("rule change");
  });
  it("reads live as one arm, with no list and no paper caveat", () => {
    const t = text(body(report({}, { mode: "live" }), { arm: "bp-25k", onArm: null }));
    expect(t).not.toMatch(/control 900|paper fills/);
  });
  it("puts nothing in order while a condor has no fees", () => {
    const t = text(body(report({ net: null, sorted: null })));
    expect(t).toContain("no fees recorded");
    expect(t).not.toContain("More common in the worst tenth");
  });
  it("says there is nothing yet", () => {
    const t = text(body(report({ condors: 0, sessions: 0, net: 0, sorted: null, first: null, last: null }, { arms: [], splits: [] })));
    expect(t).toContain("no condor has closed here yet");
    expect(t).not.toContain("What do the worst losses share?");
  });
  it("shows the module's own rules and fills, or why it cannot", () => {
    expect(text(<Rules r={RULES} />)).toMatch(/The rules a rule .*a fill a caveat/);
    expect(text(<Rules r={{ ...RULES, reason: "no paper report yet" }} />)).toContain("no paper report yet");
  });
});

describe("the chart and the links", () => {
  it("steps each net from its place to the next, losses and wins apart", () => {
    const y = (v: number) => 50 - v;
    const curve: Array<[number, number]> = [
      [0, -20],
      [1, 0],
      [2, 10],
      [3, 30],
    ];
    expect(stepsOf(curve, 4, y, true)).toBe("0.00,50.00 0.00,70.00 25.00,70.00 25.00,50.00 50.00,50.00 50.00,50.00");
    expect(stepsOf(curve, 4, y, false)).toBe("50.00,50.00 50.00,40.00 75.00,40.00 75.00,20.00 100.00,20.00 100.00,50.00");
    expect(stepsOf([[0, 5]], 1, y, true)).toBe("");
  });
  it("opens one condor on its own session, and every loss over the record, in the same ledger", () => {
    expect(tradeHref("live", "2026-11-20", "A-1")).toBe("/meic/history?mode=live&from=2026-11-20&to=2026-11-20&trade=A-1&sort=worst");
    expect(lossesHref("paper", "2026-11-02", "2026-12-01")).toBe("/meic/history?mode=paper&from=2026-11-02&to=2026-12-01&outcome=losses");
  });
  it("opens the closed trades on the losses its link names", () => {
    const Probe = () => <i>{useClosedTable("paper", { day: null, symbol: null, profile: null, era: null }).outcome}</i>;
    const Sort = () => <i>{JSON.stringify(useClosedTable("paper", { day: null, symbol: null, profile: null, era: null }).paging.page)}</i>;
    const sorted = (q: string) =>
      renderToString(
        <MemoryRouter initialEntries={[`/meic/history${q}`]}>
          <Sort />
        </MemoryRouter>,
      ).replace(/&quot;/g, '"');
    expect(sorted("?sort=worst")).toContain('"sort":"net","dir":"asc"');
    expect(sorted("")).not.toContain('"sort"');
    const at = (q: string) =>
      renderToString(
        <MemoryRouter initialEntries={[`/meic/history${q}`]}>
          <Probe />
        </MemoryRouter>,
      );
    expect(at("?outcome=losses")).toBe("<i>losses</i>");
    expect(at("?outcome=nonsense")).toBe("<i>all</i>");
  });
});
