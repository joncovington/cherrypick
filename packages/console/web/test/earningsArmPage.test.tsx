import { describe, expect, it } from "vitest";
import fs from "node:fs";
import path from "node:path";
import type { ReactElement } from "react";
import { renderToString } from "react-dom/server";
import { MemoryRouter } from "react-router-dom";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import type { EarningsArm, EarningsChange, EarningsChanges, EarningsReading, EarningsScreening, SessionDay } from "@console/shared";
import { armWeeks, askWords, eachWords, splitReadings, swingPlot, targetWords } from "../src/lib/earningsArm";
import {
  ArmBody,
  DaysCard,
  GapCard,
  HeldCard,
  KnownCard,
  RecordCard,
  SettingCard,
  ShareCard,
  SwingCard,
  TestsCard,
  WorstCard,
  restRows,
} from "../src/pages/Earnings/EarningsArmPage";
import { FrameChrome } from "../src/lightbox/ModuleFrame";

/** An earnings arm's page on the made-up states `pnpm state-preview` draws. */
const state = (name: string) =>
  (
    JSON.parse(fs.readFileSync(path.join(__dirname, "..", "..", "tools", "states", `${name}.json`), "utf-8")) as {
      api: Record<string, unknown>;
    }
  ).api;
const armOf = (name: string) => Object.entries(state(name)).find(([k]) => k.startsWith("/api/earnings/arm/"))![1] as EarningsArm;
const CON = armOf("earnings-arm");
const COPY = armOf("earnings-arm-copy");
const tests = state("earnings-arm")["/api/earnings/changes"] as EarningsChanges;
const judgedTests = state("earnings-changes-judged")["/api/earnings/changes"] as EarningsChanges;
const NEW = state("earnings-arm-new")["/api/earnings/changes"] as EarningsChanges;
const change = (x: EarningsChanges, arm: string) => x.changes.find((c) => c.arm === arm)!;
const PB = "exit:protect-breakeven:iron_condor";
const TODAY = "2027-01-21";
const nothing = () => {};

const html = (el: ReactElement) =>
  renderToString(
    <QueryClientProvider client={new QueryClient()}>
      <MemoryRouter>{el}</MemoryRouter>
    </QueryClientProvider>,
  ).replace(/<!--\s*-->/g, "");
const text = (s: string) =>
  s
    .replace(/<[^>]+>/g, " ")
    .replace(/&#x27;/g, "'")
    .replace(/&amp;/g, "&")
    .replace(/\s+/g, " ");
const body = (x: EarningsArm, over: { tests?: EarningsChanges | undefined; testsFailed?: boolean } = {}) =>
  html(<ArmBody x={x} tests={tests} testsFailed={false} scan={undefined} marks={[]} today={TODAY} onFlagged={nothing} {...over} />);
const questions = (s: string) => [...s.matchAll(/<h3[^>]*>(.*?)<\/h3>/g)].map((m) => text(m[1]!).trim());

describe("which cards an arm gets", () => {
  it("a strategy: its record, edge or luck, how it went, what was known, now, the rest", () => {
    expect(questions(body(CON))).toEqual([
      "How is it doing?",
      "Edge or luck?",
      "When did it make its money, and could it have kept more?",
      "Does anything known before the trade sort the winners?",
      "What is it doing now?",
      "Where is the rest?",
    ]);
  });

  it("a retired one is in the past, with nothing now unless it still holds something", () => {
    const old = { ...CON, retired: true, held: { trades: [], net: null, oldestMark: null } };
    const drawn = body(old);
    expect(questions(drawn)[0]).toBe("How did it do?");
    expect(questions(drawn)).not.toContain("What is it doing now?");
    expect(text(drawn)).not.toContain("Screening");
    expect(questions(body({ ...old, held: CON.held }))).toContain("What is it doing now?");
  });

  it("a set-apart one leads with the comparison, and shows no share or record as if it were a strategy", () => {
    const q = questions(body(COPY));
    expect(q).toEqual(["Is the change helping?", "What is it testing, and what does it hold?", "Where is the rest?"]);
  });

  it("an ended trial keeps its record alone", () => {
    const trial = { ...CON, arm: "advised:trial-1:iron_condor", group: "advised" as const, share: null, readings: [] };
    const s = body(trial);
    expect(questions(s)).toEqual(["How did it do?", "When did it make its money, and could it have kept more?", "Where is the rest?"]);
    // History counts the strategies alone, so nothing here sends a trial's reader there.
    expect(s).not.toContain("/earnings/history");
  });

  it("one with nothing closed says so, and what to do", () => {
    const none = { ...CON, record: null, share: null };
    expect(text(body(none))).toContain("Its record starts with its first closed trade.");
    expect(text(body({ ...none, retired: true }))).toContain("Pick all history above");
    expect(questions(body(none))).toContain("What is it doing now?");
  });

  it("a set-apart arm waits for its test, says when that cannot be read, and an unknown name is no arm", () => {
    const waiting = { ...COPY, known: false, held: { trades: [], net: null, oldestMark: null } };
    expect(text(body(waiting, { tests: undefined }))).not.toContain("no arm called");
    expect(text(body(waiting, { tests: undefined, testsFailed: true }))).toContain("Its test could not be read");
    expect(text(body(waiting, { tests: { ...tests, changes: [], error: "not installed" } }))).toContain("not installed");
    expect(text(body({ ...waiting, arm: "exit:nope:iron_condor" }))).toContain("Earnings has no arm called exit:nope:iron_condor");
    expect(text(body({ ...CON, known: false, record: null, arm: "strat_test:nope" }))).toContain("no arm called strat_test:nope");
  });
});

describe("a set-apart arm with closed trades", () => {
  it("is never drawn as a strategy while its comparison is out", () => {
    expect(COPY.record).not.toBeNull();
    expect(questions(body(COPY, { tests: undefined }))).toEqual([]);
    for (const s of [
      body(COPY, { tests: undefined, testsFailed: true }),
      body(COPY, { tests: { ...tests, changes: [], error: "not installed" } }),
    ]) {
      expect(questions(s)).toEqual(["Is the change helping?", "What does it hold?", "Where is the rest?"]);
      expect(text(s)).toContain("Its test could not be read");
      expect(text(s)).not.toContain("0 running");
    }
  });
});

describe("the record and the share", () => {
  it("shows the money as rows that add up", () => {
    const s = text(html(<RecordCard x={CON} />));
    const m = CON.record!.money;
    expect(m.gross - m.fees - m.settlement! - m.slippage!).toBeCloseTo(m.net, 6);
    for (const w of ["+$2,709.00", "-$491.52", "-$5.00", "-$1,107.95", "+$1,104.53", "83%", "since Oct 5", "every trade, flagged too"])
      expect(s).toContain(w);
    expect(text(html(<RecordCard x={{ ...CON, since: null }} />))).toContain("all history");
  });

  it("colors the range by its side and says what crossing zero means", () => {
    const s = html(<ShareCard x={CON} onFlagged={nothing} />);
    expect(s).toContain("ek-range is-unclear");
    expect(text(s)).toContain("crosses zero, so it can't be told yet");
    expect(text(s)).toContain("Net, flagged trades left out");
    const up = html(<ShareCard x={{ ...CON, share: { ...CON.share!, range: [0.2, 5] } }} onFlagged={nothing} />);
    expect(up).toContain("ek-range is-up");
    expect(text(up)).toContain("whole range above zero");
    expect(text(html(<ShareCard x={{ ...CON, flagged: { ...CON.flagged, counted: true } }} onFlagged={nothing} />))).toContain(
      "3 flagged counted",
    );
  });

  it("says why there is no share", () => {
    const none = { ...CON, share: null };
    expect(text(html(<ShareCard x={none} onFlagged={nothing} />))).toContain("Every closed trade is flagged and left out");
    expect(text(html(<ShareCard x={{ ...none, error: "not installed" }} onFlagged={nothing} />))).toContain("not installed");
    const one = { ...CON, share: { ...CON.share!, reports: 1, range: null } };
    expect(text(html(<ShareCard x={one} onFlagged={nothing} />))).toContain("needs 2 reports");
  });

  it("lists the worst with the best each reached: never up, or never recorded", () => {
    const s = text(html(<WorstCard x={CON} />));
    expect(s).toContain(`worst 7 of ${CON.worst.lost} that lost`);
    expect(s).toContain("never up");
    const t = CON.worst.trades[0]!;
    const of = (best: number | null) => text(html(<WorstCard x={{ ...CON, worst: { trades: [{ ...t, best }], lost: 1 } }} />));
    expect(of(null)).toContain("n/r");
    expect(of(null)).not.toContain("never up");
    expect(of(0)).toContain("never up");
    expect(of(12.4)).toContain("+$12");
    expect(html(<WorstCard x={CON} />)).toContain("sort=worst");
    expect(text(html(<WorstCard x={{ ...CON, worst: { trades: [], lost: 0 } }} />))).toContain("Every losing trade is flagged");
    const won = { ...CON, worst: { trades: [], lost: 0 }, swings: { ...CON.swings, trades: [] } };
    expect(text(html(<WorstCard x={won} />))).toContain("No losing trade");
    expect(text(html(<WorstCard x={{ ...CON, error: "not installed" }} />))).toContain("flags not read");
  });
});

describe("the calendar", () => {
  const net = (date: string, n = 1) => ({ date, net: n });
  it("keeps a week with no close between two that have one, and only the newest ten", () => {
    const { weeks, more } = armWeeks([net("2026-11-03"), net("2026-11-18", 4), net("2026-11-20", 5)], [], "2026-11-20");
    expect(weeks.map((w) => [w.monday, w.net])).toEqual([
      ["2026-11-02", 1],
      ["2026-11-09", null],
      ["2026-11-16", 9],
    ]);
    expect(more).toBe(false);
    const long = armWeeks([net("2026-10-06"), net("2027-01-20")], [], "2027-01-21");
    expect(long.weeks).toHaveLength(10);
    expect(long.weeks.at(-1)!.monday).toBe("2027-01-18");
    expect(long.more).toBe(true);
    expect(armWeeks([], [], TODAY)).toEqual({ weeks: [], more: false });
  });

  it("runs to today for a trading arm and stops at the last close of one that ended", () => {
    const marks: SessionDay[] = [
      { date: "2026-11-26", holiday: true },
      { date: "2026-11-27", early_close: true },
    ];
    const s = (x: EarningsArm, today: string) => html(<DaysCard x={x} marks={marks} today={today} />);
    expect(text(s(CON, "2027-02-04"))).toContain("Feb 1");
    expect(text(s({ ...CON, retired: true }, "2027-02-04"))).not.toContain("Feb 1");
    const on = s(CON, TODAY);
    expect(on).toContain("market closed");
    expect(on).toMatch(/<button[^>]*title="[^"]*Nov 16[^"]*"/);
    expect(on).not.toContain("condor,");
    expect(on).not.toMatch(/title="[^"]*condors/);
    expect(s({ ...CON, group: "advised" }, TODAY)).not.toMatch(/<button[^>]*ss-day/);
  });
});

describe("how far each trade went", () => {
  it("places a trade never down at the right and never up at the foot", () => {
    const t = CON.swings.trades.find((v) => v.best !== null)!;
    const { dots, fall, rise } = swingPlot([
      { ...t, best: 100, worst: 3 },
      { ...t, best: -4, worst: -200 },
      { ...t, best: null, worst: null },
    ]);
    expect([fall, rise]).toEqual([200, 100]);
    expect(dots.map((d) => [d.x, d.y])).toEqual([
      [100, 100],
      [0, 0],
    ]);
  });

  it("counts, and says how many had no price", () => {
    const s = html(<SwingCard x={CON} />);
    const w = CON.swings;
    expect(text(s)).toContain(`${w.lostUpFirst} of ${w.lost} losing trades had been up first`);
    expect(text(s)).toContain("2 of 96 not priced");
    expect(s.match(/<i class="is-(worthless|stopped)" style="left/g)).toHaveLength(94);
    const all = { ...CON, swings: { ...w, unpriced: 0, lost: 0, wonMiddleFall: 0 } };
    expect(text(html(<SwingCard x={all} />))).toContain("None lost money half the winners were never down");
    const none = { ...CON, swings: { ...w, trades: w.trades.slice(0, 2), unpriced: 2 } };
    expect(text(html(<SwingCard x={none} />))).toContain("No trade has a price on the way");
  });
});

describe("what was known", () => {
  it("names each reading, marks it a clue, and lists the ones still short", () => {
    const s = text(html(<KnownCard x={CON} />));
    for (const w of ["a clue, not a test", "about 31 trades in each", "a little dearer", "much dearer", "flagged left out"])
      expect(s).toContain(w);
    expect(s).toContain("Too few trades yet: past reports inside the expected move.");
    expect(s.indexOf("a little dearer")).toBeLessThan(s.indexOf("much dearer"));
    expect(text(html(<KnownCard x={{ ...CON, readings: [] }} />))).toContain("Too few trades to split in three");
    expect(text(html(<KnownCard x={{ ...CON, readings: [], error: "not installed" }} />))).toContain("not installed");
  });

  it("scales every bar together, and says how many trades each third holds", () => {
    const r = (shares: Array<number | null>, n: number): EarningsReading => ({
      key: "winrate",
      trades: n * 3,
      thirds: shares.map((share) => ({ lo: 0, hi: 1, trades: n, net: 0, share })),
    });
    expect(splitReadings([r([1, -8, null], 2), r([3, 4, 5], 2)]).axis).toBe(8);
    const short = { ...r([], 1), key: "iv_rv_ratio" as const };
    const split = splitReadings([short, r([1, 1, 1], 2)]);
    expect([split.drawn.map((v) => v.key), split.waiting.map((v) => v.key)]).toEqual([["winrate"], ["iv_rv_ratio"]]);
    expect(eachWords([r([1, 1, 1], 31), r([1, 1, 1], 32)])).toBe("about 32 trades in each");
    expect(eachWords([r([1, 1, 1], 24), r([1, 1, 1], 33)])).toBe("24 to 33 trades in each");
  });
});

describe("now", () => {
  it("shows each held trade, and why one that should close has not", () => {
    const s = text(html(<HeldCard x={CON} today={TODAY} />));
    for (const w of ["+$112.58", "2 trades open", "session 1 of 3 , since Jan 20", "Target reached, quotes too wide", "priced 10:42 AM"])
      expect(s.replace("3, since", "3 , since")).toContain(w);
    expect(text(html(<HeldCard x={{ ...CON, held: { ...CON.held, net: null } }} today={TODAY} />))).toContain("n/r net at the last price");
  });

  it("lists the tests against this strategy alone", () => {
    const s = text(html(<TestsCard x={CON} tests={tests} failed={false} />));
    expect(s).toContain("2 tests");
    expect(s).toContain("6 of 70");
    expect(s).not.toContain("iron fly");
    expect(text(html(<TestsCard x={CON} tests={undefined} failed />))).toContain("the tests could not be read");
    expect(text(html(<TestsCard x={{ ...CON, strategy: "iron_fly2" }} tests={tests} failed={false} />))).toContain(
      "Nothing is being tested",
    );
  });
});

describe("a set-apart arm", () => {
  const gap = (c: EarningsChange) => text(html(<GapCard c={c} needed={70} />));
  it("says how far apart the two are, and gives no verdict before its count", () => {
    const s = gap(change(tests, PB));
    for (const w of [
      "-$211.00 worse so far",
      "its rule changed 2 of 6 trades",
      "too early to judge",
      "Reports before it is judged 6 of 70",
    ])
      expect(s).toContain(w);
    expect(s).not.toContain("passed");
    const c = change(tests, PB);
    expect(c.nets!.original + c.difference!).toBeCloseTo(c.nets!.copy, 6);
    expect(gap(change(judgedTests, PB))).toContain("passed");
    expect(gap(change(judgedTests, PB))).not.toContain("so far");
  });

  it("starts with none closed and 0 of 70", () => {
    const s = gap(change(NEW, PB));
    expect(s).toContain("None closed yet");
    expect(s).toContain("0 of 70");
    expect(s).not.toContain("$0.00");
  });

  it("asks its question and marks the rule that differs", () => {
    const s = html(<SettingCard c={change(tests, PB)} />);
    expect(text(s)).toContain("Is it better to close a trade that was up and has come back to breakeven?");
    expect(text(s)).toContain("1 rule differs");
    expect(s.match(/<strong>/g)).toHaveLength(1);
    expect(askWords(change(tests, "exit:hold-3:expected_move_butterfly"))).toBe("Is it better to close once 3 sessions have passed?");
    expect(askWords(change(tests, "filtered:iron_fly"))).not.toContain("cheap");
    expect(askWords(change(tests, "filtered:iron_condor"))).toContain("cheap");
  });
});

describe("the rest", () => {
  it("links each tab with this arm picked where the tab can", () => {
    const scan = { scan: { state: "done" }, counts: { passes: 3 } } as unknown as EarningsScreening;
    const rows = restRows(CON, tests, scan);
    expect(rows.map((r) => r[1])).toEqual(["Closed trades", "Costs", "Decisions", "Report", "Screening", "Help"]);
    expect(rows.map((r) => r[0])).toContain("/earnings/costs?on=iron_condor");
    expect(rows[4]![3]).toBe("3");
    const late = restRows(CON, tests, { ...scan, scan: { state: "late" } } as unknown as EarningsScreening);
    expect(late[4]![3]).not.toBe("3");
  });

  it("sends a set-apart arm's reader to the arm it copies", () => {
    const rows = restRows(COPY, tests, undefined);
    expect(rows.map((r) => r[0])).toEqual([
      `/earnings/changes?change=${encodeURIComponent(PB)}`,
      "/earnings/decisions",
      "/earnings/arm/strat_test%3Airon_condor",
      "/earnings/changes",
    ]);
  });

  it("counts every losing trade, flagged too, as the swings do", () => {
    const lost = CON.swings.trades.filter((t) => t.net < 0).length;
    expect(lost).toBeGreaterThan(CON.worst.lost);
    expect(restRows(CON, tests, undefined).find((r) => r[1] === "Report")![3]).toBe(String(lost));
  });

  it("reads the target from the settings, and nothing where they give none", () => {
    const none = { targetPct: null, stopPct: null, widthPct: null, sessions: null, firstMorning: false };
    expect(targetWords({ ...none, targetPct: 50 })).toEqual({ figure: "50%", words: "of the credit is its target" });
    expect(targetWords({ ...none, widthPct: 50 })!.words).toContain("width");
    expect(targetWords(none)).toBeNull();
  });
});

describe("the page's title", () => {
  it("names the arm under its tab, which it links back to", () => {
    const s = html(
      <FrameChrome module="earnings" slideLabel="performance" leaf={{ name: "Iron condor", back: "/earnings/performance" }} />,
    );
    expect(text(s)).toContain("Earnings / performance / Iron condor");
    expect(s).toContain('href="/earnings/performance"');
    expect(text(html(<FrameChrome module="earnings" slideLabel="performance" />)).trim()).toBe("Earnings / performance");
  });
});
