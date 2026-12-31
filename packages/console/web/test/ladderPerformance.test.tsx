import { describe, it, expect, vi } from "vitest";
import { renderToString } from "react-dom/server";
import { MemoryRouter } from "react-router-dom";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import type {
  LadderBook,
  LadderLivePerformance,
  LadderPair,
  LadderPathPoint,
  LadderPerformance,
  LadderPerformanceArm,
  LadderSoldOpen,
  LadderSoldSums,
} from "@console/shared";

vi.mock("../src/lib/prefs", () => ({
  useBoolPref: () => false,
  usePrefsSync: () => undefined,
  usePrefsVersion: () => 0,
  writePref: async () => undefined,
  getPref: () => undefined,
}));

const page = await import("../src/pages/Ladder/LadderPerformanceTab");

/** The performance tab, paper and live: every figure, day and limit here is invented. */
const html = (el: React.ReactElement) =>
  renderToString(
    <QueryClientProvider client={new QueryClient()}>
      <MemoryRouter>{el}</MemoryRouter>
    </QueryClientProvider>,
  ).replace(/<!--\s*-->/g, "");
const words = (el: React.ReactElement) =>
  html(el)
    .replace(/<[^>]+>/g, " ")
    .replace(/&#x27;/g, "'")
    .replace(/\s+/g, " ")
    .replace(/ ([.,;)])/g, "$1");

const sold = (over: Partial<LadderSoldSums> = {}): LadderSoldSums => ({
  lots: 4,
  entry: -1600,
  exit: 1661,
  gross: 61,
  fees: -1,
  settlement: 0,
  slippage: 0,
  net: 60,
  per_lot: 15,
  bands: [0, 4, 0, 0],
  longest_days: 2,
  on_schedule_fee: 0,
  ...over,
});
const open = (over: Partial<LadderSoldOpen> = {}): LadderSoldOpen => ({
  open: 2,
  cost: -800,
  worth: 780,
  mark: -20,
  fees: -0.5,
  net: -20.5,
  unmarked: 0,
  unmarked_cost: 0,
  bands: [0, 0, 1, 1],
  oldest_days: 23,
  overnight: null,
  ...over,
});
const NONE = open({ open: 0, cost: 0, worth: 0, mark: 0, fees: 0, net: 0, bands: [0, 0, 0, 0], oldest_days: null });
const pt = (session: string, made: number | null, held: number | null, below: number | null, now = false): LadderPathPoint => ({
  session,
  now,
  sold: made,
  open: held,
  total: made === null || held === null ? null : made + held,
  below,
});
const POINTS = [
  pt("2026-12-10", 0, -8, -8),
  pt("2026-12-11", 30, 12, 0),
  pt("2026-12-14", 60, -52, -34),
  pt("2026-12-15", 60, -20.5, -2.5, true),
];
const book = (over: Partial<LadderBook> = {}): LadderBook => ({
  since: "2026-12-10",
  sold: sold(),
  open: open(),
  total: 39.5,
  points: POINTS,
  sessions: 4,
  unpriced: 0,
  fall: { deepest: -34, session: "2026-12-14", now: false, below_now: -2.5 },
  tied_up: { now: 800, average: 512.4, most: 1204.6, most_session: "2026-12-11" },
  room: { lots: 4, dollars: null, open: 2 },
  ...over,
});
const arm = (name: string, rank: number | null, over: Partial<LadderPerformanceArm> = {}): LadderPerformanceArm => ({
  ...book(),
  arm: name,
  enabled: true,
  apart: null,
  rank,
  rank_sold: rank,
  ...over,
});
const head = {
  ok: true as const,
  date: "2026-12-15",
  at: { date: "2026-12-15", time: "14:40" },
  since: "2026-12-10",
  sessions: 4,
  starts: [
    { date: "2026-12-10", arms: ["session", "once"], breaks: [] },
    { date: "2026-12-11", arms: ["close-reset"], breaks: ["arms"] },
    { date: "2026-12-14", arms: [], breaks: ["sizes"] },
  ],
  breaks: [{ break_date: "2026-12-14", key: "sizes", note: "an invented change" }],
};
const TWIN = arm("live-shadow", null, { apart: "twin", total: 12.34, room: { lots: 2, dollars: 500, open: 2 } });
const paper = (arms: LadderPerformanceArm[], over: Partial<LadderPerformance> = {}): LadderPerformance => ({
  ...head,
  mode: "paper",
  twin_arm: "live-shadow",
  lead: { arm: "session", next: "once", ahead: 16.84 },
  deepest: { deepest: -34, session: "2026-12-14", now: false, arms: ["session", "once", "close-reset"] },
  arms,
  ...over,
});
const ARMS = [
  arm("once", 2, { total: 22.66, rank_sold: 1 }),
  arm("session", 1, { rank_sold: 2 }),
  TWIN,
  arm("close-reset", null, { apart: "late", since: "2026-12-11" }),
];
const side = (over = {}) => ({
  since: "2026-12-10",
  sold: sold(),
  open: open(),
  total: 39.5,
  left_out: { net: 0, days: [] },
  fall: { deepest: -34, session: "2026-12-14", now: false, below_now: -2.5 },
  ...over,
});
const PAIR: LadderPair = {
  twin_arm: "live-shadow",
  follows: true,
  from: "2026-12-10",
  funds: ["BBBX"],
  live: side(),
  twin: side({ since: "2026-12-01", total: 35.25, left_out: { net: 17.48, days: ["2026-12-02"] } }),
  apart: 4.25,
};
const live = (over: Partial<LadderLivePerformance> = {}): LadderLivePerformance => ({
  ...head,
  mode: "live",
  arm: "session",
  first_buy: "2026-12-10",
  book: book({ room: { lots: 2, dollars: 900, open: 2 } }),
  beside: PAIR,
  ...over,
});
const ok = <T,>(data: T) => ({ ok: true, data, error: null });
const PaperView = ({
  t,
  arm: picked = null,
  pair = live(),
}: {
  t: LadderPerformance;
  arm?: string | null;
  pair?: LadderLivePerformance;
}) => (
  <page.LadderPaperPerformance
    res={ok(t)}
    live={ok(pair)}
    liveAbsent={false}
    arm={picked}
    onArm={() => undefined}
    onSince={() => undefined}
  />
);
const LiveView = ({ t }: { t: LadderLivePerformance }) => (
  <page.LadderLivePerformanceView res={ok(t)} absent={false} onSince={() => undefined} />
);

describe("every arm, sold and open", () => {
  it("lists live's twin apart, then the arms by place, then the ones with none and why", () => {
    const { twin, placed, rest } = page.listed(ARMS);
    expect([twin, placed, rest].map((l) => l.map((a) => a.arm))).toEqual([["live-shadow"], ["session", "once"], ["close-reset"]]);
    const said = words(<PaperView t={paper(ARMS)} />);
    expect(said).toContain("Every session: the highest total");
    expect(said).toContain("$16.84 ahead of “One lot a session”. That does not show it is the better rule.");
    expect(said).toContain("4 sold, 2 open, not ranked");
    expect(said).toContain("4 sold, 2 open, from Dec 11");
    expect(said).toContain("2 arms change places");
    expect(said).toContain("1 joined later");
  });

  it("opens on live's twin, and reads the arm picked", () => {
    const t = paper(ARMS);
    expect(page.pathArm(t, null)?.arm).toBe("live-shadow");
    expect(page.pathArm(t, "once")?.arm).toBe("once");
    expect(page.pathArm(t, "gone")?.arm).toBe("live-shadow");
    expect(html(<PaperView t={t} arm="once" />)).toMatch(/aria-pressed="true">One lot a session</);
  });

  it("says a tie is level, one arm is the only one, and none cannot be ranked", () => {
    expect(words(<PaperView t={paper(ARMS, { lead: { arm: "session", next: "once", ahead: 0 } })} />)).toContain(
      "Level with “One lot a session”.",
    );
    expect(words(<PaperView t={paper([TWIN, arm("session", 1)], { lead: null })} />)).toContain(
      "Every session: the only arm over all these days",
    );
    expect(words(<PaperView t={paper([TWIN], { lead: null })} />)).toContain("No arm can be ranked over these days");
  });

  it("names two different arms when the first place is shared", () => {
    const tie = [arm("session", 1), arm("chain", 1)];
    const said = words(<PaperView t={paper(tie, { lead: { arm: "chain", next: "session", ahead: 0 } })} />);
    expect(said).toContain("From the last lot: the highest total Level with “Every session”.");
  });

  it("walks from the gross to the total, and an open lot with no price leaves the total n/r", () => {
    expect(words(<PaperView t={paper(ARMS)} arm="session" />)).toMatch(
      /Gross on lots sold \+\$61\.00 Fees -\$1\.00 Settlement fees \$0\.00 Slippage \$0\.00 Net of lots sold \+\$60\.00 Open lots at the bid -\$20\.00 Buying and selling them, estimated -\$0\.50 Total, sold and open \+\$39\.50/,
    );
    const bare = arm("session", null, { apart: "no_price", total: null, open: open({ unmarked: 1, unmarked_cost: -400 }) });
    const said = words(<PaperView t={paper([bare])} />);
    expect(said).toContain("Open lots at the bid n/r Buying and selling them, estimated n/r Total, sold and open n/r");
    expect(said).toContain("1 open lot n/r");
    expect(said).toContain("no price, not ranked");
  });

  it("names each first day a reader may count from, and the changes inside the days counted", () => {
    expect(head.starts.map((s, i) => page.startWords(s, i === 0))).toEqual([
      "since Dec 10",
      "since Dec 11, Every close joined",
      "since Dec 14, a rule changed",
    ]);
    expect(html(<PaperView t={paper(ARMS)} />)).toContain("measurement integrity");
    // Counted from the change itself, no change is inside.
    expect(html(<PaperView t={paper(ARMS, { since: "2026-12-14" })} />)).not.toContain("measurement integrity");
    expect(words(<PaperView t={paper(ARMS)} />)).toContain("4 sessions, to Dec 15 at 2:40 PM");
  });

  it("gives an arm that never bought its words, not a chart", () => {
    const idle = arm("close-reset", null, {
      apart: "not_begun",
      since: null,
      sold: sold({ lots: 0, net: 0 }),
      open: NONE,
      total: 0,
      points: [],
    });
    const said = words(<PaperView t={paper([idle])} />);
    expect(said).toContain("0 sold, 0 open, no lot yet");
    expect(said).toContain("Its path starts with the first lot it buys.");
  });
});

describe("the path to the total", () => {
  it("breaks where a session has no total, and never bridges the gap", () => {
    const gap = [pt("2026-12-10", 0, -8, -8), pt("2026-12-11", 30, null, null), pt("2026-12-14", 60, -52, -34), pt("2026-12-15", 60, 1, 0)];
    expect(page.stretches(gap)).toEqual([[0], [2, 3]]);
    expect(html(<page.PathChart points={gap} label="x" />).match(/class="lp-total"/g)).toHaveLength(2);
    expect(html(<page.PathChart points={gap} label="x" />).match(/class="lp-sold"/g)).toHaveLength(1);
  });

  it("shades the open lots by whether they add or take, cut where the lines cross", () => {
    const parts = page.between([
      { x: 0, sold: 10, total: 0 },
      { x: 10, sold: 10, total: 20 },
      { x: 20, sold: 20, total: 20 },
      { x: 30, sold: 30, total: 30 },
    ]);
    expect(parts.map((p) => [p.gain, p.at[0]![0], p.at[1]![0]])).toEqual([
      [false, 0, 5],
      [true, 5, 10],
      [true, 10, 20],
    ]);
  });

  it("reads the newest point until the pointer moves: now, or the last close", () => {
    expect(words(<page.PathChart points={POINTS} label="x" />)).toContain("now sold +$60.00 open lots -$20.50 total +$39.50");
    expect(words(<page.PathChart points={POINTS.slice(0, 3)} label="x" />)).toContain("Dec 14 close sold +$60.00");
  });
});

describe("the days under the path", () => {
  const dated = (days: string[]) =>
    [...html(<page.PathChart points={days.map((d) => pt(d, 0, 1, 0))} label="x" />).matchAll(/<span style="left:[^>]*>([^<]*)</g)].map(
      (m) => m[1],
    );
  it("dates both ends, and a month between only where it has room", () => {
    expect(dated(["2026-11-27", "2026-11-30", "2026-12-01", "2026-12-02", "2026-12-03"])).toEqual(["Nov 27", "Dec 1", "Dec 3"]);
    expect(dated(["2026-11-24", "2026-11-25", "2026-11-27", "2026-11-30", "2026-12-01", "2026-12-02"])).toEqual(["Nov 24", "Dec 2"]);
    expect(dated(["2026-12-01"])).toEqual(["Dec 1"]);
  });
});

describe("falls and money tied up", () => {
  it("leads with the module's deepest fall, zero when none fell, and words when there is none to read", () => {
    const deep = { deepest: -91.5, session: "2026-12-15", now: true, arms: ["chain"] };
    expect(words(<PaperView t={paper(ARMS, { deepest: deep })} />)).toContain(
      "-$91.50 the deepest fall, From the last lot now, open lots counted; live's twin aside",
    );
    const none = { ...deep, deepest: 0, session: null, now: false };
    expect(words(<PaperView t={paper(ARMS, { deepest: none })} />)).toContain(
      "$0.00 no arm stood below its best at a close, live's twin aside",
    );
    expect(words(<PaperView t={paper(ARMS, { deepest: null })} />)).toContain("No arm has a fall to read yet, live's twin aside");
  });

  it("says each arm's limit, ages and money, and what was never recorded", () => {
    const said = words(<PaperView t={paper(ARMS)} />);
    expect(said).toContain("$500 ceiling");
    expect(said).toContain("4 lots at most");
    expect(said).toMatch(/tied up, average \$512 most tied up \$1,205 oldest open 23 days over 18 days 1 of 2/);
    const fresh = arm("session", 1, { fall: null, tied_up: { now: 0, average: null, most: null, most_session: null }, open: NONE });
    expect(words(<PaperView t={paper([fresh])} />)).toMatch(
      /deepest fall n\/r below its best now n\/r tied up, average n\/r most tied up n\/r oldest open none open over 18 days none open/,
    );
  });

  it("draws every arm over the same days: a late one starts part way, and now sorts after its own close", () => {
    const late = { points: POINTS.slice(2) };
    expect(page.readings([{ points: POINTS }, late])).toEqual(["2026-12-10", "2026-12-11", "2026-12-14", "2026-12-15~"]);
    expect(page.readings([{ points: [pt("2026-12-15", 0, 1, 0, true), pt("2026-12-15", 0, 0, 0)] }])).toEqual([
      "2026-12-15",
      "2026-12-15~",
    ]);
    const out = html(<page.FallLine b={book({ points: POINTS.slice(2) })} axis={page.readings([{ points: POINTS }])} lowest={-34} />);
    expect(out).toContain('points="66.67,96.00 100.00,7.06"');
  });

  it("draws a stretch of one session as a dot, on the total's line and the fall's", () => {
    const one = [pt("2026-12-10", 0, -8, -8)];
    expect(html(<page.PathChart points={one} label="x" />)).toMatch(/class="lp-total" points="(50\.00,\S+) \1"/);
    expect(html(<page.FallLine b={book({ points: one })} axis={["2026-12-10"]} lowest={-8} />)).toContain(
      '<polyline points="50.00,96.00 50.00,96.00"',
    );
  });

  it("counts the closes with no price", () => {
    expect(words(<PaperView t={paper([TWIN, arm("session", 1, { unpriced: 2 })], { lead: null })} />)).toContain("2 sessions n/r");
  });
});

describe("live and its twin", () => {
  it("gives live's total less the twin's over the days both ran, and what is left out", () => {
    const said = words(<PaperView t={paper(ARMS)} />);
    expect(said).toContain("+$4.25 live's total less its twin's Both from Dec 10, the day live started.");
    expect(said).toContain("Left out: the twin's 1 sale before then (Dec 2, +$17.48).");
    expect(said).toMatch(/Total, sold and open \+\$39\.50 \+\$35\.25 Deepest fall -\$34\.00 -\$34\.00/);
  });

  it("names the twin's own first day when that is the later one, and a level total", () => {
    const pair = { ...PAIR, apart: 0, from: "2026-12-11", twin: side({ since: "2026-12-11" }) };
    expect(words(<PaperView t={paper(ARMS)} pair={live({ beside: pair })} />)).toContain(
      "$0.00 apart in total, live and its twin Both from Dec 11, the day its twin started.",
    );
  });

  it("says when there is nothing to compare, live never ran, or the read failed", () => {
    expect(words(<PaperView t={paper(ARMS)} pair={live({ beside: null })} />)).toContain("Nothing to compare yet");
    const card = (res: never, absent: boolean) => words(<page.PairCard res={res} absent={absent} live={false} />);
    expect(card({ ok: false, data: null, error: "no live ledger" } as never, true)).toContain("Nothing to compare yet");
    expect(card({ ok: false, data: null, error: "boom" } as never, false)).toContain("live could not be read");
  });

  it("warns when no arm takes live's sizes", () => {
    expect(words(<PaperView t={paper(ARMS)} pair={live({ beside: { ...PAIR, follows: false } })} />)).toContain("sizes differ");
  });
});

describe("the live view", () => {
  it("leads with the total and what made it, then the same walk", () => {
    const said = words(<LiveView t={live()} />);
    expect(said).toContain("+$39.50 total, sold and open 4 lots sold made +$60.00; 2 open lots take $20.50 off.");
    expect(said).toContain("4 sessions, first buy Dec 10, to Dec 15 at 2:40 PM");
    expect(words(<LiveView t={live({ book: book({ open: open({ open: 1, net: 3 }) }) })} />)).toContain("1 open lot adds $3.00.");
    expect(words(<LiveView t={live({ book: book({ open: NONE }) })} />)).toContain("no lot is open.");
  });

  it("reads the fall, the money against its ceiling, and says at its cap", () => {
    const said = words(<LiveView t={live()} />);
    expect(said).toContain("-$34.00 on the Dec 14 close $2.50 below its best now, open lots counted.");
    expect(said).toContain("$800.00 in 2 open lots now Of a $900 ceiling.");
    expect(said).toContain("at its cap");
    expect(said).toContain("Average at a close $512.40 Most at a close $1,204.60 Oldest open lot 23 days Open over 18 days 1 of 2");
    const flat = book({
      fall: { deepest: 0, session: null, now: false, below_now: 0 },
      open: NONE,
      room: { lots: 2, dollars: 900, open: 0 },
    });
    const calm = words(<LiveView t={live({ book: flat })} />);
    expect(calm).toContain("never below its best at a close At its best now");
    expect(calm).not.toContain("at its cap");
  });

  it("says live never ran, and why a read failed", () => {
    expect(words(<page.LadderLivePerformanceView res={undefined} absent onSince={() => undefined} />)).toContain(
      "Live has not run on this machine",
    );
    const res = { ok: false, data: null, error: "no paper ledger" };
    expect(words(<page.LadderLivePerformanceView res={res} absent={false} onSince={() => undefined} />)).toContain("no paper ledger");
  });
});
