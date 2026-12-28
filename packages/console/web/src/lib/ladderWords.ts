/** The ladder's words shared by its tabs. An arm's config name shows on its own page and in the arms
 *  list's hover; everywhere else it goes by what it does. */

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
