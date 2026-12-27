/** Words and scales for earnings' decisions tab. Every dollar and every count arrives computed. */
import type { EarningsBlocker, EarningsDecisionDetail, EarningsDecisions, EarningsDecisionStep, EarningsExitLane } from "@console/shared";
import { armWords, clock12, reasonWords, strategyWords } from "./earningsToday";

/** Minutes after midnight as "9:40 AM"; `bare` drops the half of the day, for an axis. */
export function atWords(m: number, bare = false): string {
  const t = clock12(`${String(Math.floor(m / 60)).padStart(2, "0")}:${String(m % 60).padStart(2, "0")}`);
  return bare ? t.replace(/ [AP]M$/, "") : t;
}
export const upper = (s: string) => s.charAt(0).toUpperCase() + s.slice(1);

/** "18 min", "1 h 6 min". */
export function spanWords(m: number): string {
  if (m < 60) return `${m} min`;
  return m % 60 === 0 ? `${Math.floor(m / 60)} h` : `${Math.floor(m / 60)} h ${m % 60} min`;
}
/** How long an exit was held: "none" where nothing held it, "under 1 min" where the next check took it. */
export const heldWords = (held: number | null): string => (held === null ? "none" : held === 0 ? "under 1 min" : spanWords(held));

export const BLOCKERS: Record<EarningsBlocker, { cls: string; words: (exits: string) => string }> = {
  early: { cls: "ed-early", words: (exits) => `before ${clock12(exits).replace(/ AM$/, "")}` },
  wide: { cls: "ed-wide", words: () => "quotes too wide" },
  turn: { cls: "ed-turn", words: () => "waiting its turn" },
  other: { cls: "ed-other", words: () => "the close failed" },
};

const LONG: Record<string, string> = {
  pead_loser: "losing on the first morning",
  max_hold: "session limit",
  assignment_risk: "sold option may be assigned",
  pin_risk: "price near a sold strike",
  expiry_close: "expiring that day",
  leg_stop_delta: "sold option's delta",
};
/** Why a trade was to close, as a heading. */
export const exitWords = (reason: string): string => upper(LONG[reason] ?? reasonWords(reason));

export const laneName = (l: Pick<EarningsExitLane, "arm" | "strategy">, apart: boolean): string =>
  apart && l.arm !== null ? armWords(l.arm) : strategyWords(l.strategy);

export const stateWords = (l: Pick<EarningsExitLane, "state" | "at">, running: boolean): string =>
  l.state === "closed" ? atWords(l.at) : l.state === "gone" ? "went away" : running ? "waiting" : "not closed";

/** The lanes' shared clock: from the open to a quarter hour past the last mark, with a tick at each step. */
export function axisOf(lanes: readonly EarningsExitLane[], exits: string): { from: number; to: number; exits: number; ticks: number[] } {
  const from = 570;
  const last = Math.max(from + 45, ...lanes.map((l) => l.at), ...lanes.flatMap((l) => l.runs.map((r) => r.to)));
  const to = Math.min(960, Math.ceil((last + 1) / 15) * 15);
  const step = [15, 30, 60, 90].find((s) => (to - from) / s <= 6) ?? 120;
  const starts = Number(exits.slice(0, 2)) * 60 + Number(exits.slice(3));
  const ticks = [from];
  for (let m = Math.ceil((from + 1) / step) * step; m < to; m += step) ticks.push(m);
  // The start of exits is worth its own mark where no other sits beside it.
  const gap = (to - from) * 0.08;
  const out = ticks.filter((m) => m === from || (m - from >= gap && (starts - from < gap || Math.abs(m - starts) >= gap)));
  if (starts - from >= gap) out.push(starts);
  return { from, to, exits: starts, ticks: out.sort((a, b) => a - b) };
}

export const STEP_CLS = (s: EarningsDecisionStep): string => (s.state === "held" ? BLOCKERS[s.kind ?? "other"].cls : `ed-${s.state}`);

const DID: Record<string, string> = {
  assignment_risk: "early, it may be assigned",
  expiry_close: "on its last day",
  expired: "at expiration",
  hold_3: "after 3 sessions",
};
/** How a close reads after "Close": "at target", "for session limit". */
const closeWords = (reason: string | null): string => {
  const said = reasonWords(reason);
  return DID[reason ?? ""] ?? (said.startsWith("at ") ? said : `for ${exitWords(reason ?? "").toLowerCase()}`);
};

/** Why no trade was judged. */
export function quietWords(q: NonNullable<EarningsDecisions["quiet"]>, running: boolean): string {
  const held = q.open === 1 ? "1 trade was open" : `${q.open} trades were open`;
  if (q.why === "unpriced") return `${held}, and no check had a usable price.`;
  if (q.why === "unchecked") return `${held}, and ${running ? "none has been checked yet" : "none was checked"}.`;
  if (q.why === "entered") return "The only trades open were entered on the last session, and are first checked the session after.";
  return "No strategy had a trade open, so there was nothing to check for an exit.";
}

/** What a stretch of checks decided, and why nothing came of it. */
export function stepWords(s: EarningsDecisionStep, exits: string): { did: string; why: string } {
  if (s.state === "unpriced") return { did: "No decision", why: "no usable price" };
  if (s.state === "hold")
    return {
      did: "Hold",
      why:
        s.reason === null
          ? "no exit seen"
          : s.reason === "profit_target"
            ? "back below target"
            : s.reason === "stop_loss"
              ? "back above the stop"
              : "the reason went away",
    };
  const did = `Close ${closeWords(s.reason)}`;
  return s.state === "closed" ? { did: did.replace(/^Close/, "Closed"), why: "" } : { did, why: BLOCKERS[s.kind ?? "other"].words(exits) };
}

/** The one line that matters about an opened trade: a time and a sentence. */
export function headOf(d: EarningsDecisionDetail): { value: string; unit: string; words: string } | null {
  if (d.until !== null)
    return d.until.kind === "early"
      ? { value: clock12(d.until.at), unit: "at the earliest", words: "exits start then, if there is still a reason to close" }
      : { value: clock12(d.until.at), unit: "at the latest", words: "it then closes on wide quotes, if there is still a reason to" };
  const end = d.steps.at(-1);
  if (d.state === "closed" && end !== undefined)
    return { value: atWords(end.from), unit: "closed", words: exitWords(d.reason).toLowerCase() };
  if (d.state === "gone")
    return { value: "Went away", unit: "", words: d.running ? "no reason to close it now" : "no reason to close it at the last check" };
  return d.running
    ? { value: "Next check", unit: "", words: "it is tried again every minute" }
    : { value: "Not closed", unit: "", words: "the session ended with the exit still held" };
}

export const RANGE_WORDS: Record<EarningsDecisions["span"], string> = {
  day: "that day",
  week: "this week",
  month: "this month",
  year: "this year",
  all: "in this era",
};
