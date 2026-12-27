/** Words and scales for earnings' positions tab. Every dollar arrives computed; nothing here makes one. */
import {
  earningsArmName,
  earningsSetApartGroup,
  type EarningsCopy,
  type EarningsDatedEnd,
  type EarningsHeldEvent,
  type EarningsLegAt,
  type EarningsLoopSays,
  type EarningsPosition,
  type EarningsPositionDetail,
  type EarningsPositions,
} from "@console/shared";
import { plural } from "./format";
import { holdOf } from "./earningsChanges";
import { clock12, waitingWords } from "./earningsToday";

const upper = (s: string) => s.charAt(0).toUpperCase() + s.slice(1);
const day3 = (iso: string) => new Date(`${iso}T12:00:00Z`).toLocaleDateString("en-US", { weekday: "short", timeZone: "UTC" });
const date3 = (iso: string) =>
  new Date(`${iso}T12:00:00Z`).toLocaleDateString("en-US", { month: "short", day: "numeric", timeZone: "UTC" });

/** A time today, else its weekday inside the week ahead or behind, else its date: "3:20 PM", "Fri 3:20 PM", "Feb 5 3:20 PM". */
export function whenWords(day: string, time: string, today: string): string {
  if (day === today) return clock12(time);
  const apart = Math.abs(Date.parse(day) - Date.parse(today)) / 86_400_000;
  return `${apart < 7 ? day3(day) : date3(day)} ${clock12(time)}`;
}

export type LoopWords = { chip: string; warn: boolean; words: string };
/** What the loop's last pass over a trade came to: a chip and a sentence. */
export function loopWords(l: EarningsLoopSays): LoopWords {
  if (l.state === "unchecked") return { chip: "not checked", warn: false, words: "The loop has not checked it yet" };
  if (l.state === "entry") return { chip: "holding", warn: false, words: "Entry day, before the report" };
  if (l.state === "unpriced") return { chip: "not priced", warn: true, words: "No usable price at the last check" };
  if (l.state === "holding") return { chip: "holding", warn: false, words: "No rule met" };
  const words = upper(waitingWords({ reason: l.reason ?? "", gate: l.gate ?? "" }));
  return { chip: l.waited === null ? "held" : `held ${Math.min(l.waited.minutes, l.waited.of)} of ${l.waited.of} min`, warn: true, words };
}

/** One stretch of the loop's log in a sentence. */
export const logWords = (l: EarningsLoopSays): string => {
  const w = loopWords(l);
  return l.waited === null ? `${w.words}.` : `${w.words}, ${Math.min(l.waited.minutes, l.waited.of)} of ${l.waited.of} min.`;
};

/** "47 / 52 put, 61 / 66 call". */
export function strikeWords(legs: readonly EarningsLegAt[]): string {
  const of = (kind: "put" | "call") => {
    const k = legs
      .filter((l) => l.kind === kind)
      .map((l) => l.strike)
      .sort((a, b) => a - b);
    return k.length === 0 ? [] : [`${k.join(" / ")} ${kind}`];
  };
  return [...of("put"), ...of("call")].join(", ");
}

export function nearestWords(n: EarningsPosition["nearest"]): string | null {
  if (n === null) return null;
  const pct = `${Math.abs(n.awayPct).toFixed(1)}%`;
  if (n.kind === "middle") return `middle ${pct} ${n.above ? "above" : "below"}`;
  return `${n.kind} ${pct} ${n.awayPct < 0 ? "past" : "away"}`;
}

export const sessionWords = (t: Pick<EarningsPosition, "sessionsHeld" | "sessionCap">): string =>
  t.sessionCap === null ? "no session limit" : t.sessionsHeld === null ? "session n/r" : `session ${t.sessionsHeld} of ${t.sessionCap}`;

/** Each name once: "ZEPH, TESK, HALX". */
const names = (e: EarningsDatedEnd) => [...new Set(e.trades.map((t) => t.symbol))].join(", ");
const verb = (e: EarningsDatedEnd) => (e.trades.length === 1 ? "closes" : "close");
export function endWords(e: EarningsDatedEnd): string {
  const who = names(e);
  switch (e.kind) {
    case "patience":
      return `${who} ${verb(e)} even with wide quotes, if its rule still says so.`;
    case "sessions":
      return `${who}: ${plural(e.trades.length, "trade")} ${e.trades.length === 1 ? "reaches" : "reach"} the session limit and ${verb(e)}.`;
    case "pin":
      return `${who} ${verb(e)} if the price is near a sold strike.`;
    case "expiry":
      return `${who} ${e.trades.length === 1 ? "expires" : "expire"} that day and ${verb(e)}.`;
  }
}

/** What a copy does that its original does not, and how far along it is. */
export function copyWords(c: EarningsCopy): { name: string; rule: string; now: string } {
  const now = loopWords(c.loop);
  const said = now.warn ? `${upper(now.chip)}` : upper(now.chip);
  if (earningsSetApartGroup(c.arm) === "filtered") return { name: "Filtered", rule: "entered only when the filter keeps it", now: said };
  const { name } = earningsArmName(c.arm);
  const hold = holdOf(name);
  if (hold !== null)
    return {
      name: `Held ${hold} sessions`,
      rule: `also closes after ${hold} sessions`,
      now: now.warn ? said : c.sessionsHeld === null ? "Session n/r" : `Session ${c.sessionsHeld} of ${hold}`,
    };
  if (name === "protect-breakeven")
    return {
      name: "Protects breakeven",
      rule: "closes if it falls back to breakeven",
      now: now.warn ? said : c.armed === null ? "Armed n/r" : c.armed ? "Armed" : "Not armed yet",
    };
  return { name: upper(name.replace(/-/g, " ")), rule: "one exit rule added", now: said };
}

/** A price's place on its report's scale, in percent. */
export const placeOf = (v: number, s: NonNullable<EarningsHeldEvent["scale"]>): number =>
  Math.max(0, Math.min(100, ((v - s.lo) / (s.hi - s.lo)) * 100));

const mins = (hhmm: string) => Number(hhmm.slice(0, 2)) * 60 + Number(hhmm.slice(3));
const OPEN = 570;
/** The width the entry afternoon takes, and the gap after it, in percent. */
const ENTRY = 8;
const GAP = 2;

export interface PathBox {
  x: (day: string, time: string) => number;
  /** The first ten minutes of each session after entry, when nothing can close: left and width. */
  shut: Array<{ left: number; width: number }>;
  marks: Array<{ x: number; words: string; last: boolean }>;
}

/** The time axis: the entry afternoon in a narrow strip, then each session since at one width. Prices are
 *  saved in session only, so a night is a gap. */
export function boxOf(d: Pick<EarningsPositionDetail, "sessions">, exits: string): PathBox {
  const after = d.sessions.slice(1);
  const each = (100 - ENTRY - GAP - GAP * Math.max(0, after.length - 1)) / Math.max(1, after.length);
  const left = (i: number) => ENTRY + GAP + i * (each + GAP);
  const x = (day: string, time: string) => {
    const i = after.findIndex((s) => s.day === day);
    if (i < 0) {
      const close = mins(d.sessions[0]?.close ?? "16:00");
      return Math.max(0, Math.min(ENTRY, ((mins(time) - (close - 30)) / 30) * ENTRY));
    }
    const span = mins(after[i]!.close) - OPEN;
    return left(i) + Math.max(0, Math.min(1, (mins(time) - OPEN) / span)) * each;
  };
  return {
    x,
    shut: after.map((s, i) => ({ left: left(i), width: x(s.day, exits) - left(i) })),
    marks: [
      ...(d.sessions[0] === undefined ? [] : [{ x: 0, words: day3(d.sessions[0].day), last: false }]),
      ...after.map((s, i) => ({ x: left(i), words: after.length === 1 ? "9:30" : day3(s.day), last: false })),
      ...(after.length === 1
        ? [
            { x: x(after[0]!.day, "12:00"), words: "12:00", last: false },
            { x: 100, words: clock12(after[0]!.close).replace(/ [AP]M/, ""), last: true },
          ]
        : []),
    ],
  };
}

/** A path as one line a session, in a box 100 by 100. */
export function runsOf(points: ReadonlyArray<{ day: string; time: string; v: number }>, box: PathBox, lo: number, hi: number): string[] {
  const runs = new Map<string, string[]>();
  for (const p of points)
    runs.set(p.day, [...(runs.get(p.day) ?? []), `${box.x(p.day, p.time).toFixed(2)},${(((hi - p.v) / (hi - lo)) * 100).toFixed(2)}`]);
  return [...runs.values()].map((r) => r.join(" "));
}

export const expiryNote = (x: EarningsPositions): string | null => {
  const capped = x.byExpiry.filter((r) => r.capped);
  return capped.length === 0
    ? null
    : `${capped.length === x.byExpiry.length ? "All" : date3(capped[0]!.key)} closed by the session limit first`;
};
