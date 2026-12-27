/**
 * MEIC's attempts tab, worked out: each arm's day as stretches of one answer, the stretches the loop did not
 * check in, how long an arm waited between entries and on what, and where its strikes sit.
 *
 * Minutes are ET minutes of the day. The rows are the server's thinned ones, at most one a minute for each
 * arm and outcome, with every entry kept; a count comes from the arm's own totals, never from them.
 */
import { meicSetApartGroup } from "@console/shared";
import type { ArmRailEntry, AttemptRow } from "../components/Attempts";
import type { OccupancyLeg } from "../components/OccupancyMap";
import { etMinuteOfDay } from "./etTime";

export const OPEN = 9 * 60 + 30;
export const CLOSE = 16 * 60;
export const EARLY_CLOSE = 13 * 60;
/** Minutes with no check from any arm before it reads as the loop not running, not a slow pass. */
const GAP = 3;

/** What a minute's check came to: `out` is hours, a no-entry day or a limit; `none` is no check at all. */
export type Answer = "filled" | "no_fill" | "cadence" | "strike" | "gate" | "out" | "none";

const ANSWER: Record<string, Answer> = {
  filled: "filled",
  no_fill: "no_fill",
  cadence_blocked: "cadence",
  sign_rule_blocked: "strike",
  duplicate_blocked: "strike",
  window_blocked: "out",
};
export const answerOf = (outcome: string): Answer => ANSWER[outcome] ?? "gate";

/** A row's recorded reason: its detail, or its outcome where it has none (the server's own key). */
export const reasonKey = (r: Pick<AttemptRow, "blockDetail" | "outcome">) => r.blockDetail ?? r.outcome;

export interface Check {
  minute: number;
  answer: Answer;
  row: AttemptRow;
}

/** Each arm's checks inside the session, one a minute. Where a minute holds several, an entry outranks the rest. */
export function checksByArm(rows: AttemptRow[], close: number): Map<string, Check[]> {
  const rank = (a: Answer) => (a === "filled" ? 2 : a === "no_fill" ? 1 : 0);
  const arms = new Map<string, Map<number, Check>>();
  for (const row of rows) {
    const at = etMinuteOfDay(row.ts);
    if (at === null || at < OPEN || at >= close) continue;
    const minute = Math.floor(at);
    const own = arms.get(row.arm) ?? arms.set(row.arm, new Map()).get(row.arm)!;
    const answer = answerOf(row.outcome);
    const seen = own.get(minute);
    if (seen === undefined || rank(answer) >= rank(seen.answer)) own.set(minute, { minute, answer, row });
  }
  return new Map([...arms].map(([arm, m]) => [arm, [...m.values()].sort((a, b) => a.minute - b.minute)]));
}

export interface Span {
  from: number;
  to: number;
}

/** Where no arm checked for `GAP` minutes or more, from the open to `end`. */
export function loopGaps(checks: Map<string, Check[]>, end: number): Span[] {
  const ran = new Set([...checks.values()].flatMap((c) => c.map((x) => x.minute)));
  const out: Span[] = [];
  let from: number | null = null;
  for (let m = OPEN; m <= end; m++) {
    const quiet = m < end && !ran.has(m);
    if (quiet && from === null) from = m;
    if (!quiet && from !== null) {
      if (m - from >= GAP) out.push({ from, to: m });
      from = null;
    }
  }
  return out;
}

export interface Run extends Span {
  answer: Answer;
}

/** An arm's day as stretches of one answer. An entry stays its own mark; a minute or two missed is bridged. */
export function runsOf(checks: Check[]): Run[] {
  const out: Run[] = [];
  for (const c of checks) {
    const last = out.at(-1);
    const near = last !== undefined && c.minute - last.to < GAP;
    if (near && last.answer === c.answer && c.answer !== "filled") last.to = c.minute + 1;
    else {
      if (near && last.answer !== "filled") last.to = c.minute;
      out.push({ from: c.minute, to: c.minute + 1, answer: c.answer });
    }
  }
  return out;
}

export const entryMinutes = (checks: Check[]) => checks.filter((c) => c.answer === "filled").map((c) => c.minute);
/** Its checks inside its own entry times. */
const inTimes = (checks: Check[]) => checks.filter((c) => reasonKey(c.row) !== "outside_entry_window");

export interface Wait extends Span {
  /** `now` where the wait is still going on, `end` where it ran to the end of its entry times. */
  until: "entry" | "end" | "now";
  /** Minutes by what stopped them. */
  parts: Array<{ answer: Answer; n: number }>;
}

const PART_ORDER: Answer[] = ["cadence", "strike", "gate", "no_fill", "out", "none"];

/** An arm's stretches without an entry inside its entry times, longest first. `now` is null after the close. */
export function waitsOf(checks: Check[], gaps: Span[], now: number | null): Wait[] {
  const inside = inTimes(checks);
  if (inside.length === 0) return [];
  const fills = entryMinutes(checks);
  const last = inside.at(-1)!.minute + 1;
  // Its entry times may be over while the session is not: then the wait ended with them.
  const going = now !== null && checks.at(-1)!.minute === inside.at(-1)!.minute;
  const marks = [...fills, going ? Math.max(now, last) : last];
  const starts = [inside[0]!.minute, ...fills];
  return starts
    .map((from, i): Wait => {
      const to = marks[i]!;
      const held = (m: number) => m >= from && m < to;
      const count = new Map<Answer, number>();
      const add = (a: Answer, n: number) => n > 0 && count.set(a, (count.get(a) ?? 0) + n);
      for (const c of checks) if (held(c.minute) && c.answer !== "filled") add(c.answer, 1);
      for (const g of gaps) add("none", Math.min(g.to, to) - Math.max(g.from, from));
      return {
        from,
        to,
        until: i < fills.length ? "entry" : going ? "now" : "end",
        parts: PART_ORDER.flatMap((answer) => (count.has(answer) ? [{ answer, n: count.get(answer)! }] : [])),
      };
    })
    .filter((w) => w.to - w.from > 1 && w.parts.length > 0)
    .sort((a, b) => b.to - b.from - (a.to - a.from));
}

/** Arms by entries, most first, then by name; the arms set apart last. */
export function laneOrder(arms: ArmRailEntry[]): ArmRailEntry[] {
  const apart = (a: ArmRailEntry) => Number(meicSetApartGroup(a.arm) !== null);
  return [...arms].sort((a, b) => apart(a) - apart(b) || b.fills - a.fills || a.arm.localeCompare(b.arm));
}

/** The one reason every arm's every check was refused for, or null. */
export function oneDetail(arms: ArmRailEntry[]): string | null {
  const key = Object.keys(arms[0]?.refusalDetails ?? {})[0];
  if (key === undefined) return null;
  return arms.every((a) => a.refusalDetails[key] === a.attempts) ? key : null;
}

/** Seconds until an arm's spacing clears, from its last check; null where that is not what holds it. */
export function clearsIn(last: AttemptRow | undefined, nowMs: number, atMs: number | null): number | null {
  if (last === undefined || atMs === null || last.outcome !== "cadence_blocked" || last.secondsUntilCadenceClear === null) return null;
  return Math.max(0, last.secondsUntilCadenceClear - (nowMs - atMs) / 1000);
}

/** The symbol most of the arms' checks were for, and every symbol checked. */
export function symbolsOf(rows: AttemptRow[]): { main: string | null; all: string[] } {
  const n = new Map<string, number>();
  for (const r of rows) if (r.symbol !== null && meicSetApartGroup(r.arm) === null) n.set(r.symbol, (n.get(r.symbol) ?? 0) + 1);
  if (n.size === 0) for (const r of rows) if (r.symbol !== null) n.set(r.symbol, (n.get(r.symbol) ?? 0) + 1);
  const all = [...n].sort((a, b) => b[1] - a[1] || a[0].localeCompare(b[0])).map(([s]) => s);
  return { main: all[0] ?? null, all };
}

export interface HeldStrikes {
  arm: string;
  condors: number;
  strikes: Array<{ strike: number; legs: OccupancyLeg[] }>;
}

/** Each arm's open strikes, low to high; arms by condors held, and none of those set apart unless asked. */
export function heldStrikes(legs: OccupancyLeg[], apart: boolean): HeldStrikes[] {
  const arms = [...new Set(legs.map((l) => l.arm))].filter((a) => apart || meicSetApartGroup(a) === null);
  return arms
    .map((arm) => {
      const own = legs.filter((l) => l.arm === arm);
      const at = new Map<number, OccupancyLeg[]>();
      for (const l of own) at.set(l.strike, [...(at.get(l.strike) ?? []), l]);
      const shorts = (right: string) => own.filter((l) => l.sign < 0 && l.right === right).reduce((n, l) => n + l.count, 0);
      return {
        arm,
        // A condor holds one short of each side; a row missing one side's strike still counts by the other.
        condors: Math.max(shorts("P"), shorts("C")),
        strikes: [...at]
          .sort((a, b) => a[0] - b[0])
          .map(([strike, l]) => ({ strike, legs: l.sort((a, b) => b.right.localeCompare(a.right) || a.sign - b.sign) })),
      };
    })
    .sort((a, b) => b.condors - a.condors || a.arm.localeCompare(b.arm));
}

/** The price line the strikes are drawn on: its ends, its labels, and the closest two strikes as a share of it. */
export function strikeAxis(rows: HeldStrikes[], spot: number | null): { lo: number; hi: number; ticks: number[]; step: number } | null {
  const all = [...new Set(rows.flatMap((r) => r.strikes.map((s) => s.strike)))].sort((a, b) => a - b);
  if (all.length === 0) return null;
  const ends = [all[0]!, all.at(-1)!, ...(spot === null ? [] : [spot])];
  const [min, max] = [Math.min(...ends), Math.max(...ends)];
  const pad = Math.max((max - min) * 0.05, min * 0.0005);
  const [lo, hi] = [min - pad, max + pad];
  const near = Math.min(...all.slice(1).map((s, i) => s - all[i]!), hi - lo);
  const every = [1, 2, 5, 10, 25, 50, 100, 250, 500, 1000].find((t) => (hi - lo) / t <= 7) ?? 2500;
  const ticks: number[] = [];
  for (let t = Math.ceil(lo / every) * every; t <= hi; t += every) ticks.push(t);
  return { lo, hi, ticks, step: near / (hi - lo) };
}
