import { describe, expect, it } from "vitest";
import { renderToString } from "react-dom/server";
import { MemoryRouter } from "react-router-dom";
import type { ArmRailEntry, AttemptRow, AttemptsPayload } from "../src/components/Attempts";
import type { Occupancy, OccupancyLeg } from "../src/components/OccupancyMap";
import {
  checksByArm,
  clearsIn,
  heldStrikes,
  laneOrder,
  loopGaps,
  oneDetail,
  runsOf,
  strikeAxis,
  symbolsOf,
  waitsOf,
} from "../src/lib/meicAttempts";
import { AttemptsBody, clock, focusArm, nextWords, readSession, reasonRows, type Session } from "../src/pages/Meic/MeicAttempts";

/** MEIC's attempts tab: a lane an arm, what stopped the one picked, and the strikes held. */

const DAY = "2026-12-22";
const CLOSE = 960;
const hhmm = (m: number) => `${String(Math.floor(m / 60)).padStart(2, "0")}:${String(m % 60).padStart(2, "0")}`;
const row = (m: number, outcome: string, blockDetail: string | null = null, o: Partial<AttemptRow> = {}): AttemptRow => ({
  ts: `${DAY}T${hhmm(m)}:00`,
  arm: "bp",
  symbol: "SPX",
  outcome,
  blockDetail,
  blockingStrike: null,
  secondsUntilCadenceClear: null,
  spot: 7400,
  ...o,
});
const OUT = (m: number, o: Partial<AttemptRow> = {}) => row(m, "window_blocked", "outside_entry_window", o);
const HELD = (m: number, o: Partial<AttemptRow> = {}) => row(m, "sign_rule_blocked", "sign_rule_conflict", o);
const SOON = (m: number, s = 60, o: Partial<AttemptRow> = {}) =>
  row(m, "cadence_blocked", "entry_cadence_wait", { secondsUntilCadenceClear: s, ...o });
const IN = (m: number, o: Partial<AttemptRow> = {}) => row(m, "filled", null, o);

const rail = (rows: AttemptRow[], o: Partial<ArmRailEntry> = {}): ArmRailEntry => {
  const refusalDetails: Record<string, number> = {};
  for (const r of rows)
    if (r.outcome !== "filled") refusalDetails[r.blockDetail ?? r.outcome] = (refusalDetails[r.blockDetail ?? r.outcome] ?? 0) + 1;
  return {
    arm: rows[0]?.arm ?? "bp",
    attempts: rows.length,
    fills: rows.filter((r) => r.outcome === "filled").length,
    sessionsSeen: 62,
    sessionsWithFills: 58,
    resolvedToday: null,
    doubleStoppedToday: null,
    refusals: {},
    refusalDetails,
    lastRefusal: null,
    lastAttemptTs: null,
    lastFillTs: null,
    ...o,
  };
};
const payload = (byArm: AttemptRow[][], o: Partial<AttemptsPayload> = {}): AttemptsPayload => ({
  mode: "paper",
  module: "meic",
  tradeDate: DAY,
  breaks: [],
  arms: byArm.map((r) => rail(r)),
  timeline: byArm.flat(),
  blockedByStrike: {},
  ...o,
});
const of = (rows: AttemptRow[]) => checksByArm(rows, CLOSE).get("bp")!;
/** 9:30 to 10:10: outside, an entry at 10:00, spacing for three minutes, a held strike, an entry at 10:08. */
const DAY_ROWS = [
  ...Array.from({ length: 30 }, (_, i) => OUT(570 + i)),
  IN(600),
  SOON(601, 180),
  SOON(602, 120),
  SOON(603, 60),
  ...[604, 605, 606, 607].map((m) => HELD(m)),
  IN(608),
  HELD(609),
  OUT(610),
];
const AFTER = Date.parse("2026-12-26T18:00:00Z");
const AT = (m: number) => Date.parse(`${DAY}T${hhmm(m)}:20-05:00`);

const draw = (
  s: Session,
  o: { held?: Occupancy | null; picked?: string | null; page?: string | null; others?: string[]; before?: string } = {},
) =>
  renderToString(
    <MemoryRouter>
      <AttemptsBody
        s={s}
        picked={o.picked ?? null}
        page={o.page ?? null}
        held={o.held === undefined ? { tradeDate: DAY, legs: [] } : o.held}
        symbol="SPX"
        others={o.others}
        before={o.before}
        onPick={() => undefined}
        onGo={() => undefined}
      />
    </MemoryRouter>,
  ).replace(/<!-- -->/g, "");

describe("an arm's day", () => {
  it("keeps the session's minutes, and the entry where a minute holds several checks", () => {
    const c = of([row(560, "filled"), IN(600), HELD(600, { symbol: "XSP" }), OUT(964)]);
    expect(c.map((x) => [x.minute, x.answer])).toEqual([[600, "filled"]]);
  });

  it("joins one answer into a stretch, bridges a missed minute and leaves each entry its own", () => {
    const runs = runsOf(of([HELD(600), HELD(601), HELD(603), IN(604), IN(605), SOON(607)]));
    expect(runs.map((r) => [r.answer, r.from, r.to])).toEqual([
      ["strike", 600, 604],
      ["filled", 604, 605],
      ["filled", 605, 606],
      ["cadence", 607, 608],
    ]);
  });

  it("does not run a stretch over the time the loop was down", () => {
    const rows = [HELD(570), HELD(571), HELD(590)];
    expect(runsOf(of(rows)).map((r) => [r.from, r.to])).toEqual([
      [570, 572],
      [590, 591],
    ]);
    expect(loopGaps(checksByArm(rows, CLOSE), 592)).toEqual([{ from: 572, to: 590 }]);
  });

  it("calls it down only where no arm checked, from the open to the end asked for", () => {
    const rows = [HELD(575), ...Array.from({ length: 20 }, (_, i) => HELD(576 + i, { arm: "pm" })), HELD(597)];
    expect(loopGaps(checksByArm(rows, CLOSE), 604)).toEqual([
      { from: 570, to: 575 },
      { from: 598, to: 604 },
    ]);
  });
});

describe("the waits between entries", () => {
  it("run between entries and to the end of its entry times, longest first, by what held them", () => {
    const w = waitsOf(of(DAY_ROWS), [], null);
    expect(w.map((x) => [x.from, x.to, x.until])).toEqual([
      [600, 608, "entry"],
      [608, 610, "end"],
    ]);
    expect(w[0]!.parts).toEqual([
      { answer: "cadence", n: 3 },
      { answer: "strike", n: 4 },
    ]);
  });

  it("starts at its first check inside its times where it has not entered", () => {
    expect(waitsOf(of([OUT(570), HELD(571), HELD(572), OUT(573)]), [], null).map((x) => [x.from, x.to])).toEqual([[571, 573]]);
  });

  it("is still going only while its entry times are", () => {
    expect(waitsOf(of([IN(600), HELD(601), HELD(602)]), [], 604)[0]).toMatchObject({ to: 604, until: "now" });
    expect(waitsOf(of([IN(600), HELD(601), OUT(602)]), [], 700)[0]).toMatchObject({ to: 602, until: "end" });
  });

  it("counts the minutes the loop was down apart", () => {
    const w = waitsOf(of([IN(600), HELD(601), HELD(620), IN(621)]), [{ from: 602, to: 620 }], null);
    expect(w[0]!.parts).toEqual([
      { answer: "strike", n: 2 },
      { answer: "none", n: 18 },
    ]);
  });
});

describe("what the next entry waits on", () => {
  const next = (r: AttemptRow, now = 605) => nextWords(of([r])[0], AT(now), now);
  it("is the time its refusal said was left, less the time since", () => {
    expect(clearsIn(SOON(604, 300), AT(605), AT(604))).toBe(240);
    expect(next(SOON(604, 300))).toBe("in 4 min");
    expect(next(SOON(604, 60))).toBe("any minute");
  });
  it("is otherwise what holds it, and says where the loop has stopped checking", () => {
    expect(next(HELD(604))).toBe("strike held");
    expect(next(OUT(604))).toBe("outside times");
    expect(next(row(604, "window_blocked", "max_open_bp_reached"))).toBe("at a limit");
    expect(next(row(604, "window_blocked", "half_day_no_entries"))).toBe("no entries");
    expect(next(row(604, "gate_blocked", "credit_below_floor"))).toBe("credit low");
    expect(next(row(604, "gate_blocked", "call_delta_exceeds_ceiling"))).toBe("at a gate");
    expect(next(HELD(590))).toBe("no check since 9:50");
  });
});

describe("the arms", () => {
  const arms = [
    rail([IN(600, { arm: "a" })]),
    rail([IN(600, { arm: "control" }), IN(601, { arm: "control" })]),
    rail([IN(600, { arm: "b" }), IN(601, { arm: "b" })]),
  ];
  it("are by entries, control last whatever it entered", () => expect(laneOrder(arms).map((a) => a.arm)).toEqual(["b", "a", "control"]));
  it("read the one picked, else the page's, else the first", () => {
    const o = laneOrder(arms);
    expect([focusArm(o, "a", "control"), focusArm(o, null, "control"), focusArm(o, null, "gone")].map((a) => a.arm)).toEqual([
      "a",
      "control",
      "b",
    ]);
  });
  it("were all refused for one reason only where every check was", () => {
    const half = [570, 571].map((m) => row(m, "window_blocked", "half_day_no_entries"));
    expect(oneDetail([rail(half), rail(half)])).toBe("half_day_no_entries");
    expect(oneDetail([rail(half), rail([...half, HELD(572)])])).toBeNull();
    expect(oneDetail([rail(half), rail([...half, IN(572)])])).toBeNull();
  });
});

describe("an arm's reasons", () => {
  it("are the ledger's counts, two with one wording added, without the checks outside its times", () => {
    const a = rail(DAY_ROWS, {
      refusalDetails: { outside_entry_window: 31, entry_cadence_wait: 3, entry_spacing_wait: 2, sign_rule_conflict: 9, new_gate_x: 1 },
    });
    expect(reasonRows(a, DAY_ROWS).map((r) => [r.words, r.n, r.answer])).toEqual([
      ["a strike it needs is held the other way", 9, "strike"],
      ["too soon after its last entry", 5, "cadence"],
      ["new gate x", 1, "gate"],
    ]);
  });
});

describe("the strikes held", () => {
  const leg = (arm: string, right: "P" | "C", strike: number, sign: number, count = 1): OccupancyLeg => ({
    arm,
    right,
    strike,
    sign,
    count,
  });
  const legs = [
    leg("bp", "P", 7385, -1, 2),
    leg("bp", "P", 7375, 1, 2),
    leg("bp", "C", 7465, -1, 2),
    leg("bp", "C", 7475, 1, 2),
    leg("bp", "P", 7465, -1),
    leg("control", "P", 7000, -1),
  ];
  it("lists each arm's strikes low to high, both sides of one kept, control only when asked", () => {
    const [bp, ...rest] = heldStrikes(legs, false);
    expect(rest).toEqual([]);
    expect(bp!.condors).toBe(3);
    expect(bp!.strikes.map((s) => [s.strike, s.legs.length])).toEqual([
      [7375, 1],
      [7385, 1],
      [7465, 2],
      [7475, 1],
    ]);
    expect(heldStrikes(legs, true).map((r) => r.arm)).toEqual(["bp", "control"]);
  });
  it("are drawn on a line that holds them and the index", () => {
    const a = strikeAxis(heldStrikes(legs, false), 7500)!;
    expect(a.lo).toBeLessThan(7375);
    expect(a.hi).toBeGreaterThan(7500);
    expect(a.step * (a.hi - a.lo)).toBeCloseTo(10);
    expect(strikeAxis([], 7500)).toBeNull();
  });
  it("are of the symbol the arms checked most, control's checks aside", () => {
    const xsp = { symbol: "XSP" };
    expect(symbolsOf([HELD(600, xsp), HELD(600), HELD(601), ...[1, 2, 3].map((m) => HELD(600 + m, { arm: "control", ...xsp }))])).toEqual({
      main: "SPX",
      all: ["SPX", "XSP"],
    });
  });

  const s = readSession(payload([DAY_ROWS]), false, AT(611));
  it("say each arm's own rule, never one for all", () => {
    const html = draw(s, { held: { tradeDate: DAY, legs: [...legs, leg("pm", "P", 7385, -1)], rules: { bp: "sign", pm: "none" } } });
    expect(html).toContain("no leg the other way");
    expect(html).toContain("no strike rule");
    expect(html).toContain("control set apart");
    expect(html).toContain("short 2 7,385 put");
  });
  it("tell nothing open from not read and from still reading", () => {
    expect(draw(s)).toContain("No arm holds a condor right now.");
    expect(draw(s, { held: null })).toContain("could not be read");
    expect(draw(readSession(payload([DAY_ROWS]), false, AFTER))).toContain("This fills in during a session");
  });
});

describe("the tab", () => {
  const pm = [570, 571].map((m) => OUT(m, { arm: "pm" }));
  it("names each lane in full, last entry after the close and next before it", () => {
    const closed = draw(readSession(payload([DAY_ROWS, pm]), false, AFTER));
    expect(closed).toContain('aria-label="bp: 2 entries in 41 checks, last entry 10:08, entered 58 of 62 sessions"');
    expect(closed).toContain("up to 41 checks an arm");
    const open = draw(readSession(payload([DAY_ROWS, pm]), false, AT(611)));
    expect(open).toContain("next entry outside times");
    expect(open).toContain("Next entry");
  });
  it("reads entries against the checks inside the arm's times", () => {
    const html = draw(readSession(payload([DAY_ROWS]), false, AFTER));
    expect(html).toContain("from 10 checks inside its entry times");
    expect(html).toContain("What stopped bp");
    expect(html).toContain("Longest wait between entries</dt><dd>8 min");
  });
  it("ends an early close at one, and does not call the afternoon a gap", () => {
    const full = Array.from({ length: 210 }, (_, i) => HELD(570 + i));
    expect(readSession(payload([full]), true, AFTER).gaps).toEqual([]);
    expect(readSession(payload([full]), false, AFTER).gaps).toEqual([{ from: 780, to: 960 }]);
  });
  it("names the stretch with no checks", () => {
    const html = draw(
      readSession(
        payload([[...Array.from({ length: 90 }, (_, i) => HELD(570 + i)), ...Array.from({ length: 270 }, (_, i) => HELD(690 + i))]]),
        false,
        AFTER,
      ),
    );
    expect(html).toContain("no checks ran, 11:00 to 11:30");
  });
  it("says a day nobody could enter once, with the session before it", () => {
    const half = Array.from({ length: 210 }, (_, i) => row(570 + i, "window_blocked", "half_day_no_entries"));
    const html = draw(readSession(payload([half]), true, AFTER), { before: "2026-12-21" });
    expect(html).toContain("Every check had one answer");
    expect(html).toContain("A half day: MEIC takes no entries on it.");
    expect(html).toContain("half day, no entries</li>");
    expect(html).toContain("Open Mon, Dec 21");
    expect(html).not.toContain("What stopped bp");
  });
  it("shows a measurement break where the session is read", () => {
    expect(draw(readSession(payload([DAY_ROWS], { breaks: [{ arm: "*", reason: "a new stop rule" }] }), false, AFTER))).toContain(
      "1 measurement break",
    );
  });
  it("reads clock times on a twelve-hour face", () => expect([570, 720, 780, 825].map(clock)).toEqual(["9:30", "12:00", "1:00", "1:45"]));
});
