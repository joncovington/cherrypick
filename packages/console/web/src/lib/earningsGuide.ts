/**
 * The fixed parts of earnings' help tab, and the words its settings and studies are put in. Every rule's figure
 * comes from the settings (`/api/earnings/guide`) and every study's verdict from the local register.
 */
import type {
  EarningsChange,
  EarningsChanges,
  EarningsGuide,
  EarningsGuideStrategy,
  EarningsGuideTest,
  EarningsRecord,
  StudyRow,
} from "@console/shared";
import { EARNINGS_SLIDES, navGroups, type EarningsSlideId } from "../lightbox/navGroups";
import { fmtCount, plural } from "./format";
import { clock12 } from "./earningsToday";
import { holdOf, judged, saysOf } from "./earningsChanges";
import { sideOf } from "./earningsRecord";

/** What each tab answers. A tab added to the rail without a question here does not compile. */
const ANSWERS: Record<EarningsSlideId, string> = {
  summary: "How did it go?",
  positions: "What is open now?",
  history: "What did the closed trades add up to?",
  decisions: "What did the loop decide?",
  screening: "Who reports soon, and who passes?",
  performance: "Is any strategy clearly making money after costs?",
  costs: "What did costs take?",
  report: "Which trades did better or worse?",
  changes: "Is any change ready to judge?",
  guide: "What is all this?",
};

/** The rail's own groups, each tab with its question. */
export const tabsByGroup = () =>
  navGroups("earnings", EARNINGS_SLIDES).groups.map((g) => ({
    group: g.label ?? "",
    tabs: g.slides.map((t) => ({ ...t, answers: ANSWERS[t.id as EarningsSlideId] })),
  }));

export const WORDS: ReadonlyArray<[word: string, means: string]> = [
  ["Arm", "One set of rules, traded on paper beside the others."],
  ["Credit", "What a trade pays you when it opens."],
  ["Expected move", "The jump the options price in for the report."],
  ["Session", "One trading day."],
  ["Net", "Entry plus exit, less fees, settlement fees and slippage."],
  ["Slippage", "A charge for not filling at the middle price."],
  ["Set apart", "Shown on its own and left out of every total."],
  ["n/r", "Not recorded. It is not zero."],
];

/* --- one condor, made up --------------------------------------------------------------- */

const cents = (v: number) => Math.round(v * 100) / 100;
const [LOW, HIGH] = [80, 120];
/** Each leg with the cash one share of it moved, in and out. */
const LEGS = [
  { word: "Sold the put", strike: 94, entry: 0.9, exit: -0.06 },
  { word: "Sold the call", strike: 106, entry: 0.82, exit: -0.62 },
  { word: "Bought the put", strike: 89, entry: -0.17, exit: 0.01 },
  { word: "Bought the call", strike: 111, entry: -0.13, exit: 0.09 },
].map((l) => ({ ...l, entry: cents(l.entry * 100), exit: cents(l.exit * 100) }));
const total = (of: (l: (typeof LEGS)[number]) => number) => cents(LEGS.reduce((s, l) => s + of(l), 0));
const [ENTRY, EXIT] = [total((l) => l.entry), total((l) => l.exit)];
/** Costs, as sizes: gross less the three is the net. */
const COSTS = { fees: 5.12, settlement: 0, slippage: 6.4 };
const [SELL_PUT, SELL_CALL, BUY_PUT, BUY_CALL] = LEGS.map((l) => l.strike) as [number, number, number, number];

/** What it is worth at expiry with the stock at `price`, before fees. */
export function worthAt(price: number): number {
  const put = Math.min(SELL_PUT - BUY_PUT, Math.max(0, SELL_PUT - price));
  const call = Math.min(BUY_CALL - SELL_CALL, Math.max(0, price - SELL_CALL));
  return cents(ENTRY - (put + call) * 100);
}

export const EXAMPLE = {
  symbol: "HALX",
  soldAt: 100,
  opensAt: 102.1,
  movePct: 6.2,
  legs: LEGS,
  entry: ENTRY,
  exit: EXIT,
  gross: cents(ENTRY + EXIT),
  ...COSTS,
  net: cents(ENTRY + EXIT - COSTS.fees - COSTS.settlement - COSTS.slippage),
  shape: {
    best: worthAt(100),
    worst: worthAt(LOW),
    low: LOW,
    high: HIGH,
    even: [SELL_PUT - ENTRY / 100, SELL_CALL + ENTRY / 100] as const,
    corners: [LOW, BUY_PUT, SELL_PUT, SELL_CALL, BUY_CALL, HIGH].map((p) => [p, worthAt(p)] as const),
    legs: [
      [BUY_PUT, "buy put"],
      [SELL_PUT, "sell put"],
      [SELL_CALL, "sell call"],
      [BUY_CALL, "buy call"],
    ] as const,
  },
};

/** What buying the example back costs at the condor's own target and stop; null where the settings do not say. */
export function exampleLimits(g: Pick<EarningsGuide, "strategies"> | undefined): { target: number | null; stop: number | null } {
  const c = g?.strategies.find((s) => s.strategy === "iron_condor");
  const of = (pct: number | null | undefined, sign: number) => (pct == null ? null : cents(ENTRY * (1 + (sign * pct) / 100)));
  return { target: of(c?.targetPct, -1), stop: of(c?.stopPct, 1) };
}

/* --- the strategies -------------------------------------------------------------------- */

export interface StrategySays {
  /** Its worth at expiry, over a 64 by 32 box. */
  shape: string;
  asks: string;
  does: string;
}
export const SAYS: Record<string, StrategySays> = {
  iron_condor: {
    shape: "0,26 12,26 20,8 44,8 52,26 64,26",
    asks: "Does the stock stay inside the move its options priced?",
    does: "Sells a put one expected move below and a call one above. Buys one further out on each side.",
  },
  iron_fly: {
    shape: "0,28 10,28 32,4 54,28 64,28",
    asks: "Does it move much less than that?",
    does: "Sells a put and a call at today's price. Buys one further out on each side.",
  },
  directional_credit_spread: {
    shape: "0,26 24,26 40,8 64,8",
    asks: "Does it stay away from the side priced richer?",
    does: "Sells one side only, the dearer one, so it breaks even about one expected move away.",
  },
  expected_move_butterfly: {
    shape: "0,24 16,24 32,4 48,24 64,24",
    asks: "Does it land about one move away, on the side option prices pick?",
    does: "Pays to open. Calls above when puts are priced rich, puts below when calls are. In between, no trade.",
  },
};

/** "half the credit", "40% of the credit". */
export const shareOf = (pct: number, what: string): string =>
  pct === 50 ? `half ${what}` : pct === 25 ? `a quarter of ${what}` : pct === 100 ? `all of ${what}` : `${String(pct)}% of ${what}`;

const PAYS = (s: EarningsGuideStrategy) => !s.overnight;
/** Where it takes a gain; null where the settings do not say. */
export function targetWords(s: EarningsGuideStrategy): string | null {
  if (PAYS(s)) return s.widthPct === null ? null : `worth ${shareOf(s.widthPct, "its width")}`;
  return s.targetPct === null ? null : shareOf(s.targetPct, "the credit");
}
export const stopWords = (s: EarningsGuideStrategy): string | null =>
  PAYS(s) ? "none" : s.stopPct === null ? null : shareOf(s.stopPct, "the credit");

/** One answer for every strategy in the column, or that each has its own. */
function together(words: Array<string | null>): string | null {
  const all = new Set(words);
  return all.size === 1 ? [...all][0]! : all.size === 0 ? null : "each its own";
}

export const RETIRED: Record<string, { was: string; why: string }> = {
  atm_calendar: { was: "Sold the near option, bought a later one.", why: "Lost money and rarely won." },
  double_calendar: { was: "The same, on the call and the put side.", why: "Lost money and rarely won." },
  broken_wing_butterfly: {
    was: "A butterfly with one wing wider.",
    why: "Costs took far more of its premium than any other's, and it lost in every period.",
  },
};

/** What a set-apart arm changes, in a sentence. */
export function changeSays(c: Pick<EarningsChange, "kind" | "rule" | "strategy" | "rules">): string {
  if (c.kind === "filter")
    return c.strategy === "iron_condor"
      ? "Skips a name whose past moves vary widely, or whose options look cheap."
      : "Skips a name whose past moves vary widely.";
  const held = holdOf(c.rule);
  if (held !== null) return `Closes once ${plural(held, "session")} have passed, whatever it has made.`;
  if (c.rule === "protect-breakeven") {
    const arms = c.rules.targetPct === null ? "half its target" : shareOf(c.rules.targetPct / 2, "the credit");
    return `Once it has made ${arms}, closes if it falls back to breakeven.`;
  }
  return `${saysOf(c).replace(/^./, (l) => l.toUpperCase())}.`;
}

/* --- what the tests found -------------------------------------------------------------- */

/** The studies of the rules on this page, by the register's own id. */
export const STUDIES: ReadonlyArray<[study: string, label: string]> = [
  ["item31", "Paper's rule, replayed on past reports"],
  ["item67", "The same rule with paper's spread screen"],
  ["item131", "Condor with other short strikes, no stop"],
  ["item132", "Condor with every entry gate added"],
  ["item133", "Can a replay repeat what paper picked?"],
];

export interface Finding {
  label: string;
  word: string;
  tone: "good" | "bad" | "";
  study: string | null;
}

export function studyFindings(rows: ReadonlyArray<Pick<StudyRow, "study" | "status" | "provisional">>): Finding[] {
  return STUDIES.flatMap(([study, label]) => {
    const row = rows.find((r) => r.study === study);
    if (row === undefined) return [];
    const word = row.provisional ? "provisional" : row.status.replace(/_/g, " ");
    return [{ label, word, tone: word === "passed" ? "good" : word === "failed" ? "bad" : "", study } as const];
  });
}

/** Paper's own record: where the module's ranges for the strategies still trading sit against zero. */
export function recordFinding(x: Pick<EarningsRecord, "shares" | "arms" | "error">): Finding {
  const retired = new Set(x.arms.filter((a) => a.retired).map((a) => a.arm));
  const sides = x.shares.filter((s) => !retired.has(s.arm)).map(sideOf);
  const n = (side: string) => sides.filter((s) => s === side).length;
  const [up, down] = [n("up"), n("down")];
  const of = fmtCount(sides.length);
  const [word, tone] =
    x.error !== null
      ? (["not read", ""] as const)
      : up > 0
        ? ([`${fmtCount(up)} of ${of} above zero`, "good"] as const)
        : down > 0
          ? ([`${fmtCount(down)} of ${of} below zero`, "bad"] as const)
          : (["still open", ""] as const);
  return { label: "Paper's own record", word, tone, study: null };
}

export function changesFinding(x: Pick<EarningsChanges, "changes" | "error">): Finding {
  const done = x.changes.filter(judged);
  const passed = done.filter((c) => c.status === "pass").length;
  const word =
    x.error !== null
      ? "not read"
      : x.changes.length === 0
        ? "none running"
        : done.length === 0
          ? "not scored"
          : passed > 0
            ? `${fmtCount(passed)} of ${fmtCount(x.changes.length)} passed`
            : `${fmtCount(done.length)} of ${fmtCount(x.changes.length)} failed`;
  return { label: "The set-apart tests now running", word, tone: passed > 0 ? "good" : done.length > 0 ? "bad" : "", study: null };
}

/** The card's one line: how many of the findings are good. */
export function foundLead(found: readonly Finding[]): { value: string; unit: string; words: string } {
  const good = found.filter((f) => f.tone === "good").length;
  return good === 0
    ? { value: "No edge shown", unit: "", words: "no rule on this page has passed a test" }
    : { value: fmtCount(good), unit: `of ${fmtCount(found.length)} passed`, words: "a pass is one test, not a promise" };
}

/* --- the clock, the screen, the exits --------------------------------------------------- */

export interface ClockRow {
  name: string;
  note: string | null;
  normal: string;
  half: string;
}
export function clockRows({ clock }: Pick<EarningsGuide, "clock">): ClockRow[] {
  const { normal, half } = clock;
  const both = (name: string, at: string, about = ""): ClockRow => ({
    name,
    note: null,
    normal: about + clock12(at),
    half: about + clock12(at),
  });
  const enter = (d: typeof normal) =>
    d.enter === null ? "none" : `${clock12(d.enter.from).replace(/ [AP]M$/, "")}–${clock12(d.enter.to)}`;
  return [
    ...(clock.firstPass === null ? [] : [both("First pass over coming reports; it decides no entry", clock.firstPass, "~")]),
    both("Prices only, no exits", clock.prices),
    both("Exits start", clock.exits),
    {
      name: "Expiry close",
      note: "Anything expiring today is closed",
      normal: clock12(normal.expiryClose),
      half: clock12(half.expiryClose),
    },
    // The scan takes the loop from its first minute, so exits stop there where that comes first.
    {
      name: "Exits stop",
      note: "On a normal day the entry scan takes over",
      normal: clock12(normal.enter !== null && normal.enter.from < normal.lastCheck ? normal.enter.from : normal.lastCheck),
      half: clock12(half.lastCheck),
    },
    { name: "Screen and enter", note: "Names reporting before the next open", normal: enter(normal), half: enter(half) },
    { name: "Market closes", note: null, normal: clock12(normal.close), half: clock12(half.close) },
  ];
}

const TESTS: Record<EarningsGuideTest, [name: string, least: (v: number) => string]> = {
  avg_volume: ["Shares traded", (v) => `${fmtCount(v)} a day or more`],
  winrate: ["Past reports", (v) => `The move stayed inside its priced range on ${String(v)}% or more`],
  iv_rv_ratio: ["Option prices", (v) => `At least ${String(v)} times the stock's usual moves`],
  market_cap: ["Company size", (v) => `$${fmtCount(v / 1e9)} billion or more`],
  combined_option_volume: ["Options traded", (v) => `${fmtCount(v)} contracts or more`],
};

/** Each test with what it asks. A figure the strategies do not share reads "set per strategy", and one from a file
 *  that could not be read is null. */
export function screenRows({ screen: s, read }: Pick<EarningsGuide, "screen" | "read">): Array<[string, string | null]> {
  const said = (v: number | null, words: (v: number) => string) => (v !== null ? words(v) : read ? "Set per strategy" : null);
  const move = said(s.minMovePct, (v) => `${String(v)}% or more`);
  return [
    ["When it reports", "After today's close, or before the next open"],
    ["Liquidity", "On the suite's tradable list, with weekly options"],
    ["Price", said(s.minPrice, (v) => `$${String(v)} or more`)],
    ["Expected move", s.flyMinDollars === null || move === null ? move : `${move}; the fly asks $${s.flyMinDollars.toFixed(2)} or more`],
    ["Nearest expiry", said(s.maxDays, (v) => `Within ${plural(v, "day")}`)],
    ["Near against later", "Near dates priced above later ones (not the butterfly)"],
    ["Past moves", "Not too scattered, where known (not the butterfly)"],
    ["Quotes", "Enough open contracts, and bid close to ask"],
    ...s.more.map(({ test, min }): [string, string | null] => [TESTS[test][0], said(min, TESTS[test][1])]),
    ["One strategy only", "The fly needs a strike close to the price; the credit spread, one side clearly dearer"],
    ["Risk", said(s.riskPct, (v) => `One contract may lose ${String(v)}% of the paper account at most`)],
  ];
}

const NTH = ["", "First", "Second", "Third", "Fourth", "Fifth"];
export interface EndRow {
  /** Null for the two that are not in the order. */
  n: number | null;
  /** The module's own word for it; null for the two that are not in the order. */
  reason: string | null;
  name: string;
  says: string;
  /** What it does to those that take a credit, and to the butterfly; null where the settings do not say. */
  credit: string | null;
  pays: string | null;
}
/** The words that mean a rule leaves the trade alone. */
export const IDLE = new Set(["does not apply", "no stop", "waits"]);

/** The rules in the order the module tries them (`management.evaluate`). */
export function endRows(g: Pick<EarningsGuide, "strategies" | "clock" | "ends">): EndRow[] {
  const { ends, clock } = g;
  const credit = g.strategies.filter((s) => s.overnight);
  const pays = g.strategies.filter(PAYS);
  const made = (words: string | null) => (words === null || words === "each its own" ? words : `${words} made`);
  const lost = (words: string | null) => (words === null || words === "each its own" ? words : `${words} lost`);
  const last = ends.pinMinutes === 60 ? "last hour" : `last ${plural(ends.pinMinutes, "minute")}`;
  const at = (hhmm: string) => clock12(hhmm);
  const rows: Array<Omit<EndRow, "n">> = [
    {
      reason: "expiry_close",
      name: "Expiry day",
      says: `${at(clock.normal.expiryClose)} on the day any leg expires, whatever it has made. ${at(clock.half.expiryClose)} on a half day.`,
      credit: "closes",
      pays: "closes",
    },
    {
      reason: "pin_risk",
      name: "Near a sold strike",
      says: `In the ${last} of expiry day, the price is within $${String(ends.pinDollars)} of a strike it sold.`,
      credit: "closes",
      pays: "closes",
    },
    { reason: "entry_session", name: "Day of entry", says: "Nothing else acts until the next session.", credit: "waits", pays: "waits" },
    {
      reason: "assignment_risk",
      name: "Early assignment risk",
      says: "A sold option is likely to be exercised early.",
      credit: "closes",
      pays: "closes",
    },
    {
      reason: "profit_target",
      name: "At target",
      says: "It has made enough.",
      credit: made(together(credit.map(targetWords))),
      pays: together(pays.map(targetWords)),
    },
    { reason: "stop_loss", name: "At stop", says: "It has lost enough.", credit: lost(together(credit.map(stopWords))), pays: "no stop" },
    {
      reason: "max_hold",
      name: `${NTH[ends.sessions] ?? `${String(ends.sessions)}th`} session`,
      says: "Time is up.",
      credit: "closes",
      pays: "does not apply",
    },
    {
      reason: "pead_loser",
      name: "Losing the first morning",
      says: "At or below breakeven at the first check after the report.",
      credit: ends.firstMorning ? "closes" : "does not apply",
      pays: "does not apply",
    },
  ];
  const wait = `waits up to ${String(ends.patience)} min`;
  return [
    ...rows.map((r, i) => ({ ...r, n: i + 1 })),
    {
      n: null,
      reason: null,
      name: "Quotes too wide to trust",
      says: "A close is held back. The expiry close never is.",
      credit: wait,
      pays: wait,
    },
    {
      n: null,
      reason: null,
      name: "Left open past expiry",
      says: "Should not happen: the expiry close comes first.",
      credit: "settled at its worth",
      pays: "settled at its worth",
    },
  ];
}

const NUMBERS = ["no", "one", "two", "three", "four", "five", "six", "seven"];
export const numberWord = (n: number): string => NUMBERS[n] ?? fmtCount(n);
