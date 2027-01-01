import type { LadderGuide, LadderGuideLive, LadderGuidePaper, StudyRow } from "@console/shared";
import { clock12 } from "../../lib/earningsToday";
import { LADDER_SLIDES, type LadderSlideId } from "../../lightbox/navGroups";
import { fmtUsdPlain } from "../../components/summary/kit";
import { armWords, byArmOrder, ownLevels, pct, ruleName } from "../../lib/ladderWords";

/**
 * The words of the ladder's help tab. The rule's figures come from the settings (`cli guide`) and each study's
 * verdict from the local register: none is written here. A figure is null where the settings do not say.
 */

/** Whole dollars without their cents. */
export const dollars = (v: number): string => fmtUsdPlain(v).replace(/\.00$/, "");

/* --- the tests ------------------------------------------------------------------------- */

/** The studies of the ladder, by the register's own id. `whole`: it tested the rule itself for a profit, where the
 *  others tested one change to it. */
export const TESTS: ReadonlyArray<{ item: number; label: string; whole: boolean }> = [
  { item: 26, label: "Daily bars", whole: true },
  { item: 27, label: "A falling target for long holds", whole: false },
  { item: 95, label: "One-minute bars", whole: true },
  { item: 96, label: "Buying overnight too", whole: false },
  { item: 129, label: "Real stock quotes", whole: true },
  { item: 135, label: "One fund alone, with added checks", whole: false },
];
export const OTHERS: ReadonlyArray<{ item: number; label: string }> = [
  { item: 28, label: "The same rule before 2011" },
  { item: 29, label: "Options instead of shares" },
  { item: 76, label: "Covered calls on stuck lots" },
  { item: 102, label: "A call spread to repair stuck lots" },
  { item: 120, label: "The falling target, read forward in paper" },
];

export interface TestRow {
  item: number;
  label: string;
  study: string;
  word: string;
  failed: boolean;
  /** Passed outright; a provisional pass is not one. */
  passed: boolean;
}
type Study = Pick<StudyRow, "study" | "status" | "provisional" | "outcome">;

const STATUS: Record<string, string> = { declared: "still open", running: "still open", observation: "still open" };

export function testRows(tests: ReadonlyArray<{ item: number; label: string }>, rows: readonly Study[]): TestRow[] {
  return tests.flatMap(({ item, label }) => {
    const row = rows.find((r) => r.study === `item${String(item)}`);
    if (row === undefined) return [];
    const provisional = row.provisional || /^provisional/i.test(row.outcome ?? "");
    const word = row.status === "passed" && provisional ? "provisional pass" : (STATUS[row.status] ?? row.status.replace(/_/g, " "));
    return [{ item, label, study: row.study, word, failed: word === "failed", passed: word === "passed" }];
  });
}

/** What the tests of the rule itself come to. A pass on one change to it never counts as an edge. */
export function testsLead(rows: readonly TestRow[]): { value: string; unit: string; words: string } {
  const whole = rows.filter((r) => TESTS.some((t) => t.item === r.item && t.whole));
  const done = whole.filter((r) => r.failed || r.passed);
  const good = whole.filter((r) => r.passed).length;
  if (whole.length === 0) return { value: "No study here", unit: "", words: "no test of this rule is saved on this machine" };
  if (good > 0) return { value: String(good), unit: `of ${String(whole.length)} passed`, words: "a pass is one test, not a promise" };
  if (done.length === 0) return { value: "Not judged", unit: "", words: "no test of this rule saved here has finished" };
  return { value: "No edge shown", unit: "", words: "no test shows the rule makes money" };
}

/* --- the rule --------------------------------------------------------------------------- */

const BUYS: Record<string, (drop: string | null) => Array<string | null>> = {
  session: (d) => [d, "steps under yesterday's close"],
  close_reset: () => ["The same steps, from the latest close"],
  chain: (d) => [d, "under the last lot bought"],
  once: () => ["At most one buy per day"],
};
const ORDER = Object.keys(BUYS);

export interface BuyRow {
  entry: string;
  name: string;
  /** The step first where it is part of the words, then the words; null reads "set per arm". */
  drop: number | null;
  stepped: boolean;
  words: string;
  arms: string[];
}
export function buyRows(paper: LadderGuidePaper): BuyRow[] {
  const rank = (e: string) => (ORDER.includes(e) ? ORDER.indexOf(e) : ORDER.length);
  return [...paper.buys]
    .sort((a, b) => rank(a.entry) - rank(b.entry))
    .map(({ entry, drop }) => {
      const parts = BUYS[entry]?.("") ?? ["This rule has no words here yet"];
      return {
        entry,
        name: ruleName(entry, "fixed"),
        drop,
        stepped: parts.length > 1,
        words: String(parts.at(-1)),
        arms: byArmOrder(paper.arms.filter((a) => a.entry === entry)).map((a) => {
          const own = [...(a.symbols ? [`${a.symbols.join(" and ")} only`] : []), ...ownLevels(a.levels)];
          return own.length === 0 ? armWords(a.arm) : `${armWords(a.arm)} (${own.join("; ")})`;
        }),
      };
    });
}

/* --- the day ---------------------------------------------------------------------------- */

export interface ClockRow {
  at: string;
  /** Read from the settings. */
  set: boolean;
  does: string;
}
/** The day in order. A time from settings that did not read is null, and goes after the ones that did. */
export function clockRows({ paper, live }: Pick<LadderGuide, "paper" | "live">): Array<Omit<ClockRow, "at"> & { at: string | null }> {
  const at = (hm: string | undefined) => (hm === undefined ? null : clock12(hm));
  /** One row where paper and live share the time, or live's is not known; else one each, the earlier first. */
  const both = (ours: string | null, lives: string | null, shared: string, alone: string, livesOwn: string, papersOwn: string) =>
    ours === lives || lives === null
      ? [{ at: ours, set: true, does: lives === null ? alone : shared }]
      : [
          { at: lives, set: true, does: livesOwn },
          { at: ours, set: true, does: papersOwn },
        ].sort((a, b) => minutes(a.at) - minutes(b.at));
  const [start, end] = [at(paper?.hours.start), at(paper?.hours.end)];
  const starts = "Loop starts. Quotes can start later.";
  return [
    ...both(start, at(live?.hours.start), starts, starts, "Live can buy from here.", "Paper starts. Quotes can start later."),
    { at: "9:30 to 4:00", set: false, does: "Regular market hours" },
    ...(paper?.buys.some((b) => b.entry === "close_reset")
      ? [{ at: "4:00 PM", set: false, does: "“Every close” moves its steps, at 1:00 PM on a half day" }]
      : []),
    ...both(
      end,
      at(live?.hours.end),
      "Loop stops. Live cancels waiting buys.",
      "Loop stops.",
      "Live cancels waiting buys.",
      "Paper stops.",
    ),
    { at: "Overnight", set: false, does: "Nothing fills" },
    { at: "Half days", set: false, does: "No new lot. Held lots can sell." },
  ];
}
const minutes = (at: string | null): number => {
  const m = /^(\d+):(\d+) ([AP])M$/.exec(at ?? "");
  return m === null ? Infinity : (Number(m[1]) % 12) * 60 + Number(m[2]) + (m[3] === "P" ? 720 : 0);
};

export const FILLS: ReadonlyArray<[what: string, how: string]> = [
  ["Buy", "The ask reaches the buy step"],
  ["Sell", "The bid reaches the target"],
  ["Price", "The step or target, if crossed since the last quote. The market, if already past it."],
  ["Missed", "A touch shorter than one minute"],
  ["Fees", "No commission. Clearing on each side, regulator fees on the sale."],
];

/* --- what stops a live buy --------------------------------------------------------------- */

export const NEEDS: ReadonlyArray<[what: string, means: string]> = [
  ["Live switched on", "A setting a person writes by hand."],
  ["Signed off by a person", "A written note: who, and when."],
  ["Ladder switched on", "The suite's own switch for this module."],
  [
    "Live armed",
    "For today, or standing until a person disarms it. Disarming stops new buys at once. The loop then cancels waiting buys, and one can still fill first.",
  ],
  ["Account chosen", "One account, shown masked."],
  [
    "Arm, fund and limits valid",
    "The arm must be a running paper arm, the fund on the ladder's list, and every limit a number that works.",
  ],
];

export interface Stop {
  what: string;
  /** The limit's own figures; null where the live settings did not read. */
  limit?: string[] | null;
  /** The words around the figures, one more than there are figures. */
  around?: string[];
  means: string;
  /** The planner's own reasons this covers, so none it can give goes unsaid. */
  codes: readonly string[];
}
export function stops(live: LadderGuideLive | null, freshMinutes: number): Stop[] {
  const figures = (of: (l: LadderGuideLive) => string[]) => (live === null ? null : of(live));
  const halt =
    live === null
      ? "The suite-wide stop is up. Whether a waiting buy is cancelled is a live setting, and those did not read."
      : `The suite-wide stop is up. A waiting buy is ${live.halt_cancels ? "cancelled" : "left as it is"}.`;
  return [
    { what: "Halt flag", means: halt, codes: ["halted"] },
    {
      what: "Halt setting not valid",
      means:
        "The setting for what a halt does to a waiting buy does not read. No new buy, halt or not; a halt still cancels a waiting one.",
      codes: ["on_halt_invalid"],
    },
    { what: "Half day", means: "The market closes early. Waiting buys are cancelled.", codes: ["half_day_no_entries"] },
    {
      what: "Being disarmed",
      means:
        "A person disarmed it, or turned a switch off under a standing arm. Waiting buys are cancelled, and the arm ends once none is left at the broker. Buying again needs a new YES.",
      codes: ["disarming"],
    },
    {
      what: "Live switched off",
      means:
        "A person turned live or its sign-off off. The loop cancels waiting buys and places nothing, so a buy that fills first gets no sell. In a dry run it cancels nothing.",
      codes: ["switched_off"],
    },
    {
      what: "Fund added after arming",
      means: "The arm covers the funds listed when it was given. A new one buys nothing until the ladder is armed again.",
      codes: ["not_armed_symbol"],
    },
    {
      what: "Fund switched off",
      means: "Its live ladder is off in the settings. Waiting buys are cancelled, and its lots keep their sells.",
      codes: ["ladder_off"],
    },
    {
      what: "Outside the hours",
      limit: figures((l) => [clock12(l.hours.start), clock12(l.hours.end)]),
      around: ["", " to ", ""],
      means: "No buy before the first time. At the second, waiting buys are cancelled.",
      codes: ["before_session_start", "after_disarm_at"],
    },
    {
      what: "Lot cap reached",
      limit: figures((l) => [String(l.lots)]),
      around: ["", " open"],
      means: "Per fund, a waiting buy counts as a lot. In all, and across funds that move together, only open lots count.",
      codes: ["name_cap_full", "total_cap_full", "group_cap_full"],
    },
    {
      what: "Dollar ceiling",
      limit: figures((l) => [dollars(l.max_open_dollars)]),
      around: ["", ""],
      means: "Once one more lot would take what the open lots cost past it, every waiting buy is cancelled until a lot sells.",
      codes: ["dollar_ceiling", "over_cap"],
    },
    {
      what: "Loss on open lots",
      limit: figures((l) => [dollars(l.loss_dollars), pct(l.loss_frac)]),
      around: ["", ", ", " of the ceiling"],
      means: "Open lots down this much stop new buys, and waiting buys are cancelled.",
      codes: ["drawdown_breaker"],
    },
    {
      what: "No fresh quote",
      limit: [`${String(freshMinutes)} minutes`],
      around: ["", ""],
      means: "No quote this recent, for the fund or for a lot already held. A waiting buy at a step still wanted stays.",
      codes: ["no_fresh_quote", "breaker_no_mark"],
    },
    { what: "No posted close", means: "There is no close to step down from. A waiting buy stays.", codes: ["no_reference_close"] },
    {
      what: "Lot too small",
      limit: figures((l) => [String(l.min_shares)]),
      around: ["under ", " shares"],
      means: "The lot size buys too few shares at that price.",
      codes: ["lot_too_small"],
    },
    {
      what: "No settled cash",
      means: "A cash account spends only settled money. A waiting buy stays, unless the cash cannot be read: then it is cancelled.",
      codes: ["settled_cash_short", "cash_unreadable"],
    },
    {
      what: "Shares do not match",
      means:
        "The broker holds fewer than recorded, a split looks due or does not read, or the shares cannot be read. Waiting buys are cancelled.",
      codes: ["positions_unreadable", "positions_shortfall", "suspected_split", "splits_invalid"],
    },
    {
      what: "Order already ended",
      means: "The broker ended that buy today, or an old one is still being cancelled.",
      codes: ["ended_today", "waiting_for_cancel"],
    },
    { what: "Broker not answering", means: "Nothing is placed until its orders can be read.", codes: ["broker_unread"] },
    {
      what: "Order left unsure",
      means:
        "The broker never said whether an order went in. No order is sent, sells included, until that is settled. It can need a person.",
      codes: [],
    },
  ];
}

/* --- the tabs and the words -------------------------------------------------------------- */

/** What each tab answers. A tab added to the rail without a question here does not compile. */
const ANSWERS: Record<Exclude<LadderSlideId, "guide">, string> = {
  summary: "What happened today?",
  positions: "What is still waiting to sell?",
  history: "What did sold lots make?",
  arms: "How does each arm buy and sell?",
  decisions: "What did the loop decide, and why?",
  performance: "Is anything clearly making money?",
  costs: "What did fees take?",
  changes: "Is any change ready to judge?",
};
export const TABS = LADDER_SLIDES.flatMap(({ id, label }) => (id === "guide" ? [] : [{ id, label, asks: ANSWERS[id] }]));

export const words = (oldDays: number): Array<[word: string, means: string]> => [
  ["Lot", "One purchase, sold by itself"],
  ["Arm", "One set of rules, with its own record"],
  ["Open lot", "Bought and not yet sold"],
  ["At the bid", "At what a buyer offers now"],
  ["Net", "Entry plus exit, less fees, settlement and slippage. The last two are zero here."],
  ["Old", `Open more than ${String(oldDays)} days. The group's own mark; nothing acts on it.`],
  ["Standing arm", "Armed every trading day until disarmed"],
  ["n/r", "Not recorded or not readable. Not zero."],
];
