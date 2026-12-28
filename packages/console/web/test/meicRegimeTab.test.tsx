import { describe, expect, it } from "vitest";
import { renderToString } from "react-dom/server";
import { MemoryRouter } from "react-router-dom";
import type { RegimeArm, RegimeCell, RegimeCuts, RegimeCutsPayload, RegimeDimension, RegimePair } from "@console/shared";
import {
  armCuts,
  armNeeds,
  axisOf,
  beatsLuck,
  bucketWord,
  marketsMet,
  orderBuckets,
  orderDims,
  pairRows,
  perCondor,
  pickArm,
  reads,
  seenAt,
  sessionAfter,
} from "../src/lib/meicRegime";
import { KindGrid, NoFile, RegimeBody } from "../src/pages/Meic/MeicRegime";

/** MEIC's regime cuts tab: what counts as readable, what gets a color, and what it says before then. */

const cell = (bucket: string, avg: number, o: Partial<RegimeCell> = {}, iv: [number, number] | null = [avg - 10, avg + 10]): RegimeCell => {
  const trades = o.trades ?? 20;
  return {
    bucket,
    valueMin: null,
    valueMax: null,
    sessions: 10,
    trades,
    netPnl: avg * trades,
    avgPnl: avg,
    winRate: 0.6,
    profitFactor: null,
    completed: null,
    completionRate: null,
    thin: false,
    fragile: false,
    robustness:
      iv === null
        ? null
        : {
            positiveSessions: null,
            largestSessionNet: null,
            largestSessionShare: null,
            signFlipsDroppingOne: null,
            netInterval: [iv[0] * trades, iv[1] * trades],
            intervalLevel: 0.9,
            intervalExcludesZero: iv[0] > 0 || iv[1] < 0,
          },
    history: null,
    ...o,
  };
};
const dim = (buckets: RegimeCell[], o: Partial<RegimeDimension> = {}): RegimeDimension => ({
  coveragePct: 100,
  tagged: 40,
  untagged: 0,
  sessions: 20,
  effectiveN: 20,
  dailyScale: false,
  degenerate: false,
  underpowered: false,
  sessionsNeeded: 0,
  buckets,
  paired: [],
  ...o,
});
const arm = (name: string, dimensions: Record<string, RegimeDimension>, o: Partial<RegimeArm> = {}): RegimeArm => ({
  arm: name,
  eraStart: null,
  eraBreak: null,
  sessions: 20,
  trades: 40,
  netPnl: 400,
  winRate: 0.6,
  completed: null,
  completionRate: null,
  thin: false,
  dimensions,
  today: null,
  ...o,
});
const pair = (a: string, b: string, up: number, down: number, diff: number, p: number): RegimePair => ({
  a,
  b,
  sessions: up + down,
  aBetterSessions: up,
  bBetterSessions: down,
  meanDiffPerTrade: diff,
  medianDiffPerTrade: diff,
  signTestP: p,
});
const weak = (needed: number | null, buckets: RegimeCell[] = []) => dim(buckets, { underpowered: true, sessionsNeeded: needed });

const readable = arm("bp", {
  trend: dim([cell("down_from_open", -30), cell("flat", 4), cell("up_from_open", 25)], {
    paired: [pair("flat", "down_from_open", 1, 9, -12, 0.02), pair("up_from_open", "flat", 5, 4, 3, 1)],
  }),
  gex: dim([cell("deep_positive", 8, { fragile: true }), cell("negative", 1, { thin: true, sessions: 1 })]),
  center_offset: dim([cell("at_spot", 10)], { degenerate: true }),
  vol_implied: weak(4),
});
const cuts = (o: Partial<RegimeCuts> = {}): RegimeCuts => ({
  cutVersion: 2,
  module: "meic",
  generatedAt: "2026-12-21T16:40:11-05:00",
  session: "2026-12-21",
  symbol: null,
  armColumn: "arm",
  entryModes: null,
  thinBelowSessions: 3,
  minEffectiveN: 14,
  era: {
    start: "2026-11-03",
    key: null,
    boundingBreak: { breakDate: "2026-11-03", scope: "*", kind: "stop_rule_changed", reason: "the stop reads the mark" },
    breaks: [],
    ignoredFuture: [],
    caveats: [],
  },
  arms: [
    readable,
    arm("late", { gex: weak(5) }, { sessions: 9 }),
    arm("control", { gex: dim([cell("negative", 2)]) }, { sessions: 30 }),
    arm("advised:old-one", { gex: dim([cell("negative", 2)]) }),
  ],
  crossTabs: [],
  dimensions: ["gex", "trend"],
  multiplicity: {
    alpha: 0.1,
    pairedAlpha: 0.1,
    intervals: 0,
    intervalsExcludingZero: 0,
    intervalsExpectedByChance: null,
    pairedTests: 57,
    pairedBelowAlpha: 6,
    pairedExpectedByChance: 5.7,
  },
  history: null,
  today: { session: "2026-12-21", at: "2026-12-21T16:04:00-05:00", buckets: { gex: "deep_positive", trend: "flat" } },
  ...o,
});
const text = (n: React.ReactElement) => renderToString(<MemoryRouter>{n}</MemoryRouter>).replace(/<!--\s*-->/g, "");
const body = (c: RegimeCuts, picked: string | null = null, lastReadable: string | null = null, off: Set<string> | null = new Set()) =>
  text(
    <RegimeBody
      payload={{ status: "ok", cuts: c, stale: null, lastReadable, sessions: [] }}
      arm={picked}
      onArm={() => undefined}
      onDay={() => undefined}
      off={off}
    />,
  );
const early = (needs: Array<number | null>) =>
  cuts({ arms: needs.map((n, i) => arm(`a${String(i)}`, { gex: weak(n, [cell("negative", 1, { sessions: 2 })]) }, { sessions: 2 })) });

describe("what a cut can say", () => {
  it("puts a cell's range on the scale of one condor", () => {
    expect(perCondor(cell("flat", 5, { trades: 4 }))).toEqual([-5, 15]);
    expect(perCondor(cell("flat", 5, {}, null))).toBeNull();
  });
  it("reads a sign only where the writer's range is clear of zero", () => {
    expect(reads(cell("x", 25))).toBe("up");
    expect(reads(cell("x", -25))).toBe("down");
    expect(reads(cell("x", 5))).toBe("unclear");
    expect(reads(cell("x", 25, { thin: true }))).toBeNull();
    expect(reads(cell("x", 25, {}, null))).toBeNull();
  });
  it("scales to the widest range that no one session decides, and to a fragile one only when there is no other", () => {
    expect(axisOf([cell("a", 5), cell("b", 300, { fragile: true })])).toBe(20);
    expect(axisOf([cell("b", 300, { fragile: true })])).toBe(400);
    expect(axisOf([cell("a", 5), cell("b", 900, { thin: true })])).toBe(20);
    expect(axisOf([])).toBe(1);
  });
  it("sorts an arm's cuts by what can be done with them", () => {
    expect(armCuts(readable)).toEqual({ read: ["gex", "trend"], flat: ["center_offset"], weak: ["vol_implied"] });
  });
  it("counts the sessions to an arm's first reading, and does not guess where the writer did not say", () => {
    expect(armNeeds(readable)).toBe(0);
    expect(armNeeds(arm("x", { gex: weak(9), trend: weak(5) }))).toBe(5);
    expect(armNeeds(arm("x", { gex: weak(null) }))).toBeNull();
  });
  it("opens on the module's own arm with the longest record that can be read", () => {
    const arms = [
      arm("control", readable.dimensions, { sessions: 40 }),
      arm("long", { gex: weak(1) }, { sessions: 30 }),
      arm("a", readable.dimensions, { sessions: 15 }),
      arm("b", readable.dimensions, { sessions: 18 }),
    ];
    expect(pickArm(arms, null)?.arm).toBe("b");
    expect(pickArm(arms, "long")?.arm).toBe("long");
    expect(pickArm(arms, "gone")?.arm).toBe("b");
    expect(pickArm(arms.slice(0, 2), null)?.arm).toBe("control");
    expect(pickArm([], null)).toBeNull();
  });
  it("calls it more than luck only past one chance in twenty", () => {
    const m = (pairedTests: number, pairedBelowAlpha: number, pairedAlpha: number | null = 0.1) => ({
      pairedTests,
      pairedBelowAlpha,
      pairedAlpha,
    });
    expect(beatsLuck(m(57, 6))).toBe(false);
    expect(beatsLuck(m(57, 9))).toBe(false); // 0.107
    expect(beatsLuck(m(57, 11))).toBe(true); // 0.022
    expect(beatsLuck(m(0, 0))).toBeNull();
    expect(beatsLuck(m(57, 6, null))).toBeNull();
  });
  it("puts the better kind first, turns its gain round with it, and sorts the least likely luck first", () => {
    expect(pairRows(readable)).toEqual([
      { dim: "trend", better: "down_from_open", other: "flat", wins: 9, losses: 1, diff: 12, p: 0.02 },
      { dim: "trend", better: "up_from_open", other: "flat", wins: 5, losses: 4, diff: 3, p: 1 },
    ]);
  });
});

describe("the words", () => {
  it("names a kind of market plainly, and one it does not know by its own key", () => {
    expect(bucketWord("gex", "near_flip")).toBe("near the flip");
    expect(bucketWord("new_cut", "very_odd")).toBe("very odd");
    expect(bucketWord("gex", "untagged")).toBe("not measured");
  });
  it("orders cuts and kinds for reading, with what it does not know last", () => {
    expect(orderDims(["odd", "skew", "gex"])).toEqual(["gex", "skew", "odd"]);
    expect(orderBuckets("vol_event", ["untagged", "event", "compression"])).toEqual(["compression", "event", "untagged"]);
  });
  it("gives the values a kind was seen at in the cut's own unit", () => {
    expect(seenAt("trend", { valueMin: 0.003, valueMax: 0.0112 })).toBe("0.30% to 1.12%");
    expect(seenAt("vol_implied", { valueMin: 0.31, valueMax: 0.31 })).toBe("0.31");
    expect(seenAt("trend", { valueMin: null, valueMax: 1 })).toBeNull();
  });
  it("counts forward over weekends, holidays and half days", () => {
    const off = new Set(["2026-12-24", "2026-12-25"]);
    expect(sessionAfter("2026-12-23", 1, off)).toBe("2026-12-28");
    expect(sessionAfter("2026-12-23", 2, off)).toBe("2026-12-29");
  });
  it("counts a market from the arm that met it most, and leaves the condor's own shape out", () => {
    const met = marketsMet(
      cuts({
        arms: [
          arm("a", { trend: dim([cell("flat", 1, { sessions: 2 })]), skew: dim([cell("flat", 1)]) }),
          arm("b", { trend: dim([cell("flat", 1, { sessions: 5 })]) }),
        ],
      }),
    );
    expect(met.find((d) => d.dim === "trend")?.buckets.find((b) => b.bucket === "flat")?.sessions).toBe(5);
    expect(met.some((d) => d.dim === "skew")).toBe(false);
  });
});

describe("the tab", () => {
  it("leads with what stands out beside what luck would give", () => {
    const html = body(cuts());
    expect(html).toContain("6 of 57");
    expect(html).toContain("about 6 would by luck alone");
    expect(html).toContain("no more than luck");
    expect(html).toContain("Arms with enough to read</dt><dd>1 of 2</dd>"); // own arms: the control and the past study are not counted
  });
  it("colors a range only when it is clear of zero", () => {
    const html = body(cuts());
    const bar = (word: string) =>
      new RegExp(`aria-label="${word}:[^>]*><i class="rg-zero"></i><i class="rg-range ([a-z-]*)`).exec(html)?.[1];
    expect(bar("down")).toBe("is-stopped");
    expect(bar("up")).toBe("is-worthless");
    expect(bar("flat")).toBe("");
  });
  it("gives a thin kind no bar and no figure, and marks now and fragile on their rows", () => {
    const html = body(cuts());
    const row = (word: string) =>
      html
        .split('<span class="rg-kind">')
        .find((s) => s.startsWith(word))!
        .split("</li>")[0]!;
    expect(row("negative")).toContain("too few");
    expect(row("negative")).not.toContain("rg-range");
    expect(row("negative")).not.toContain("rg-mark");
    expect(row("positive")).toContain(">now<");
    expect(row("positive")).toContain(">fragile<");
    expect(row("down")).not.toContain(">now<");
    expect(row("down")).not.toContain(">fragile<");
  });
  it("lists the control last, folds past studies, and says how many sessions an arm lacks", () => {
    const html = body(cuts());
    expect(html).toContain("1 past study");
    expect(html).not.toContain("old-one");
    expect(html).toContain("5 more");
    expect(html.indexOf("<b>late</b>")).toBeLessThan(html.indexOf("<b>control</b>"));
  });
  it("shows a picked past study in the list without the prefix", () => {
    expect(body(cuts(), "advised:old-one")).toMatch(/aria-pressed="true"[^>]*>(?:(?!<\/button>).)*<b>old-one<\/b>/);
  });
  it("says what a picked arm still needs instead of drawing it", () => {
    const html = body(cuts(), "late");
    expect(html).toContain("5 more sessions for late");
    expect(html).not.toContain("rg-range");
    expect(html).not.toContain("just the day?");
  });
  it("counts the pairs that stand out for the arm", () => {
    expect(body(cuts())).toContain("1 of 2 stands out");
  });
  it("shades the grid by net per condor and hatches a thin square", () => {
    const x = (buckets: string[], avg: number, thin = false) => ({ ...cell("", avg), buckets, thin });
    const html = text(
      <KindGrid
        arm={readable}
        tab={{
          dims: ["gex", "trend"],
          arms: [
            {
              arm: "bp",
              cells: [x(["negative", "flat"], -20), x(["deep_positive", "flat"], 10), x(["negative", "up_from_open"], 500, true)],
            },
          ],
        }}
      />,
    );
    expect(html).toContain("var(--mt-neg) 45%");
    expect(html).toContain("var(--mt-pos) 29%");
    expect(html).toMatch(/class="at-gap"[^>]*><span>too few/);
    expect(html).not.toContain("<b>+$500");
    expect(html).toContain('class="is-none"');
  });
});

describe("before anything can be read", () => {
  it("says how many sessions are left, from the arm nearest to it, and about when", () => {
    const html = body(early([12, 13]), null, "2026-12-18", new Set(["2026-12-24", "2026-12-25", "2027-01-01"]));
    expect(html).toContain("12 more");
    expect(html).toContain("Jan 11");
    expect(html).toContain("Stop rule changed");
    expect(html).toContain("Dec 18");
    expect(html).toContain("a0: 2 of 14 sessions");
    expect(html).toContain("a1: 1 of 14 sessions");
    expect(html).not.toContain("stand out");
  });
  it("gives no date without the market calendar, and no count the writer did not give", () => {
    expect(body(early([12]), null, null, null)).not.toContain("about");
    expect(body(early([null]))).toContain("Too few");
  });
  it("offers no earlier file when there is none", () => {
    expect(body(early([12]))).not.toContain("Last file that could be read");
  });
  it("still opens a night that wrote no arms", () => {
    expect(body(cuts({ arms: [] }))).toContain("too early to read");
  });
});

describe("no file", () => {
  const say = (payload: Exclude<RegimeCutsPayload, { status: "ok" }>, day: string | null) => text(<NoFile payload={payload} day={day} />);
  it("keeps a night with no file apart from a file that failed", () => {
    expect(say({ status: "absent", path: "x", sessions: [] }, null)).toContain("Nothing written yet");
    expect(say({ status: "absent", path: "x", sessions: [] }, "2026-12-18")).toContain("--session 2026-12-18");
    const failed = say({ status: "failed", error: "cut_version 9", sessions: [] }, null);
    expect(failed).toContain("cut_version 9");
    expect(failed).toContain("not an empty night");
  });
});
