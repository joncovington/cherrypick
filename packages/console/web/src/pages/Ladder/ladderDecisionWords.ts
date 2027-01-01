import type { LadderArmStep, LadderDecisions, LadderLiveStep, LadderLogEntry, LadderOrderRow, LadderWatchGap } from "@console/shared";
import { clock12 } from "../../lib/earningsToday";
import { fmtCash, plural } from "../../lib/format";
import { waitWords } from "../../lib/ladderWords";

/**
 * The words of the ladder's decisions tab. Pure: the module says what happened and why (`cli decisions`);
 * this file spells it.
 */

const p2 = (v: number | null | undefined): string => (v == null ? "n/r" : v.toFixed(2));
const at12 = (hm: string | null): string => (hm === null ? "n/r" : clock12(hm));
const spaced = (code: string): string => {
  const s = code.replace(/_/g, " ");
  return s.charAt(0).toUpperCase() + s.slice(1);
};

/** Why no lot was bought, in a few words. */
export const REASONS: Record<string, string> = {
  name_cap_full: "At its lot cap for the fund",
  arm_cap_full: "At its lot cap across funds",
  total_cap_full: "At its lot cap across funds",
  group_cap_full: "At the cap for funds that move together",
  dollar_ceiling: "At its dollar limit",
  over_cap: "No room in the account for another lot",
  ladder_off: "This fund's live ladder is off",
  lot_too_small: "Lot too small",
  no_reference_close: "No close to price from",
  no_fresh_quote: "No fresh quote",
  breaker_no_mark: "No price for a held lot",
  drawdown_breaker: "Open lots past the loss limit",
  halted: "The halt flag was up",
  on_halt_invalid: "The halt setting didn't read",
  disarming: "It was being switched off",
  switched_off: "Live was switched off",
  half_day_no_entries: "Half day, no buys",
  after_disarm_at: "Buying hours over",
  before_session_start: "Before buying hours",
  unarmed: "Not armed",
  not_armed: "Not armed",
  not_armed_symbol: "Fund added after arming",
  limits_invalid: "The live limits are not valid",
  ended_today: "That order had already ended today",
  waiting_for_cancel: "Waiting for an old order to cancel",
  settled_cash_short: "Not enough settled cash",
  cash_unreadable: "Cash could not be read",
  positions_unreadable: "Positions could not be read",
  positions_shortfall: "The broker held fewer shares",
  suspected_split: "The shares looked split",
  splits_invalid: "A split in the config is not valid",
  resting: "A buy rested and did not fill",
  no_check: "No check ran",
  broker_unread: "The broker could not be read",
  not_recorded: "Not recorded",
};
export const reasonWords = (code: string): string => REASONS[code] ?? spaced(code);

const ALERTS: Record<string, string> = {
  hospital: "A lot is open past its alert age",
  partial_buy: "Only part of a buy filled",
  partial_sell: "Only part of a lot sold",
  partial_sell_review: "Part of a lot sold; it waits for a person",
  sell_filled_for_no_open_lot: "A sell filled that matches no open lot",
  sell_ended_repeatedly: "A sell ended unfilled three times and is not placed again",
  orphan_sell: "A sell rests for a lot the ladder does not hold",
  no_whole_shares_after_split: "A split left under one share",
  split_leaves_no_whole_share: "A split left under one share",
  disarm_slow: "Switching off is waiting on a resting buy",
  disarm_in_dry_run: "Switched off in dry run; a resting buy was left",
  lot_without_sell: "A buy filled while live was off; the lot has no sell",
};
export const alertWords = (code: string): string => ALERTS[code] ?? reasonWords(code);

const SOLD_AT: Record<string, string> = {
  target_gain: "At its gain target.",
  target_breakeven: "At breakeven after fees.",
  target_floor: "At its floor price.",
};
const CANCELS: Record<string, string> = {
  not_wanted: "The plan no longer wanted it.",
  blocked: "Buys for this fund were stopped.",
  terms_changed: "To place it again at a new price or size.",
  duplicate: "A second sell on the same lot.",
  after_disarm_at: "The day's buying hours ended.",
  disarming: "The ladder was switched off.",
  switched_off: "Live was switched off.",
};

/** "253 checks, to 2:40 PM", or nothing for one check. */
const checksWords = (e: Pick<LadderLogEntry, "checks" | "to">): string =>
  e.checks !== null && e.checks > 1 ? `${plural(e.checks, "check")}${e.to === null ? "" : `, to ${at12(e.to)}`}.` : "";

export type LogTone = "buy" | "sell" | "warn" | "bad" | "plain";
export interface LogWords {
  kind: string;
  tone: LogTone;
  what: string;
  more: string;
}

const lotOf = (e: LadderLogEntry): string => `${e.shares === null ? "" : `${String(e.shares)} `}${e.symbol ?? ""}`.trim();
const orderOf = (e: LadderLogEntry): string => {
  const prices = e.prices ?? [e.price];
  return e.orders > 1 ? `${e.symbol ?? ""} at ${prices.map(p2).join(", ")}` : `${lotOf(e)} at ${p2(e.price)}`;
};
const side = (e: LadderLogEntry): string => (e.side === "sell" ? "Sell" : "Buy");
/** "Buy", "Sell", or "4 buys". */
const orders = (e: LadderLogEntry): string => (e.orders > 1 ? `${String(e.orders)} ${e.side === "sell" ? "sells" : "buys"}` : side(e));

/** One log entry, in words. */
export function logWords(e: LadderLogEntry, live: boolean): LogWords {
  const checks = checksWords(e);
  const join = (...xs: string[]) => xs.filter((x) => x !== "").join(" ");
  switch (e.kind) {
    case "bought":
      return {
        kind: "bought",
        tone: "buy",
        what: `${lotOf(e)} at ${p2(e.price)}, ${fmtCash(e.value)}`,
        more: live ? "The resting buy filled." : "",
      };
    case "sold":
      return {
        kind: "sold",
        tone: "sell",
        what: `${lotOf(e)} at ${p2(e.price)}, ${e.value === null ? "net n/r" : `${fmtCash(e.value)} net`}`,
        more: e.code === null ? "" : (SOLD_AT[e.code] ?? `${spaced(e.code)}.`),
      };
    case "place":
    case "would_place":
      return {
        kind: "order",
        tone: "plain",
        what: `${orders(e)} ${e.kind === "place" ? "resting" : "it would have placed"}: ${orderOf(e)}`,
        more:
          e.code === "level"
            ? e.orders > 1
              ? "At the next buy steps."
              : "At the next buy step."
            : e.code === "target"
              ? "At the lot's sell price."
              : "",
      };
    case "cancel":
    case "would_cancel":
      return {
        kind: "order",
        tone: "plain",
        what: `${orders(e)} ${e.kind === "cancel" ? "cancelled" : "it would have cancelled"}: ${orderOf(e)}`,
        more: e.code === null || e.code === "" ? "" : (CANCELS[e.code] ?? `${reasonWords(e.code)}.`),
      };
    case "refused": {
      const cancel = e.code?.startsWith("cancel") === true;
      return {
        kind: "refused",
        tone: "bad",
        what: `${cancel ? `Cancel of ${orders(e).toLowerCase()}` : orders(e)} not taken: ${orderOf(e)}`,
        more: join("The broker or a check turned it down.", checks),
      };
    }
    case "no_buy":
      return {
        kind: "no buy",
        tone: "warn",
        what: `${e.symbol === null ? "" : `${e.symbol}: `}${reasonWords(e.code ?? "not_recorded")}`,
        more: join(e.price === null ? "" : `The price was at the ${p2(e.price)} step.`, checks),
      };
    case "alert":
      return {
        kind: "alert",
        tone: "bad",
        what: `${e.symbol === null ? "" : `${e.symbol}: `}${alertWords(e.code ?? "alert")}`,
        more: checks,
      };
    case "split":
      return { kind: "split", tone: "warn", what: `${e.symbol ?? "A fund"}: a lot restated for a split`, more: "" };
    case "positions":
      return {
        kind: "shares",
        tone: "plain",
        what: `${e.symbol ?? "A fund"}: the account holds extra shares`,
        more: join("They are left alone.", checks),
      };
    case "sell_check":
      return { kind: "check", tone: "plain", what: `${e.symbol ?? "A fund"}: the broker was asked if the sell would be taken`, more: "" };
    default:
      return { kind: "note", tone: "plain", what: spaced(e.code ?? e.kind), more: checks };
  }
}

/* ---------------------------------------------------------------- how orders ended */

/** The buy orders' endings, in the order they are drawn. */
export const ENDS = [
  "filled",
  "part_filled",
  "resting",
  "day_end",
  "replaced",
  "full",
  "stopped",
  "cancel_refused",
  "broker",
  "other",
] as const;

/** `end` is the hour the day's buys are cancelled. */
export function endWords(code: string, end: string): string {
  const words: Record<string, string> = {
    filled: "Filled",
    part_filled: "Part filled",
    resting: "Resting now",
    day_end: `Cancelled at ${clock12(end)}`,
    replaced: "Cancelled when the plan moved",
    full: "Cancelled when the account was full",
    stopped: "Cancelled when buys stopped",
    cancel_refused: "Expired after a refused cancel",
    broker: "Ended by the broker",
    other: "Ended, reason not recorded",
  };
  return words[code] ?? spaced(code);
}

/** Orders counted by how they ended, in the drawn order; an ending of no orders is left out. */
export function byEnd(rows: readonly LadderOrderRow[]): Array<[string, number]> {
  const n = new Map<string, number>();
  for (const o of rows) n.set(o.end, (n.get(o.end) ?? 0) + 1);
  const known: readonly string[] = ENDS;
  const rank = (e: string) => (known.includes(e) ? known.indexOf(e) : known.length);
  return [...n.entries()].sort((a, b) => rank(a[0]) - rank(b[0]));
}

/* ---------------------------------------------------------------- the steps */

/** Whether the day's low was at or under a price. */
export const lowReached = (low: number | null, price: number | null): boolean => low !== null && price !== null && low <= price;

/** What happened at one of live's steps: [state, words beside it]. */
export function stepWords(s: LadderLiveStep, low: number | null, steps: readonly LadderLiveStep[], today: boolean): [string, string] {
  if (s.state === "bought") return [`at ${at12(s.at)}`, `${plural(s.shares ?? 0, "share")}, ${fmtCash(s.value)}`];
  if (s.state === "skipped") return [`at ${at12(s.at)}`, s.why === null ? "" : reasonWords(s.why)];
  // What keeps a buy from resting there: a lot cap, once a lot has been bought. On a past day only a half day still says it.
  const waits = s.why !== null && (today || s.why === "half_day_no_entries") ? waitWords(s.why)[0] : "";
  if (low === null) return ["No price", waits];
  if (!lowReached(low, s.price)) return ["Not reached", waits];
  const before = steps.find((x) => x.state === "skipped" && x.step < s.step);
  if (before !== undefined) return ["Reached", `after step ${String(before.step)} was skipped`];
  return ["Reached", today ? "no fill on record yet" : "no lot on record"];
}

/** "Now 2 of 2, full" beside a lot bought; "Holds 1 of 3" where none was. */
export function holdWords(s: LadderArmStep): string {
  if (s.cap === null) return "";
  return `${String(s.held)} of ${String(s.cap)}${s.held >= s.cap ? ", full" : ""}`;
}

const NUMBERS = ["No", "One", "Two", "Three", "Four", "Five", "Six", "Seven", "Eight", "Nine", "Ten"];

/** "Six arms bought SEMX. One arm skipped a buy in TRIQ. No other step was reached." */
export function paperSays(d: Pick<LadderDecisions, "arms" | "funds">): string {
  const count = (symbol: string, has: (s: LadderArmStep) => boolean) =>
    d.arms.filter((a) => a.steps[symbol] !== undefined && has(a.steps[symbol])).length;
  const arms = (n: number) => `${NUMBERS[n] ?? String(n)} ${n === 1 ? "arm" : "arms"}`;
  const said = d.funds.flatMap(({ symbol }) => {
    const [bought, skipped] = [count(symbol, (s) => s.bought > 0), count(symbol, (s) => s.state === "skipped")];
    return [
      ...(bought === 0 ? [] : [`${arms(bought)} bought ${symbol}.`]),
      ...(skipped === 0 ? [] : [`${arms(skipped)} skipped a buy in ${symbol}.`]),
    ];
  });
  // A step the price got to with neither on record is in the table, so the sentence does not deny it.
  const other = d.arms.some((a) =>
    d.funds.some((f) => a.steps[f.symbol]?.state === "waiting" && lowReached(f.low, a.steps[f.symbol]?.price ?? null)),
  );
  if (!other) said.push(said.length === 0 ? "The price reached no arm's step." : "No other step was reached.");
  return said.join(" ");
}

/* ---------------------------------------------------------------- the watching */

const GAPS: Record<string, string> = {
  no_check: "No check was recorded, and neither was the cause.",
  broker_unread: "The broker could not be read, so nothing was placed or cancelled.",
  not_armed: "Not armed: it read the broker and placed nothing.",
  positions_unreadable: "Positions could not be read, so no new buys.",
  cash_unreadable: "Cash could not be read, so no new buys.",
  no_quote: "No fresh quote.",
};
export const gapWords = (kind: string): string => GAPS[kind] ?? spaced(kind);

/** The missed stretches, two notes on the same minutes as one row. */
export function foldGaps(gaps: readonly LadderWatchGap[]): Array<{ from: string; to: string; kinds: string[] }> {
  const out = new Map<string, { from: string; to: string; kinds: string[] }>();
  for (const g of gaps) {
    const key = `${g.from}|${g.to}`;
    const row = out.get(key) ?? { from: g.from, to: g.to, kinds: [] };
    if (!row.kinds.includes(g.kind)) row.kinds.push(g.kind);
    out.set(key, row);
  }
  return [...out.values()];
}
