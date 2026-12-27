/** Words and small sums for earnings' today tab. Every dollar arrives computed; nothing here makes one. */
import {
  earningsArmName,
  earningsSetApartGroup,
  type EarningsClock,
  type EarningsFilledLeg,
  type EarningsHeldTrade,
  type EarningsTradeDetail,
  type EarningsWindowMoney,
} from "@console/shared";

const STRATEGIES: Record<string, string> = {
  iron_fly: "Iron fly",
  iron_condor: "Iron condor",
  directional_credit_spread: "Credit spread",
  expected_move_butterfly: "Butterfly",
  broken_wing_butterfly: "Broken-wing butterfly",
  atm_calendar: "Calendar",
  double_calendar: "Double calendar",
};

/** A code as words: "avg_volume" → "Avg volume". */
const spoken = (code: string) => {
  const words = code.replace(/[_-]/g, " ").trim();
  return words.charAt(0).toUpperCase() + words.slice(1);
};

export const strategyWords = (strategy: string): string => STRATEGIES[strategy] ?? spoken(strategy);

const EXITS: Record<string, string> = { "protect-breakeven": "protects breakeven", "hold-3": "held 3 sessions" };

/** An arm's name in words: "Iron fly", "Filtered iron condor", "Iron condor, protects breakeven". */
export function armWords(arm: string): string {
  const { name, twinOf } = earningsArmName(arm);
  const group = earningsSetApartGroup(arm);
  if (group === null || twinOf === null) return strategyWords(name);
  if (group === "filtered") return `Filtered ${strategyWords(twinOf).toLowerCase()}`;
  return `${strategyWords(twinOf)}, ${EXITS[name] ?? name.replace(/-/g, " ")}`;
}

const REASONS: Record<string, string> = {
  profit_target: "at target",
  stop_loss: "at stop",
  time_exit: "time limit",
  legacy_next_morning: "next morning",
  expiry_close: "closed on expiry day",
  max_hold: "session limit",
  assignment_risk: "assignment risk",
  pead_loser: "first-morning loser",
  leg_stop_delta: "short leg's delta",
  pin_risk: "pin risk",
  expired: "expired",
  protect_breakeven: "at breakeven",
  hold_3: "after 3 sessions",
};
/** Why a trade closed. */
export const reasonWords = (reason: string | null): string => (reason === null ? "n/r" : (REASONS[reason] ?? spoken(reason).toLowerCase()));

const GATES: Record<string, string> = {
  spread_too_wide: "quotes too wide",
  before_exec_window: "exits not open yet",
  tick_execution_cap: "next in line",
  unusable_mark: "no usable price",
};
const DECIDED: Record<string, string> = {
  profit_target: "target reached",
  stop_loss: "stop reached",
  max_hold: "session limit reached",
  missing_leg_quotes: "a quote is missing",
};
/** An exit the loop decided on and could not take: "target reached, quotes too wide". */
export const waitingWords = (w: { reason: string; gate: string }): string =>
  `${DECIDED[w.reason] ?? reasonWords(w.reason)}, ${GATES[w.gate] ?? spoken(w.gate).toLowerCase()}`;

const REFUSALS: Record<string, string> = {
  avg_volume_below_minimum: "Too little volume",
  no_listed_options: "No options listed",
  not_tradable: "Options too thin",
  price_below_minimum: "Price too low",
  bid_ask_spread_too_wide: "Quotes too wide",
  front_expiration_days_too_far_out: "No near expiration",
  expected_move_pct_below_minimum: "Expected move too small",
  expected_move_below_minimum: "Expected move too small",
  term_structure_insufficient: "Front IV not high enough",
  combined_open_interest_below_minimum: "Too little open interest",
  no_weekly_options: "No weekly options",
};
export const refusalWords = (reason: string): string => REFUSALS[reason] ?? spoken(reason);

/** "15:20" → "3:20 PM"; "09:40" → "9:40 AM". */
export function clock12(hhmm: string): string {
  const [h, m] = hhmm.split(":");
  const hour = Number(h);
  return `${hour % 12 === 0 ? 12 : hour % 12}:${m} ${hour < 12 ? "AM" : "PM"}`;
}

export interface ClockStep {
  at: string;
  words: string;
  state: "done" | "now" | "ahead";
}

/** The day's times, each past, running or ahead. Once the market has closed nothing is running. */
export function clockSteps(c: EarningsClock): ClockStep[] {
  const steps: Array<[string, string]> = [
    ["09:30", "Prices only, no exits"],
    [c.exits, "Exits start"],
    [c.expiryClose, "Anything expiring today closes"],
    ...(c.scan === null ? [] : [[c.scan, "Tonight's names are screened again and entered"] as [string, string]]),
    ...(c.lastEntry === null ? [] : [[c.lastEntry, "Last entry"] as [string, string]]),
    ...(c.scan === null ? [[c.close, "The market closes early, no entries"] as [string, string]] : []),
  ];
  const begun = steps.filter(([at]) => at <= c.now).length;
  return steps.map(([at, words], i) => ({
    at,
    words,
    state: c.now >= c.close || i < begun - 1 ? "done" : i === begun - 1 ? "now" : "ahead",
  }));
}

/** Where a gross result sits between what would stop a trade and what would take it, 0 to 100, with the
 *  entry's own place. The floor is the stop, or the most it can lose where the strategy has none. Null
 *  where either end is not known. */
export function trackOf(t: EarningsHeldTrade): { floor: number; isStop: boolean; target: number; at: number | null; zero: number } | null {
  const floor = t.stop ?? (t.maxLoss === null ? null : -Math.abs(t.maxLoss));
  if (floor === null || t.target === null || t.target <= floor) return null;
  const span = t.target - floor;
  const place = (v: number) => Math.max(0, Math.min(100, ((v - floor) / span) * 100));
  const gross = t.entryCash === null || t.closeNow === null ? null : t.entryCash + t.closeNow;
  return { floor, isStop: t.stop !== null, target: t.target, at: gross === null ? null : place(gross), zero: place(0) };
}

/** What the costs took of a gross gain, in percent; null where the gross was not a gain. */
export const costShare = (m: EarningsWindowMoney): number | null => (m.gross > 0 ? (m.costs / m.gross) * 100 : null);

/** Up to `n` places spread evenly over a list, the first and last among them. */
export function spread(length: number, n: number): number[] {
  if (length <= n) return Array.from({ length }, (_, i) => i);
  return Array.from({ length: n }, (_, i) => Math.round((i * (length - 1)) / (n - 1)));
}

/** "Sell 2 puts 100". */
export const legWords = (l: Pick<EarningsFilledLeg, "action" | "contracts" | "kind" | "strike">): string =>
  `${l.action === "sell" ? "Sell" : "Buy"} ${l.contracts} ${l.kind}${l.contracts === 1 ? "" : "s"} ${l.strike}`;

export interface PathShape {
  /** One line a session, as SVG points in percent of the box. */
  runs: string[];
  /** Each session and where it starts. */
  sessions: Array<{ day: string; x: number }>;
  lines: Array<{ key: "zero" | "stop" | "target"; value: number; y: number }>;
  zero: number;
  last: { gross: number; y: number };
}

/** A trade's saved prices laid out in a box 100 by 100. The scale always holds zero, the stop and the
 *  target, so a path is read against what would have ended it. Null with nothing saved. */
export function pathOf(d: Pick<EarningsTradeDetail, "path" | "stop" | "target">): PathShape | null {
  if (d.path.length === 0) return null;
  const gross = d.path.map((p) => p.gross);
  const ends = [d.stop, d.target].filter((v): v is number => v !== null);
  const [lo, hi] = [Math.min(0, ...gross, ...ends), Math.max(0, ...gross, ...ends)];
  const span = hi - lo || 1;
  const y = (v: number) => Math.round((4 + ((hi - v) / span) * 92) * 100) / 100;
  const x = (i: number) => Math.round((d.path.length === 1 ? 100 : (i / (d.path.length - 1)) * 100) * 100) / 100;
  const runs = new Map<string, string[]>();
  const sessions: PathShape["sessions"] = [];
  d.path.forEach((p, i) => {
    const run = runs.get(p.session) ?? [];
    if (run.length === 0) sessions.push({ day: p.session, x: x(i) });
    run.push(`${x(i)},${y(p.gross)}`);
    runs.set(p.session, run);
  });
  const lines: PathShape["lines"] = [{ key: "zero", value: 0, y: y(0) }];
  if (d.stop !== null) lines.push({ key: "stop", value: d.stop, y: y(d.stop) });
  if (d.target !== null) lines.push({ key: "target", value: d.target, y: y(d.target) });
  return {
    runs: [...runs.values()].map((r) => r.join(" ")),
    sessions,
    lines,
    zero: y(0),
    last: { gross: gross.at(-1)!, y: y(gross.at(-1)!) },
  };
}
