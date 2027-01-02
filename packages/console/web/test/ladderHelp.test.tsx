import { describe, it, expect, vi } from "vitest";
import { renderToString } from "react-dom/server";
import { MemoryRouter } from "react-router-dom";
import type { BridgedResult, LadderGuide, LadderGuideLive, LadderGuidePaper, StudiesBoard } from "@console/shared";

vi.mock("../src/lib/prefs", () => ({
  useBoolPref: () => false,
  usePrefsSync: () => undefined,
  usePrefsVersion: () => 0,
  writePref: async () => undefined,
  getPref: () => undefined,
}));

let guideRead: { data?: unknown; isError?: boolean; error?: unknown };
let studiesRead: { data?: unknown; isError?: boolean; error?: unknown };
vi.mock("../src/lib/api", async (orig) => ({
  ...(await orig<typeof import("../src/lib/api")>()),
  useLadderGuide: () => guideRead,
}));
vi.mock("../src/pages/Backtest/studyIndex", async (orig) => ({
  ...(await orig<typeof import("../src/pages/Backtest/studyIndex")>()),
  useStudies: () => studiesRead,
}));

const page = await import("../src/pages/Ladder/LadderHelp");
const said = await import("../src/pages/Ladder/ladderHelpWords");
const { REASONS } = await import("../src/pages/Ladder/ladderDecisionWords");
const { LADDER_SLIDES } = await import("../src/lightbox/navGroups");

/** The help tab: every setting and figure here is invented. */
const html = (el: React.ReactElement) => renderToString(<MemoryRouter>{el}</MemoryRouter>).replace(/<!--\s*-->/g, "");
const words = (el: React.ReactElement) =>
  html(el)
    .replace(/<[^>]+>/g, " ")
    .replace(/&#x27;/g, "'")
    .replace(/\s+/g, " ")
    .replace(/ ([,.;])/g, "$1")
    .trim();

const paper = (over: Partial<LadderGuidePaper> = {}): LadderGuidePaper => ({
  arms: [
    { arm: "chain", entry: "chain", target: "fixed", follows: false },
    { arm: "session", entry: "session", target: "fixed", follows: false },
    { arm: "live-shadow", entry: "session", target: "fixed", follows: true },
  ],
  buys: [
    { entry: "chain", drop: 0.085 },
    { entry: "session", drop: 0.06 },
  ],
  drop: 0.06,
  gain: 0.03,
  funds: [
    { symbol: "SEMX", lot_dollars: 910, max_open_lots: 5 },
    { symbol: "TRIQ", lot_dollars: 910, max_open_lots: 5 },
  ],
  max_open_lots_total: 9,
  hours: { start: "08:20", end: "19:45" },
  ...over,
});
const live = (over: Partial<LadderGuideLive> = {}): LadderGuideLive => ({
  arm: "session",
  funds: ["SEMX"],
  lot_dollars: 215,
  sizes: { SEMX: 215 },
  off: [],
  min_shares: 4,
  lots: 3,
  max_open_dollars: 645,
  loss_dollars: 225.75,
  loss_frac: 0.35,
  hours: { start: "08:20", end: "19:45" },
  dry_run: true,
  halt_cancels: true,
  ...over,
});
const week: LadderGuide["example"] = {
  drop: 0.07,
  gain: 0.04,
  lot_dollars: 1000,
  days: [
    { day: "Mon", steps: [18.6, 17.29] },
    { day: "Tue", steps: [17.67, 16.43] },
  ],
  path: [
    [0, 20],
    [0.95, 18],
    [1.5, 19.5],
    [1.95, 17],
  ],
  bid: 17,
  lots: [
    {
      name: "A",
      shares: 53,
      buy: 18.6,
      bought_at: 0.67,
      sell: 19.35,
      sold_at: 1.44,
      entry_value: -985.8,
      exit_value: 1025.55,
      gross_pnl: 39.75,
      fees: 0.11,
      settlement: 0,
      slippage: 0,
      net_pnl: 39.64,
    },
    {
      name: "B",
      shares: 56,
      buy: 17.67,
      bought_at: 1.83,
      sell: null,
      sold_at: null,
      entry_value: -989.52,
      exit_value: 952,
      gross_pnl: -37.52,
      fees: 0.13,
      settlement: 0,
      slippage: 0,
      net_pnl: -37.65,
    },
  ],
  sold_net: 39.64,
  open_fees: 0.13,
  total: 1.99,
};
const guide = (over: Partial<LadderGuide> = {}): LadderGuide => ({
  ok: true,
  paper: paper(),
  paper_problem: null,
  live: live(),
  live_problem: null,
  rule: { hold_days: 31, breakeven_days: 119, floor: 0.94, old_days: 17, fresh_minutes: 14 },
  example: week,
  ...over,
});
const study = (item: number, status: string, outcome: string | null = null) => ({
  study: `item${String(item)}`,
  status,
  outcome,
  provisional: false,
});
const ASIS = [
  study(26, "failed"),
  study(27, "passed"),
  study(95, "failed"),
  study(96, "passed", "provisional pass (no split)"),
  study(129, "failed"),
  study(135, "failed"),
];
const board = (rows: ReturnType<typeof study>[]) =>
  ({ ok: true, data: { rows, unregistered: [] }, error: null }) as unknown as BridgedResult<StudiesBoard>;

describe("the tests of the rule", () => {
  it("never counts a pass on one change to the rule as an edge", () => {
    const rows = said.testRows(said.TESTS, ASIS);
    expect(said.testsLead(rows)).toMatchObject({ value: "No edge shown", unit: "" });
    expect(rows.map((r) => r.word)).toEqual(["failed", "passed", "failed", "provisional pass", "failed", "failed"]);
  });

  it("takes every verdict from the register, and a pass of the rule itself changes the lead", () => {
    const rows = said.testRows(said.TESTS, [study(26, "passed"), study(95, "failed")]);
    expect(said.testsLead(rows)).toMatchObject({ value: "1", unit: "of 2 passed" });
    const provisional = said.testRows(said.TESTS, [study(26, "passed", "provisional pass"), study(95, "failed")]);
    expect(said.testsLead(provisional).value).toBe("No edge shown");
  });

  it("does not count a pass on one fund with added checks as the rule's", () => {
    const rows = said.testRows(said.TESTS, [study(26, "failed"), study(135, "passed")]);
    expect(said.testsLead(rows).value).toBe("No edge shown");
  });

  it("claims nothing where no test of the rule is saved, or none has finished", () => {
    expect(said.testsLead([]).value).toBe("No study here");
    expect(said.testsLead(said.testRows(said.TESTS, [study(27, "failed")])).value).toBe("No study here");
    expect(said.testsLead(said.testRows(said.TESTS, [study(26, "declared"), study(95, "no_verdict")])).value).toBe("Not judged");
    expect(said.testRows(said.OTHERS, [study(120, "declared"), study(28, "no_verdict")]).map((r) => r.word)).toEqual([
      "no verdict",
      "still open",
    ]);
  });

  it("lists the verdicts in the order they were run, a later failure after the pass it retests", () => {
    const out = words(<page.TestsCard board={board([...ASIS, study(28, "no_verdict")])} failed={null} />);
    expect(out).toContain("No edge shown no test shows the rule makes money");
    expect(out.indexOf("Real stock quotes failed")).toBeGreaterThan(out.indexOf("A falling target for long holds passed"));
    expect(out).toContain("Other ladder studies 1");
    // A pass on one change is a plain chip: only a failure carries a color.
    expect(html(<page.TestsCard board={board(ASIS)} failed={null} />)).not.toContain("chip-ok");
  });

  it("says nothing of the tests when they could not be read", () => {
    const out = words(<page.TestsCard board={{ ok: false, data: null, error: "the register is locked" }} failed={null} />);
    expect(out).toContain("studies not read");
    expect(out).toContain("the register is locked");
    expect(out).not.toContain("No edge shown");
    expect(words(<page.TestsCard board={undefined} failed="no answer" />)).toContain("no answer");
  });
});

describe("what the rule does", () => {
  it("reads every step and gain from the settings, and days and floor from the rule", () => {
    const out = words(<page.WhatCard g={guide()} />);
    expect(out).toContain("It buys a lot 6% under a close and sells that lot alone at 3% over its cost.");
    expect(out).toContain("Every session 6% steps under yesterday's close 2 The arms Live's paper twin; Every session");
    expect(out).toContain("From the last lot 8.5% under the last lot bought 1 The arm From the last lot");
    expect(out.indexOf("6% steps")).toBeLessThan(out.indexOf("8.5% under"));
    expect(out).toContain("Cost plus 3% to day 31, breakeven to day 119, then 94% of cost");
  });

  it("says each arm has its own where they differ, and n/r where the settings did not read", () => {
    expect(words(<page.WhatCard g={guide({ paper: paper({ drop: null }) })} />)).toContain("a lot its arm's own step under a close");
    const out = words(<page.WhatCard g={guide({ paper: null, paper_problem: "the file is torn" })} />);
    expect(out).toContain("paper settings not read");
    expect(out).toContain("the file is torn");
    expect(out).toContain("It buys a lot n/r under a close");
    expect(out).not.toContain("Buy rule");
  });
});

describe("the made-up week", () => {
  it("shows the module's money, each cost on its own line, and the total beside what the sold list says", () => {
    const out = words(<page.WeekCard x={week} />);
    expect(out).toContain("+$1.99 total, sold and open the sold list alone reads +$39.64");
    expect(out).toContain("made-up prices");
    expect(out).toContain(
      "Entry, 53 shares at $18.60 -$985.80 Exit, sold at $19.35 +$1,025.55 Gross +$39.75 Fees -$0.11 Settlement fees $0.00 Slippage $0.00 Net, lot A +$39.64",
    );
    expect(out).toContain(
      "Lot A, sold, net +$39.64 Lot B, open, at the bid, gross -$37.52 Estimated fees on the open lots -$0.13 Total, sold and open +$1.99",
    );
  });

  it("draws the fills where the module put them, says them to a screen reader, and nothing pulses", () => {
    const out = html(<page.WeekChart x={week} />);
    expect(out).toContain("Lot A is bought Mon at 18.60 and sold Tue at 19.35. Lot B is bought Tue at 17.67 and is still open.");
    expect(out).toContain('class="is-buy" style="left:33.50%;');
    expect(out).toContain('class="is-sold" style="left:72.00%;');
    expect(out).not.toMatch(/ring|pulse/);
  });
});

describe("the day", () => {
  it("runs in order, with the close step only while an arm uses it", () => {
    const rows = (g: LadderGuide) => said.clockRows(g).map((r) => `${String(r.at)} ${r.does}`);
    expect(rows(guide())).toEqual([
      "8:20 AM Loop starts. Quotes can start later.",
      "9:30 to 4:00 Regular market hours",
      "7:45 PM Loop stops. Live cancels waiting buys.",
      "Overnight Nothing fills",
      "Half days No new lot. Held lots can sell.",
    ]);
    const withClose = guide({ paper: paper({ buys: [{ entry: "close_reset", drop: 0.06 }] }) });
    expect(rows(withClose)[2]).toBe("4:00 PM “Every close” moves its steps, at 1:00 PM on a half day");
  });

  it("gives live's start its own row where the two differ, and keeps a time that did not read off the top", () => {
    const later = guide({ live: live({ hours: { start: "09:35", end: "19:45" } }) });
    expect(
      said
        .clockRows(later)
        .slice(0, 2)
        .map((r) => `${String(r.at)} ${r.does}`),
    ).toEqual(["8:20 AM Paper starts. Quotes can start later.", "9:35 AM Live can buy from here."]);
    expect(
      said
        .clockRows(guide({ paper: null }))
        .map((r) => r.at)
        .slice(0, 2),
    ).toEqual(["8:20 AM", null]);
  });

  it("keeps one row for the start and the stop when live's settings did not read", () => {
    const rows = said.clockRows(guide({ live: null })).filter((r) => r.set);
    expect(rows.map((r) => `${String(r.at)} ${r.does}`)).toEqual(["8:20 AM Loop starts. Quotes can start later.", "7:45 PM Loop stops."]);
  });

  it("gives live's stop its own row where the two differ, the earlier first", () => {
    const at = (end: string) =>
      said
        .clockRows(guide({ live: live({ hours: { start: "08:20", end } }) }))
        .slice(2, 4)
        .map((r) => `${String(r.at)} ${r.does}`);
    expect(at("12:30")).toEqual(["12:30 PM Live cancels waiting buys.", "7:45 PM Paper stops."]);
    expect(at("20:00")).toEqual(["7:45 PM Paper stops.", "8:00 PM Live cancels waiting buys."]);
  });
});

describe("what can stop a live buy", () => {
  it("covers every reason the live loop can give for not buying", () => {
    const covered = new Set(said.stops(live(), 14).flatMap((s) => s.codes));
    // Paper's own cap, the arm and the limits (the other list), and what is not a refusal.
    const elsewhere = ["arm_cap_full", "unarmed", "not_armed", "limits_invalid", "resting", "no_check", "not_recorded"];
    expect(Object.keys(REASONS).filter((c) => !covered.has(c) && !elsewhere.includes(c))).toEqual([]);
    expect([...covered].filter((c) => !(c in REASONS))).toEqual([]);
  });

  it("shows live's own limits", () => {
    const out = words(<page.StopsCard g={guide()} />);
    expect(out).toContain("Outside the hours 8:20 AM to 7:45 PM");
    expect(out).toContain("Lot cap reached 3 open");
    expect(out).toContain("Dollar ceiling $645");
    expect(out).toContain("Loss on open lots $225.75, 35% of the ceiling");
    expect(out).toContain("No fresh quote 14 minutes");
    expect(out).toContain("Lot too small under 4 shares");
    expect(out).toContain("A stop on buying cancels no sell.");
  });

  it("says what a halt does to a waiting buy from the setting, never a guess", () => {
    const halt = (l: LadderGuideLive | null) => said.stops(l, 14)[0]!.means;
    expect(halt(live())).toContain("A waiting buy is cancelled.");
    expect(halt(live({ halt_cancels: false }))).toContain("left as it is");
    expect(halt(null)).toContain("did not read");
  });

  it("says disarming cancels a waiting buy that can still fill first, and never that a bad halt setting needs a halt", () => {
    const out = words(<page.StopsCard g={guide()} />);
    expect(out).toContain("Disarming stops new buys at once. The loop then cancels waiting buys, and one can still fill first.");
    expect(out).toContain("a buy that fills first gets no sell");
    expect(out).toContain("Buying again needs a new YES.");
    expect(out).toContain("No new buy, halt or not");
    expect(out).toContain("No order is sent, sells included, until that is settled. It can need a person.");
  });

  it("reads n/r for each limit when live's settings do not read", () => {
    const out = words(<page.StopsCard g={guide({ live: null, live_problem: "live.symbols is empty" })} />);
    expect(out).toContain("live settings not read");
    expect(out).toContain("live.symbols is empty");
    for (const what of ["Outside the hours", "Lot cap reached", "Dollar ceiling", "Loss on open lots", "Lot too small"])
      expect(out).toContain(`${what} n/r`);
  });
});

describe("paper and live, side by side", () => {
  it("sets each side's own settings apart", () => {
    const out = words(<page.BesideCard g={guide()} />);
    expect(out).toContain("Arms 3, never added together One: Every session");
    expect(out).toContain("Funds SEMX, TRIQ SEMX only");
    expect(out).toContain("Lot size $910 $215");
    expect(out).toContain("Open lots 5 per fund, 9 in all 3 in all");
    expect(out).toContain("Dollar ceiling None $645");
    expect(out).toContain("Sends no order on, so no order is sent");
  });

  it("names each live fund's own lot size where they differ", () => {
    const own = live({ funds: ["SEMX", "TRIQ"], sizes: { SEMX: 215, TRIQ: 90 } });
    expect(words(<page.BesideCard g={guide({ live: own })} />)).toContain("Lot size $910 SEMX $215, TRIQ $90");
  });

  it("names each fund where their sizes differ, and says orders are real when dry run is off", () => {
    const funds = [
      { symbol: "SEMX", lot_dollars: 910, max_open_lots: 5 },
      { symbol: "TRIQ", lot_dollars: null, max_open_lots: 5 },
    ];
    const out = words(<page.BesideCard g={guide({ paper: paper({ funds }), live: live({ dry_run: false }) })} />);
    expect(out).toContain("Lot size SEMX $910, TRIQ set per arm $215");
    expect(out).toContain("off, so orders are real");
  });

  it("never says whether orders are real when live's settings do not read", () => {
    const out = words(<page.BesideCard g={guide({ live: null, live_problem: "x" })} />);
    expect(out).toContain("Dry run Sends no order n/r");
  });
});

describe("the page", () => {
  it("links every other tab with its question", () => {
    expect(said.TABS.map((t) => t.id)).toEqual(LADDER_SLIDES.map((s) => s.id).filter((id) => id !== "guide"));
    const out = html(<page.TabsCard />);
    for (const t of said.TABS) expect(out).toContain(`href="/ladder/${t.id}"`);
  });

  it("keeps the rest of the page when the settings do not read, and says so when nothing answered", () => {
    studiesRead = { data: board(ASIS) };
    guideRead = { data: { ok: true, data: guide({ paper: null, live: null, paper_problem: "torn", live_problem: "torn" }), error: null } };
    const out = words(<page.LadderHelp />);
    for (const q of ["Does the rule make money?", "What happens in a falling week?", "When does it act?", "What can stop a live buy?"])
      expect(out).toContain(q);
    expect(out).toContain("Open more than 17 days");
    guideRead = { data: { ok: false, data: null, error: "not installed" } };
    expect(words(<page.LadderHelp />)).toContain("not installed");
    guideRead = { isError: true, error: new Error("refused") };
    expect(words(<page.LadderHelp />)).toContain("refused");
    guideRead = {};
    expect(words(<page.LadderHelp />)).toContain("No edge shown");
  });

  it("writes rates with per, never a", () => {
    studiesRead = { data: board(ASIS) };
    guideRead = { data: { ok: true, data: guide(), error: null } };
    // An arm's own name is its name.
    const out = words(<page.LadderHelp />).replace(/One lot a session/g, "");
    expect(out).not.toMatch(/\b(once|one \w+|buys?|lots?|quotes?) a (session|day|minute|share)\b/i);
  });
});

describe("an arm with funds or percentages of its own", () => {
  it("is named with them under its buy rule", () => {
    const base = paper();
    const own = { symbols: ["TRIQ"], levels: { TRIQ: { drop: 0.04, gain: 0.02 } } };
    const g = paper({ arms: base.arms.map((a) => (a.arm === "chain" ? { ...a, ...own } : a)) });
    expect(said.buyRows(g).find((r) => r.entry === "chain")!.arms).toEqual(["From the last lot (TRIQ only; TRIQ: 4% under, 2% over cost)"]);
    expect(said.buyRows(base).find((r) => r.entry === "chain")!.arms).toEqual(["From the last lot"]);
  });
});
