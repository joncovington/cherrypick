/** Words and scales for earnings' screening tab. Every count arrives computed. */
import type { EarningsMiss, EarningsMorningState, EarningsReportTime, EarningsScreenBreakdown } from "@console/shared";
import { fmtCount } from "./format";

export const STATES: Array<{ state: EarningsMorningState; label: string; chip: string; cls: string }> = [
  { state: "passes", label: "passes", chip: "chip", cls: "es-pass" },
  { state: "near", label: "just misses", chip: "chip chip-warn", cls: "es-near" },
  { state: "clears", label: "may still clear", chip: "chip chip-warn", cls: "es-clears" },
  { state: "fails", label: "fails", chip: "chip chip-bad", cls: "es-fail" },
  { state: "unchecked", label: "not checked", chip: "chip", cls: "es-none" },
];
export const stateOf = (s: EarningsMorningState) => STATES.find((x) => x.state === s)!;

const CRITERIA: Record<string, { name: string; fmt: (v: number) => string; below?: true }> = {
  price: { name: "Price", fmt: (v) => `$${v.toFixed(2)}` },
  combined_open_interest: { name: "Open interest", fmt: (v) => fmtCount(Math.round(v)) },
  term_structure: { name: "Term structure", fmt: (v) => v.toFixed(3), below: true },
  expected_move: { name: "Expected move", fmt: (v) => `$${v.toFixed(2)}` },
  iv_rv_ratio: { name: "IV to usual move", fmt: (v) => v.toFixed(2) },
  winrate: { name: "Stayed inside", fmt: (v) => `${Math.round(v * 100)}%` },
  avg_volume: { name: "Average volume", fmt: (v) => fmtCount(Math.round(v)) },
};
export const criterionWords = (c: string): string => CRITERIA[c]?.name ?? c.replace(/_/g, " ");

/** "IV to usual move 1.09, needs 1.25"; a reading never taken names what is missing. */
export function missWords(m: EarningsMiss): string {
  const c = CRITERIA[m.criterion];
  const name = criterionWords(m.criterion);
  if (m.measured === null || m.needs === null) return `${name} not read`;
  const fmt = c?.fmt ?? String;
  return `${name} ${fmt(m.measured)}, needs ${fmt(m.needs)}${c?.below ? " or lower" : ""}`;
}

/** The meter runs to a quarter past the limit. */
export const LIMIT_AT = 80;
export const meterOf = (m: EarningsMiss): number | null =>
  m.measured === null || !m.needs ? null : Math.max(0, Math.min(100, (m.measured / m.needs) * LIMIT_AT));

const REASONS: Record<string, string> = {
  avg_volume_below_minimum: "Average volume too low",
  no_listed_options: "No options listed",
  iv_rv_ratio_below_minimum: "IV to usual move too low",
  winrate_below_minimum: "Stayed inside too rarely",
  market_cap_below_minimum: "Company too small",
  bid_ask_spread_too_wide: "Spread too wide",
  expected_move_below_minimum: "Dollar move too small",
  expected_move_pct_below_minimum: "Expected move too small",
  price_below_minimum: "Price too low",
  no_weekly_options: "No weekly options",
  insufficient_skew_signal: "Skew too weak",
  direction_signal_neutral: "Skew picks no side",
  combined_open_interest_below_minimum: "Open interest too low",
  front_expiration_days_too_far_out: "Expiry too far out",
  combined_option_volume_below_minimum: "Option volume too low",
  term_structure_insufficient: "Term structure too flat",
  atm_delta_abs_above_maximum: "Delta too high",
  realized_move_too_inconsistent: "Past moves too uneven",
  move_tail_veto: "A past move far too large",
  strategy_retired: "Strategy retired",
  strategy_not_started: "Strategy not started yet",
  entry_window_closed: "Past the entry window",
  not_tradable: "Name not tradable, thin or illiquid",
  order_build_failed: "Order could not be built",
  risk_cap_exceeded: "Over the risk cap",
  leg_quotes_unavailable: "A leg had no quote",
  save_trade_failed: "Trade could not be saved",
  unexpected_error: "The loop hit an error",
};
/** A check that turned a name away, or a drop after it passed. */
export function whyWords(reason: string | null): string {
  if (reason === null) return "Reason not recorded";
  if (reason.endsWith("_unverified")) return "A reading was missing";
  const words = reason.replace(/_/g, " ");
  return REASONS[reason] ?? words.charAt(0).toUpperCase() + words.slice(1);
}
export const KIND_WORDS = { first: "option checks not run", screen: "most common reason", passed: "passed the screen" } as const;

const date3 = (iso: string) =>
  new Date(`${iso}T12:00:00Z`).toLocaleDateString("en-US", { month: "short", day: "numeric", timeZone: "UTC" });
const WHEN: Record<EarningsReportTime, string> = { after: "after close", before: "before open", unknown: "time not given" };
/** "Jan 21, after close". */
export const reportWords = (r: { date: string | null; when: EarningsReportTime }): string =>
  r.date === null ? WHEN[r.when] : `${date3(r.date)}, ${WHEN[r.when]}`;

export const BANDS = [
  ["es-b1", "within a tenth"],
  ["es-b2", "a tenth to a quarter"],
  ["es-b3", "a quarter to half"],
  ["es-b4", "further off"],
] as const;

export const inBands = (bands: readonly number[]): number => bands.reduce((s, v) => s + v, 0);

/** Candidates one option-chain check alone turned away, and how many sat within a tenth of its limit. */
export function nearOf(b: EarningsScreenBreakdown): { close: number; all: number } {
  const chain = b.distances.filter((d) => !d.first);
  return { close: inBands(chain.map((d) => d.bands[0])), all: inBands(chain.map((d) => inBands(d.bands))) };
}
