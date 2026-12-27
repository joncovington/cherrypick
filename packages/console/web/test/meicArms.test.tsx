import { describe, expect, it } from "vitest";
import { renderToString } from "react-dom/server";
import { MemoryRouter } from "react-router-dom";
import type { ModulePerformanceGroup } from "@console/shared";
import { armParamTarget } from "../src/components/armpage/ModuleArmPage";
import type { ArmRailEntry } from "../src/components/Attempts";
import { armNetAndSessions } from "../src/components/performance/ArmStrip";
import {
  armLines,
  armRecord,
  armRefusals,
  boardSum,
  dayReasons,
  labelAtTop,
  mainReason,
  marketDaysTo,
  oneReason,
  payoffWindow,
  sessionNet,
  type ArmPerf,
  type ArmSession,
  meicArmHref,
} from "../src/lib/meicArms";
import { ArmsTable, BookCard, ChecksCard, Strip, boardOrder, lineColours, noEntryWords, perfStatus } from "../src/pages/Meic/MeicArms";
import type { ForestArm, MeicForest } from "../src/pages/Meic/MeicForestCard";
import { More } from "../src/pages/Meic/SummarySlide";

/** MEIC's arms tab: every arm's book, a line for each arm, and why its checks were refused. */

const session = (arm: string, net: number | null, o: Partial<ArmSession> = {}): ArmSession => ({
  arm,
  entered: 3,
  expired: 3,
  settled: 0,
  stopped: 0,
  early: 0,
  open: 0,
  booked: 3,
  realisedNet: net,
  ...o,
});

const rail = (arm: string, attempts: number, fills: number, refusals: Record<string, number>, details = refusals): ArmRailEntry => ({
  arm,
  attempts,
  fills,
  sessionsSeen: 1,
  sessionsWithFills: fills > 0 ? 1 : 0,
  resolvedToday: null,
  doubleStoppedToday: null,
  refusals,
  refusalDetails: details,
  lastRefusal: null,
  lastAttemptTs: null,
  lastFillTs: null,
});

const group = (tag: string, nets: Array<[string, number]>, more: object = {}): ModulePerformanceGroup =>
  ({
    tag,
    reading: { net_pnl: nets.reduce((n, [, v]) => n + v, 0), sessions: nets.length },
    sessionNets: nets,
    tradeNets: [],
    ...more,
  }) as unknown as ModulePerformanceGroup;

const ok = (...groups: ModulePerformanceGroup[]): ArmPerf => ({ status: "ok", groups, from: "2026-08-21" });
const LOADING: ArmPerf = { status: "loading" };

const html = (node: React.ReactNode, at = "/meic/arms") => renderToString(<MemoryRouter initialEntries={[at]}>{node}</MemoryRouter>);
const text = (s: string) =>
  s
    .replace(/<!-- -->/g, "")
    .replace(/<[^>]+>/g, " ")
    .replace(/\s+/g, " ")
    .trim();

const DAYS = ["2026-11-09", "2026-11-10", "2026-11-11"];

describe("the days a strip draws", () => {
  it("are the last market days up to the session, whatever an arm closed", () => {
    // Thanksgiving (the 26th) and two weekends are skipped.
    expect(marketDaysTo("2026-12-01", new Set(["2026-11-26"]), null, 5)).toEqual([
      "2026-11-24",
      "2026-11-25",
      "2026-11-27",
      "2026-11-30",
      "2026-12-01",
    ]);
    expect(marketDaysTo("2026-12-01", new Set(), null)).toHaveLength(10);
  });

  it("never reach back past the start of the evidence window", () => {
    expect(marketDaysTo("2026-08-25", new Set(), "2026-08-21")).toEqual(["2026-08-21", "2026-08-24", "2026-08-25"]);
  });

  it("are the same for every arm, with a gap where one closed nothing", () => {
    const perf = ok(group("a", [["2026-11-10", 40]]), group("b", [["2026-11-09", -5]]));
    const lines = armLines([session("a", 1), session("b", 1)], [], perf, DAYS, null);
    expect(lines.map((l) => l.strip.map((d) => d.net))).toEqual([
      ["nothing", 40, "nothing"],
      [-5, "nothing", "nothing"],
    ]);
  });
});

describe("an arm's record", () => {
  const nets: Array<[string, number]> = [
    ["2026-11-09", 100],
    ["2026-11-10", -40],
    ["2026-11-11", 30],
  ];

  it("divides its net by the sessions with a close", () => {
    expect(armRecord(group("a", nets), null)).toEqual({ net: 90, sessions: 3, perSession: 30 });
  });

  it("stops at the picked session", () => {
    expect(armRecord(group("a", nets), "2026-11-10")).toEqual({ net: 60, sessions: 2, perSession: 30 });
  });

  it("is none for an arm with no close in the window", () => {
    expect(armRecord(undefined, null)).toBeNull();
    expect(armRecord(group("a", []), null)).toBeNull();
    expect(armRecord(group("a", nets), "2026-11-01")).toBeNull();
  });

  it("is n/r from the first condor whose fees are not recorded, and whole before it", () => {
    const g = group("a", nets, { firstUnscored: { session: "2026-11-11", records: 1 } });
    expect(armRecord(g, null)).toMatchObject({ net: null, perSession: null });
    expect(armRecord(g, "2026-11-10")).toMatchObject({ net: 60 });
    expect(armLines([], [], ok(g), DAYS, null, ["a"])[0]!.strip.at(-1)!.net).toBe("n/r");
  });

  it("takes no later day for whole where more than one condor has no fees", () => {
    const strip = (records: number) =>
      armLines([], [], ok(group("a", nets, { firstUnscored: { session: "2026-11-10", records } })), DAYS, null, ["a"])[0]!.strip.map(
        (d) => d.net,
      );
    expect(strip(1)).toEqual([100, "n/r", 30]);
    expect(strip(2)).toEqual([100, "n/r", "n/r"]);
    // What the read gives an arm with every fee recorded.
    const whole = group("a", nets, { firstUnscored: { session: null, records: 0 } });
    expect(armRecord(whole, null)).toMatchObject({ net: 90 });
    expect(armLines([], [], ok(whole), DAYS, null, ["a"])[0]!.strip.map((d) => d.net)).toEqual([100, -40, 30]);
    const undated = group("a", nets, { firstUnscored: { session: null, records: 1 } });
    expect(armRecord(undated, "2026-11-09")).toMatchObject({ net: null });
  });

  it("falls back to the closes when the reading has no net or sessions", () => {
    expect(armNetAndSessions(group("a", nets, { reading: {} }))).toEqual({ net: null, sessions: 3 });
  });

  it("reads the board's state from the performance query, and the other mode's kept answer as loading", () => {
    const data = { ok: true, groups: [], era: { from: "2026-08-21" } } as never;
    expect(perfStatus({ data: undefined, isError: false })).toEqual({ status: "loading" });
    expect(perfStatus({ data: undefined, isError: true })).toEqual({ status: "failed" });
    expect(perfStatus({ data: { ok: false } as never, isError: false })).toEqual({ status: "failed" });
    expect(perfStatus({ data, isError: false })).toEqual({ status: "ok", groups: [], from: "2026-08-21" });
    expect(perfStatus({ data, isError: false, isPlaceholderData: true })).toEqual({ status: "loading" });
  });
});

describe("the session's sum", () => {
  const lines = (...s: ArmSession[]) => armLines(s, [], LOADING, [], null);

  it("leaves out control and the past advisor arms", () => {
    const t = boardSum(lines(session("a", 10), session("b", -4), session("control", 900), session("advised:late", 70)));
    expect(t).toMatchObject({ arms: 2, entered: 6, expired: 6, net: 6 });
  });

  it("counts only what is realized while condors are open", () => {
    const t = boardSum(
      lines(session("a", -80, { stopped: 1, expired: 0, open: 2, booked: 1 }), session("b", 0, { expired: 0, open: 3, booked: 0 })),
    );
    expect(t).toMatchObject({ stopped: 1, open: 5, net: -80 });
  });

  it("has no net with nothing closed, and n/r where one arm's fees are missing", () => {
    const open = session("a", 0, { expired: 0, open: 3, booked: 0 });
    expect(sessionNet(open)).toBeNull();
    expect(boardSum(lines(open)).net).toBeNull();
    expect(boardSum(lines(session("a", 5), session("b", null))).net).toBe("n/r");
  });

  it("adds up each way a condor can end", () => {
    const s = { entered: 9, expired: 4, settled: 3, stopped: 1, early: 1 };
    expect(boardSum(lines(session("a", 5, s), session("b", 5, s)))).toMatchObject({ expired: 8, settled: 6, stopped: 2, early: 2 });
  });
});

describe("the refusals", () => {
  it("leave out an entry that did not fill, and share the commonest among the refused", () => {
    const r = armRefusals(rail("a", 100, 4, { no_fill: 16, cadence_blocked: 20, window_blocked: 60 }))!;
    expect(r).toMatchObject({ checks: 100, fills: 4, refused: 80, unfilled: 16, top: { key: "window_blocked", share: 0.75 } });
    expect(armRefusals(rail("a", 10, 0, { no_fill: 6 }))!.top).toBeNull();
  });

  it("keep one order on every arm, an unknown reason last", () => {
    const r = armRefusals(rail("a", 10, 0, { new_rule: 1, gate_blocked: 2, window_blocked: 3 }))!;
    expect(r.parts.map((p) => p.key)).toEqual(["window_blocked", "gate_blocked", "new_rule"]);
  });

  it("are one sentence only when every arm's every check had the same reason", () => {
    const all = (...r: ArmRailEntry[]) => oneReason(r.map((x) => armRefusals(x)!));
    expect(all(rail("a", 5, 0, { window_blocked: 5 }), rail("b", 5, 0, { window_blocked: 5 }))).toBe("window_blocked");
    expect(all(rail("a", 5, 1, { window_blocked: 4 }), rail("b", 5, 0, { window_blocked: 5 }))).toBeNull();
    expect(all(rail("a", 5, 0, { window_blocked: 5 }), rail("b", 5, 0, { gate_blocked: 5 }))).toBeNull();
    expect(all(rail("a", 5, 0, { window_blocked: 4, no_fill: 1 }))).toBeNull();
  });

  it("count only the checks inside its entry times, and name the rule that refused most", () => {
    const inside = { gate_blocked: 29, window_blocked: 308 };
    const r = armRefusals(
      rail("a", 337, 0, inside, { outside_entry_window: 308, credit_below_floor: 27, credit_below_fee_adjusted_floor: 2 }),
    )!;
    expect(r).toMatchObject({ checks: 29, outside: 308, refused: 29, parts: [{ key: "gate_blocked", n: 29 }] });
    expect(r.top).toEqual({ key: "credit_below_floor", share: 27 / 29 });
  });

  it("count two recorded reasons with one wording as one", () => {
    const r = armRefusals(
      rail("a", 10, 0, { cadence_blocked: 6, gate_blocked: 4 }, { entry_cadence_wait: 3, credit_below_floor: 4, entry_spacing_wait: 3 }),
    )!;
    expect(r.top!.share).toBe(0.6);
  });

  it("say its hours where it was never checked inside them", () => {
    const r = armRefusals(rail("a", 5, 0, { window_blocked: 5 }, { outside_entry_window: 5 }))!;
    expect(r).toMatchObject({ checks: 0, parts: [], top: null });
    expect(mainReason(r)).toBe("outside_entry_window");
    expect(mainReason(armRefusals(rail("a", 5, 5, {}))!)).toBeNull();
    const card = (...rails: ArmRailEntry[]) => text(html(<ChecksCard lines={armLines([], rails, LOADING, [], null)} />));
    const early = (arm: string) => rail(arm, 5, 0, { window_blocked: 5 }, { outside_entry_window: 5 });
    expect(card(early("a"), early("b"))).toContain("No arm was checked inside its entry times.");
    expect(card(early("a"), rail("b", 5, 2, { gate_blocked: 3 }, { credit_below_floor: 3 }))).toContain("0 of 0 outside its entry times –");
  });

  it("say a half day is one", () => {
    const half = (arm: string) => rail(arm, 288, 0, { window_blocked: 288 }, { half_day_no_entries: 288 });
    const out = text(html(<ChecksCard lines={armLines([], [half("a"), half("b")], LOADING, [], null)} />));
    expect(out).toContain("A half day: MEIC takes no entries on it. The loop still ran, 288 checks an arm.");
  });

  it("read in words on the card, an outcome it does not know by its own name", () => {
    const out = text(
      html(<ChecksCard lines={armLines([], [rail("a", 40, 4, { sign_rule_blocked: 27, new_rule: 9 })], LOADING, [], null)} />),
    );
    expect(out).toContain("4 of 40");
    expect(out).toContain("sign rule blocked 75%");
    expect(out).toContain("new rule");
    const same = [rail("a", 288, 0, { window_blocked: 288 }), rail("b", 288, 0, { window_blocked: 288 })];
    expect(text(html(<ChecksCard lines={armLines([], same, LOADING, [], null)} />))).toContain("288 checks an arm, each refused");
  });
});

describe("the arms' table", () => {
  const perf = ok(
    group("a", [["2026-11-10", 40]]),
    group("b", [["2026-11-10", -900]]),
    group("control", [["2026-11-10", 90000]]),
    group("idle", [["2026-11-09", 500]]),
  );
  const lines = armLines(
    [session("a", 10, { entered: 4, stopped: 1 }), session("b", 25), session("control", 5000)],
    [rail("idle", 9, 0, { window_blocked: 9 })],
    perf,
    DAYS,
    null,
  );
  const table = (at = "", l = lines, p: ArmPerf = perf) =>
    html(<ArmsTable lines={l} colours={lineColours(l)} perf={p} href={(arm) => `${meicArmHref(arm)}${at}`} />);

  it("sorts by the session's net, then the arms that did not enter, with control last whatever the sort", () => {
    const names = (key: string, dir: "asc" | "desc") => boardOrder(lines, { key, dir }).map((l) => l.arm);
    expect(names("today", "desc")).toEqual(["b", "a", "idle", "control"]);
    expect(names("net", "desc")).toEqual(["idle", "a", "b", "control"]);
    expect(names("net", "asc").at(-1)).toBe("control");
  });

  it("opens each arm's page and keeps the page's query", () => {
    expect(table("?mode=live")).toContain('href="/meic/arm/a?mode=live"');
  });

  it("keeps an arm that only checked entries, and says it entered nothing", () => {
    expect(text(table())).toMatch(/idle – no entry/);
  });

  it("says why under no entry, and nothing where no check is recorded", () => {
    const quiet = armLines([], [rail("a", 9, 0, { gate_blocked: 9 }, { credit_below_floor: 9 })], perf, DAYS, null, ["b"]);
    const out = table("", quiet);
    expect(out).toContain('no entry</span><small title="credit below the floor">credit too low</small>');
    expect(out.match(/no entry<\/span><\/td>/g)).toHaveLength(1);
  });

  it("draws control on no shared scale", () => {
    const out = table();
    expect(text(out)).toContain("set apart, own scale");
    expect(out.match(/aria-label="[^"]*last 3 sessions/g)).toHaveLength(4);
    expect(lineColours(lines).get("control")).toBe("var(--chart-neutral)");
  });

  it("scales a strip to its own largest day, and never flattens a small one", () => {
    const own = armLines(
      [],
      [],
      ok(
        group("a", [
          ["2026-11-09", -1000],
          ["2026-11-10", 500],
          ["2026-11-11", 3],
        ]),
      ),
      DAYS,
      null,
      ["a"],
    );
    const out = table("", own);
    expect(out).toContain('class="is-down" style="height:50%"');
    expect(out).toContain('class="is-up" style="height:25%"');
    expect(out).toContain('class="is-up" style="height:4%"');
    expect(out).toContain("Nov 9 -$1,000.00, Nov 10 +$500.00, Nov 11 +$3.00");
  });

  it("says on each empty day why the arm entered nothing, and a day's net where it closed", () => {
    const day = (date: string, attempts: number, fills: number, refusals: Record<string, number>, refusalDetails = refusals) => ({
      date,
      arm: "a",
      attempts,
      fills,
      refusals,
      refusalDetails,
    });
    const why = dayReasons({
      days: [
        day("2026-11-09", 37, 0, { window_blocked: 30, gate_blocked: 7 }, { outside_entry_window: 30, credit_below_floor: 7 }),
        day("2026-11-10", 5, 1, { gate_blocked: 4 }, { credit_below_floor: 4 }),
        day("2026-11-12", 3, 0, { no_fill: 3 }),
        day("2026-11-16", 9, 0, { window_blocked: 9 }, { half_day_no_entries: 9 }),
      ],
      voided: ["2026-11-13"],
    });
    expect(why("a", "2026-11-09")).toBe("no entry: credit below the floor");
    expect(why("a", "2026-11-10")).toBe("entered, nothing closed");
    expect(why("a", "2026-11-12")).toBe("no entry: did not fill");
    expect(why("a", "2026-11-13")).toBe("session left out of the record");
    expect(why("a", "2026-11-16")).toBe("no entry: half day");
    // No check on record: nothing is claimed.
    expect(why("b", "2026-11-09")).toBeNull();
    expect(dayReasons(undefined)("a", "2026-11-09")).toBeNull();
    const strip = armLines([], [], ok(group("a", [["2026-11-10", 40]])), DAYS, null, ["a"])[0]!.strip;
    const at = (over: number | null) => html(<Strip arm="a" days={strip} why={why} initiallyOver={over} />);
    expect(at(null)).toContain("Nov 9 no entry: credit below the floor, Nov 10 +$40.00, Nov 11 nothing closed");
    expect(at(null)).not.toContain("abd-tip");
    expect(text(at(0))).toBe("Mon, Nov 9 no entry: credit below the floor");
    expect(text(at(1))).toBe("Tue, Nov 10 +$40.00");
    expect(text(at(2))).toBe("Wed, Nov 11 nothing closed");
  });

  it("tells a day that closed at $0 from one that closed nothing", () => {
    const flat = armLines([], [], ok(group("a", [["2026-11-10", 0]])), DAYS, null, ["a"]);
    const out = table("", flat);
    expect(out.match(/class="is-flat"/g)).toHaveLength(1);
    expect(out.match(/class="is-gap"/g)).toHaveLength(2);
    expect(text(out)).toContain("closed at $0");
  });

  it("says what a record is waiting on", () => {
    const at = (p: ArmPerf) => text(table("", armLines([session("a", 10)], [], p, DAYS, null), p));
    expect(at(LOADING)).toContain("reading its record");
    expect(at({ status: "failed" })).toContain("record not read");
    expect(at(ok())).toContain("no close on record");
  });

  it("keeps an arm's color when the order changes", () => {
    const a = lineColours(lines);
    const b = lineColours([...lines].reverse());
    expect([...a.keys()].every((k) => a.get(k) === b.get(k))).toBe(true);
  });
});

describe("the payoff chart", () => {
  const prices = Array.from({ length: 41 }, (_, i) => 7000 + i * 5);
  // Flat to 7060, up to 7075, flat to 7120, down to 7135, flat.
  const curve = prices.map((p) => (p <= 7060 || p >= 7135 ? -900 : p >= 7075 && p <= 7120 ? 100 : -300));

  it("draws only where a line bends, with a margin", () => {
    const w = payoffWindow(prices, [curve], null)!;
    expect(prices[w.from]!).toBeGreaterThan(7030);
    expect(prices[w.from]!).toBeLessThanOrEqual(7060);
    expect(prices[w.to]!).toBeGreaterThanOrEqual(7135);
    expect(prices[w.to]!).toBeLessThan(7165);
    expect(w.bottom).toBeLessThanOrEqual(-900);
    expect(w.top).toBeGreaterThanOrEqual(100);
    expect(w.dollars).toContain(0);
  });

  it("takes the noise of added credits for no bend", () => {
    const noisy = curve.map((v, i) => v + (i % 2) * 1e-11);
    expect(payoffWindow(prices, [noisy], null)).toMatchObject({ from: payoffWindow(prices, [curve], null)!.from });
  });

  it("reaches the spot where it sits past the last bend", () => {
    const w = payoffWindow(prices, [curve], 7190)!;
    expect(prices[w.to]!).toBeGreaterThanOrEqual(7190);
  });

  it("moves the spot's label to the top only where a line runs under it at the foot", () => {
    const w = payoffWindow(prices, [curve], null)!;
    expect(labelAtTop(prices, [curve], w, 7136, false)).toBe(true);
    const high = curve.map(() => -300);
    expect(labelAtTop(prices, [high], { ...w, bottom: -1000, top: 200 }, 7100, false)).toBe(false);
  });
});

describe("the book card", () => {
  const curveOf = (arm: string): ForestArm => ({
    arm,
    positions: [],
    prices: [7000, 7005, 7010, 7015],
    pnl: [-100, 50, 50, -100],
    outcome: { entered: 1, stopped: 0, expired: 1, open: 0, realisedNet: 0 },
    perPosition: [],
  });
  const forest = (o: Partial<MeicForest>): MeicForest =>
    ({
      symbol: "SPX",
      symbols: ["SPX"],
      arms: [],
      asEntered: [],
      session: [],
      armSymbols: ["SPX"],
      releasedStrikes: [],
      lastSpot: null,
      ...o,
    }) as MeicForest;
  const card = (f: MeicForest, s: ArmSession[]) => {
    const lines = armLines(s, [], LOADING, [], null);
    return text(
      html(
        <BookCard
          forest={f}
          lines={lines}
          colours={lineColours(lines)}
          none={{ title: "No arm entered", body: "why" }}
          before="2026-12-23"
          onDay={() => undefined}
        />,
      ),
    );
  };

  it("says the net is so far while condors are open, and draws the book as it stands", () => {
    const s = session("a", -80, { stopped: 1, expired: 0, open: 2, booked: 1 });
    const out = card(forest({ arms: [curveOf("a")], asEntered: [curveOf("a")] }), [s]);
    expect(out).toContain("realized so far, on stopped sides");
    expect(out).toContain("book as it stands");
  });

  it("draws the book as entered once only control holds condors", () => {
    const f = forest({ arms: [curveOf("control")], asEntered: [curveOf("a"), curveOf("control")] });
    const out = card(f, [session("a", 5), session("control", 9, { expired: 0, open: 3 })]);
    expect(out).toContain("book as entered");
    expect(out).toContain("1 arm entered, after every cost");
  });

  it("names the arms that hold nothing now, whose lines the book as it stands leaves out", () => {
    const f = forest({ arms: [curveOf("a")], asEntered: [curveOf("a"), curveOf("b")] });
    const open = session("a", 0, { expired: 0, open: 3, booked: 0 });
    expect(card(f, [open, session("b", -20, { expired: 0, stopped: 3 })])).toContain("nothing open: b");
  });

  it("says which symbol it draws on a day with two", () => {
    const f = forest({ asEntered: [curveOf("a")], symbols: ["SPX", "XSP"], armSymbols: ["SPX", "XSP"] });
    expect(card(f, [session("a", 5)])).toContain("SPX only");
    // A symbol only control traded is in none of the figures, so it is not named.
    expect(card(forest({ asEntered: [curveOf("a")], symbols: ["SPX", "XSP"] }), [session("a", 5)])).not.toContain("SPX only");
  });

  it("offers the session before when no arm entered", () => {
    const out = card(forest({}), [session("control", 5)]);
    expect(out).toContain("No arm entered");
    expect(out).toContain("Open Wed, Dec 23");
  });

  it("says why nobody entered", () => {
    const no = { holiday: false, half: false };
    expect(noEntryWords("2026-12-24", "2026-12-26", { ...no, half: true }).body).toContain("half day");
    expect(noEntryWords("2026-12-23", "2026-12-23", no).title).toContain("yet today");
    expect(noEntryWords("2026-12-22", "2026-12-23", no).title).toBe("No arm entered on Dec 22");
    expect(noEntryWords("2026-12-22", "2026-12-23", no, ["control"]).title).toBe("Only control entered on Dec 22");
    expect(noEntryWords(null, "2026-12-23", no).title).toBe("No session yet");
  });
});

describe("the tab's links", () => {
  it("send an old ?arm= link to that arm's page with the rest of its query", () => {
    expect(armParamTarget(new URLSearchParams("arm=bp-10k&mode=live"), meicArmHref)).toBe("/meic/arm/bp-10k?mode=live");
    expect(armParamTarget(new URLSearchParams("arm=advised:late window"), meicArmHref)).toBe("/meic/arm/advised%3Alate%20window");
    expect(armParamTarget(new URLSearchParams("arm="), meicArmHref)).toBeNull();
    expect(armParamTarget(new URLSearchParams("mode=live"), meicArmHref)).toBeNull();
  });

  it("stay in live from a card in live, and carry no mode where the address has none", () => {
    expect(html(<More to="/meic/forest">Forest</More>, "/meic/arms?mode=live")).toContain('href="/meic/forest?mode=live"');
    expect(html(<More to="/meic/forest">Forest</More>)).toContain('href="/meic/forest"');
  });
});
