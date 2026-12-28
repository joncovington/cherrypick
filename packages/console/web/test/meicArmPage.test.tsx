import { describe, expect, it } from "vitest";
import { renderToString } from "react-dom/server";
import { MemoryRouter } from "react-router-dom";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import type {
  AheadSession,
  ArmBacktestReading,
  AttributionArmResult,
  AttributionTotals,
  MeicChange,
  MeicGuideArm,
  MeicOpenBook,
  MeicRecord,
  MeicRecordArm,
  MeicRecordDay,
  MeicSessionRow,
} from "@console/shared";
import type { ArmRailEntry, AttemptsPayload } from "../src/components/Attempts";
import { aheadOf, aheadWords, moneySteps, pairOf } from "../src/lib/meicArmPage";
import { meicArmHref } from "../src/lib/meicArms";
import { railSlide } from "../src/components/shell/Shell";
import {
  AgainstCard,
  BacktestCard,
  DaysCard,
  LastCard,
  MeicArmPage,
  MoneyCard,
  NextCard,
  RecordCard,
  RestCard,
  TestCard,
  changeOf,
  colourOf,
  soleSymbol,
} from "../src/pages/Meic/MeicArmPage";

/** One MEIC arm's page, on made-up arms: what each card says, and which of them a kind of arm has. */

const nothing = () => undefined;
const html = (el: React.ReactElement, client = new QueryClient()) =>
  renderToString(
    <QueryClientProvider client={client}>
      <MemoryRouter>{el}</MemoryRouter>
    </QueryClientProvider>,
  ).replace(/<!--\s*-->/g, "");
const plain = (s: string) =>
  s
    .replace(/<[^>]+>/g, " ")
    .replace(/&#x27;/g, "'")
    .replace(/\s+/g, " ");
const text = (el: React.ReactElement) => plain(html(el));
const links = (s: string) => [...s.matchAll(/href="(\/meic\/[^"]*)"/g)].map((m) => m[1]);

const day = (date: string, net: number | null, condors = 1): MeicRecordDay => ({ date, net, condors });
const cut = { condors: 4, sessions: 3, net: 80, perCondor: 20, range: null, sign: "few" as const };
const arm = (name: string, over: Partial<MeicRecordArm> = {}): MeicRecordArm =>
  ({ ...cut, arm: name, group: null, retired: false, vsControl: null, ...over }) as MeicRecordArm;
const DAYS = [day("2026-11-30", 100, 2), day("2026-12-01", -60), day("2026-12-03", 40)];
const record = (own: Partial<MeicRecord["own"]> = {}): MeicRecord => ({
  mode: "paper",
  arms: [arm("arm-a"), arm("arm-b"), arm("control", { group: "control" }), arm("gone", { retired: true })],
  pool: cut,
  since: "2026-11-30",
  own: {
    ...cut,
    gross: 110,
    fees: 30,
    oneLot: true,
    days: DAYS,
    outcomes: { wins: 3, losses: 1, avgWin: 47, avgLoss: -60, breakEvenPct: 56, profitFactor: 2 },
    ratios: { sharpe: null, sortino: null, calmar: null, recovery: null, sessions: 3, thin: true },
    byEntry: [],
    changes: [],
    unread: [],
    ...own,
  },
});
const row = (date: string, net: number | null, condors = 1): MeicSessionRow => ({
  date,
  condors,
  won: net === null ? null : net > 0 ? condors : 0,
  endings: [{ ending: "expired", trades: condors }],
  gross: (net ?? 0) + 5,
  fees: net === null ? null : 5,
  settlementFees: 0,
  net,
  feesMissing: net === null ? 1 : 0,
});
const totals = (over: Partial<AttributionTotals> = {}): AttributionTotals =>
  ({
    theta: 300,
    vega: -50,
    delta: 20,
    gamma: -140,
    vannaCharm: 5,
    residual: -5,
    gross: 111,
    fees: 20,
    settlement: 10,
    net: 81,
    trades: 4,
    notPricedYet: 0,
    overBound: 0,
    settlementNotRecorded: 0,
    lowCoverage: 0,
    sessions: 3,
    notRead: {},
    ...over,
  }) as AttributionTotals;
const change = (over: Partial<MeicChange> = {}): MeicChange => ({
  arm: "arm-a",
  against: "arm-b",
  asked: null,
  state: "running",
  says: "a made-up arm",
  starts: null,
  first: "2026-11-30",
  last: "2026-12-03",
  since: "2026-11-30",
  settings: [{ label: "Condors a day, target", against: "1", own: "3" }],
  sessions: 20,
  gap: 12.5,
  range: [4, 21],
  reading: "ready",
  direction: "better",
  toGo: 0,
  better: 12,
  trimmed: 11,
  pairedFirst: null,
  pairedLast: null,
  unscored: 0,
  path: [],
  ...over,
});
const guideArm = (over: Partial<MeicGuideArm> = {}): MeicGuideArm => ({
  arm: "arm-a",
  against: "arm-b",
  asked: null,
  says: "a made-up arm",
  asks: "Are three better than one?",
  how: "It sells up to three.",
  first: "2026-11-30",
  starts: null,
  started: true,
  symbols: ["SPX"],
  cells: { when: ["14:00", "14:30"], a_day: "3", delta: "by VIX", wings: "10", stop: "none", buying_power: "no limit" },
  differs: ["a_day"],
  also: 0,
  settings: [{ label: "Condors a day, target", against: "1", own: "3" }],
  note: null,
  ...over,
});

describe("the two nets", () => {
  it("starts at the arm's own first session, ends at its last, and keeps a net over a day sat out", () => {
    const other = [day("2026-11-27", 999), day("2026-11-30", 10), day("2026-12-02", 5), day("2026-12-04", 999)];
    expect(pairOf(DAYS, other)).toEqual({
      left: null,
      days: [
        { date: "2026-11-30", own: 100, other: 10 },
        { date: "2026-12-01", own: 40, other: 10 },
        { date: "2026-12-02", own: 40, other: 15 },
        { date: "2026-12-03", own: 80, other: 15 },
      ],
    });
  });

  it("says why the other is not drawn, and draws the arm alone", () => {
    const left = (other: MeicRecordDay[] | null) => {
      const p = pairOf(DAYS, other);
      expect(p.days.map((d) => d.own)).toEqual([100, 40, 80]);
      expect(p.days.every((d) => d.other === null)).toBe(true);
      return p.left;
    };
    expect(left(null)).toBeNull();
    expect(left([day("2026-11-27", 5)])).toBe("none");
    expect(left([day("2026-12-01", null)])).toBe("fees");
    expect(left([day("2026-12-01", 5, 21)])).toBe("size");
    expect(pairOf(DAYS, [day("2026-12-01", 5, 20)]).left).toBeNull();
    // Its own first day has no fees: nothing is drawn, and that is no fault of the other's.
    expect(pairOf([day("2026-11-30", null)], [day("2026-12-01", 5)])).toEqual({ days: [], left: null });
    // The arm's condors after its last day with fees are not on the chart, so they do not count.
    expect(pairOf([DAYS[0]!, day("2026-12-01", null, 50)], [day("2026-11-30", 5, 11)]).left).toBe("size");
  });
});

describe("the money steps", () => {
  const own = record().own;
  it("adds up to the page's own net to the cent, each bar starting where the last ended", () => {
    const { steps, whole } = moneySteps(totals(), own)!;
    expect(whole).toBe(true);
    const parts = steps.slice(0, -1);
    expect(parts.reduce((sum, s) => sum + (s.value ?? 0), 0)).toBeCloseTo(own.net!, 2);
    parts.slice(1).forEach((s, i) => expect(s.from).toBeCloseTo(parts[i]!.to, 9));
    expect(parts.at(-1)!.to).toBeCloseTo(own.net!, 9);
    expect(steps.at(-1)).toMatchObject({ key: "net", value: 80, from: 0, to: 80 });
    expect(steps.map((s) => [s.key, s.value])).toContainEqual(["fees", -20]);
    expect(steps.map((s) => [s.key, s.value])).toContainEqual(["settlement", -10]);
    expect(steps.map((s) => [s.key, s.value])).toContainEqual(["fills", -20]);
  });

  it("reaches the net of the ones read when some are not", () => {
    const { steps, whole } = moneySteps(totals({ trades: 3 }), own)!;
    expect(whole).toBe(false);
    expect(steps.at(-1)!.value).toBe(81);
    expect(steps.slice(0, -1).reduce((sum, s) => sum + (s.value ?? 0), 0)).toBeCloseTo(81, 2);
  });

  it("reads a settlement never recorded as not recorded, and has no steps without fees", () => {
    const { steps } = moneySteps(totals({ settlement: 0, settlementNotRecorded: 4 }), own)!;
    expect(steps.find((s) => s.key === "settlement")).toMatchObject({ value: null, says: "not recorded apart from the fees" });
    expect(steps.find((s) => s.key === "fees")).toMatchObject({ value: -30, says: "trading and settlement fees" });
    // One condor without it is enough: the rest is a part, and would read as all of it.
    const part = moneySteps(totals({ settlement: 6, settlementNotRecorded: 1 }), own)!.steps;
    expect(part.find((s) => s.key === "settlement")!.value).toBeNull();
    expect(part.find((s) => s.key === "fees")!.value).toBe(-30);
    expect(part.at(-2)!.to).toBeCloseTo(own.net!, 9);
    expect(moneySteps(totals(), { ...own, fees: null, net: null })).toBeNull();
  });
});

const gate = (label: string, name: string | null = null, effect: string | null = null, depends_on: string | null = null) => ({
  label,
  name,
  effect,
  depends_on,
});
const ahead = (over: Partial<AheadSession> = {}): AheadSession => ({
  session: "2026-12-28",
  weekday: "Monday",
  close: "16:00",
  early_close: false,
  closed_before: [],
  gates: [],
  unknown: [],
  ...over,
});

describe("the sessions ahead", () => {
  it("goes by a rule's label", () => {
    expect(aheadOf(ahead())).toEqual({ chip: null, words: null, depends: null });
    expect(aheadOf(ahead({ gates: [gate("FOMC", "Fed day", "Closes at 13:00", "the setting")] }))).toEqual({
      chip: "closes early",
      words: "Fed day: Closes at 13:00",
      depends: "Depends on the setting.",
    });
    expect(aheadOf(ahead({ gates: [gate("Novel")] }))).toMatchObject({ chip: null, words: "Novel" });
  });

  it("lets a half day outrank every other rule, and says what the calendar cannot", () => {
    const half = ahead({ early_close: true, gates: [gate("FOMC", "Fed day")] });
    expect(aheadOf(half)).toMatchObject({ chip: "no trading", words: "Half day" });
    expect(aheadOf(ahead({ unknown: ["FOMC"] })).words).toBe("The calendar does not say for FOMC.");
    expect(aheadWords([half, ahead({ gates: [gate("QuarterlyExpiry")] }), ahead()])).toBe("1 day off, 1 early close");
    expect(aheadWords([ahead()])).toBe("all normal days");
  });

  it("lists them, marking an arm's first session", () => {
    const d = { error: null, sessions: [ahead(), ahead({ session: "2026-12-29", weekday: "Tuesday", early_close: true })] };
    const out = text(<NextCard q={{ data: d as never, failed: null }} starts="2026-12-29" />);
    expect(out).toContain("Mon Dec 28 a normal day");
    expect(out).toContain("Tue Dec 29 first session Half day no trading");
  });
});

describe("its record", () => {
  const card = (own: Partial<MeicRecord["own"]> = {}, other: MeicSessionRow[] | null | undefined = [row("2026-12-01", 15)]) => (
    <RecordCard x={record(own)} name="arm-a" against="arm-b" other={other} colour="red" onArm={nothing} />
  );
  it("leads with the net, its rows add up, and it names both lines", () => {
    const out = text(card());
    expect(out).toContain("+$80.00 net 4 condors in 3 sessions");
    expect(out).toContain("Before fees +$110.00 Fees -$30.00 Net +$80.00");
    expect(out).toContain("Condors that made money 75%");
    expect(out).toContain("Furthest below its high -$60.00");
    expect(out).toContain("Worst session, Dec 1 -$60.00");
    expect(out).toContain("arm-b, the arm it is read against");
    expect(links(html(card()))).toEqual(["/meic/performance", "/meic/history"]);
  });

  it("reads n/r where a condor's fees were never recorded, never zero", () => {
    const out = text(card({ net: null, fees: null, perCondor: null, outcomes: null, days: [DAYS[0]!, day("2026-12-01", null)] }));
    expect(out).toContain("n/r net");
    expect(out).toContain("Fees n/r Net n/r");
    expect(out).toContain("Furthest below its high n/r");
    expect(out).toContain("fees missing");
    expect(out).not.toContain("$0.00");
  });

  it("says why the other arm is not there", () => {
    expect(text(card({}, [row("2026-12-01", 15, 40)]))).toContain("arm-b too large to draw");
    expect(text(card({}, []))).toContain("arm-b closed nothing in these sessions");
    expect(text(card({}, null))).toContain("arm-b could not be read");
    expect(text(card({}, null))).not.toContain("the arm it is read against");
    expect(text(card({}, undefined))).not.toMatch(/arm-b (too|closed|could)/);
  });
});

describe("against the arm its settings name", () => {
  const card = (c: MeicChange, guide: MeicGuideArm | null = guideArm()) => <AgainstCard c={c} guide={guide} needed={10} onArm={nothing} />;
  it("is found among the arms running and the ones over", () => {
    const x = { changes: [change()], past: [change({ arm: "gone", state: "retired" })] } as never;
    expect(changeOf(x, "arm-a")?.against).toBe("arm-b");
    expect(changeOf(x, "gone")?.state).toBe("retired");
    expect(changeOf(x, "control")).toBeNull();
    expect(changeOf(undefined, "arm-a")).toBeNull();
  });

  it("gives the question, the gap with its range, and what is set differently", () => {
    const out = text(card(change()));
    expect(out).toContain("Against arm-b");
    expect(out).toContain("Are three better than one? It sells up to three.");
    expect(out).toContain("Gap per condor +$12.50");
    expect(out).toContain("better, the whole 95% range");
    expect(out).toContain("Sessions to a decision enough now");
    expect(out).toContain("Setting arm-b arm-a Condors a day, target 1 3");
    expect(text(card(change({ range: [-4, 21], reading: "leaning", toGo: 8 })))).toContain("can't tell, the 95% range holds zero");
    expect(text(card(change({ range: [-4, 21], reading: "leaning", toGo: 8 })))).toContain("about 8 more");
  });

  it("holds the gap back under the sessions it needs", () => {
    const few = change({ sessions: 9, reading: "too_early", toGo: null });
    expect(text(card(few))).toContain("Gap per condor too early");
    expect(text(card(few))).not.toContain("+$12.50");
    expect(text(card(change({ sessions: 0, gap: null, range: null, reading: "too_early", toGo: null })))).toContain("10 at least");
    const over = text(card({ ...few, state: "retired" }, null));
    expect(over).toContain("Gap per condor too few sessions");
    expect(over).toContain("no longer running");
    expect(over).not.toContain("Sessions to a decision");
  });
});

describe("its net by session", () => {
  const card = (rows: MeicSessionRow[], over: Partial<Parameters<typeof DaysCard>[0]> = {}) => (
    <DaysCard
      rows={rows}
      marks={[{ date: "2026-12-04", early_close: true } as never]}
      marksFailed={false}
      today="2026-12-27"
      clock="12:00"
      ended={false}
      alone={false}
      name="arm-a"
      colour="red"
      onOpen={nothing}
      onArm={nothing}
      {...over}
    />
  );
  it("counts the sessions that made money and names the best and worst", () => {
    const out = text(card([row("2026-12-03", 40), row("2026-12-01", -60), row("2026-11-30", 100)]));
    expect(out).toContain("2 of 3 sessions made money best Nov 30, worst Dec 1");
    expect(out).toContain("half day");
    expect(text(card([row("2026-12-01", null)]))).toContain("n/r sessions made money");
  });

  it("stops a week past the last trade, and keeps the newest eight weeks", () => {
    const early = text(card([row("2026-12-01", 5)]));
    expect(early).toContain("Dec 7");
    expect(early).not.toContain("Dec 14");
    expect(early).not.toContain("newest 8 weeks");
    const long = text(card([row("2026-12-22", 5), row("2026-10-01", 5)]));
    expect(long).toContain("newest 8 weeks");
    expect(long).not.toContain("Sep 28");
  });
});

const reading = (over: Partial<ArmBacktestReading> = {}, r: Record<string, unknown> = {}): ArmBacktestReading =>
  ({
    module: "meic",
    arm: "arm-a",
    unit: "session",
    matches: [],
    chosen: { run: "made-up run", run_arm: "x", window: "w", first: null, last: "9999-12-31", sessions: 400 },
    paper_from: "2026-11-30",
    withheld: false,
    error: null,
    reading: {
      state: "inside",
      licensed: false,
      reference: {
        trades: 400,
        first: "2020-01-02",
        last: "2026-11-30",
        mean: 3,
        band: [1, 2, 3].map((k) => ({ k, p10: -50 * k, p50: 3 * k, p90: 50 * k })),
      },
      paper: {
        mean: 27,
        counts: { inside: 2 },
        band_at: { p10: -150, p90: 150 },
        rows: [100, 40, 80].map((running) => ({ running })),
      },
      ...r,
    },
    ...over,
  }) as unknown as ArmBacktestReading;

describe("against its backtest", () => {
  const card = (d: ArmBacktestReading | undefined, over: { begun?: boolean; narrowed?: boolean; failed?: string } = {}) => (
    <BacktestCard
      q={{ data: d, failed: over.failed ?? null }}
      name="arm-a"
      colour="red"
      begun={over.begun ?? true}
      narrowed={over.narrowed ?? false}
    />
  );
  it("says where the record stands on the run's paths", () => {
    const out = text(card(reading()));
    expect(out).toContain("Inside its usual range after 3 sessions, 8 in 10 backtest paths ended between -$150.00 and +$150.00");
    expect(out).toContain("Sessions inside the usual day 2 of 3");
    expect(out).toContain("Jan 2020 to Nov 2026");
    expect(html(card(reading()))).toContain("/backtest/runs?run=made-up%20run");
    expect(text(card(reading({}, { state: "too_few" })))).toContain("Too early to say");
  });

  it("shows no figure of a licensed run while licensed results are off", () => {
    const out = html(card(reading({ withheld: true, reading: null })));
    expect(plain(out)).toContain("Licensed results are off");
    expect(out).not.toMatch(/\$|made-up|400|2020/);
  });

  it("has a sentence for every other answer", () => {
    expect(text(card(reading({ chosen: null, reading: null })))).toContain("No backtest has these settings");
    expect(text(card(reading({ error: "made-up trouble" })))).toContain("made-up trouble");
    expect(text(card(undefined, { failed: "down" }))).toContain("it could not be read: down");
    const early = text(card(reading(), { begun: false }));
    expect(early).toContain("Ready for its first session");
    expect(early).not.toContain("Net per session");
    const none = reading({}, { state: "too_few", paper: { rows: [], mean: null } });
    expect(text(card(none))).toContain("0 sessions to compare none closed since Nov 30");
  });

  it("says when it cannot follow the symbol or era picked", () => {
    expect(text(card(reading(), { narrowed: true }))).toContain("does not follow the pick");
    expect(text(card(reading()))).not.toContain("does not follow the pick");
  });
});

describe("what made and lost the money", () => {
  const card = (t: AttributionTotals | null, over: Partial<AttributionArmResult> = {}) => (
    <MoneyCard
      q={{
        data: { ok: true, read: true, reason: null, error: null, data: t === null ? null : { totals: t }, ...over } as never,
        failed: null,
      }}
      x={record()}
      name="arm-a"
      colour="red"
      onArm={nothing}
    />
  );
  it("uses plain names on the rows, down to the record's own net", () => {
    const out = text(card(totals()));
    expect(out).toContain("Time passing each option loses value by the minute +$300.00 +$75.00");
    expect(out).toContain("Big moves losses speed up as a strike gets near -$140.00 -$35.00");
    expect(out).toContain("Net +$80.00 +$20.00");
    expect(out).toContain("all 4 condors read");
    expect(out).not.toMatch(/\b(theta|gamma|vega|vanna)\b/i);
  });

  it("says which condors are missing from it", () => {
    const out = text(card(totals({ trades: 3, notPricedYet: 1, overBound: 2, lowCoverage: 1 })));
    expect(out).toContain("3 of 4 read");
    expect(out).toContain("Net of those read not the record's net +$81.00 +$27.00");
    expect(out).toContain("2 poorly explained");
    expect(out).toContain("1 thinly quoted");
    expect(text(card(totals({ trades: 0, notPricedYet: 4 })))).toContain("wait for tonight's job");
    expect(text(card(null, { ok: false, error: "made-up trouble" }))).toContain("made-up trouble");
  });
});

const rail = (over: Partial<ArmRailEntry> = {}): ArmRailEntry => ({
  arm: "arm-a",
  attempts: 40,
  fills: 1,
  sessionsSeen: 4,
  sessionsWithFills: 3,
  resolvedToday: null,
  doubleStoppedToday: null,
  refusals: { cadence_blocked: 9 },
  refusalDetails: { outside_entry_window: 30, cadence_blocked: 9 },
  lastRefusal: null,
  lastAttemptTs: null,
  lastFillTs: null,
  ...over,
});
const checks = (a: ArmRailEntry[]): AttemptsPayload => ({
  mode: "paper",
  module: "meic",
  tradeDate: "2026-12-03",
  breaks: [],
  arms: a,
  timeline: [],
  blockedByStrike: {},
});
const book = (n: number) => ({ tradeDate: "2026-12-03", condors: Array.from({ length: n }) }) as unknown as MeicOpenBook;

describe("the last session", () => {
  const card = (a: ArmRailEntry[], over: { past?: boolean; open?: MeicOpenBook; rows?: MeicSessionRow[] } = {}) => (
    <LastCard
      q={{ data: checks(a), failed: null }}
      open={over.open}
      rows={over.rows ?? [row("2026-12-03", 40)]}
      name="arm-a"
      colour="red"
      alone={false}
      past={over.past ?? false}
      onArm={nothing}
      onForest={nothing}
    />
  );
  it("counts what it sold and the checks inside its entry times", () => {
    const out = text(card([rail()], { open: book(0) }));
    expect(out).toContain("1 condor sold Dec 3, net +$40.00");
    expect(out).toContain("Checks inside its entry times 10");
    expect(out).toContain("nothing open");
    expect(links(html(card([rail()])))).toEqual(["/meic/attempts", "/meic/positions", "/meic/forest"]);
    expect(text(card([rail()], { open: book(2) }))).toContain("Open now 2");
    expect(text(card([rail()]))).not.toContain("nothing open");
  });

  it("says a half day is one, and that an arm was not checked", () => {
    const half = rail({ fills: 0, attempts: 40, refusalDetails: { outside_entry_window: 30, half_day_no_entries: 10 } });
    expect(text(card([half], { rows: [row("2026-12-01", 4)] }))).toContain("Nothing sold on Dec 3 A half day");
    expect(text(card([half], { rows: [row("2026-12-01", 4)] }))).toContain("last closed a condor on Dec 1");
    const mixed = rail({
      fills: 0,
      attempts: 40,
      refusalDetails: { outside_entry_window: 30, half_day_no_entries: 4, cadence_blocked: 6 },
    });
    expect(text(card([mixed]))).toContain("0 condors sold");
    expect(text(card([]))).toContain("It has not been checked here");
  });

  it("does not say what a stopped arm holds now", () => {
    const out = text(card([rail()], { past: true, open: book(0) }));
    expect(out).not.toContain("Open now");
    expect(out).not.toContain("nothing open");
  });
});

describe("the rest of it", () => {
  const card = (regime: Parameters<typeof RestCard>[0]["regime"]) => (
    <RestCard
      x={record()}
      report={{ data: { own: { sorted: { worst: { share: 0.4 } } } } as never, failed: null }}
      regime={regime}
      attempts={{ data: checks([rail()]), failed: null }}
      name="arm-a"
      colour="red"
      onArm={nothing}
    />
  );
  it("gives one figure for each tab and opens it", () => {
    const paper = card({ data: { status: "missing" } as never, failed: null });
    expect(links(html(paper))).toEqual(["exits", "regime", "report", "costs", "attempts", "history"].map((t) => `/meic/${t}`));
    const out = text(paper);
    expect(out).toContain("1 of 4 condors lost");
    expect(out).toContain("40% of its losses in the worst tenth");
    expect(out).toContain("$7.50 a condor");
    expect(out).toContain("75% of sessions with an entry");
    expect(links(html(card(null)))).not.toContain("/meic/regime");
  });
});

it("shows an arm that has not begun its question and first session, with no money", () => {
  const a = guideArm({ first: null, started: false, starts: "2027-01-04" });
  const out = text(<TestCard a={a} colour="red" onArm={nothing} />);
  expect(out).toContain("not started");
  expect(out).toContain("Jan 4 its first session");
  expect(out).toContain("Are three better than one?");
  expect(out).not.toContain("$");
});

it("keeps the arm's own color, but never the other line's gray", () => {
  const x = record();
  expect(colourOf(x, "arm-a")).toBe("var(--arm-1)");
  expect(colourOf(x, "arm-b")).toBe("var(--arm-2)");
  const every = colourOf(null, "arm-a");
  expect([colourOf(x, "control"), colourOf(x, "gone"), colourOf(x, "nobody")]).toEqual([every, every, every]);
  const seven = { ...x, arms: Array.from({ length: 7 }, (_, i) => arm(`arm-${String(i)}`)) };
  expect(colourOf(seven, "arm-6")).toBe(every);
});

describe("the page", () => {
  const scope = { day: null, symbol: "XSP", profile: "arm-a", era: "sample" };
  const page = (ready: boolean, mode: "paper" | "live" = "paper") => (
    <MeicArmPage
      {...({ mode, day: null, symbol: "XSP", onMode: nothing, onDay: nothing, reasons: [] } as unknown as Parameters<
        typeof MeicArmPage
      >[0])}
      name="arm-a"
      scope={scope}
      usualEra
      ready={ready}
      onArm={nothing}
      onSymbol={nothing}
      onOpen={nothing}
    />
  );
  const asked = (ready: boolean) => {
    const client = new QueryClient();
    html(page(ready), client);
    return client
      .getQueryCache()
      .getAll()
      .map((q) => ({ key: JSON.stringify(q.queryKey), on: (q.options as { enabled?: boolean }).enabled !== false }));
  };

  it("is addressed by the arm's name, under the arms tab", () => {
    expect(meicArmHref("arm-a")).toBe("/meic/arm/arm-a");
    expect(meicArmHref("advised:late window")).toBe("/meic/arm/advised%3Alate%20window");
    expect(railSlide("meic", "arm")).toBe("arms");
  });

  it("asks for nothing scoped until the era is known", () => {
    const scoped = asked(false).filter((q) => q.key.includes("sample"));
    expect(scoped.length).toBeGreaterThanOrEqual(5);
    expect(scoped.filter((q) => q.on)).toEqual([]);
  });

  it("reads every scoped card in the symbol and era picked", () => {
    const scoped = asked(true).filter((q) => q.key.includes("sample"));
    expect(scoped.filter((q) => !q.key.includes("XSP"))).toEqual([]);
    expect(scoped.some((q) => q.on && q.key.includes("attribution"))).toBe(true);
  });

  /** The page with its reads answered: `past` stopped, `run` has a stored run, `calendar` can be asked ahead. */
  const answeredPage = (o: {
    mode?: "paper" | "live";
    past?: boolean;
    run?: boolean;
    calendar?: boolean;
    began?: boolean;
    closed?: boolean;
    lost?: "changes" | "guide";
  }) => {
    const mode = o.mode ?? "paper";
    const client = new QueryClient();
    const one = { day: null, symbol: null, profile: "arm-a", era: "sample" };
    const last = o.past === true ? "2026-12-03" : null;
    const x = o.closed === false ? record({ condors: 0, sessions: 0, days: [], outcomes: null }) : record();
    const guide = {
      error: null,
      arms: o.past === true ? [] : [guideArm(o.began === false ? { first: null, started: false, starts: "2027-01-04" } : {})],
      past: o.past === true ? [{ arm: "arm-a", state: "ended", says: null, first: null, last: null, ended: null, why: null }] : [],
    };
    const c = change(o.past === true ? { state: "retired", settings: [] } : {});
    const at = `mode=${mode}&era=sample`;
    const put = (key: unknown[], data: unknown) => client.setQueryData(key, data);
    put(["meic-record", "record", at, "arm-a"], x);
    put(["meic-guide"], o.lost === "guide" ? { error: "made-up trouble", arms: [], past: [] } : guide);
    put(
      ["meic-changes", "/api/meic/changes?count=since&era=sample"],
      o.lost === "changes"
        ? { error: "made-up trouble", needed: 10, changes: [], past: [] }
        : { error: null, needed: 10, changes: [c], past: [] },
    );
    put(["meic-sessions", mode, null, "arm-a", "sample"], { mode, sessions: o.closed === false ? [] : [row("2026-12-03", 40)] });
    put(["arm-reading", "meic", "arm-a"], o.run === false ? reading({ chosen: null, reading: null }) : reading());
    put(
      ["sessions-ahead", "meic", "arm-a"],
      o.calendar === false ? { error: "no such arm", sessions: [] } : { error: null, sessions: [ahead()] },
    );
    put(["attempts", "meic", mode, last, "arm-a", null, "sample"], checks([rail()]));
    put(["meic-open", mode, { ...one, day: last }], book(0));
    const el = (
      <MeicArmPage
        {...({ mode, day: null, onMode: nothing, onDay: nothing, sessions: [], session: null } as unknown as Parameters<
          typeof MeicArmPage
        >[0])}
        name="arm-a"
        scope={one}
        usualEra
        ready
        onArm={nothing}
        onSymbol={nothing}
        onOpen={nothing}
      />
    );
    return plain(html(el, client));
  };

  it("has every section for an arm trading on paper", () => {
    const out = answeredPage({});
    for (const q of ["How is arm-a doing?", "Is it working?", "Is it trading as its backtest did?", "Where did its money come from?"])
      expect(out).toContain(q);
    expect(out).toContain("What did it just do, and what is coming?");
    expect(out).toContain("The next ten sessions");
    expect(out).toContain("Regime cuts");
  });

  it("speaks of a stopped arm in the past, and reads the last session it closed a condor in", () => {
    const out = answeredPage({ past: true });
    for (const q of ["How did arm-a do?", "Did it work?", "Did it trade as its backtest did?", "What did it do last?"])
      expect(out).toContain(q);
    expect(out).not.toContain("The next ten sessions");
    // Seeded under that day alone, so the card has it only by asking for it.
    expect(out).toContain("1 condor sold Dec 3");
  });

  it("drops a stopped arm's backtest where no run matches, and keeps a running one's", () => {
    expect(answeredPage({ past: true, run: false })).not.toContain("Against its backtest");
    expect(answeredPage({ run: false })).toContain("No backtest has these settings");
  });

  it("has no comparison, backtest or regime line in live, nor the days ahead of an arm only live trades", () => {
    const out = answeredPage({ mode: "live", calendar: false });
    expect(out).toContain("Which days made money?");
    for (const w of ["Against arm-b", "Against its backtest", "Regime cuts", "The next ten sessions"]) expect(out).not.toContain(w);
    expect(answeredPage({ mode: "live" })).toContain("The next ten sessions");
  });

  it("says when a read it leans on failed, rather than dropping the card", () => {
    const changes = answeredPage({ lost: "changes" });
    expect(changes).toContain("Against the other arm");
    expect(changes).toContain("it could not be read: made-up trouble");
    expect(answeredPage({ lost: "guide" })).toContain("cannot say whether it has begun or stopped: made-up trouble");
    expect(answeredPage({})).not.toContain("could not be read");
    // The changes read knows a stopped arm too.
    expect(answeredPage({ lost: "guide", past: true })).toContain("How did arm-a do?");
  });

  it("shows what an arm that has not begun will test, and says when nothing has closed", () => {
    const later = answeredPage({ began: false, closed: false });
    expect(later).toContain("What will arm-a test?");
    expect(later).not.toContain("Its record");
    expect(answeredPage({ closed: false })).toContain("arm-a has closed none on paper");
    expect(answeredPage({ closed: false })).not.toContain("Open its paper record");
    expect(answeredPage({ closed: false, mode: "live" })).toContain("Open its paper record");
  });
});

it("knows the symbol a session's book was in only where the arm traded one", () => {
  const arms = (...symbols: string[]) =>
    ({ arms: [...symbols.map((symbol) => ({ arm: "arm-a", symbol })), { arm: "arm-b", symbol: "SPX" }] }) as never;
  expect(soleSymbol(arms("XSP"), "arm-a")).toBe("XSP");
  expect(soleSymbol(arms("XSP", "SPX"), "arm-a")).toBeNull();
  expect(soleSymbol(arms(), "arm-a")).toBeNull();
  expect(soleSymbol(undefined, "arm-a")).toBeNull();
});
