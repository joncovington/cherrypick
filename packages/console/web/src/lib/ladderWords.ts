import type { LadderFundLevels, LadderRule } from "@console/shared";

/** The ladder's words shared by its tabs. An arm goes by what it does; its config name is on its own page. */

const ARMS: Record<string, string> = {
  "live-shadow": "Live's paper twin",
  session: "Every session",
  "session-decay": "Every session, target falls",
  "close-reset": "Every close",
  chain: "From the last lot",
  once: "One lot a session",
  decay: "One lot a session, target falls",
};

/** The arm in plain words; one the console has no words for keeps its config name. */
export const armWords = (arm: string): string => ARMS[arm] ?? arm;

/** A fraction of the settings as a percent, to the hundredth: 0.07 is "7%", 0.0325 "3.25%". */
export const pct = (v: number): string => `${String(Math.round(v * 10000) / 100)}%`;

/** The funds an arm buys and sells by a drop and gain of its own, a phrase each: "TQQQ: 4% under, 2% over cost". */
export const ownLevels = (levels: LadderFundLevels | undefined): string[] =>
  Object.entries(levels ?? {}).map(([fund, x]) => `${fund}: ${pct(x.drop)} under, ${pct(x.gain)} over cost`);

type Side = "drop" | "gain";
const SAID: Record<Side, string> = { drop: "under", gain: "over cost" };

/** The drop or gain an arm's rule is said by, and each fund it trades at another ("TQQQ: 4% under"). An arm whose
 *  listed funds all share one of their own is said by that one: the arm's applies to none of them. */
export function ruleSide(rule: Pick<LadderRule, "drop" | "target" | "levels" | "symbols">, side: Side): { flat: number; own: string[] } {
  const arms = side === "drop" ? rule.drop : rule.target.gain;
  const levels = Object.entries(rule.levels ?? {});
  const listed = (rule.symbols ?? []).map((f) => rule.levels?.[f]?.[side]);
  const shared = listed[0] !== undefined && listed.every((v) => v === listed[0]) ? listed[0] : arms;
  return { flat: shared, own: levels.filter(([, x]) => x[side] !== shared).map(([f, x]) => `${f}: ${pct(x[side])} ${SAID[side]}`) };
}

const ENTRIES: Record<string, string> = { session: "session", once: "once", chain: "chain", close_reset: "close-reset" };
/** A buy rule and its target in the arms' own words: "Every session, target falls". */
export const ruleName = (entry: string, target: string): string =>
  `${armWords(ENTRIES[entry] ?? entry)}${target === "decay" ? ", target falls" : ""}`;

const ORDER = Object.keys(ARMS);

/** Live's twin first, then by rule; an arm with no words of its own goes last, in the order it came. */
export function byArmOrder<T extends { arm: string }>(rows: readonly T[]): T[] {
  const at = (arm: string) => (ORDER.includes(arm) ? ORDER.indexOf(arm) : ORDER.length);
  return [...rows].sort((a, b) => at(a.arm) - at(b.arm));
}

/** What keeps a step from buying, as a chip and its hover text. */
const WAITS: Record<string, [string, string]> = {
  name_cap_full: ["waits for a sale", "Every lot place for this fund is taken. No buy rests at this price until a lot sells."],
  arm_cap_full: ["waits for a sale", "Every lot place is taken. No buy rests at this price until a lot sells."],
  group_cap_full: [
    "waits for a sale",
    "Every lot place for funds that move together is taken. No buy rests at this price until a lot sells.",
  ],
  dollar_ceiling: ["waits for a sale", "This lot would take the open lots past the dollar limit. No buy rests here until a lot sells."],
  over_cap: ["waits for a sale", "The account has no room for another lot, so no live buy rests until a lot sells."],
  ladder_off: ["switched off", "This fund's live ladder is switched off. It buys nothing; its lots keep their sells."],
  lot_too_small: ["lot too small", "A lot at this price is fewer shares than the smallest it may buy."],
  half_day_no_entries: ["half day, no buys", "The market closes early that day, so the ladder buys nothing. Open lots can still sell."],
};

export const waitWords = (reason: string): [string, string] => WAITS[reason] ?? [reason.replace(/_/g, " "), "The module gave this reason."];

const SKIPS: Record<string, string> = {
  name_cap_full: "full",
  arm_cap_full: "full",
  group_cap_full: "full",
  dollar_ceiling: "at its dollar limit",
  lot_too_small: "lot too small",
  half_day_no_entries: "half day",
  no_reference_close: "no close to price from",
};

/** Why an arm skipped a fund, in a chip's words: "SOXL full". */
export const skipChip = (symbol: string, reason: string): string => `${symbol} ${SKIPS[reason] ?? reason.replace(/_/g, " ")}`;

const STEP_SIZES = [0.01, 0.02, 0.05, 0.1, 0.2, 0.5, 1, 2, 5, 10, 20, 50, 100, 200, 500];

/** A price scale's marks: both ends round, four steps at most, everything in `prices` inside it. */
export function priceTicks(prices: readonly number[]): number[] {
  if (prices.length === 0) return [];
  const lo = Math.min(...prices);
  const hi = Math.max(...prices);
  for (const step of STEP_SIZES) {
    const a = Math.floor(lo / step + 1e-9);
    const b = Math.max(a + 1, Math.ceil(hi / step - 1e-9));
    if (b - a <= 4) return Array.from({ length: b - a + 1 }, (_, i) => Math.round((a + i) * step * 100) / 100);
  }
  return [lo, hi];
}
