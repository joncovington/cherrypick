/** Words and scales for earnings' performance tab. Every dollar arrives computed; nothing here makes one. */
import { earningsArmName, type EarningsRecord, type EarningsRecordArm, type EarningsShare } from "@console/shared";
import { fmtCount } from "./format";
import { strategyWords } from "./earningsToday";
import { roundAxis } from "./meicRecord";

/** Fewer closed trades or reports than this carry a chip saying so. */
export const FEW = 30;

const CHANGES: Record<string, string> = {
  lifecycle_cutover: "exits managed over days",
  entry_universe_construction: "fewer names listed",
  winrate_nearest_close_window: "past moves read closer",
  advisor_era_cutover: "this era began",
  symbol_screen_edge_gates_off: "three entry checks off",
  expiry_settlement: "expiries settled",
  exit_gate_absolute_spread_floor: "wide-quote rule eased",
  entry_calendar_admissibility_gate_removed: "more names let in",
  spread_gate_zero_bid_floor: "zero bids let through",
  expiry_close: "closes before expiry",
  entry_universe: "tradable names only",
  entry_and_exit_patience: "waits for better quotes",
  review_2026_11: "exit rules changed",
};
/** What changed, in a few words; a change this does not know says its own key. */
export const changeWords = (key: string): string => CHANGES[key] ?? key.replace(/_/g, " ");

export type Side = "up" | "down" | "unclear" | "none";
/** Where the whole 90% range sits against zero. */
export const sideOf = (s: Pick<EarningsShare, "range">): Side =>
  s.range === null ? "none" : s.range[0] > 0 ? "up" : s.range[1] < 0 ? "down" : "unclear";
export const SIDE_WORDS: Record<Side, string> = { up: "above zero", down: "below zero", unclear: "can't tell", none: "" };

/** A half width, in percent, that holds every share and range. */
export const axisOf = (shares: readonly EarningsShare[]): number => roundAxis(shares.flatMap((s) => [s.share ?? 0, ...(s.range ?? [])]));

/** How many trading strategies are clearly above zero, and what of the rest. */
export function verdictOf(x: Pick<EarningsRecord, "shares" | "arms">): { up: number; of: number; ranged: number; rest: string } {
  const retired = new Set(x.arms.filter((a) => a.retired).map((a) => a.arm));
  const trading = x.shares.filter((s) => !retired.has(s.arm)).map(sideOf);
  const n = (side: Side) => trading.filter((s) => s === side).length;
  const [up, down] = [n("up"), n("down")];
  const reports = x.shares.some((s) => s.reports > 1);
  const rest =
    trading.length === 0
      ? "every trading strategy's closed trades are flagged and left out"
      : trading.length === n("none")
        ? reports
          ? "no range: nothing was recorded at risk"
          : "no range yet: a range needs 2 reports"
        : up + down === 0
          ? "every trading range crosses zero, so none can be told yet"
          : down === 0
            ? "a range on its own side of zero is all this sample can show"
            : `${fmtCount(down)} clearly below zero`;
  return { up, of: trading.length, ranged: x.shares.filter((s) => s.range !== null).length, rest };
}

/** What a set-apart arm is, under its name. */
export function apartWords(a: Pick<EarningsRecordArm, "arm" | "group">): string | null {
  const { twinOf } = earningsArmName(a.arm);
  if (twinOf === null) return null;
  const of = strategyWords(twinOf).toLowerCase();
  return a.group === "filtered" ? `entry filters on ${of}` : a.group === "exit" ? `one exit added to ${of}` : `trial on ${of}`;
}

/** The first and the last, for the two ends of an axis. */
export const endsOf = <T>(rows: readonly T[]): T[] => (rows.length < 2 ? [...rows] : [rows[0]!, rows.at(-1)!]);

/** The strategies that closed a trade and have no share: every one of their trades is flagged and left out, or the
 *  module no longer lists them. */
export function leftOut(x: Pick<EarningsRecord, "arms" | "shares">): Array<{ a: EarningsRecordArm; why: string }> {
  const read = new Set(x.shares.map((s) => s.arm));
  return x.arms
    .filter((a) => a.group === null && !read.has(a.arm))
    .map((a) => ({ a, why: a.flagged === a.money.trades ? "every trade is flagged" : "not in the module's verdict" }));
}
